"""Documents, Excel import, company options and backups."""
import base64
import binascii
import zipfile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..models import Attachment, Branch, Customer, User
from ..security import admin_user, audit, super_user, tenant_user
from ..serializers import row
from ..services import backup, importer
from .common import options, owned

router = APIRouter(prefix="/api", tags=["files"])
MAX_FILE = 3 * 1024 * 1024
TYPES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png", b"%PDF-": "application/pdf"}


def decode(data: str, limit: int) -> bytes:
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "The file could not be read.")
    if len(raw) > limit:
        raise HTTPException(400, f"File is larger than {limit // (1024 * 1024)} MB.")
    return raw


@router.get("/customers/{customer_id}/files")
def files(customer_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    owned(db, Customer, customer_id, user)
    q = select(Attachment).where(Attachment.customer_id == customer_id).order_by(Attachment.id.desc())
    return [row(a, "tenant_id", "data") for a in db.scalars(q)]


@router.post("/customers/{customer_id}/files")
def upload(customer_id: int, data: schemas.AttachmentIn, user: User = Depends(tenant_user),
           db: Session = Depends(get_db)):
    owned(db, Customer, customer_id, user)
    raw = decode(data.data, MAX_FILE)
    mime = next((m for magic, m in TYPES.items() if raw.startswith(magic)), None)
    if not mime:
        raise HTTPException(400, "Only JPG, PNG or PDF files are allowed.")
    db.add(Attachment(tenant_id=user.tenant_id, customer_id=customer_id, kind=data.kind, filename=data.filename,
                      mime=mime, data=raw, uploaded_by=user.name))
    audit(db, user, "file.upload", f"{data.kind} {data.filename}")
    db.commit()
    return {"ok": True}


def own_file(db, file_id: int, user: User) -> Attachment:
    a = db.get(Attachment, file_id)
    if not a or a.tenant_id != user.tenant_id:
        raise HTTPException(404, "File not found.")
    owned(db, Customer, a.customer_id, user)  # branch check
    return a


@router.get("/files/{file_id}")
def download(file_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    a = own_file(db, file_id, user)
    content, mime = a.data, a.mime
    audit(db, user, "file.view", f"{a.kind} {a.filename}")
    db.commit()
    return Response(content, media_type=mime, headers={"X-Content-Type-Options": "nosniff",
                                                      "Cache-Control": "private, no-store"})


@router.delete("/files/{file_id}")
def remove(file_id: int, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    a = own_file(db, file_id, user)
    audit(db, user, "file.delete", f"{a.kind} {a.filename}")
    db.delete(a)
    db.commit()
    return {"ok": True}


@router.get("/import/template")
def template(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    code = db.scalar(select(Branch.code).where(Branch.tenant_id == user.tenant_id).order_by(Branch.id).limit(1))
    return Response(importer.template(code or "MB"),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/import")
def do_import(data: schemas.ImportIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    raw = decode(data.data, 5 * 1024 * 1024)
    try:
        result = importer.run(db, raw, user)
    except (ValueError, KeyError, zipfile.BadZipFile, IntegrityError) as e:
        db.rollback()
        raise HTTPException(400, str(e) if type(e) is ValueError else "This is not a valid .xlsx file.")
    if data.commit and not result["errors"]:
        audit(db, user, "import", f"{result['customers']} customers, {result['contracts']} contracts")
        db.commit()
        result["saved"] = True
    else:
        db.rollback()
        result["saved"] = False
    return result


@router.get("/options")
def get_options(user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return row(options(db, user.tenant_id), "tenant_id")


@router.put("/options")
def save_options(data: schemas.OptionsIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    current = options(db, user.tenant_id)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(current, k, v)
    audit(db, user, "options.update")
    db.commit()
    return {"ok": True}


# Backups hold every company's data, so only the platform owner can reach them.
@router.get("/backups", dependencies=[Depends(super_user)])
def backups():
    items = sorted(backup.FOLDER.glob("qistpro-*.db"), reverse=True) if backup.FOLDER.exists() else []
    return {"available": backup.available(),
            "items": [{"id": p.name, "name": p.name, "size_kb": p.stat().st_size // 1024,
                       "test": backup.last_report(p)} for p in items]}


@router.post("/backups/{name}/verify", dependencies=[Depends(super_user)])
def verify_backup(name: str):
    if not any(p.name == name for p in backup.FOLDER.glob("qistpro-*.db")):
        raise HTTPException(404, "Backup not found.")
    return backup.verify(name)


@router.post("/backups", dependencies=[Depends(super_user)])
def make_backup():
    if not backup.available():
        raise HTTPException(400, "Built-in backup works with SQLite. Use pg_dump for PostgreSQL.")
    name = backup.create()
    return {"name": name, "test": backup.verify(name)}


@router.get("/backups/{name}", dependencies=[Depends(super_user)])
def get_backup(name: str):
    match = next((p for p in backup.FOLDER.glob("qistpro-*.db") if p.name == name), None)
    if not match:
        raise HTTPException(404, "Backup not found.")
    return FileResponse(match, filename=match.name, media_type="application/octet-stream")
