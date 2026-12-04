#!/usr/bin/env python3
"""Keep the state of an orchestrated run: the lock, the helper state files.

Commands:

  runstate.py acquire <run-folder> --session TEXT
      Take the run's LOCK for this orchestrator session.
  runstate.py heartbeat <run-folder> --session TEXT
      Mark the orchestrator as alive. Exit 1 when it does not hold the lock.
  runstate.py release <run-folder> --session TEXT
      Give the lock back.
  runstate.py helper <run-folder> <group> <role> <moment> [--pr N] [--branch NAME] [--note TEXT]
      Write state/<group>-<role>.json for one helper at one moment.
  runstate.py limit <run-folder> --until TIME --model TEXT [--message TEXT]
      Record a usage-limit stop: the LIMIT file, one STATE.md line and the QUEUE.md row.
  runstate.py status <run-folder>
      Print the lock, the usage limit while it holds, and one line per helper. A read: it writes nothing.

A lock is fresh when its newest sign of life (the lock heartbeat or any
helper state write) is at most 120 minutes old. Else it is stale, and a new
start may take it over.

Exit codes: 0 done, or the answer is yes. 1 the answer is no (a refused lock,
a lock you do not hold). 2 wrong use, or something is broken.
`limit`: 1 means that LIMIT and STATE.md are written and the QUEUE.md row is not.

Python 3.9 or later, standard library only.
"""

import argparse
import contextlib
import fcntl
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

STALE_SECONDS = 120 * 60
MOMENTS = ("started", "branch-pushed", "pr-opened", "ci-ended", "done", "stopped")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
GROUP_RE = r"[A-Za-z0-9][A-Za-z0-9._-]*"
ROLE_RE = r"[a-z][a-z0-9]*"  # no '-': the last '-' of <group>-<role>.json then always splits the two
SESSION_RE = r"[A-Za-z0-9][A-Za-z0-9._-]{7,}"


class UnreadableError(Exception):
    """A run file exists but cannot be read as the script expects."""


class UsageError(Exception):
    """Wrong use: a bad argument or a folder that is not a run folder."""


def time_text(moment):
    return moment.astimezone(timezone.utc).strftime(TIME_FORMAT)


def parse_time(text):
    return datetime.strptime(text, TIME_FORMAT).replace(tzinfo=timezone.utc)


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def age_text(seconds):
    seconds = max(0, int(seconds))
    minutes = seconds // 60
    if minutes < 120:
        return "%d min" % minutes
    if seconds < 48 * 3600:
        return "%d h %d min" % (minutes // 60, minutes % 60)
    return "%d d" % (seconds // 86400)


def check_run(text):
    run = Path(text).expanduser().resolve()
    if not (run / "WORKLIST.md").is_file():
        raise UsageError("not a run folder: %s (no WORKLIST.md)" % run)
    return run


def check_session(session):
    if not session or "${" in session:
        raise UsageError('no session id: the skill text was not filled by the harness (got "%s")' % (session or ""))
    if not re.fullmatch(SESSION_RE, session):
        raise UsageError("bad session id: %r. Allowed: 8 or more letters, digits, '.', '_' and '-'" % session)
    return session


def check_name(kind, value, pattern, allowed):
    if not re.fullmatch(pattern, value or ""):
        raise UsageError("bad %s: %r. Allowed: %s" % (kind, value, allowed))


def write_json(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def read_lock(run):
    path = Path(run) / "LOCK"
    if not os.path.lexists(str(path)):
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
        for key in ("session", "started_at", "heartbeat_at"):
            if not isinstance(data.get(key), str):
                raise ValueError("no %s" % key)
        parse_time(data["started_at"])
        parse_time(data["heartbeat_at"])
        return data
    except (OSError, ValueError) as error:
        raise UnreadableError("%s: %s" % (path, error))


def helper_states(run):
    folder = Path(run) / "state"
    out = []
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob("*.json")):
        state = None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and all(isinstance(data.get(k), str) for k in ("group", "role", "moment", "at")):
                parse_time(data["at"])
                state = data
        except (OSError, ValueError):
            state = None
        out.append((path.name, state))
    return out


def last_sign_of_life(lock, states):
    best = (parse_time(lock["heartbeat_at"]), "lock heartbeat") if lock else (None, None)
    for _name, state in states:
        if state is None:
            continue
        at = parse_time(state["at"])
        if best[0] is None or at > best[0]:
            best = (at, "%s %s %s" % (state["group"], state["role"], state["moment"]))
    return best


def _append_state_line(run, line):
    path = Path(run) / "STATE.md"
    prefix = ""
    if not path.exists():
        prefix = "# State\n\n"
    else:
        data = path.read_text(encoding="utf-8")
        if data and not data.endswith("\n"):
            prefix = "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(prefix + line + "\n")


def _new_lock(session, now):
    return {"session": session, "started_at": time_text(now), "heartbeat_at": time_text(now)}


def _create_lock(path, session, now):
    """Make LOCK only if no LOCK exists. Return False when one exists.

    The full lock is written to a temporary file first and then linked to LOCK in one step, so a kill at
    any moment never leaves an empty or half-written LOCK.
    """
    tmp = path.with_name("LOCK.new-%s-%d" % (session, os.getpid()))
    tmp.write_text(json.dumps(_new_lock(session, now), indent=2) + "\n", encoding="utf-8")
    try:
        os.link(str(tmp), str(path))
        return True
    except FileExistsError:
        return False
    finally:
        tmp.unlink()


@contextlib.contextmanager
def _mutex(run):
    """Hold an OS file lock while one command reads and changes LOCK.

    Without it, a release or heartbeat that read LOCK could delete or overwrite a lock that
    another session took over between the read and the write.
    """
    with open(str(Path(run) / "LOCK.mutex"), "a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def acquire(run, session, now):
    with _mutex(run):
        return _acquire(Path(run), session, now)


def _acquire(run, session, now):
    path = run / "LOCK"
    if _create_lock(path, session, now):
        return 0, "lock taken by %s (%s)" % (session, path)
    try:
        lock = read_lock(run)
    except UnreadableError:
        return 1, ("LOCK cannot be read: %s.\nDo not start. If no orchestrator runs this run, the owner deletes "
                   "that file, then starts again." % path)
    if lock is None:
        return _acquire(run, session, now)
    if lock["session"] == session:
        lock["heartbeat_at"] = time_text(now)
        write_json(path, lock)
        return 0, "lock kept by %s" % session
    sign, source = last_sign_of_life(lock, helper_states(run))
    age = (now - sign).total_seconds()
    if age <= STALE_SECONDS:
        stale_at = sign + timedelta(seconds=STALE_SECONDS)
        return 1, ("This run is locked by session %s. Last sign of life: %s (%s ago, %s). A second orchestrator "
                   "must not start.\nIf that session is closed: the owner deletes %s, then starts again. If it "
                   "still runs: do not start. The lock goes stale at %s."
                   % (lock["session"], time_text(sign), age_text(age), source, path, time_text(stale_at)))
    if not _take_stale(path, lock, session, now):
        return 1, ("Another session took the lock first. Do not start. Run the status command to see which "
                   "session holds it now.")
    _append_state_line(run, "- %s Lock taken over by session %s from session %s. Last sign of life: %s (%s ago, %s)."
                       % (time_text(now), session, lock["session"], time_text(sign), age_text(age), source))
    return 0, "stale lock taken over from %s" % lock["session"]


def _take_stale(path, stale, session, now):
    """Take over a stale LOCK so that only one of two racing starts wins.

    The stale file is moved aside with one rename: only one start can move it. If the moved file is not the
    stale lock this start judged (another start already replaced it), it is put back without overwriting, and
    this start loses. If it cannot be put back because a LOCK exists again, that LOCK wins. If it cannot be
    put back for another reason, it stays beside LOCK under its moved name, so no lock is lost. The new LOCK
    is then made with one link, so a second creator also loses.
    """
    aside = path.with_name("LOCK.taken-by-%s" % session)
    try:
        os.rename(str(path), str(aside))
    except FileNotFoundError:
        return False
    try:
        moved = json.loads(aside.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        moved = None
    if moved != stale:
        try:
            os.link(str(aside), str(path))
        except FileExistsError:
            pass
        except OSError:
            return False
        aside.unlink()
        return False
    aside.unlink()
    return _create_lock(path, session, now)


def _not_holder(reason):
    return 1, ("You do not hold the lock (%s). Change nothing more in WORKLIST.md. Add one line to STATE.md and end."
               % reason)


def heartbeat(run, session, now):
    with _mutex(run):
        return _heartbeat(Path(run), session, now)


def _heartbeat(run, session, now):
    try:
        lock = read_lock(run)
    except UnreadableError:
        return _not_holder("LOCK cannot be read")
    if lock is None:
        return _not_holder("no LOCK")
    if lock["session"] != session:
        return _not_holder("held by session %s" % lock["session"])
    lock["heartbeat_at"] = time_text(now)
    write_json(run / "LOCK", lock)
    return 0, "heartbeat %s" % time_text(now)


def release(run, session):
    with _mutex(run):
        return _release(run, session)


def _release(run, session):
    path = Path(run) / "LOCK"
    try:
        lock = read_lock(run)
    except UnreadableError:
        return 1, ("LOCK cannot be read: %s stays. Only the owner deletes it, after checking that no "
                   "orchestrator runs this run." % path)
    if lock is None:
        return 0, "no lock"
    if lock["session"] != session:
        return 1, "not your lock: %s stays" % path
    path.unlink()
    return 0, "lock released"


def write_helper(run, group, role, moment, now, pr=None, branch=None, note=None):
    check_name("group", group, GROUP_RE, "letters, digits, '.', '_' and '-'")
    check_name("role", role, ROLE_RE, "one lower-case word such as planner or builder")
    if moment not in MOMENTS:
        raise UsageError("bad moment: %r. Allowed: %s" % (moment, ", ".join(MOMENTS)))
    path = Path(run) / "state" / ("%s-%s.json" % (group, role))
    path.parent.mkdir(exist_ok=True)
    history = []
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(old, dict) or not isinstance(old.get("history", []), list):
                raise ValueError("not a state object")
            history = list(old.get("history", []))
            pr = pr if pr is not None else old.get("pr")
            branch = branch if branch is not None else old.get("branch")
        except (OSError, ValueError):
            print("warning: %s could not be read; a new history starts" % path, file=sys.stderr)
            history = []
    at = time_text(now)
    history.append({"moment": moment, "at": at})
    write_json(path, {"group": group, "role": role, "moment": moment, "at": at, "pr": pr, "branch": branch,
                      "note": note, "history": history})
    return 0, "state written: %s %s %s (%s)" % (group, role, moment, path)


def lock_line(run, now):
    path = Path(run) / "LOCK"
    try:
        lock = read_lock(run)
    except UnreadableError:
        return "lock: unreadable (%s)" % path
    if lock is None:
        return "lock: none"
    sign, source = last_sign_of_life(lock, helper_states(run))
    age = (now - sign).total_seconds()
    word = "fresh" if age <= STALE_SECONDS else "stale: a new start may take it over"
    return "lock: held, last sign of life %s ago (%s), %s" % (age_text(age), source, word)


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def set_queue_row(queue_path, project, run_name, status, start_after):
    """Set the Status and Start after cells of one run's row. Return None, or the reason it is not set."""
    queue_path = Path(queue_path)
    if not queue_path.is_file():
        return "no QUEUE.md at %s" % queue_path
    try:
        lines = queue_path.read_text(encoding="utf-8").splitlines(True)
    except (OSError, UnicodeDecodeError) as error:
        return "QUEUE.md cannot be read: %s" % error
    header = None
    for index, line in enumerate(lines):
        if line.startswith("|"):
            names = [cell.lower() for cell in _cells(line)]
            if all(name in names for name in ("project", "run", "status", "start after")):
                header = (index, names)
                break
    if header is None:
        return "no table with the columns Project, Run, Status and Start after"
    start, names = header
    matches = []
    for index in range(start + 1, len(lines)):
        if not lines[index].startswith("|"):
            break
        cells = _cells(lines[index])
        if len(cells) <= max(names.index("project"), names.index("run")):
            continue
        run_cell = cells[names.index("run")]
        if cells[names.index("project")] == project and (
                run_cell == run_name or "`%s`" % run_name in run_cell):
            matches.append(index)
    if not matches:
        return "no row for %s %s" % (project, run_name)
    if len(matches) > 1:
        return "%d rows match %s %s" % (len(matches), project, run_name)
    index = matches[0]
    cells = _cells(lines[index])
    if len(cells) != len(names):
        return "the row has %d cells, the header has %d" % (len(cells), len(names))
    cells[names.index("status")] = status
    cells[names.index("start after")] = start_after
    ending = "\n" if lines[index].endswith("\n") else ""
    lines[index] = "| " + " | ".join(cells) + " |" + ending
    tmp = queue_path.with_name(queue_path.name + ".tmp")
    try:
        tmp.write_text("".join(lines), encoding="utf-8")
        os.replace(str(tmp), str(queue_path))
    except OSError as error:
        return "QUEUE.md cannot be written: %s" % error
    return None


def write_limit(run, until, model, message, now):
    try:
        until_time = parse_time(until or "")
    except ValueError:
        until_time = None
    if until_time is None or until_time <= now:
        raise UsageError("--until must be a UTC time after now, in the form 2026-12-07T08:00:00Z")
    until = time_text(until_time)
    message = " ".join((message or "").splitlines()).strip()
    run = Path(run)
    try:
        limits = _read_limits(run / "LIMIT") or {}
    except ValueError:
        limits = {}  # a broken file holds nothing to keep
    # One entry per model: a limit on the fallback model must not hide the limit on the strongest model.
    limits[model] = {"model": model, "until": until, "message": message, "written_at": time_text(now)}
    write_json(run / "LIMIT", limits)
    _append_state_line(run, ("- %s Usage limit: %s is limited until %s. %s" % (time_text(now), model, until,
                                                                             message)).rstrip())
    status = "waiting (limit until %s)" % until
    start_after = "%s is limited until %s" % (model, until)
    why = set_queue_row(run.parent.parent / "QUEUE.md", run.parent.name, run.name, status, start_after)
    if why is None:
        return 0, "limit written: %s until %s. QUEUE.md row set to %s." % (model, until, status)
    return 1, ("limit written to LIMIT and STATE.md, but the QUEUE.md row is not set: %s. Do not run this command "
               "again. Set the row by hand: Status \"%s\", Start after \"%s\"." % (why, status, start_after))


def _read_limits(path):
    """Return {model: entry} from LIMIT, None when there is no file. Raise ValueError when it is broken."""
    if not os.path.lexists(str(path)):
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(str(error))
    if not isinstance(data, dict):
        raise ValueError("not a limit object")
    for model, entry in data.items():
        if not isinstance(entry, dict) or entry.get("model") != model or not isinstance(entry.get("until"), str):
            raise ValueError("not a limit entry")
        parse_time(entry["until"])  # raises ValueError on a bad time
    return data


def limit_lines(run, now):
    path = Path(run) / "LIMIT"
    try:
        limits = _read_limits(path)
    except ValueError:
        return ["limit: unreadable (%s)" % path]
    lines = []
    for entry in (limits or {}).values():
        until = parse_time(entry["until"])
        if until <= now:
            continue  # a passed limit prints nothing; the file stays as the record for the retro
        text = "limit: %s until %s, resets in %s" % (entry["model"], entry["until"],
                                                    age_text((until - now).total_seconds()))
        if isinstance(entry.get("message"), str) and entry["message"]:
            text += " (%s)" % entry["message"]
        lines.append(text + " -> wait")
    return lines


def status_lines(run, now):
    lines = [lock_line(run, now)]
    lines.extend(limit_lines(run, now))
    states = helper_states(run)
    for name, state in states:
        if state is None:
            lines.append("helper: %s unreadable" % name)
            continue
        text = "helper: %s %s %s" % (state["group"], state["role"], state["moment"])
        if state.get("pr") is not None:
            text += " pr #%s" % state["pr"]
        text += " %s ago" % age_text((now - parse_time(state["at"])).total_seconds())
        if state.get("note"):
            text += " (%s)" % state["note"]
        text += " -> skip" if state["moment"] == "done" else " -> continue"
        lines.append(text)
    if not states:
        lines.append("helper: none (no state files)")
    return lines


def build_parser():
    parser = argparse.ArgumentParser(description="Keep the lock and the helper state of an orchestrated run.")
    sub = parser.add_subparsers(dest="command")
    for name in ("acquire", "heartbeat", "release"):
        cmd = sub.add_parser(name)
        cmd.add_argument("run_folder")
        cmd.add_argument("--session", required=True)
    helper = sub.add_parser("helper")
    helper.add_argument("run_folder")
    helper.add_argument("group")
    helper.add_argument("role")
    helper.add_argument("moment")
    helper.add_argument("--pr", type=int)
    helper.add_argument("--branch")
    helper.add_argument("--note")
    limit = sub.add_parser("limit")
    limit.add_argument("run_folder")
    limit.add_argument("--until", required=True)
    limit.add_argument("--model", required=True)
    limit.add_argument("--message")
    status = sub.add_parser("status")
    status.add_argument("run_folder")
    return parser


def dispatch(args, now):
    run = check_run(args.run_folder)
    if args.command == "acquire":
        return acquire(run, check_session(args.session), now)
    if args.command == "heartbeat":
        return heartbeat(run, check_session(args.session), now)
    if args.command == "release":
        return release(run, check_session(args.session))
    if args.command == "helper":
        return write_helper(run, args.group, args.role, args.moment, now, args.pr, args.branch, args.note)
    if args.command == "limit":
        return write_limit(run, args.until, args.model, args.message, now)
    if args.command == "status":
        return 0, "\n".join(status_lines(run, now))
    raise UsageError("unknown command")


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    if not args.command:
        parser.print_usage(sys.stderr)
        return 2
    try:
        code, message = dispatch(args, utc_now())
    except UsageError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in %s: %r" % (args.command, error), file=sys.stderr)
        return 2
    if message:
        print(message, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
