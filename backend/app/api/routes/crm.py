"""Tenant-scoped contact management, spreadsheet import, and do-not-call controls."""
import csv
import io
import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import func, or_, select

from app.api.deps import WorkspaceContext, require_permission
from app.core.config import settings
from app.core.errors import AppError, Conflict, NotFound
from app.models import Contact, ContactTag, SuppressionEntry
from app.services import audit

router = APIRouter(tags=["contacts"])
VALID_STATUSES = {"new", "contacted", "interested", "not_interested", "follow_up", "converted", "invalid", "do_not_contact"}
CONTACT_FIELDS = {"first_name", "last_name", "phone_e164", "email", "company", "status", "consent_source", "notes", "tags"}


def to_e164(value: str, country_code: str = "91") -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    if value.startswith("+"):
        digits = re.sub(r"\D", "", value)
        return f"+{digits}" if 8 <= len(digits) <= 15 and not digits.startswith("0") else None
    digits = re.sub(r"\D", "", value)
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith(country_code) and 8 <= len(digits) <= 15:
        return f"+{digits}"
    if digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and country_code:
        digits = country_code + digits
    return f"+{digits}" if 8 <= len(digits) <= 15 and not digits.startswith("0") else None


class ContactIn(BaseModel):
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    phone_e164: str
    email: EmailStr | None = None
    company: str | None = Field(default=None, max_length=160)
    status: str = "new"
    consent_source: str | None = Field(default=None, max_length=120)
    consent_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=10000)
    tags: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("phone_e164")
    @classmethod
    def phone(cls, v: str) -> str:
        normalized = to_e164(v)
        if not normalized:
            raise ValueError("Enter a valid phone number with country code.")
        return normalized

    @field_validator("status")
    @classmethod
    def status_value(cls, v: str) -> str:
        if v not in VALID_STATUSES:
            raise ValueError("Choose a valid lead status.")
        return v

    @model_validator(mode="after")
    def consent_pair(self):
        if bool(self.consent_at) != bool(self.consent_source):
            raise ValueError("Consent date and source must be supplied together.")
        return self


class ContactPatch(BaseModel):
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    phone_e164: str | None = None
    email: EmailStr | None = None
    company: str | None = Field(default=None, max_length=160)
    status: str | None = None
    consent_source: str | None = Field(default=None, max_length=120)
    consent_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=10000)
    tags: list[str] | None = Field(default=None, max_length=30)


class SuppressionIn(BaseModel):
    phone_e164: str
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("phone_e164")
    @classmethod
    def phone(cls, v: str) -> str:
        normalized = to_e164(v)
        if not normalized:
            raise ValueError("Enter a valid phone number with country code.")
        return normalized


class OptOutIn(BaseModel):
    reason: str | None = Field(default="Contact opted out", max_length=200)


def _tags(db, contact_id: str) -> list[str]:
    return list(db.scalars(select(ContactTag.tag).where(ContactTag.contact_id == contact_id).order_by(ContactTag.tag)))


def _out(db, c: Contact) -> dict:
    return {"id": c.id, "first_name": c.first_name, "last_name": c.last_name, "phone_e164": c.phone_e164,
            "email": c.email, "company": c.company, "status": c.status, "opt_out": c.opt_out,
            "opted_out_at": c.opted_out_at, "consent_source": c.consent_source, "consent_at": c.consent_at,
            "notes": c.notes, "tags": _tags(db, c.id), "last_contacted_at": c.last_contacted_at,
            "created_at": c.created_at, "updated_at": c.updated_at}


def _set_tags(db, contact: Contact, tags: list[str]) -> None:
    clean = sorted({tag.strip().lower()[:40] for tag in tags if tag.strip()})
    existing = db.scalars(select(ContactTag).where(ContactTag.contact_id == contact.id)).all()
    for row in existing:
        if row.tag not in clean:
            db.delete(row)
    known = {row.tag for row in existing}
    for tag in clean:
        if tag not in known:
            db.add(ContactTag(contact_id=contact.id, tag=tag))


def _contact(ctx: WorkspaceContext, contact_id: str) -> Contact:
    row = ctx.db.get(Contact, contact_id)
    if not row:
        raise NotFound("Contact")
    return row


@router.get("/contacts")
def list_contacts(q: str | None = None, status: str | None = None, tag: str | None = None,
                  limit: int = 50, offset: int = 0, ctx: WorkspaceContext = Depends(require_permission("contacts.view"))):
    if not 1 <= limit <= 200 or offset < 0:
        raise AppError("Choose a page size from 1 to 200.", "validation_error", 422)
    filters = []
    if q:
        like = f"%{q.strip().lower()}%"
        filters.append(or_(func.lower(Contact.phone_e164).like(like), func.lower(Contact.email).like(like),
                           func.lower(Contact.first_name).like(like), func.lower(Contact.last_name).like(like),
                           func.lower(Contact.company).like(like)))
    if status:
        filters.append(Contact.status == status)
    if tag:
        # Use EXISTS instead of joining tags so each contact appears once. Counting a
        # DISTINCT Contact row also asks PostgreSQL to compare its JSON attributes column,
        # which has no equality operator.
        filters.append(select(ContactTag.id).where(ContactTag.contact_id == Contact.id,
                                                     ContactTag.tag == tag.strip().lower()).exists())
    total = ctx.db.scalar(select(func.count(Contact.id)).where(*filters)) or 0
    rows = ctx.db.scalars(select(Contact).where(*filters).order_by(Contact.created_at.desc())
                          .limit(limit).offset(offset)).all()
    return {"total": total, "items": [_out(ctx.db, c) for c in rows]}


@router.post("/contacts", status_code=201)
def create_contact(body: ContactIn, request: Request, ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    if ctx.db.scalar(select(Contact.id).where(Contact.phone_e164 == body.phone_e164)):
        raise Conflict("A contact with this phone number already exists.")
    values = body.model_dump(exclude={"tags"})
    contact = Contact(**values)
    ctx.db.add(contact)
    ctx.db.flush()
    _set_tags(ctx.db, contact, body.tags)
    audit.record(ctx.db, "contact.created", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="contact", target_id=contact.id, request=request)
    ctx.db.commit()
    ctx.db.refresh(contact)
    return _out(ctx.db, contact)


@router.patch("/contacts/{contact_id}")
def update_contact(contact_id: str, body: ContactPatch, request: Request,
                   ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    contact = _contact(ctx, contact_id)
    values = body.model_dump(exclude_unset=True)
    tags = values.pop("tags", None)
    if values.get("phone_e164"):
        values["phone_e164"] = to_e164(values["phone_e164"])
        if not values["phone_e164"]:
            raise AppError("Enter a valid phone number with country code.", "validation_error", 422)
        duplicate = ctx.db.scalar(select(Contact.id).where(Contact.phone_e164 == values["phone_e164"], Contact.id != contact.id))
        if duplicate:
            raise Conflict("A contact with this phone number already exists.")
    if "status" in values and values["status"] not in VALID_STATUSES:
        raise AppError("Choose a valid lead status.", "validation_error", 422)
    for key, value in values.items():
        setattr(contact, key, value)
    if tags is not None:
        _set_tags(ctx.db, contact, tags)
    if contact.opt_out:
        contact.status = "do_not_contact"
    audit.record(ctx.db, "contact.updated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="contact", target_id=contact.id, details={"fields": sorted(values)}, request=request)
    ctx.db.commit()
    ctx.db.refresh(contact)
    return _out(ctx.db, contact)


@router.delete("/contacts/{contact_id}", status_code=204)
def delete_contact(contact_id: str, request: Request, ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    contact = _contact(ctx, contact_id)
    audit.record(ctx.db, "contact.deleted", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="contact", target_id=contact.id, request=request)
    ctx.db.delete(contact)
    ctx.db.commit()
    return None


@router.post("/contacts/{contact_id}/opt-out")
def opt_out(contact_id: str, body: OptOutIn, request: Request,
            ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    contact = _contact(ctx, contact_id)
    contact.opt_out, contact.opted_out_at, contact.status = True, datetime.now(timezone.utc), "do_not_contact"
    reason = body.reason
    suppression = ctx.db.scalar(select(SuppressionEntry).where(SuppressionEntry.phone_e164 == contact.phone_e164))
    if not suppression:
        ctx.db.add(SuppressionEntry(phone_e164=contact.phone_e164, reason=reason))
    audit.record(ctx.db, "contact.opted_out", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="contact", target_id=contact.id, request=request)
    ctx.db.commit()
    ctx.db.refresh(contact)
    return _out(ctx.db, contact)


@router.get("/contacts/suppressions")
def list_suppressions(ctx: WorkspaceContext = Depends(require_permission("contacts.view"))):
    rows = ctx.db.scalars(select(SuppressionEntry).order_by(SuppressionEntry.created_at.desc())).all()
    return [{"id": r.id, "phone_e164": r.phone_e164, "reason": r.reason, "created_at": r.created_at} for r in rows]


@router.post("/contacts/suppressions", status_code=201)
def add_suppression(body: SuppressionIn, request: Request,
                    ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    row = ctx.db.scalar(select(SuppressionEntry).where(SuppressionEntry.phone_e164 == body.phone_e164))
    if not row:
        row = SuppressionEntry(phone_e164=body.phone_e164, reason=body.reason)
        ctx.db.add(row)
    contact = ctx.db.scalar(select(Contact).where(Contact.phone_e164 == body.phone_e164))
    if contact:
        contact.opt_out, contact.opted_out_at, contact.status = True, datetime.now(timezone.utc), "do_not_contact"
    audit.record(ctx.db, "contact.suppression_added", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="suppression", target_id=row.id, details={"phone_e164": body.phone_e164}, request=request)
    ctx.db.commit()
    return {"id": row.id, "phone_e164": row.phone_e164, "reason": row.reason}


@router.delete("/contacts/suppressions/{suppression_id}", status_code=204)
def remove_suppression(suppression_id: str, request: Request,
                       ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    row = ctx.db.get(SuppressionEntry, suppression_id)
    if not row:
        raise NotFound("Suppression")
    audit.record(ctx.db, "contact.suppression_removed", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="suppression", target_id=row.id, request=request)
    ctx.db.delete(row)
    ctx.db.commit()
    return None


def _read_rows(raw: bytes, filename: str) -> tuple[list[str], list[dict]]:
    if filename.lower().endswith(".csv"):
        try:
            text = raw.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text))
            headers = reader.fieldnames or []
            return headers, list(reader)
        except (UnicodeDecodeError, csv.Error):
            raise AppError("The CSV file couldn't be read. Save it as UTF-8 and try again.", "invalid_file", 422)
    if not filename.lower().endswith(".xlsx") or not raw.startswith(b"PK"):
        raise AppError("Upload a CSV or XLSX file.", "invalid_file", 422)
    try:
        from openpyxl import load_workbook
        from zipfile import BadZipFile, ZipFile
        with ZipFile(io.BytesIO(raw)) as archive:
            if len(archive.infolist()) > 1000 or sum(info.file_size for info in archive.infolist()) > 50 * 1024 * 1024:
                raise AppError("This spreadsheet is too large to process.", "file_too_large", 413)
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheet = book.active
        values = sheet.iter_rows(values_only=True)
        headers = [str(v).strip() if v is not None else "" for v in next(values, ())]
        rows = [dict(zip(headers, row)) for row in values if any(v is not None for v in row)]
        book.close()
        return headers, rows
    except AppError:
        raise
    except Exception as exc:  # malformed workbooks are reported as validation errors
        raise AppError("The XLSX file couldn't be read. Check the workbook and try again.", "invalid_file", 422) from exc


@router.post("/contacts/import")
async def import_contacts(request: Request, file: UploadFile = File(...), mapping: str | None = Form(default=None),
                          country_code: str = Form(default="91"),
                          ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    raw = await file.read(settings.upload_max_bytes + 1)
    if len(raw) > settings.upload_max_bytes:
        raise AppError("The import file is too large.", "file_too_large", 413)
    headers, rows = _read_rows(raw, file.filename or "")
    if len(rows) > 5000:
        raise AppError("Import up to 5,000 contacts at a time.", "import_limit", 413)
    try:
        column_map = json.loads(mapping) if mapping else {}
    except ValueError:
        raise AppError("Column mapping must be valid JSON.", "validation_error", 422)
    if not isinstance(column_map, dict) or set(column_map) - CONTACT_FIELDS:
        raise AppError("Column mapping contains an unsupported contact field.", "validation_error", 422)
    if not column_map:
        normalized = {h.strip().lower().replace(" ", "_"): h for h in headers}
        column_map = {key: normalized[key] for key in CONTACT_FIELDS if key in normalized}
        for key, aliases in {"phone_e164": ("phone", "phone_number", "mobile", "mobile_number")}.items():
            if key not in column_map:
                hit = next((normalized[a] for a in aliases if a in normalized), None)
                if hit:
                    column_map[key] = hit
    if "phone_e164" not in column_map or column_map["phone_e164"] not in headers:
        raise AppError("Map a phone number column before importing.", "validation_error", 422)
    for field, column in column_map.items():
        if not isinstance(column, str) or column not in headers:
            raise AppError("One or more mapped columns aren't in the uploaded file.", "validation_error", 422)

    created, duplicates, invalid, errors = 0, 0, 0, []
    seen: set[str] = set()
    for index, row in enumerate(rows, start=2):
        phone = to_e164(str(row.get(column_map["phone_e164"]) or ""), country_code)
        if not phone:
            invalid += 1
            if len(errors) < 25:
                errors.append({"row": index, "message": "Phone number is invalid."})
            continue
        if phone in seen or ctx.db.scalar(select(Contact.id).where(Contact.phone_e164 == phone)):
            duplicates += 1
            continue
        seen.add(phone)
        def value(key: str) -> str | None:
            col = column_map.get(key)
            v = row.get(col) if col else None
            return str(v).strip()[:10000] if v not in (None, "") else None
        consent_source = value("consent_source")
        consent_at = None
        if value("consent_at"):
            try:
                consent_at = datetime.fromisoformat(value("consent_at").replace("Z", "+00:00"))
                if consent_at.tzinfo is None:
                    consent_at = consent_at.replace(tzinfo=timezone.utc)
            except ValueError:
                invalid += 1
                if len(errors) < 25:
                    errors.append({"row": index, "message": "Consent date is invalid."})
                continue
        if bool(consent_source) != bool(consent_at):
            consent_source = None
            consent_at = None
        status = value("status") or "new"
        if status not in VALID_STATUSES:
            status = "new"
        contact = Contact(phone_e164=phone, first_name=value("first_name"), last_name=value("last_name"),
                          email=value("email"), company=value("company"), status=status,
                          consent_source=consent_source, consent_at=consent_at, notes=value("notes"))
        ctx.db.add(contact)
        ctx.db.flush()
        if value("tags"):
            _set_tags(ctx.db, contact, value("tags").split(","))
        created += 1
    audit.record(ctx.db, "contacts.imported", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="contact_import", details={"created": created, "duplicates": duplicates, "invalid": invalid}, request=request)
    ctx.db.commit()
    return {"created": created, "duplicates": duplicates, "invalid": invalid, "errors": errors}


@router.post("/contacts/import/preview")
async def preview_contact_import(file: UploadFile = File(...),
                                 ctx: WorkspaceContext = Depends(require_permission("contacts.manage"))):
    raw = await file.read(settings.upload_max_bytes + 1)
    if len(raw) > settings.upload_max_bytes:
        raise AppError("The import file is too large.", "file_too_large", 413)
    headers, rows = _read_rows(raw, file.filename or "")
    if not headers:
        raise AppError("The import file needs a header row.", "invalid_file", 422)
    return {"headers": headers, "sample": [{k: str(v)[:200] if v is not None else "" for k, v in row.items()}
                                             for row in rows[:5]], "rows": len(rows)}
