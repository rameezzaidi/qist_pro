"""Encryption at rest for CNIC copies, photos and agreements (AES via Fernet).

The key is kept outside the database: DOC_KEY in the environment, else the file backend/.doc-key
(created on first run). A database or backup file on its own cannot reveal any document.
LOSING THE KEY MEANS LOSING THE DOCUMENTS, so keep a copy of it somewhere safe.
"""
import os

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from ..config import BASE_DIR

MARK = b"QPENC1:"
KEY_FILE = BASE_DIR / ".doc-key"
_cipher = None


def cipher() -> Fernet:
    global _cipher
    if _cipher is None:
        key = os.getenv("DOC_KEY", "").strip()
        if not key:
            if not KEY_FILE.exists():
                try:
                    with open(KEY_FILE, "xb") as f:
                        f.write(Fernet.generate_key())
                except FileExistsError:
                    pass
                except OSError:  # read-only host such as Vercel
                    raise WrongKey("Set the DOC_KEY environment variable (this host cannot store the key file).")
            key = KEY_FILE.read_text().strip()
        _cipher = Fernet(key)
    return _cipher


def has_key() -> bool:
    return bool(os.getenv("DOC_KEY", "").strip()) or KEY_FILE.exists()


def encrypt(data: bytes) -> bytes:
    return MARK + cipher().encrypt(data)


def decrypt(data: bytes) -> bytes:
    if not data.startswith(MARK):  # saved before encryption was added
        return data
    try:
        return cipher().decrypt(data[len(MARK):])
    except InvalidToken:
        raise WrongKey("This document was encrypted with a different key. Restore the original .doc-key file.")


class WrongKey(Exception):
    pass


class EncryptedBytes(TypeDecorator):
    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(value)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt(bytes(value))


def encrypt_existing(engine) -> int:
    """Encrypts documents uploaded by an earlier version. Safe to run on every start."""
    from sqlalchemy import text

    count = 0
    with engine.connect() as con:
        ids = [r[0] for r in con.execute(text("SELECT id FROM attachments WHERE substr(data, 1, 7) != :m")
                                         if engine.dialect.name == "sqlite" else
                                         text("SELECT id FROM attachments WHERE substring(data from 1 for 7) != :m"),
                                         {"m": MARK})]
    for file_id in ids:  # one at a time: files can be large
        with engine.begin() as con:
            raw = con.execute(text("SELECT data FROM attachments WHERE id = :i"), {"i": file_id}).scalar()
            con.execute(text("UPDATE attachments SET data = :d WHERE id = :i"), {"d": encrypt(bytes(raw)), "i": file_id})
        count += 1
    return count
