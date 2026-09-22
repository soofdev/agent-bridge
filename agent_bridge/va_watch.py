#!/usr/bin/env python3
"""
va-watch — register wake-ups with the Telegram⇄Claude bridge.

The bridge injects VA_CHAT_ID and VA_INSTANCE_DIR into every claude turn; this
tool writes rows into <instance>/watches.db that the bridge's poll loop fires.

  va-watch pid <pid> "<note>" [expire_hours]    wake when that pid exits
  va-watch file <path> "<note>" [expire_hours]  wake when that file appears
  va-watch in <minutes> "<note>"                wake after a delay
  va-watch list                                 last 20 watches
"""

import os
import sqlite3
import sys
import time
from datetime import datetime

DEFAULT_EXPIRE_H = 8


def die(msg):
    print(f"va-watch: {msg}", file=sys.stderr)
    sys.exit(1)


def main(argv):
    instance_dir = os.path.expanduser(
        os.environ.get("VA_INSTANCE_DIR") or "~/.agent-bridge"
    )
    os.makedirs(instance_dir, exist_ok=True)
    db_path = os.path.join(instance_dir, "watches.db")
    if not argv:
        print(__doc__.strip())
        return 0
    cmd, args = argv[0], argv[1:]

    conn = sqlite3.connect(db_path, timeout=15)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS watches(
             id INTEGER PRIMARY KEY AUTOINCREMENT,
             chat_id INTEGER NOT NULL,
             kind TEXT NOT NULL,
             target TEXT,
             note TEXT,
             created_at REAL,
             fire_at REAL,
             expires_at REAL,
             status TEXT DEFAULT 'pending',
             fired_at REAL)"""
    )

    if cmd == "list":
        rows = conn.execute(
            "SELECT id, kind, target, note, created_at, fire_at, status"
            " FROM watches ORDER BY id DESC LIMIT 20"
        ).fetchall()
        if not rows:
            print("no watches.")
            return 0
        for wid, kind, target, note, created_at, fire_at, status in rows:
            when = datetime.fromtimestamp(created_at).strftime("%b %d %H:%M")
            extra = ""
            if kind == "at" and fire_at:
                extra = f" fires {datetime.fromtimestamp(fire_at).strftime('%b %d %H:%M')}"
            print(f"#{wid} [{status}] {kind} {target}{extra} — {note} ({when})")
        return 0

    chat_id = os.environ.get("VA_CHAT_ID")
    if not chat_id:
        # Never register a watch with no destination.
        die(
            "no VA_CHAT_ID in the environment — this shell was not spawned by the "
            "bridge, so a watch registered here could never be delivered. Refusing."
        )

    now = time.time()

    if cmd == "pid":
        if len(args) < 2:
            die('usage: va-watch pid <pid> "<note>" [expire_hours]')
        try:
            pid = int(args[0])
        except ValueError:
            die(f"'{args[0]}' is not a pid")
        alive = True
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            alive = False
        except PermissionError:
            pass
        if not alive:
            die(
                f"pid {pid} is ALREADY DEAD — a watch on it would fire instantly and "
                "tell you nothing. Just check its output and report the result now, "
                "or watch the real worker pid / a marker file the job writes when done."
            )
        note = args[1]
        expire_h = float(args[2]) if len(args) > 2 else DEFAULT_EXPIRE_H
        conn.execute(
            "INSERT INTO watches(chat_id, kind, target, note, created_at, fire_at,"
            " expires_at, status) VALUES(?,?,?,?,?,NULL,?, 'pending')",
            (int(chat_id), "pid", str(pid), note, now, now + expire_h * 3600),
        )
        conn.commit()
        print(f"watching pid {pid} — you'll be woken when it exits (expires in {expire_h:g}h).")

    elif cmd == "file":
        if len(args) < 2:
            die('usage: va-watch file <path> "<note>" [expire_hours]')
        path = os.path.abspath(os.path.expanduser(args[0]))
        if os.path.exists(path):
            die(
                f"{path} ALREADY EXISTS — a watch on it would fire instantly and "
                "tell you nothing. Just read it and report the result now, or watch "
                "a marker file the job writes when it finishes."
            )
        note = args[1]
        expire_h = float(args[2]) if len(args) > 2 else DEFAULT_EXPIRE_H
        conn.execute(
            "INSERT INTO watches(chat_id, kind, target, note, created_at, fire_at,"
            " expires_at, status) VALUES(?,?,?,?,?,NULL,?, 'pending')",
            (int(chat_id), "file", path, note, now, now + expire_h * 3600),
        )
        conn.commit()
        print(f"watching for {path} — you'll be woken when it appears (expires in {expire_h:g}h).")

    elif cmd == "in":
        if len(args) < 2:
            die('usage: va-watch in <minutes> "<note>"')
        try:
            minutes = float(args[0])
        except ValueError:
            die(f"'{args[0]}' is not a number of minutes")
        if minutes <= 0:
            die("minutes must be > 0")
        note = args[1]
        fire_at = now + minutes * 60
        conn.execute(
            "INSERT INTO watches(chat_id, kind, target, note, created_at, fire_at,"
            " expires_at, status) VALUES(?,?,?,?,?,?,?, 'pending')",
            (int(chat_id), "at", "", note, now, fire_at,
             fire_at + DEFAULT_EXPIRE_H * 3600),
        )
        conn.commit()
        print(
            f"wake-up scheduled for "
            f"{datetime.fromtimestamp(fire_at).strftime('%H:%M:%S')} ({minutes:g} min)."
        )

    else:
        die(f"unknown command '{cmd}'. Commands: pid, file, in, list")
    return 0


def cli():
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    cli()
