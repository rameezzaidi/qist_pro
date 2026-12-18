"""SQLite backups with a real restore test. For PostgreSQL use pg_dump or your host's backups.

A backup only counts once it has been restored: verify() copies it into a fresh database, then checks
the file's integrity, the foreign keys, the money totals, the ledger and that documents still decrypt.
"""
import json
import sqlite3
import tempfile
from pathlib import Path

from ..config import BASE_DIR, DATABASE_URL, now
from . import crypto

FOLDER = BASE_DIR / "backups"
KEEP = 14

# every query must return 0 on healthy data
MONEY_CHECKS = {
    "Receipts match their allocations":
        "SELECT count(*) FROM payments p WHERE p.voided = 0 AND p.kind != 'down_payment' AND NOT (p.kind = 'opening' AND NOT EXISTS "
        "(SELECT 1 FROM allocations a WHERE a.payment_id = p.id)) AND p.amount != "
        "(SELECT coalesce(sum(principal + late_fee), 0) FROM allocations a WHERE a.payment_id = p.id)",
    "Installments match their receipts":
        "SELECT count(*) FROM installments i WHERE i.paid + i.late_fee_paid != (SELECT coalesce(sum(a.principal + "
        "a.late_fee), 0) FROM allocations a JOIN payments p ON p.id = a.payment_id "
        "WHERE a.installment_id = i.id AND p.voided = 0)",
    "Ledger debits equal credits":
        "SELECT count(*) FROM (SELECT entry_id FROM journal_lines GROUP BY entry_id HAVING sum(debit) != sum(credit))",
}
COUNTED = ("tenants", "users", "customers", "contracts", "installments", "payments", "attachments", "journal_entries")


def available() -> bool:
    return DATABASE_URL.startswith("sqlite:///")


def live_path() -> Path:
    return Path(DATABASE_URL.removeprefix("sqlite:///"))


def copy(source: Path, target: Path):
    """SQLite's online backup: a consistent copy even while the app is writing."""
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def create() -> str:
    FOLDER.mkdir(exist_ok=True)
    name = f"qistpro-{now():%Y%m%d-%H%M%S}.db"
    copy(live_path(), FOLDER / name)
    for old in sorted(FOLDER.glob("qistpro-*.db"))[:-KEEP]:
        old.unlink()
        report_path(old).unlink(missing_ok=True)
    return name


def check_database(path: Path) -> list[dict]:
    """Runs all checks against a database file and returns one line per check."""
    results = []

    def add(name, ok, detail=""):
        results.append({"check": name, "ok": bool(ok), "detail": str(detail)})

    db = sqlite3.connect(path)
    try:
        answer = db.execute("PRAGMA integrity_check").fetchone()[0]
        add("File integrity", answer == "ok", answer)
        broken = db.execute("PRAGMA foreign_key_check").fetchall()
        add("Linked records", not broken, f"{len(broken)} broken links")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for table in (t for t in COUNTED if t != "journal_entries" or t in tables):
            add(f"Table {table}", True, f"{db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]:,} rows")
        for name, sql in MONEY_CHECKS.items():
            if "journal_lines" in sql and "journal_lines" not in tables:
                continue  # backup made by an older version
            wrong = db.execute(sql).fetchone()[0]
            add(name, not wrong, f"{wrong} mismatches")
        sample = db.execute("SELECT data FROM attachments ORDER BY id DESC LIMIT 20").fetchall()
        if sample:
            if any(bytes(d).startswith(crypto.MARK) for d, in sample) and not crypto.has_key():
                add("Documents decrypt", False, "the .doc-key file is missing")
            else:
                for data, in sample:
                    crypto.decrypt(bytes(data))
                add("Documents decrypt", True, f"{len(sample)} newest files opened")
    except (sqlite3.DatabaseError, crypto.WrongKey, ValueError) as e:
        add("Read database", False, e)
    finally:
        db.close()
    return results


def report_path(backup_file: Path) -> Path:
    return backup_file.with_suffix(".check.json")


def verify(name: str) -> dict:
    """Test restore: copies the backup into an empty database and checks that copy."""
    source = FOLDER / name
    with tempfile.TemporaryDirectory() as folder:
        restored = Path(folder) / "restore-test.db"
        try:
            copy(source, restored)
            checks = check_database(restored)
        except sqlite3.DatabaseError as e:
            checks = [{"check": "Restore", "ok": False, "detail": str(e)}]
    report = {"ok": all(c["ok"] for c in checks), "at": f"{now():%Y-%m-%d %H:%M}", "checks": checks}
    report_path(source).write_text(json.dumps(report))
    return report


def last_report(backup_file: Path) -> dict | None:
    try:
        return json.loads(report_path(backup_file).read_text())
    except (OSError, ValueError):
        return None


def daily():
    """One backup a day, restore-tested straight away."""
    if available() and not list(FOLDER.glob(f"qistpro-{now():%Y%m%d}-*.db")):
        name = create()
        report = verify(name)
        if not report["ok"]:
            print(f"BACKUP RESTORE TEST FAILED for {name}:",
                  [c for c in report["checks"] if not c["ok"]], flush=True)
