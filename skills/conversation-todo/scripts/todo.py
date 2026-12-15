"""Local conversation reminders. All stored and compared times are Beijing time."""

import argparse
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
from uuid import uuid4


BEIJING = timezone(timedelta(hours=8))
LEVELS = ("session", "halfday", "daily", "stage")
EVENTS = ("session", "stage")
SLOTS = (time(11, 30), time(17, 30))


def local_minute(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(BEIJING)
    return parsed.replace(tzinfo=None).isoformat(timespec="minutes")


@contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        # Closing the descriptor releases the OS lock, including after a crash.
        yield


def save(path, rows):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
    try:
        with open(name, "w", encoding="utf-8") as out:
            json.dump(rows, out, ensure_ascii=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def digest_slot(now):
    for clock in reversed(SLOTS):
        if now.time() >= clock:
            return datetime.combine(now.date(), clock).isoformat(timespec="minutes")
    return None


def receipt(row, checkpoint):
    return f"{row['id']}/{row['revision']}/{checkpoint}"


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=Path.home() / ".local/state/conversation-todo/tasks.json")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("add", "edit", "list", "context"):
        p = sub.add_parser(cmd)
        if cmd != "edit":
            p.add_argument("--project", default=os.getcwd())
            p.add_argument("--chat", default=os.getenv("CODEX_THREAD_ID"))
        if cmd in ("add", "edit"):
            if cmd == "edit":
                p.add_argument("id")
            p.add_argument("--title", required=cmd == "add")
            p.add_argument("--level", choices=LEVELS, required=cmd == "add")
            p.add_argument("--trigger", help="observable checkpoint for an event reminder")
            p.add_argument("--start", type=local_minute, help="first eligible date or local date-time")
        if cmd == "list":
            p.add_argument("--all-statuses", action="store_true")
    for cmd in ("done", "cancel"):
        sub.add_parser(cmd).add_argument("id")
    sub.add_parser("digest")
    sub.add_parser("ack").add_argument("receipts", nargs="+")
    return parser.parse_args()


def match_title(rows, item):
    for row in rows:
        if row["status"] != "open" or row["project"] != item["project"]:
            continue
        if row["level"] == "session" or item["level"] == "session":
            if row["chat"] != item["chat"]:
                continue
        if row["title"].casefold() == item["title"].casefold():
            return row
    return None


def validate(item):
    if not item["title"].strip():
        raise ValueError("title is required")
    if item["level"] == "stage" and not item["trigger"].strip():
        raise ValueError("a stage reminder needs an observable --trigger")
    if item["level"] == "session" and not item["chat"]:
        raise ValueError("a session reminder needs the current --chat ID")


def process(args, rows, now):
    minute = now.isoformat(timespec="minutes")
    cmd = args.cmd
    if cmd in ("add", "context", "list"):
        project = os.path.normcase(str(Path(args.project).resolve()))
    if cmd == "add":
        item = dict(id=uuid4().hex, title=args.title.strip(), project=project, chat=args.chat,
                    level=args.level, trigger=(args.trigger or "").strip(), start=args.start or minute,
                    status="open", revision=1, last_notice=None)
        validate(item)
        existing = match_title(rows, item)
        if existing:
            return existing, False
        rows.append(item)
        return item, True
    if cmd in ("edit", "done", "cancel"):
        item = next((r for r in rows if r["id"] == args.id), None)
        if item is None:
            raise ValueError("unknown task ID")
        if cmd != "edit":
            item["status"] = "done" if cmd == "done" else "cancelled"
        else:
            if item["status"] != "open":
                raise ValueError("task is already closed")
            updates = {k: getattr(args, k).strip() for k in ("title", "level", "trigger", "start")
                       if getattr(args, k) is not None}
            if all(item[k] == v for k, v in updates.items()):
                return item, False
            candidate = {**item, **updates}
            validate(candidate)
            if match_title((r for r in rows if r is not item), candidate):
                raise ValueError("another open item already has this title")
            item.update(updates)
            item["revision"] += 1
            item["last_notice"] = None
        return item, True
    if cmd == "ack":
        marked = []
        by_id = {r["id"]: r for r in rows}
        for value in args.receipts:
            task_id, rev, checkpoint = value.split("/", 2)
            item = by_id.get(task_id)
            if not item or rev != str(item["revision"]) or item["status"] != "open":
                continue
            if item["level"] in EVENTS:
                if checkpoint != "event":
                    raise ValueError("invalid event receipt")
            elif local_minute(checkpoint) != checkpoint or checkpoint[-5:] not in ("11:30", "17:30"):
                raise ValueError("invalid digest receipt")
            if (item["last_notice"] or "") < checkpoint:
                item["last_notice"] = checkpoint
                marked.append(task_id)
        return marked, bool(marked)
    if cmd == "list":
        return [r for r in rows if r["project"] == project and
                (r["level"] != "session" or r["chat"] == args.chat) and
                (args.all_statuses or r["status"] == "open")], False

    reminders = []
    slot = digest_slot(now)
    for row in rows:
        if row["status"] != "open":
            continue
        if cmd == "context":
            if row["project"] != project or row["level"] not in EVENTS or row["start"] > minute:
                continue
            if row["level"] == "session" and row["chat"] != args.chat:
                continue
            checkpoint = "event"
        else:
            if not slot or row["level"] in EVENTS or row["start"] > slot:
                continue
            if row["level"] == "daily" and slot[-5:] != "17:30":
                continue
            checkpoint = slot
        if (row["last_notice"] or "") < checkpoint:
            reminders.append({**row, "receipt": receipt(row, checkpoint)})
    return reminders, False


def main():
    args = options()
    path = args.store.expanduser()
    with locked(path):
        rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(rows, list):
            raise ValueError("invalid task file")
        result, changed = process(args, rows, datetime.now(BEIJING).replace(tzinfo=None))
        if changed:
            save(path, rows)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as err:
        sys.exit(str(err))
