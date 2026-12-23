#!/usr/bin/env python3
"""Record each process that an orchestrated run starts, say if it is live, and stop them at the close-out.

Usage:
  resources.py start <run folder> --owner <group>-<role>|orchestrator --label TEXT -- COMMAND [ARG ...]
  resources.py status <run folder>
  resources.py close <run folder> [--wait SECONDS]

start   Runs COMMAND in a session of its own and stays until COMMAND ends, so start it in the background.
        It writes <run folder>/resources/<id>.json: the process id, the start time of the process, a
        token that it puts in the environment of COMMAND and, at the end, the exit status. It passes
        SIGTERM, SIGINT and SIGHUP on to COMMAND. Its exit code is the exit code of COMMAND (128 plus
        the signal number when a signal ended it), or 2 when nothing was started.
status  Prints one line for each record (live, exited or unknown) and one line for each helper state
        file. It writes nothing and sends no signal. Exit code 0.
close   Sends SIGTERM to each live process of the run, waits (30 seconds unless --wait says another
        time), and prints the same lines as status. It can run again: a second call finds nothing to
        stop. It does not stop a process of a helper whose state is not `done` or `stopped`, because
        that helper may still work. For a helper that is gone, check that its work is committed and
        pushed, write its state (`runstate.py helper <run folder> <group> <role> stopped`), and close again.
        Exit code 0: no process of the run is left. Exit code 1: one is left, or one is unknown.

The rule: no proof, no signal. A signal goes only to a process with the process id of a record, the
start time of that record, and the token of that record in its environment, and only when the record was
written for this run folder. A process id that no process has, or that another process took (another start
time), is "exited" when the record comes from this computer. In every other case the process is "unknown"
and gets no signal. A record is a claim that each helper can write, so an `ended_at` never hides a process
that still has the process id and the start time. A helper that runs inside the harness (a subagent) has
no process of its own: its line says "unknown", never "exited". A live process of a helper does not prove
that the helper still works, so that line says only that the process is live.

On macOS some processes do not show their environment: a program of the system (/bin/sh, /bin/sleep), and
a server that sets its own process title. They are "unknown", so `close` does not stop them. SIGTERM to
the `start` command that runs the server stops it.

Start time: on Linux, field 22 of /proc/<pid>/stat with the boot id in front. On macOS, `ps -o lstart=`.
Token: on Linux, /proc/<pid>/environ. On macOS, `ps -E`. On another system `start` refuses.

Exit code 2: wrong use, or something is broken. Standard library only, Python 3.9 or later.
"""
import argparse
import json
import os
import platform
import re
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

from runstate import (GROUP_RE, ROLE_RE, UsageError, age_text, check_run, helper_states, parse_time, time_text,
                      utc_now, write_json)

ENV_NAME = "BA_ORCHESTRATION_RESOURCE"
FOLDER = "resources"
ORCHESTRATOR = "orchestrator"
ENDED_MOMENTS = ("done", "stopped")
START_POLL = 0.2
DEFAULT_WAIT = 30
MAX_WAIT = 300
POLL_SECONDS = 0.25
TOKEN_RE = re.compile(ENV_NAME + r"=([0-9a-f]{32})(?![0-9a-f])")
START_RE = re.compile(r"[0-9a-f-]{36} [0-9]+"  # Linux: the boot id and the clock ticks
                      r"|[A-Z][a-z]{2} [A-Z][a-z]{2} [0-9]{1,2} [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4}")  # macOS
MAX_PID = 2 ** 31 - 1
GONE = object()  # read_start: no process has this id now


def _ps(*args):
    """Run ps in the C locale. Return (exit code, stdout), or None when ps cannot run."""
    env = dict(os.environ, LC_ALL="C", LANG="C", TZ="UTC")  # lstart is local time: one zone keeps the text the same
    try:
        done = subprocess.run(["ps"] + list(args), capture_output=True, text=True, errors="replace", timeout=20,
                              env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode, done.stdout


def parse_linux_start(stat_text, boot_id):
    """The start time from the text of /proc/<pid>/stat: GONE for a zombie, None when it cannot be read.

    The command name is in brackets and can hold spaces and brackets, so the fields are counted after
    the last ')'. Field 3 (the state) is then the first one, and field 22 (the start time in clock ticks
    since the boot) is the 20th. The boot id is in front, because the ticks start at 0 after each boot.
    """
    fields = stat_text.rsplit(")", 1)[-1].split()
    if len(fields) < 20 or not fields[19].isdigit() or not boot_id:
        return None
    if fields[0] == "Z":
        return GONE
    return "%s %s" % (boot_id, fields[19])


def parse_ps_start(code, out):
    """The start time from `ps -o stat=,lstart= -p <pid>`: GONE for a zombie, None when it cannot be read."""
    parts = out.split()
    if code == 0 and len(parts) >= 2:
        return GONE if parts[0].startswith("Z") else " ".join(parts[1:])
    return None


def _system_start(pid):
    if sys.platform.startswith("linux"):
        try:
            stat_text = Path("/proc/%d/stat" % pid).read_text(encoding="utf-8", errors="replace")
            boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return parse_linux_start(stat_text, boot_id)
    result = _ps("-o", "stat=,lstart=", "-p", str(pid))
    return None if result is None else parse_ps_start(*result)


def read_start(pid):
    """The start time of a process as text. GONE: no such process. None: it cannot be read.

    An empty answer of ps or of /proc is no proof that the process is gone (/proc can hide a process).
    Only the kernel says that: getpgid finds no process with this id.
    """
    if not (sys.platform.startswith("linux") or sys.platform == "darwin"):
        return None
    start = _system_start(pid)
    if start is GONE or (start is not None and START_RE.fullmatch(start)):
        return start
    try:
        os.getpgid(pid)
    except ProcessLookupError:
        return GONE
    except OSError:
        pass
    return None


def parse_ps_carriers(out, own):
    """Map each token to the process ids that show it, from `ps -A -wwE -o pid=,stat=,command=`.

    ps prints the environment after the arguments, so a process with the token text in its arguments
    is in the map too. That can add a "left" line. It cannot cause a signal: a signal also needs the
    process id and the start time of the record. None: this script itself is not in the list, so the
    list is not complete.
    """
    found, complete = {}, False
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or parts[1].startswith("Z"):
            continue
        if int(parts[0]) == own:
            complete = True
            continue
        for token in TOKEN_RE.findall(parts[2]):
            found.setdefault(token, set()).add(int(parts[0]))
    return found if complete else None


def carriers():
    """Map each token to the ids of the processes that carry it in their environment.

    None: the list of processes cannot be read. A process of another user does not show its
    environment, so it is never in the map.
    """
    own = os.getpid()
    if sys.platform.startswith("linux"):
        try:
            names = os.listdir("/proc")
        except OSError:
            return None
        if str(own) not in names:
            return None  # /proc is not the list of the processes that this script runs in
        found = {}
        for name in names:
            if not name.isdigit() or int(name) == own:
                continue
            try:
                data = Path("/proc/%s/environ" % name).read_bytes()
            except OSError:
                continue  # another user's process, or it ended
            for entry in data.split(b"\0"):
                match = TOKEN_RE.fullmatch(entry.decode("ascii", "replace"))
                if match:
                    found.setdefault(match.group(1), set()).add(int(name))
        return found
    if sys.platform == "darwin":
        result = _ps("-A", "-wwE", "-o", "pid=,stat=,command=")
        if result is None or result[0] != 0:
            return None
        return parse_ps_carriers(result[1], own)
    return None


def _is_time(value):
    try:
        parse_time(value)
    except (TypeError, ValueError):
        return False
    return True


def _valid(data, stem):
    """True when each field that the script uses has the form that `start` writes. The text fields go into a
    line of the output, so they hold no line break."""
    return (isinstance(data, dict) and isinstance(data.get("pid"), int) and 1 < data["pid"] <= MAX_PID
            and isinstance(data.get("token"), str) and re.fullmatch(r"[0-9a-f]{32}", data["token"]) is not None
            and data.get("id") == stem and stem == data["token"][:8]
            and all(isinstance(data.get(key), str) and data[key].isprintable() for key in ("owner", "label"))
            and all(isinstance(data.get(key), str) for key in ("run", "host"))
            and _is_time(data.get("started_at"))
            and (data.get("ended_at") is None or _is_time(data["ended_at"]))
            and (data.get("start") is None
                 or isinstance(data["start"], str) and START_RE.fullmatch(data["start"]) is not None))


def read_records(run):
    """Each record of the run as (file name, record or None), oldest first. None: not a readable record."""
    folder = Path(run) / FOLDER
    try:
        names = sorted(name for name in os.listdir(str(folder)) if name.endswith(".json"))
    except FileNotFoundError:
        return []
    except OSError:
        return [("", None)]  # the folder is there and cannot be read: that is not "no records"
    out = []
    for name in names:
        try:
            data = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        out.append((name, data if _valid(data, name[:-len(".json")]) else None))
    return sorted(out, key=lambda item: (item[1] is None, (item[1] or {}).get("started_at", ""), item[0]))


def record_state(run, record, carrying):
    """(word, others): word is live, exited or unknown. others: the other processes that carry the token."""
    pid = record["pid"]
    with_token = set((carrying or {}).get(record["token"], ()))
    start = read_start(pid)
    word = "unknown"
    if start is not GONE and (start is None or record["start"] is None):
        if record.get("ended_at") and carrying is not None and pid not in with_token:
            word = "exited"  # the `start` command saw the end, and nothing here says otherwise
    elif start == record["start"]:
        if pid in with_token and record["run"] == str(run):  # a record that was copied from another run is no proof
            word = "live"
    elif record.get("ended_at") or record["host"] == platform.node():
        word = "exited"  # no process has the process id, or it belongs to another process now
    return word, sorted(with_token - (set() if word == "exited" else {pid}))


def send_signal(run, record):
    """Send SIGTERM to the process group of a record. True when it was sent.

    This is the one place where a signal leaves the script for a process that is not its own child.
    It reads the proof again, just before the signal: no proof, no signal.
    """
    pid = record["pid"]
    if record_state(run, record, carriers())[0] != "live":
        return False
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, signal.SIGTERM)  # `start` made the process the leader of its own group
        else:
            os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _exit_text(record):
    status = record.get("exit_status")
    if not isinstance(status, int) or isinstance(status, bool):
        return "exit status not recorded"
    return "exit status %d" % status if status >= 0 else "ended by signal %d" % -status


def process_line(record, word, others, note=None):
    text = 'process: %s %s "%s" pid %d %s' % (record["id"], record["owner"], record["label"], record["pid"], word)
    if word == "exited":
        text += " (%s)" % _exit_text(record)
    elif word == "unknown":
        text += " (no proof that it is the process of the record%s)" % (
            ". Before that: " + note if note else ": not signalled")
    elif note:
        text += " (%s)" % note
    if others:
        text += ". Other processes with its token: pid %s" % ", ".join(str(pid) for pid in others)
    return text


def helper_lines(run, states, now):
    """One line for each helper state file. A helper is never "exited": a script cannot see a subagent."""
    live = {}
    for record, word, _others in states:
        if word == "live":
            live[record["owner"]] = live.get(record["owner"], 0) + 1
    lines = []
    for name, state in helper_states(run):
        owner = name[:-len(".json")]
        count = live.get(owner, 0)
        if state is None:
            head = "helper process: %s (state unreadable)" % owner
        else:
            head = "helper process: %s (%s, %s ago)" % (
                owner, state["moment"], age_text((now - parse_time(state["at"])).total_seconds()))
        if not count:
            lines.append(head + ": unknown (it has no live process record. A helper inside the harness has no "
                                "process of its own)")
        else:
            lines.append(head + ": %d live process record%s (this does not prove that the helper still works)"
                         % (count, "" if count == 1 else "s"))
    return lines


def _report(run, now, notes=None):
    """(lines, open count): the lines of status, and how many records are live, unknown, unreadable or left."""
    carrying = carriers()
    lines, states, open_count = [], [], 0
    for name, record in read_records(run):
        if record is None:
            lines.append("process: resources/%s unreadable record: unknown (not signalled. The owner reads the "
                         "file and removes it when its "
                         "process is gone)" % name)
            open_count += 1
            continue
        word, others = record_state(run, record, carrying)
        states.append((record, word, others))
        lines.append(process_line(record, word, others, (notes or {}).get(record["id"])))
        open_count += 1 if word != "exited" or others else 0
    if not lines:
        lines.append("process: none (no records)")
    if carrying is None:
        lines.append("process: list unreadable: unknown. No signal is sent, and a process that is left cannot be seen.")
        open_count += 1
    return lines + helper_lines(run, states, now), open_count


def close(run, wait, now):
    """Stop the live processes of the run. Return (lines, exit code)."""
    moments = {name[:-len(".json")]: state for name, state in helper_states(run)}
    carrying = carriers()
    notes, targets = {}, []
    for _name, record in read_records(run):
        if record is None or record_state(run, record, carrying)[0] != "live":
            continue
        owner = record["owner"]
        state = moments.get(owner)
        if record["token"] == os.environ.get(ENV_NAME):
            notes[record["id"]] = "not signalled: this command runs inside it"
        elif owner != ORCHESTRATOR and (state is None or state["moment"] not in ENDED_MOMENTS):
            notes[record["id"]] = ("not signalled: its helper has not said done or stopped (state: %s). If the "
                                   "helper is gone, check that its work is saved, write its state as stopped, "
                                   "and close again" % (state["moment"] if state else
                                                        "unreadable" if owner in moments else "missing"))
        elif send_signal(run, record):
            targets.append(record)
            notes[record["id"]] = "SIGTERM sent, still live after %d s" % wait
        else:
            notes[record["id"]] = "not signalled: the proof or the permission was gone at the second check"
    deadline = time.monotonic() + wait
    while targets:
        carrying = carriers()
        states = [record_state(run, record, carrying) for record in targets]
        if all(word == "exited" and not others for word, others in states) or time.monotonic() >= deadline:
            break
        time.sleep(POLL_SECONDS)
    gone = [record["id"] for record in targets if record_state(run, record, carrying)[0] == "exited"]
    for _ in range(8):  # the wrapper of a stopped process writes the exit status: give it two seconds
        by_id = {record["id"]: record for _name, record in read_records(run) if record}
        if all(by_id.get(key, {}).get("ended_at") for key in gone):
            break
        time.sleep(POLL_SECONDS)
    lines, open_count = _report(run, now, notes)
    return lines, 1 if open_count else 0


def check_owner(run, owner):
    if owner == ORCHESTRATOR:
        return owner
    if not re.fullmatch("%s-%s" % (GROUP_RE, ROLE_RE), owner or ""):
        raise UsageError("bad owner: %r. Use <group>-<role>, or %s" % (owner, ORCHESTRATOR))
    if not (run / "state" / (owner + ".json")).is_file():
        raise UsageError("no helper state file for %s. A helper writes its state first (runstate.py helper) and "
                         "uses its own <group>-<role>. Only the orchestrator uses %s" % (owner, ORCHESTRATOR))
    return owner


def start(run, owner, label, command, now):
    """Run the command, record it, wait for it. Return its exit code."""
    owner = check_owner(run, owner)
    label = " ".join((label or "").split())[:200]
    if not label or '"' in label or not label.isprintable():
        raise UsageError("give --label a short text with no double quote and no control character")
    if not command:
        raise UsageError("no command: put it after --")
    if not isinstance(read_start(os.getpid()), str) or carriers() is None:
        raise UsageError("this system (%s) does not let the script read the start time and the environment of a "
                         "process. Nothing was started" % sys.platform)
    token = secrets.token_hex(16)
    (run / FOLDER).mkdir(exist_ok=True)
    path = run / FOLDER / (token[:8] + ".json")
    pending = []
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, lambda number, _frame: pending.append(number))
    try:
        child = subprocess.Popen(command, env=dict(os.environ, **{ENV_NAME: token}), start_new_session=True,
                                 stdin=subprocess.DEVNULL)
    except OSError as error:
        raise UsageError("cannot start %s: %s. Nothing was started" % (command[0], error))
    started = read_start(child.pid)
    record = {"schema_version": 1, "id": token[:8], "owner": owner, "label": label, "command": command,
              "pid": child.pid, "start": started if isinstance(started, str) else None, "token": token,
              "started_at": time_text(now), "run": str(run), "host": platform.node()}
    failure = None
    try:
        write_json(path, record)
    except OSError as error:  # a process with no record is what this script is there to prevent
        failure = error
        pending.append(signal.SIGTERM)
        print("error: cannot write the record %s: %s. The command gets SIGTERM" % (path, error), file=sys.stderr,
              flush=True)  # now, because a command that ignores SIGTERM keeps this script here
    while True:
        code = child.poll()
        if code is not None:
            break
        # Signals go on here and not in the handler: poll() just said that the command is not reaped,
        # so no other process can have its id.
        while pending:
            try:
                os.killpg(child.pid, pending.pop(0))
            except (ProcessLookupError, PermissionError):
                pass
        time.sleep(START_POLL)
    if failure:
        raise UsageError("cannot write the record %s: %s. The command was stopped" % (path, failure))
    record.update(ended_at=time_text(utc_now()), exit_status=code)
    try:
        write_json(path, record)
    except OSError as error:  # the command did run: its exit code stays the answer
        print("error: cannot write the end of the command to the record %s: %s" % (path, error), file=sys.stderr)
    return code if code >= 0 else 128 - code


def build_parser():
    parser = argparse.ArgumentParser(
        description="Record the processes that an orchestrated run starts, and stop them at the close-out.")
    sub = parser.add_subparsers(dest="command")
    begin = sub.add_parser("start")
    begin.add_argument("run_folder")
    begin.add_argument("--owner", required=True)
    begin.add_argument("--label", required=True)
    sub.add_parser("status").add_argument("run_folder")
    end = sub.add_parser("close")
    end.add_argument("run_folder")
    end.add_argument("--wait", type=int, default=DEFAULT_WAIT)
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command_line = None
    if "--" in argv:  # the command of `start` is all that follows the first "--"
        cut = argv.index("--")
        argv, command_line = argv[:cut], argv[cut + 1:]
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    if not args.command:
        parser.print_usage(sys.stderr)
        return 2
    try:
        run = check_run(args.run_folder)
        if (args.command == "start") != (command_line is not None):
            raise UsageError("`start` takes a command after --, and only `start` does")
        if args.command == "start":
            return start(run, args.owner, args.label, command_line, utc_now())
        if args.command == "status":
            lines, code = _report(run, utc_now())[0], 0
        else:
            if not 0 <= args.wait <= MAX_WAIT:
                raise UsageError("--wait takes 0 to %d seconds" % MAX_WAIT)
            lines, code = close(run, args.wait, utc_now())
    except UsageError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in %s: %r" % (args.command, error), file=sys.stderr)
        return 2
    print("\n".join(lines))
    if code:
        print("close-out not complete: a process of the run is left or unknown. See the lines above.",
              file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
