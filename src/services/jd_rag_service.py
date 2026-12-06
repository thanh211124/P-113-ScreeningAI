"""RAG Service trên Thư viện JD chuẩn (Neon pgvector + JSONB cosine + lexical fallback).

Phục vụ 2 điểm trong hệ thống:
1. JD AI Parser (`jd_ai_parser.py`): đối chiếu JD thô với JD chuẩn để chuẩn hóa tiêu chí & gợi ý mục thiếu.
2. CV Screening Agent (`screening_graph.py`): cung cấp rubric/benchmark chuẩn cho LLM chấm 4 chiều nhất quán hơn
   và đính kèm `rag_references` vào `score_breakdown` (XAI).
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.models.standard_jd import StandardJDTemplate
from src.services.llm import borrow_openai_client

logger = logging.getLogger(__name__)

_ORIGIN_ASYNC_OPENAI = AsyncOpenAI
_EMBED_CACHE_TTL_SECONDS = 3600.0
_EMBED_CACHE_MAX = 128
_EMBED_CACHE: dict[tuple[str, str], tuple[float, list[float]]] = {}
_RAG_CACHE_TTL_SECONDS = 1800.0
_RAG_CACHE_MAX = 64
_RAG_CACHE: dict[tuple[str, str, str, str, int], tuple[float, list[StandardJDMatch]]] = {}


def invalidate_rag_cache() -> None:
    """Clear cached RAG search and embedding results when templates change."""
    _RAG_CACHE.clear()
    _EMBED_CACHE.clear()

_LIBRARY_PATH = Path(__file__).resolve().parents[2] / "data" / "standard_jds" / "standard_jd_library.json"
_TOKEN_RE = re.compile(r"[a-z0-9+#.]{2,}", re.I)
_SENIOR_YEARS_RE = re.compile(r"(?:>=?\s*|từ\s+|trên\s+|at\s+least\s+)?([4-9]|[1-2]\d)\s*\+?\s*(?:years?|yrs?|năm)", re.I)
_ENTRY_LEVELS = frozenset({"intern", "fresher", "ojt"})
_SENIOR_LEVELS = frozenset({"senior", "lead", "principal", "staff", "architect"})

_ROLE_FAMILY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("intern_ojt", re.compile(r"\b(intern|internship|ojt|thực\s*tập|fresher|trainee)\b", re.I)),
    ("ai_ml", re.compile(r"\b(ai|ml|machine\s*learning|llm|genai|nlp|computer\s*vision|rag|langgraph|langchain|pytorch)\b", re.I)),
    ("data", re.compile(r"\b(data\s*engineer|data\s*analyst|etl|airflow|dbt|spark|bigquery|snowflake|bi\s*analyst)\b", re.I)),
    ("devops", re.compile(r"\b(devops|sre|site\s*reliability|cloud\s*engineer|kubernetes|terraform|infrastructure)\b", re.I)),
    ("qa", re.compile(r"\b(qa|qc|tester|test\s*engineer|automation\s*test|playwright|selenium|cypress)\b", re.I)),
    ("mobile", re.compile(r"\b(mobile|flutter|react\s*native|ios|android|swift|kotlin)\b", re.I)),
    ("product_ba", re.compile(r"\b(business\s*analyst|product\s*owner|product\s*manager|\bba\b|\bpo\b|\bpm\b|bpmn|prd)\b", re.I)),
    ("fullstack", re.compile(r"\b(full[\s-]*stack)\b", re.I)),
    ("frontend", re.compile(r"\b(front[\s-]*end|react|vue|angular|next\.?js|ui\s*developer)\b", re.I)),
    ("backend", re.compile(r"\b(back[\s-]*end|fastapi|django|spring\s*boot|golang|node\.?js|microservices|api\s*engineer)\b", re.I)),
)


@dataclass(slots=True)
class StandardJDMatch:
    slug: str
    title: str
    role_family: str
    level: str
    domain: str
    summary: str
    similarity: float
    retrieval_mode: str
    mandatory_skills: list[str] = field(default_factory=list)
    preferred_skills: list[str] = field(default_factory=list)
    domain_knowledge: list[str] = field(default_factory=list)
    rubric_notes: str = ""

    def to_reference_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            "role_family": self.role_family,
            "level": self.level,
            "domain": self.domain,
            "similarity": round(float(self.similarity), 4),
            "retrieval_mode": self.retrieval_mode,
            "mandatory_skills": self.mandatory_skills[:8],
            "rubric_notes": self.rubric_notes,
        }


def infer_role_family(
    title: str | None = None,
    *,
    mandatory_skills: list[str] | None = None,
    domain: str | None = None,
    scoring_mode: str | None = None,
) -> str | None:
    """Suy luận `role_family` từ tiêu đề JD, kỹ năng cốt lõi và chế độ chấm điểm để pre-filter RAG."""
    if scoring_mode and scoring_mode.strip().casefold() == "ojt":
        return "intern_ojt"
    title_str = (title or "").strip()
    for family, pattern in _ROLE_FAMILY_PATTERNS:
        if title_str and pattern.search(title_str):
            return family

    combined = " ".join(filter(None, [title_str, " ".join(mandatory_skills or []), domain or ""]))
    if not combined.strip():
        return None
    for family, pattern in _ROLE_FAMILY_PATTERNS:
        if family == "intern_ojt":
            continue
        if pattern.search(combined):
            return family
    return None


def infer_level(
    title: str | None = None,
    *,
    scoring_mode: str | None = None,
    experience_years_min: float | None = None,
    explicit_level: str | None = None,
) -> str | None:
    """Suy luận cấp bậc chuẩn (`intern`, `junior`, `middle`, `senior`) cho pre-filter RAG."""
    if explicit_level:
        norm = explicit_level.strip().casefold()
        if norm in ("intern", "fresher", "ojt"):
            return "intern"
        if norm in ("junior", "entry"):
            return "junior"
        if norm in ("mid", "middle"):
            return "middle"
        if norm in _SENIOR_LEVELS:
            return "senior"

    if scoring_mode and scoring_mode.strip().casefold() == "ojt":
        return "intern"

    t = (title or "").casefold()
    if any(k in t for k in ("senior", "lead", "principal", "staff", "architect", "trưởng nhóm", "kiến trúc sư")):
        return "senior"
    if _SENIOR_YEARS_RE.search(title or ""):
        return "senior"
    if any(k in t for k in ("intern", "fresher", "ojt", "thực tập", "trainee")):
        return "intern"
    if any(k in t for k in ("junior", "entry")):
        return "junior"
    if any(k in t for k in ("middle", "mid-level", "mid level")):
        return "middle"

    if experience_years_min is not None:
        if experience_years_min >= 4.0:
            return "senior"
        if experience_years_min >= 1.5:
            return "middle"
    return None


def _is_senior_target(level: str | None) -> bool:
    return bool(level and level.strip().casefold() in _SENIOR_LEVELS)


def build_structured_rag_query(
    title: str | None,
    *,
    role_family: str | None = None,
    level: str | None = None,
    mandatory_skills: list[str] | None = None,
    domain: str | None = None,
) -> str:
    """Xây dựng chuỗi query ngữ nghĩa cô đọng (KHÔNG embed JD thô dài dòng gây nhiễu cosine similarity)."""
    skills_str = ", ".join(s.strip() for s in (mandatory_skills or []) if s and s.strip())
    return (
        f"Role: {(title or 'General').strip()} | "
        f"Family: {(role_family or 'general').strip()} | "
        f"Level: {(level or 'any').strip()} | "
        f"Core Skills: {skills_str or 'none'} | "
        f"Domain: {(domain or 'general').strip()}"
    )


def _build_searchable_text(entry: dict[str, Any]) -> str:
    criteria = entry.get("structured_criteria") or {}
    return build_structured_rag_query(
        str(entry.get("title") or ""),
        role_family=str(entry.get("role_family") or ""),
        level=str(entry.get("level") or ""),
        mandatory_skills=list(criteria.get("mandatory_skills") or []),
        domain=str(entry.get("domain") or ""),
    ) + "\n" + str(entry.get("summary") or "") + "\n" + str(entry.get("rubric_notes") or "")


@lru_cache(maxsize=1)
def load_standard_jd_library() -> tuple[dict[str, Any], ...]:
    """Đọc bộ thư viện JD chuẩn từ file JSON seed (cached trong RAM)."""
    if not _LIBRARY_PATH.is_file():
        logger.warning("Standard JD library file not found: %s", _LIBRARY_PATH)
        return ()
    raw = json.loads(_LIBRARY_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return ()
    normalized: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("slug"):
            continue
        cloned = dict(item)
        cloned["content_text"] = _build_searchable_text(cloned)
        normalized.append(cloned)
    return tuple(normalized)


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=False))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _tokenize(value: str) -> set[str]:
    return {m.group(0).casefold() for m in _TOKEN_RE.finditer(value or "")}


def _lexical_score(
    query_tokens: set[str],
    entry: dict[str, Any],
    *,
    role_family: str | None = None,
    level: str | None = None,
    domain: str | None = None,
) -> float:
    """Tính điểm tương đồng từ vựng có phân hóa rõ ràng (weighted Jaccard + skill coverage), tránh phẳng 45%."""
    if not query_tokens:
        return 0.0
    doc_text = str(entry.get("content_text") or _build_searchable_text(entry))
    doc_tokens = _tokenize(doc_text)
    if not doc_tokens:
        return 0.0

    criteria = entry.get("structured_criteria") or {}
    mandatory_list = [str(s) for s in (criteria.get("mandatory_skills") or []) if s]
    mandatory_tokens = _tokenize(" ".join(mandatory_list))
    title_tokens = _tokenize(str(entry.get("title") or ""))

    # Cosine trên tập token nhị phân (phân hóa tốt hơn khi độ dài văn bản khác nhau)
    denom = math.sqrt(len(query_tokens) * len(doc_tokens))
    token_cosine = (len(query_tokens & doc_tokens) / denom) if denom > 0 else 0.0
    skill_coverage = (
        len(query_tokens & mandatory_tokens) / len(mandatory_tokens) if mandatory_tokens else 0.0
    )
    title_overlap = len(query_tokens & title_tokens) / len(title_tokens) if title_tokens else 0.0

    # Tổng trọng số chuẩn hóa đúng bằng 1.00 (luôn nằm trong [0.0, 1.0] đồng nhất thang đo cosine similarity)
    entry_family = str(entry.get("role_family") or "").casefold()
    entry_level = str(entry.get("level") or "").casefold()
    entry_domain = str(entry.get("domain") or "").casefold()

    family_signal = 0.5 if not role_family else (1.0 if role_family.casefold() == entry_family else 0.0)
    level_signal = 0.5 if not level else (1.0 if level.casefold() == entry_level else 0.0)
    domain_signal = (
        1.0 if (domain and any(tok in entry_domain for tok in _tokenize(domain))) else (0.5 if not domain else 0.0)
    )

    score = (
        0.35 * token_cosine
        + 0.32 * skill_coverage
        + 0.13 * title_overlap
        + 0.10 * family_signal
        + 0.05 * level_signal
        + 0.05 * domain_signal
    )

    if role_family and role_family.casefold() != entry_family:
        score *= 0.55  # Phạt mạnh nếu khác hoàn toàn role_family
    if _is_senior_target(level) and entry_level in _ENTRY_LEVELS:
        score *= 0.2  # Phạt cực nặng (0.2x) nếu ứng viên/JD Senior bị so với mẫu Intern/Fresher

    return round(max(0.0, min(1.0, score)), 4)


async def embed_text(value: str) -> list[float] | None:
    """Tạo vector embedding qua OpenAI Embeddings API (`text-embedding-3-small`)."""
    settings = get_settings()
    if not settings.rag_enabled:
        return None
    if not settings.openai_api_key or settings.openai_api_key.startswith("your-"):
        return None
    cleaned = (value or "").strip()
    if not cleaned:
        return None

    embed_key = (settings.rag_embedding_model, cleaned[:8_000])
    if settings.app_env != "test":
        cached = _EMBED_CACHE.get(embed_key)
        if cached is not None:
            exp, cached_vec = cached
            if time.monotonic() < exp:
                return list(cached_vec)
            _EMBED_CACHE.pop(embed_key, None)

    try:
        async with borrow_openai_client(
            AsyncOpenAI,
            _ORIGIN_ASYNC_OPENAI,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url or None,
            timeout=15.0,
            max_retries=2,
        ) as client:
            resp = await client.embeddings.create(
                model=settings.rag_embedding_model,
                input=cleaned[:8_000],
            )
            usage = getattr(resp, "usage", None)
            if usage is not None:
                from src.services.ai_usage_service import record_ai_usage

                prompt_tok = int(getattr(usage, "prompt_tokens", 0) or getattr(usage, "total_tokens", 0) or 0)
                await record_ai_usage(
                    feature="rag_embedding",
                    model=settings.rag_embedding_model,
                    prompt_tokens=prompt_tok,
                    completion_tokens=0,
                    total_tokens=prompt_tok,
                )
            vec = resp.data[0].embedding if resp.data else None
            out = [float(x) for x in vec] if vec else None
            if out and settings.app_env != "test":
                if len(_EMBED_CACHE) >= _EMBED_CACHE_MAX:
                    _EMBED_CACHE.clear()
                _EMBED_CACHE[embed_key] = (time.monotonic() + _EMBED_CACHE_TTL_SECONDS, list(out))
            return out
    except Exception as exc:  # noqa: BLE001 — log warning rõ ràng trước khi fallback
        logger.warning("Embedding API unavailable (%s: %s), falling back to lexical RAG.", type(exc).__name__, exc)
        return None


def _format_pgvector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


async def seed_standard_jds(
    db: AsyncSession,
    *,
    compute_embeddings: bool = True,
    force_recompute: bool = False,
) -> int:
    """Upsert toàn bộ thư viện JD chuẩn từ JSON vào bảng `standard_jd_templates` (kèm pgvector nếu có)."""
    entries = load_standard_jd_library()
    settings = get_settings()
    upserted = 0

    for entry in entries:
        slug = str(entry["slug"])
        content_text = str(entry.get("content_text") or _build_searchable_text(entry))
        existing = await db.scalar(select(StandardJDTemplate).where(StandardJDTemplate.slug == slug))

        vec: list[float] | None = existing.embedding if (existing and not force_recompute) else None
        if compute_embeddings and not vec:
            vec = await embed_text(content_text)

        if existing is None:
            row = StandardJDTemplate(
                slug=slug,
                title=str(entry["title"]),
                role_family=str(entry["role_family"]),
                level=str(entry["level"]),
                domain=str(entry["domain"]),
                summary=str(entry["summary"]),
                content_text=content_text,
                structured_criteria=dict(entry.get("structured_criteria") or {}),
                rubric_notes=str(entry.get("rubric_notes") or ""),
                embedding=vec,
                embedding_model=settings.rag_embedding_model if vec else None,
            )
            db.add(row)
            await db.flush()
            row_id = row.id
        else:
            existing.title = str(entry["title"])
            existing.role_family = str(entry["role_family"])
            existing.level = str(entry["level"])
            existing.domain = str(entry["domain"])
            existing.summary = str(entry["summary"])
            existing.content_text = content_text
            existing.structured_criteria = dict(entry.get("structured_criteria") or {})
            existing.rubric_notes = str(entry.get("rubric_notes") or "")
            if vec:
                existing.embedding = vec
                existing.embedding_model = settings.rag_embedding_model
            await db.flush()
            row_id = existing.id

        # Cập nhật thêm cột native pgvector `embedding_vec` trong savepoint (không lỗi nếu DB chưa cài pgvector)
        if vec:
            try:
                async with db.begin_nested():
                    await db.execute(
                        text(
                            "UPDATE standard_jd_templates "
                            "SET embedding_vec = CAST(:vec AS vector) "
                            "WHERE id = :row_id"
                        ),
                        {"vec": _format_pgvector_literal(vec), "row_id": row_id},
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning("pgvector column update skipped for slug='%s': %s", slug, exc)
        upserted += 1

    await db.commit()
    invalidate_rag_cache()
    return upserted


def _row_to_match(row: StandardJDTemplate | dict[str, Any], similarity: float, mode: str) -> StandardJDMatch:
    if isinstance(row, dict):
        criteria = row.get("structured_criteria") or {}
        return StandardJDMatch(
            slug=str(row.get("slug") or ""),
            title=str(row.get("title") or ""),
            role_family=str(row.get("role_family") or ""),
            level=str(row.get("level") or ""),
            domain=str(row.get("domain") or ""),
            summary=str(row.get("summary") or ""),
            similarity=round(float(similarity), 4),
            retrieval_mode=mode,
            mandatory_skills=list(criteria.get("mandatory_skills") or []),
            preferred_skills=list(criteria.get("preferred_skills") or []),
            domain_knowledge=list(criteria.get("domain_knowledge") or []),
            rubric_notes=str(row.get("rubric_notes") or ""),
        )
    criteria = row.structured_criteria or {}
    return StandardJDMatch(
        slug=row.slug,
        title=row.title,
        role_family=row.role_family,
        level=row.level,
        domain=row.domain,
        summary=row.summary,
        similarity=round(float(similarity), 4),
        retrieval_mode=mode,
        mandatory_skills=list(criteria.get("mandatory_skills") or []),
        preferred_skills=list(criteria.get("preferred_skills") or []),
        domain_knowledge=list(criteria.get("domain_knowledge") or []),
        rubric_notes=row.rubric_notes or "",
    )


def _filter_tiers(role_family: str | None, level: str | None) -> list[tuple[str | None, str | None]]:
    """Tạo chuỗi tầng pre-filter: chặt nhất (role_family + level) -> chỉ role_family -> không lọc."""
    tiers: list[tuple[str | None, str | None]] = []
    if role_family and level:
        tiers.append((role_family, level))
    if role_family:
        tiers.append((role_family, None))
    if not role_family and level:
        tiers.append((None, level))
    tiers.append((None, None))
    # Loại trùng thứ tự
    out: list[tuple[str | None, str | None]] = []
    for pair in tiers:
        if pair not in out:
            out.append(pair)
    return out


async def _query_pgvector(
    db: AsyncSession,
    vec_lit: str,
    *,
    role_family: str | None,
    level: str | None,
    k: int,
    exclude_entry_levels: bool = False,
) -> list[dict[str, Any]]:
    """Chạy SQL pre-filter theo `role_family` và `level` TRƯỚC khi tính khoảng cách vector `<=>`.

    Lưu ý asyncpg/PostgreSQL: xây dựng mệnh đề `WHERE` động theo giá trị khác `None` thay vì
    `(:param IS NULL OR col = :param)` để tránh lỗi `could not determine data type of parameter`.
    """
    for rf, lv in _filter_tiers(role_family, level):
        clauses = ["embedding_vec IS NOT NULL"]
        params: dict[str, Any] = {"vec": vec_lit, "k": k}
        if rf is not None:
            clauses.append("role_family = :role_family")
            params["role_family"] = rf
        if lv is not None:
            clauses.append("level = :level")
            params["level"] = lv
        if exclude_entry_levels:
            clauses.append("LOWER(level) NOT IN ('intern', 'fresher', 'ojt')")

        where_sql = " AND ".join(clauses)
        stmt = text(
            "SELECT slug, title, role_family, level, domain, summary, structured_criteria, "
            "rubric_notes, (1 - (embedding_vec <=> CAST(:vec AS vector))) AS similarity "
            "FROM standard_jd_templates "
            f"WHERE {where_sql} "
            "ORDER BY similarity DESC "
            "LIMIT :k"
        )
        async with db.begin_nested():
            rows = (await db.execute(stmt, params)).mappings().all()
            if rows:
                return [dict(r) for r in rows]
    return []


async def retrieve_standard_jds(
    query_text: str,
    *,
    db: AsyncSession | None = None,
    role_family: str | None = None,
    level: str | None = None,
    domain: str | None = None,
    top_k: int | None = None,
    use_embeddings: bool = True,
) -> list[StandardJDMatch]:
    """Truy xuất Top-K JD chuẩn gần nhất với SQL pre-filtering theo `role_family` & `level`.

    Thứ tự ưu tiên:
      1. Native `pgvector` cosine similarity (`1 - (embedding_vec <=> :vec)`) có pre-filter SQL.
      2. DB JSONB embeddings cosine similarity có pre-filter `role_family`/`level`.
      3. Lexical + skill coverage fallback trên thư viện cục bộ (có pre-filter `role_family`/`level`).
    """
    settings = get_settings()
    if not settings.rag_enabled:
        return []
    k = top_k or settings.rag_top_k
    cleaned_query = (query_text or "").strip()
    if not cleaned_query:
        return []

    norm_family = role_family.strip().casefold() if role_family else None
    inferred_from_query = infer_level(cleaned_query) if not level else None
    norm_level = (
        infer_level(explicit_level=level) or level.strip().casefold()
        if level
        else inferred_from_query
    )
    exclude_entry_levels = _is_senior_target(norm_level)

    rag_cache_key = (cleaned_query, norm_family or "", norm_level or "", (domain or "").strip().casefold(), k)
    if settings.app_env != "test" and db is not None and use_embeddings:
        cached_rag = _RAG_CACHE.get(rag_cache_key)
        if cached_rag is not None:
            exp, cached_matches = cached_rag
            if time.monotonic() < exp:
                return list(cached_matches)
            _RAG_CACHE.pop(rag_cache_key, None)

    query_vec: list[float] | None = None
    if use_embeddings and db is not None:
        query_vec = await embed_text(cleaned_query)

    # 1. Native pgvector cosine similarity search trên Neon PostgreSQL với SQL pre-filtering
    if db is not None and query_vec is not None:
        try:
            vec_lit = _format_pgvector_literal(query_vec)
            rows = await _query_pgvector(
                db,
                vec_lit,
                role_family=norm_family,
                level=norm_level,
                k=k,
                exclude_entry_levels=exclude_entry_levels,
            )
            if rows:
                out = [
                    _row_to_match(r, max(0.0, min(1.0, float(r.get("similarity") or 0.0))), "pgvector")
                    for r in rows
                ]
                if settings.app_env != "test":
                    if len(_RAG_CACHE) >= _RAG_CACHE_MAX:
                        _RAG_CACHE.clear()
                    _RAG_CACHE[rag_cache_key] = (time.monotonic() + _RAG_CACHE_TTL_SECONDS, list(out))
                return out
            logger.warning(
                "pgvector returned 0 rows (table may not be seeded with embedding_vec yet), trying JSONB fallback."
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("pgvector query failed (%s: %s), trying JSONB/lexical fallback.", type(exc).__name__, exc)

        # 2. Fallback DB JSONB embedding cosine similarity (vẫn pre-filter theo role_family & level + loại entry cho Senior)
        try:
            async with db.begin_nested():
                db_rows = (
                    await db.scalars(
                        select(StandardJDTemplate).where(StandardJDTemplate.embedding.is_not(None))
                    )
                ).all()
                if db_rows:
                    for rf, lv in _filter_tiers(norm_family, norm_level):
                        filtered = [
                            r
                            for r in db_rows
                            if (rf is None or r.role_family.casefold() == rf)
                            and (lv is None or r.level.casefold() == lv)
                            and (not exclude_entry_levels or r.level.casefold() not in _ENTRY_LEVELS)
                            and isinstance(r.embedding, list)
                            and len(r.embedding) > 0
                        ]
                        if not filtered:
                            continue
                        scored_db = [(cosine_similarity(query_vec, r.embedding or []), r) for r in filtered]
                        scored_db.sort(key=lambda item: item[0], reverse=True)
                        top_db = [item for item in scored_db[:k] if item[0] > 0.0]
                        if top_db:
                            out = [_row_to_match(r, score, "vector_jsonb") for score, r in top_db]
                            if settings.app_env != "test":
                                if len(_RAG_CACHE) >= _RAG_CACHE_MAX:
                                    _RAG_CACHE.clear()
                                _RAG_CACHE[rag_cache_key] = (time.monotonic() + _RAG_CACHE_TTL_SECONDS, list(out))
                            return out
        except Exception as exc:  # noqa: BLE001
            logger.warning("DB JSONB vector lookup failed (%s: %s), using lexical fallback.", type(exc).__name__, exc)

    # 3. Lexical + Skill Coverage fallback trên thư viện JD chuẩn cục bộ (có pre-filter + loại entry cho Senior)
    library = load_standard_jd_library()
    if not library:
        return []
    q_tokens = _tokenize(cleaned_query)

    for rf, lv in _filter_tiers(norm_family, norm_level):
        candidates = [
            entry
            for entry in library
            if (rf is None or str(entry.get("role_family") or "").casefold() == rf)
            and (lv is None or str(entry.get("level") or "").casefold() == lv)
            and (
                not exclude_entry_levels
                or str(entry.get("level") or "").casefold() not in _ENTRY_LEVELS
            )
        ]
        if not candidates:
            continue
        scored: list[tuple[float, dict[str, Any]]] = []
        for entry in candidates:
            sim = _lexical_score(
                q_tokens,
                entry,
                role_family=norm_family,
                level=norm_level,
                domain=domain,
            )
            if sim > 0.0:
                scored.append((sim, entry))
        if scored:
            scored.sort(key=lambda item: item[0], reverse=True)
            return [_row_to_match(entry, sim, "lexical_fallback") for sim, entry in scored[:k]]
    return []


def format_rag_context_for_screening(matches: list[StandardJDMatch]) -> str:
    """Định dạng rubric/benchmark từ thư viện JD chuẩn để chèn vào prompt Stage 2 Screening."""
    if not matches:
        return ""
    blocks: list[str] = []
    for idx, m in enumerate(matches, start=1):
        blocks.append(
            f"[JD Chuẩn #{idx}: {m.title} | Cấp bậc: {m.level} | Lĩnh vực: {m.domain} | Độ tương đồng: {m.similarity:.2f}]\n"
            f"- Kỹ năng cốt lõi tham chiếu: {', '.join(m.mandatory_skills[:8])}\n"
            f"- Nghiệp vụ ngành tham chiếu: {', '.join(m.domain_knowledge[:6])}\n"
            f"- Rubric đánh giá chuẩn: {m.rubric_notes}"
        )
    return "\n\n".join(blocks)


def format_rag_context_for_jd_parser(matches: list[StandardJDMatch]) -> str:
    """Định dạng tham chiếu ngắn gọn từ thư viện JD chuẩn cho bước gợi ý tiêu chí JD."""
    if not matches:
        return ""
    lines: list[str] = []
    for m in matches[:2]:
        lines.append(
            f"- {m.title} ({m.level}, {m.domain}): kỹ năng chuẩn [{', '.join(m.mandatory_skills[:8])}], "
            f"nghiệp vụ [{', '.join(m.domain_knowledge[:4])}]"
        )
    return "\n".join(lines)


def serialize_rag_references(matches: list[StandardJDMatch]) -> list[dict[str, Any]]:
    return [m.to_reference_dict() for m in matches]
