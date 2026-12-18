"""Restore a backup over the live database. STOP THE APP FIRST.

    python restore.py                 list backups
    python restore.py <backup name>   test it, save the current database, then restore it
"""
import sqlite3
import sys

from app.config import now
from app.services import backup


def main():
    if not backup.available():
        sys.exit("This tool works with SQLite. For PostgreSQL use pg_restore.")
    names = sorted((p.name for p in backup.FOLDER.glob("qistpro-*.db")), reverse=True)
    if len(sys.argv) != 2:
        print("Backups:", *names or ["(none yet)"], sep="\n  ")
        return
    name = sys.argv[1]
    if name not in names:
        sys.exit("Backup not found. Run 'python restore.py' to see the list.")
    report = backup.verify(name)
    for check in report["checks"]:
        print("OK  " if check["ok"] else "FAIL", check["check"], "-", check["detail"])
    if not report["ok"]:
        sys.exit("This backup failed its test. Nothing was changed.")
    if input("Stop the app, then type YES to replace the current data: ").strip() != "YES":
        sys.exit("Cancelled. Nothing was changed.")
    live = backup.live_path()
    if live.exists():
        safety = backup.FOLDER / f"before-restore-{now():%Y%m%d-%H%M%S}.db"
        try:
            backup.copy(live, safety)
        except sqlite3.DatabaseError:  # the live file is damaged: keep it as it is
            safety.write_bytes(live.read_bytes())
            live.unlink()
        print("Current data saved as", safety.name)
    backup.copy(backup.FOLDER / name, live)
    failed = [c for c in backup.check_database(live) if not c["ok"]]
    print("Restored." if not failed else f"Restored, but checks failed: {failed}")


if __name__ == "__main__":
    main()
