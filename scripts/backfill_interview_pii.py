"""Explicit PII backfill. Dry-run by default; never runs during app startup/migrations."""

import argparse
import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.db.session import async_session_factory
from src.interview_config import get_interview_settings
from src.models.candidate import Candidate, Resume
from src.models.interview_workflow import CandidatePIIVault, ResumePrivatePayload
from src.services.cv_parser import clean_anonymized_display_text
from src.services.pii_vault import decrypt_payload, protect_candidate, protect_resume


async def run(apply: bool, candidate_id: uuid.UUID | None, limit: int, after_id: uuid.UUID | None = None):
    if apply and get_interview_settings().pii_mode != "vault":
        raise SystemExit("Set INTERVIEW_PII_MODE=vault with a valid key ring before --apply.")
    async with async_session_factory() as db:
        query = select(Candidate).order_by(Candidate.id).limit(limit).with_for_update()
        if candidate_id:
            query = query.where(Candidate.id == candidate_id)
        if after_id:
            query = query.where(Candidate.id > after_id)
        candidates = list((await db.scalars(query)).all())
        counts = {"scanned": len(candidates), "candidateVaultsMissing": 0, "resumeArchivesMissing": 0, "applied": False,
                  "nextAfterId": str(candidates[-1].id) if len(candidates) == limit else None}
        for candidate in candidates:
            vault = await db.get(CandidatePIIVault, candidate.id)
            counts["candidateVaultsMissing"] += int(vault is None)
            full_name = candidate.full_name
            if apply:
                if vault:
                    full_name = decrypt_payload(f"candidate:{candidate.id}", vault.envelope).get("full_name")
                elif candidate.full_name == candidate.masked_code and not candidate.email:
                    raise SystemExit("Found masked candidate without vault; refusing to overwrite missing identity.")
                await protect_candidate(db, candidate)
            resumes = (await db.scalars(select(Resume).where(Resume.candidate_id == candidate.id)
                                        .options(selectinload(Resume.attachment_records)))).all()
            for resume in resumes:
                archived = await db.get(ResumePrivatePayload, resume.id)
                counts["resumeArchivesMissing"] += int(archived is None)
                if apply:
                    resume.anonymized_text = clean_anonymized_display_text(resume.anonymized_text or "", full_name=full_name,
                                                                           masked_code=candidate.masked_code)
                    await protect_resume(db, resume, resume.attachment_records)
        if apply:
            await db.flush()
            for candidate in candidates:
                vault = await db.get(CandidatePIIVault, candidate.id)
                decrypt_payload(f"candidate:{candidate.id}", vault.envelope)
                if candidate.full_name != candidate.masked_code or candidate.email != "":
                    raise SystemExit("PII cutover verification failed; transaction will roll back.")
            await db.commit()
            counts["applied"] = True
        else:
            await db.rollback()
        print(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Explicitly encrypt and scrub the selected batch.")
    parser.add_argument("--candidate-id", type=uuid.UUID)
    parser.add_argument("--after-id", type=uuid.UUID, help="Resume batch scanning after this candidate ID.")
    parser.add_argument("--limit", type=int, default=200)
    arguments = parser.parse_args()
    if not 1 <= arguments.limit <= 1000:
        parser.error("--limit must be 1..1000")
    asyncio.run(run(arguments.apply, arguments.candidate_id, arguments.limit, arguments.after_id))
