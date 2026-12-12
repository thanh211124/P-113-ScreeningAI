"""Authenticated private storage and explicit access auditing for US-19."""

from __future__ import annotations

import base64
import json
import os
import uuid
from copy import deepcopy
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.interview_config import get_interview_settings
from src.models.candidate import Candidate, Resume
from src.models.hitl import AuditLog
from src.models.interview_workflow import CandidatePIIVault, ResumePrivatePayload
from src.models.screening import Screening
from src.models.user import User
from src.services.interview_errors import InterviewError

CONTACT_FIELDS = ("full_name", "email", "phone", "address", "linkedin_url", "github_url")


def vault_mode() -> bool:
    return get_interview_settings().pii_mode == "vault"


def _keys() -> tuple[str, dict[str, bytes]]:
    settings = get_interview_settings()
    try:
        keys = {k: base64.b64decode(v, validate=True) for k, v in json.loads(settings.keys_json).items()}
        if settings.key_id not in keys or any(len(v) != 32 for v in keys.values()):
            raise ValueError("Invalid key ring")
        return settings.key_id, keys
    except (ValueError, TypeError, AttributeError) as exc:
        raise InterviewError(503, "PII_VAULT_UNAVAILABLE", "Kho PII chưa được cấu hình khóa hợp lệ.") from exc


def encrypt_payload(entity: str, data: dict[str, Any]) -> dict[str, Any]:
    key_id, keys = _keys()
    nonce = os.urandom(12)
    aad = f"bo01:1:{entity}".encode()
    content = json.dumps(data, ensure_ascii=False, default=str).encode()
    ciphertext = AESGCM(keys[key_id]).encrypt(nonce, content, aad)
    return {"version": 1, "keyId": key_id, "nonce": base64.b64encode(nonce).decode(), "ciphertext": base64.b64encode(ciphertext).decode()}


def decrypt_payload(entity: str, envelope: dict[str, Any]) -> dict[str, Any]:
    _, keys = _keys()
    try:
        if envelope["version"] != 1:
            raise ValueError("Unsupported envelope")
        plain = AESGCM(keys[envelope["keyId"]]).decrypt(
            base64.b64decode(envelope["nonce"], validate=True),
            base64.b64decode(envelope["ciphertext"], validate=True),
            f"bo01:1:{entity}".encode(),
        )
        result = json.loads(plain)
        if not isinstance(result, dict):
            raise ValueError("Invalid payload")
        return result
    except Exception as exc:
        raise InterviewError(503, "PII_VAULT_UNAVAILABLE", "Không giải mã được dữ liệu riêng tư.") from exc


async def protect_candidate(
    db: AsyncSession,
    candidate: Candidate,
    pii: dict[str, Any] | None = None,
    *,
    is_new: bool = False,
) -> None:
    if not vault_mode():
        return
    payload = pii or {field: getattr(candidate, field, None) for field in (*CONTACT_FIELDS, "gender", "date_of_birth")}
    row = None if is_new else await db.get(CandidatePIIVault, candidate.id)
    if row is None:
        db.add(CandidatePIIVault(candidate_id=candidate.id, envelope=encrypt_payload(f"candidate:{candidate.id}", payload)))
    elif pii is not None:
        row.envelope = encrypt_payload(f"candidate:{candidate.id}", payload)
    else:
        decrypt_payload(f"candidate:{candidate.id}", row.envelope)
    candidate.full_name = candidate.masked_code
    candidate.email = ""
    for field in (*CONTACT_FIELDS[2:], "gender", "date_of_birth"):
        setattr(candidate, field, None)


async def protect_resume(
    db: AsyncSession,
    resume: Resume,
    attachments: list | None = None,
    *,
    is_new: bool = False,
) -> None:
    if not vault_mode():
        return
    records = attachments or []
    payload = {"rawText": resume.ocr_raw_text, "filename": resume.original_filename, "storagePath": resume.storage_path,
               "attachments": [{"id": str(a.id), "filename": a.original_filename, "storagePath": a.storage_path,
                                "text": a.extracted_text} for a in records]}
    row = None if is_new else await db.get(ResumePrivatePayload, resume.id)
    if row is None:
        db.add(ResumePrivatePayload(resume_id=resume.id, envelope=encrypt_payload(f"resume:{resume.id}", payload)))
    else:
        decrypt_payload(f"resume:{resume.id}", row.envelope)
    resume.original_filename = f"resume_{resume.id}{os.path.splitext(resume.original_filename)[1]}"
    resume.storage_path = f"private:{resume.id}"
    resume.ocr_raw_text = ""
    parsed = deepcopy(resume.parsed_data or {})
    for i, att in enumerate(parsed.get("attachments", [])):
        att["fileName"] = f"attachment_{i + 1}{os.path.splitext(att.get('fileName', ''))[1]}"
        att["s3Key"] = f"private:{resume.id}:att:{i}"
    resume.parsed_data = parsed
    for i, att in enumerate(records):
        att.original_filename = f"attachment_{i + 1}{os.path.splitext(att.original_filename)[1]}"
        att.extracted_text = ""
        att.storage_path = f"private:{resume.id}:att:{i}"


async def resolve_private_storage_key(db: AsyncSession, resume_id: uuid.UUID, key: str) -> str:
    if not vault_mode():
        return key
    row = await db.get(ResumePrivatePayload, resume_id)
    if row is None:
        raise InterviewError(503, "PII_VAULT_UNAVAILABLE", "Chưa có archive hồ sơ.")
    payload = decrypt_payload(f"resume:{resume_id}", row.envelope)
    if key == f"private:{resume_id}":
        return payload["storagePath"]
    for i, attachment in enumerate(payload.get("attachments", [])):
        if key == f"private:{resume_id}:att:{i}":
            return attachment["storagePath"]
    raise InterviewError(404, "INTERVIEW_RESOURCE_NOT_FOUND", "Không tìm thấy tài liệu riêng tư.")


async def private_raw_text(db: AsyncSession, resume: Resume) -> str:
    """Văn bản CV gốc (chứa PII) — vault mode giải mã từ ResumePrivatePayload, ngược lại đọc `ocr_raw_text`."""
    if not vault_mode():
        return resume.ocr_raw_text or ""
    row = await db.get(ResumePrivatePayload, resume.id)
    if row is None:
        raise InterviewError(503, "PII_VAULT_UNAVAILABLE", "Chưa có archive hồ sơ.")
    return str(decrypt_payload(f"resume:{resume.id}", row.envelope).get("rawText") or "")


async def contact_for_candidate(db: AsyncSession, candidate: Candidate) -> dict[str, Any]:
    if not vault_mode():
        return {f: getattr(candidate, f, None) for f in CONTACT_FIELDS}
    row = await db.get(CandidatePIIVault, candidate.id)
    if row is None:
        raise InterviewError(503, "PII_VAULT_UNAVAILABLE", "Hồ sơ chưa được chuyển sang kho PII.")
    data = decrypt_payload(f"candidate:{candidate.id}", row.envelope)
    return {f: data.get(f) for f in CONTACT_FIELDS}


async def batch_contacts_for_candidates(
    db: AsyncSession,
    candidates: list[Candidate],
) -> dict[uuid.UUID, dict[str, Any]]:
    """Load contact fields for multiple candidates in a single vault query."""
    if not candidates:
        return {}
    if not vault_mode():
        return {c.id: {f: getattr(c, f, None) for f in CONTACT_FIELDS} for c in candidates}

    cand_ids = list({c.id for c in candidates})
    vault_rows = (
        await db.scalars(select(CandidatePIIVault).where(CandidatePIIVault.candidate_id.in_(cand_ids)))
    ).all()
    by_id = {row.candidate_id: row for row in vault_rows}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for cand in candidates:
        row = by_id.get(cand.id)
        if row is None:
            raise InterviewError(503, "PII_VAULT_UNAVAILABLE", "Hồ sơ chưa được chuyển sang kho PII.")
        data = decrypt_payload(f"candidate:{cand.id}", row.envelope)
        out[cand.id] = {f: data.get(f) for f in CONTACT_FIELDS}
    return out


def audit_event(db: AsyncSession, user_id: uuid.UUID | None, screening_id: uuid.UUID, action: str,
                values: dict[str, Any], old_values: dict[str, Any] | None = None) -> AuditLog:
    row = AuditLog(id=uuid.uuid4(), user_id=user_id, action=action, entity_table="screenings", entity_id=screening_id,
                   old_values=old_values, new_values=values)
    db.add(row)
    return row


async def access_contact(db: AsyncSession, screening: Screening, user: User, reason: str,
                         channel: str = "interview", fields: tuple[str, ...] = CONTACT_FIELDS) -> tuple[dict[str, Any], uuid.UUID]:
    from src.services.hitl_service import HITLStatus, derive_hitl_status, get_hitl_version

    await db.refresh(screening, attribute_names=["flags", "is_shortlisted", "is_rejected", "reviewed_by_id"], with_for_update=True)
    if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
        raise InterviewError(403, "INTERVIEW_NOT_FINAL_SHORTLISTED", "Chỉ mở thông tin sau khi HR chốt Shortlist.")
    contact = await contact_for_candidate(db, screening.candidate)
    selected = {field: contact.get(field) for field in fields}
    event = audit_event(db, user.id, screening.id, "PII_DE_ANONYMIZED", {
        "eventType": "PII_UNMASK", "reason": reason, "channel": channel,
        "hitlStatus": "final_shortlisted", "hitlVersion": get_hitl_version(screening),
        "fields": [field for field in fields if selected.get(field)], "requestId": uuid.uuid4().hex,
    })
    return selected, event.id


async def batch_access_contacts(
    db: AsyncSession,
    screenings: list[Screening],
    user: User,
    reason: str,
    channel: str = "interview",
    fields: tuple[str, ...] = CONTACT_FIELDS,
) -> dict[uuid.UUID, dict[str, Any]]:
    """Batch version of `access_contact` for paginated lists — avoids N+1 vault/refresh queries."""
    from src.services.hitl_service import HITLStatus, derive_hitl_status, get_hitl_version

    if not screenings:
        return {}
    for screening in screenings:
        if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
            raise InterviewError(403, "INTERVIEW_NOT_FINAL_SHORTLISTED", "Chỉ mở thông tin sau khi HR chốt Shortlist.")

    candidates = [s.candidate for s in screenings if s.candidate is not None]
    by_candidate = await batch_contacts_for_candidates(db, candidates)
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for screening in screenings:
        contact = by_candidate.get(screening.candidate_id, {})
        selected = {field: contact.get(field) for field in fields}
        audit_event(
            db,
            user.id,
            screening.id,
            "PII_DE_ANONYMIZED",
            {
                "eventType": "PII_UNMASK",
                "reason": reason,
                "channel": channel,
                "hitlStatus": "final_shortlisted",
                "hitlVersion": get_hitl_version(screening),
                "fields": [field for field in fields if selected.get(field)],
                "requestId": uuid.uuid4().hex,
            },
        )
        out[screening.id] = selected
    return out
