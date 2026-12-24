#!/usr/bin/env python3
"""Record each process that an orchestrated run starts, say if it is live, and stop them at the close-out.

Usage:
  resources.py start <run folder> --helper <group>-<role>|orchestrator --label TEXT -- COMMAND [ARG ...]
  resources.py status <run folder>
  resources.py close <run folder> [--wait SECONDS] [--session SESSION]

start   Runs COMMAND in a session of its own and stays until COMMAND ends, so start it in the background.
        It writes <run folder>/resources/<id>.json: the process id, the start time of the process, a
        token that it puts in the environment of COMMAND and, at the end, the exit status. Then it prints
        one line that starts with `recorded:` on standard error. It passes SIGTERM, SIGINT and SIGHUP on
        to COMMAND. Its exit code is the exit code of COMMAND (128 plus the signal number when a signal
        ended it). Exit code 2 with a line that starts with `error:` on standard error and no `recorded:`
        line comes from the script: nothing was started, or the record could not be written and COMMAND
        was stopped. A COMMAND can also exit 2 itself: then the `recorded:` line is there.
status  Prints one line for each record (live, exited or unknown) and one line for each helper state
        file. It writes nothing and sends no signal. Exit code 0.
close   Sends SIGTERM to each live process of the run, waits for them to end (30 seconds unless --wait says
        another time; the reads of the process list and of the exit status come on top), and prints the
        same lines as status. It can run again: a second call finds nothing to stop. It does not stop a
        process of a helper whose state is not `done` or `stopped`, because that helper may still work.
        For a helper that is gone, check that its work is committed and pushed, write its state
        (`runstate.py helper <run folder> <group> <role> stopped`), and close again. With --session it
        stops nothing and exits 2 when that session does not hold the LOCK of the run. It reads the LOCK
        again before each signal. When the session lost it in the meantime, it sends no more signals, names
        the processes that got one, and exits 2.
        Exit code 0: no recorded process of the run is left. A server that was started without the
        script is not seen: read "Servers started" in the reports. Exit code 1: one is left, or one is
        unknown.

The rule: no proof, no signal. A signal goes only to a process with the process id of a record, the
start time of that record, and the token of that record in its environment, and only when the record was
written for this run folder. A process id that no process has, or that another process took (another start
time), is "exited" when the record comes from this computer or has an `ended_at`. When a process of its
process group still runs, the line says so and the record counts as left, but no signal goes to that
process alone. In every other case the process is "unknown", with the reason, and gets no signal. A record
is a claim that each helper can write, so an `ended_at` never hides a process that still has the process id
and the start time. A helper that runs inside the harness (a subagent) has no process of its own: its line
says "not seen", never "exited". A live process of a helper does not prove that the helper still works, so
that line says only that the process is live.

On macOS some processes do not show their environment: a program of the system (/bin/sh, /bin/sleep), and
a server that sets its own process title. They are "unknown", so `close` does not stop them. SIGTERM to
the `start` command that runs the server stops it. On Linux a server that writes its title over its
environment can lose the token in the same way (not verified).

Start time: on Linux, field 22 of /proc/<pid>/stat with the boot id in front. On macOS, `ps -o lstart=`.
Token: on Linux, /proc/<pid>/environ. On macOS, `ps -E`. On another system `start` refuses.

Exit code 2: wrong use, or something is broken. Standard library only, Python 3.9 or later.
"""
import argparse
import contextlib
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

from runstate import (GROUP_RE, ROLE_RE, UsageError, _mutex, age_text, check_run, held_lock, helper_states, parse_time,
                      time_text, utc_now, write_json)

ENV_NAME = "BA_ORCHESTRATION_RESOURCE"
FOLDER = "resources"
ORCHESTRATOR = "orchestrator"
ENDED_MOMENTS = ("done", "stopped")
START_POLL = 0.2
DEFAULT_WAIT = 30
MAX_WAIT = 300
MAX_LABEL = 200
POLL_SECONDS = 0.25
TOKEN_RE = re.compile(ENV_NAME + r"=([0-9a-f]{32})(?![0-9a-f])")
START_RE = re.compile(r"[0-9a-f-]{36} [0-9]+"  # Linux: the boot id and the clock ticks
                      r"|[A-Z][a-z]{2} [A-Z][a-z]{2} [0-9]{1,2} [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4}")  # macOS
MAX_PID = 2 ** 31 - 1
GONE = object()  # read_start: no process has this id now
GROUP_LEFT = "Its process group still has a process"
NO_LIST = "the process list cannot be read"
NO_START = "the start time cannot be read"
NO_START_IN_RECORD = "the record has no start time"
NO_TOKEN = "the token is not in its environment"
OTHER_RUN = "the record names another run folder"
OTHER_HOST = "the record names another computer"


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
            and all(isinstance(data.get(key), str) and data[key].isprintable() for key in ("helper", "label"))
            and all(isinstance(data.get(key), str) for key in ("run", "host"))
            and _is_time(data.get("started_at"))
            and (data.get("ended_at") is None or _is_time(data["ended_at"]))
            and "start" in data
            and (data["start"] is None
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


def group_has_member(pid):
    """True when a process group with this id has a process, also a zombie. Signal 0 delivers nothing."""
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # there is one, and this user may not signal it
    return True


def record_state(run, record, carrying):
    """(word, others, why): word is live, exited or unknown. others: the other processes that carry the token.
    why: the reason for unknown, or GROUP_LEFT. Nothing of the record is left only at ("exited", [], None)."""
    pid = record["pid"]
    with_token = set((carrying or {}).get(record["token"], ()))
    start = read_start(pid)
    word, why = "unknown", None
    if start is not GONE and (start is None or record["start"] is None):
        if start is not None and record.get("ended_at") and carrying is not None and pid not in with_token:
            word = "exited"  # the `start` command saw the end, and the process with this id can be read
        else:
            why = NO_START if start is None else NO_START_IN_RECORD
    elif start == record["start"]:
        if record["run"] != str(run):  # a record that was copied from another run is no proof
            why = OTHER_RUN
        elif pid not in with_token:
            why = NO_LIST if carrying is None else NO_TOKEN
        else:
            word = "live"
    elif record.get("ended_at") or record["host"] == platform.node():
        word = "exited"  # no process has the process id, or it belongs to another process now
        # A process id is given out again only when no group has that id, so only GONE needs the question.
        if start is GONE and group_has_member(pid):
            why = GROUP_LEFT
    else:
        why = OTHER_HOST
    return word, sorted(with_token - (set() if word == "exited" else {pid})), why


class LockLostError(Exception):
    """Another session took the LOCK of the run over while `close` ran."""


def send_signal(run, record, session=None):
    """Send SIGTERM to the process group of a record. Return None when it was sent, else the reason why not.

    This is the one place where a signal leaves the script for a process that is not its own child.
    With a session it takes the mutex of the LOCK first and holds it to the end, so no other session can take the
    run over before the signal, and no wait stands between the proof and the signal. Others wait for the mutex
    as long as two calls of `ps` take (about 50 ms; a `ps` that hangs is stopped after 20 s).
    It reads the proof again here: no proof, no signal. The start time comes after the slow process list, then the
    state of the helper, then the group: `start` makes each process the leader of a group of its own, so a
    process that leads no group gets no signal.
    A gap of an instant stays between the last read and the signal. No call closes it on macOS. It needs the
    whole group to end and its id to be given out again in that instant.
    """
    pid, helper = record["pid"], record["helper"]
    no_proof = "not signalled: the proof or the permission was gone at the second check"
    with _mutex(run) if session is not None else contextlib.nullcontext():
        lost = held_lock(run, session)[1] if session is not None else None
        if lost:
            raise LockLostError(lost)
        if record_state(run, record, carriers())[0] != "live":
            return no_proof
        moments = {name[:-len(".json")]: state for name, state in helper_states(run)}
        state = moments.get(helper)
        if helper != ORCHESTRATOR and (state is None or state["moment"] not in ENDED_MOMENTS):
            return ("not signalled: its helper has not said done or stopped (state: %s). If the helper is gone, "
                    "check that its work is saved, write its state as stopped, and close again"
                    % (_safe(state["moment"]) if state else "unreadable" if helper in moments else "missing"))
        try:
            if os.getpgid(pid) != pid:
                return no_proof
            os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            return no_proof
    return None


def _safe(text):
    """Text that another program chose, for one line of output: a line break in it must not make a new line."""
    return text if text.isprintable() else ascii(text)


def _exit_text(record):
    status = record.get("exit_status")
    if not isinstance(status, int) or isinstance(status, bool):
        return "exit status not recorded"
    return "exit status %d" % status if status >= 0 else "ended by signal %d" % -status


def process_line(record, word, others, why, note=None):
    pid = record["pid"]
    text = 'process: %s %s "%s" pid %d %s' % (record["id"], record["helper"], record["label"], pid, word)
    if word == "exited":
        text += " (%s)" % _exit_text(record)
        if why:
            text += ". %s (%s). `ps -A -o pid=,pgid=,command=` shows the members of group %d" % (
                why, note or "not signalled", pid)
    elif word == "unknown":
        text += " (%s%s)" % (why, ". Before that: " + note if note else ": not signalled")
        if why not in (OTHER_RUN, OTHER_HOST):
            text += (". Next step: `ps -o ppid=,command= -p %d` shows its parent. If the parent is the `resources.py "
                     "start` command of this run, SIGTERM to the parent stops this process" % pid)
    elif note:
        text += " (%s)" % note
    if others:
        text += ". Other processes with its token: pid %s" % ", ".join(str(other) for other in others)
    return text


def helper_lines(run, states, now):
    """One line for each helper state file. A helper is never "exited": a script cannot see a subagent."""
    live = {}
    for record, word in states:
        if word == "live":
            live[record["helper"]] = live.get(record["helper"], 0) + 1
    lines = []
    for name, state in helper_states(run):
        helper = name[:-len(".json")]
        count = live.get(helper, 0)
        if state is None:
            head = "helper process: %s (state unreadable)" % _safe(helper)
        else:
            head = "helper process: %s (%s, %s ago)" % (
                _safe(helper), _safe(state["moment"]), age_text((now - parse_time(state["at"])).total_seconds()))
        if not count:
            lines.append(head + ": not seen (no process record of it is live. A helper inside the harness has no "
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
            if name:
                lines.append("process: resources/%s unreadable record: unknown (not signalled. The owner reads the "
                             "file and removes it when its process is gone)" % _safe(name))
            else:
                lines.append("process: resources/ folder unreadable: unknown (not signalled. No record can be read, so "
                             "a process of the run can be left. Repair the folder. Do not remove it)")
            open_count += 1
            continue
        word, others, why = record_state(run, record, carrying)
        states.append((record, word))
        lines.append(process_line(record, word, others, why, (notes or {}).get(record["id"])))
        open_count += 1 if word != "exited" or others or why else 0
    if not lines:
        lines.append("process: none (no records)")
    if carrying is None:
        lines.append("process: list unreadable: unknown. No signal is sent, and a process that is left cannot be seen.")
        open_count += 1
    return lines + helper_lines(run, states, now), open_count


def close(run, wait, now, session=None):
    """Stop the live processes of the run. Return (lines, exit code). With a session: only while it holds the lock."""
    carrying = carriers()
    notes, targets = {}, []
    for _name, record in read_records(run):
        if record is None or record_state(run, record, carrying)[0] != "live":
            continue
        if record["token"] == os.environ.get(ENV_NAME):
            notes[record["id"]] = "not signalled: this command runs inside it"
            continue
        try:
            why_not = send_signal(run, record, session)
        except LockLostError as error:
            sent = ", ".join("%s pid %d" % (target["id"], target["pid"]) for target in targets) or "no process"
            raise UsageError("you do not hold the lock any more (%s). No more signals are sent. SIGTERM went to: %s. "
                             "The session that holds the lock closes the run" % (_safe(str(error)), sent))
        if why_not is None:
            targets.append(record)
        notes[record["id"]] = why_not or "SIGTERM sent, still live after %d s" % wait
    deadline = time.monotonic() + wait
    while targets:
        carrying = carriers()
        states = [record_state(run, record, carrying) for record in targets]
        if all(state == ("exited", [], None) for state in states) or time.monotonic() >= deadline:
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


def check_helper(run, helper):
    if helper == ORCHESTRATOR:
        return helper
    if not re.fullmatch("%s-%s" % (GROUP_RE, ROLE_RE), helper or ""):
        raise UsageError("bad helper: %r. Use <group>-<role>, or %s" % (helper, ORCHESTRATOR))
    if not (run / "state" / (helper + ".json")).is_file():
        raise UsageError("no helper state file for %s. A helper writes its state first (runstate.py helper) and "
                         "uses its own <group>-<role>. Only the orchestrator uses %s" % (helper, ORCHESTRATOR))
    return helper


def start(run, helper, label, command, now):
    """Run the command, record it, wait for it. Return its exit code."""
    helper = check_helper(run, helper)
    label = " ".join((label or "").split())
    if not label or len(label) > MAX_LABEL or '"' in label or not label.isprintable():
        raise UsageError("give --label a text of 1 to %d characters with no double quote and no control character"
                         % MAX_LABEL)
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
    record = {"schema_version": 1, "id": token[:8], "helper": helper, "label": label, "command": command,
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
    else:
        with contextlib.suppress(OSError):  # a closed standard error is no reason to leave the command alone
            print("recorded: %s pid %d" % (record["id"], child.pid), file=sys.stderr, flush=True)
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
    begin = sub.add_parser("start", usage="resources.py start <run folder> --helper <group>-<role>|orchestrator "
                                          "--label TEXT -- COMMAND [ARG ...]")
    begin.add_argument("run_folder")
    begin.add_argument("--helper", required=True)
    begin.add_argument("--label", required=True)
    sub.add_parser("status").add_argument("run_folder")
    end = sub.add_parser("close")
    end.add_argument("run_folder")
    end.add_argument("--wait", type=int, default=DEFAULT_WAIT)
    end.add_argument("--session")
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
            return start(run, args.helper, args.label, command_line, utc_now())
        if args.command == "status":
            lines, code = _report(run, utc_now())[0], 0
        else:
            if not 0 <= args.wait <= MAX_WAIT:
                raise UsageError("--wait takes 0 to %d seconds" % MAX_WAIT)
            if args.session is not None:
                lock, why = held_lock(run, args.session)
                if lock is None:
                    raise UsageError("you do not hold the lock (%s). Nothing was stopped: the session that holds the "
                                     "lock closes the run" % why)
            lines, code = close(run, args.wait, utc_now(), args.session)
    except UsageError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in %s: %r" % (args.command, error), file=sys.stderr)
        return 2
    print("\n".join(lines))
    if code:
        print("close-out not complete: a process of the run is left or unknown. See the lines above that start with "
              "\"process:\".", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
