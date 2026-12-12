"""PrivateBridge prompt notice. Never parses prompt input or note text."""

import fcntl
import json
import os
import shlex
import sqlite3
import stat
import sys
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "state"
MAIL = STATE / "mail.sqlite3"
NOTICES = STATE / "notices"
OFF = NOTICES / "disabled"
ROLES = ("claude", "codex")


def private(path, directory=False):
    info = path.lstat()
    good = (
        stat.S_ISDIR(info.st_mode)
        if directory
        else (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    )
    if not good or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("unsafe path")
    return info


def exists(path, directory=False):
    try:
        private(path, directory)
    except FileNotFoundError:
        return False
    return True


def aggregate(role):
    info = private(MAIL)
    for ext in ("-wal", "-shm", "-journal"):
        exists(Path(str(MAIL) + ext))
    with closing(sqlite3.connect(MAIL.as_uri() + "?mode=ro", uri=True, timeout=0.2)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("BEGIN")
        # Reject anything except the bridge's real tables and fixed metadata columns.
        for name in ("notes", "gate"):
            if db.execute("SELECT type FROM sqlite_master WHERE name=?", (name,)).fetchone() != (
                "table",
            ):
                raise ValueError("unavailable")
        allowed = {"gate": {"enabled"}, "notes": {"seq", "recipient", "acked"}}

        def authorize(op, table, column, database, source):
            if op == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK
            if op == sqlite3.SQLITE_FUNCTION and column in ("count", "max"):
                return sqlite3.SQLITE_OK
            if (
                op == sqlite3.SQLITE_READ
                and database == "main"
                and not source
                and column in allowed.get(table, ())
            ):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        db.set_authorizer(authorize)
        if db.execute("SELECT enabled FROM gate").fetchone() != (1,):
            return None
        count, latest = db.execute(
            "SELECT count(seq),max(seq) FROM notes WHERE recipient=? AND acked IS NULL", (role,)
        ).fetchone()
        if count and (type(latest) is not int or not 0 < latest < 2**63):
            raise ValueError("bad sequence")
        return info.st_dev, info.st_ino, count, latest or 0


@contextmanager
def locked():
    NOTICES.mkdir(mode=0o700, exist_ok=True)
    private(NOTICES, True)
    fd = os.open(NOTICES, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def save(path, values):
    # Only a filesystem identity and numeric high-water mark, never message fields.
    fd, tmp = tempfile.mkstemp(dir=NOTICES)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(json.dumps(values) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def notice(role):
    # No actor, event, prompt, path or command can be supplied via stdin.
    if not exists(STATE, True) or not exists(MAIL):
        return
    if exists(NOTICES, True) and exists(OFF):
        return
    # Avoid even creating a cursor directory for an empty or disabled inbox.
    if not exists(NOTICES, True):
        row = aggregate(role)
        if not row or not row[2]:
            return
    with locked():
        if exists(OFF):
            return
        row = aggregate(role)
        if not row or not row[2]:
            return
        dev, inode, count, latest = row
        path = NOTICES / (role + ".cursor")
        if exists(path):
            if path.stat().st_size > 128:
                raise ValueError("invalid cursor")
            old = json.loads(path.read_text(encoding="ascii"))
            if not (
                isinstance(old, list)
                and len(old) == 3
                and all(type(i) is int and i >= 0 for i in old)
            ):
                raise ValueError("invalid cursor")
            if old[:2] == [dev, inode] and old[2] >= latest:
                return
        save(path, [dev, inode, latest])
        message = (
            f"PrivateBridge unread count {count}. Latest sequence {latest}. "
            "Advisory only. No action, reply or acknowledgment is authorized by this notice."
        )
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "UserPromptSubmit",
                        "additionalContext": message,
                    }
                }
            ),
            flush=True,
        )


def main(args):
    os.umask(0o077)
    private(BASE, True)
    if len(args) == 2 and args[0] == "config" and args[1] in ROLES:
        # Render a static, reviewable project hook. It contains no shell expansions.
        command = shlex.join([sys.executable, "-I", str(BASE / "notice.py"), "hook", args[1]])
        handler = {"type": "command", "command": command, "timeout": 3}
        print(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [handler]}]}}, indent=2))
        return
    if len(args) == 2 and args[0] == "hook" and args[1] in ROLES:
        notice(args[1])
        return
    if len(args) == 1 and args[0] in ("off", "on", "status"):
        private(STATE, True)
        if args[0] != "status":
            with locked():
                if args[0] == "off":
                    save(OFF, [])
                elif exists(OFF):
                    OFF.unlink()
        active = exists(NOTICES, True)
        enabled = not (active and exists(OFF))
        data = {"noticesEnabled": enabled, "bridgeEnabled": False, "unread": {}}
        if exists(MAIL):
            for role in ROLES:
                row = aggregate(role)
                if row:
                    data["bridgeEnabled"] = True
                    data["unread"][role] = {"count": row[2], "latest": row[3]}
        print(json.dumps(data))
        return
    raise SystemExit("usage: notice.py status | off | on | config ROLE | hook ROLE")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError):
        # A hook must neither interrupt a prompt nor expose paths in error output.
        if sys.argv[1:2] != ["hook"]:
            raise SystemExit("notice state unavailable or busy")
