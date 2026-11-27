"""Unit tests cho Standard JD RAG service (`src/services/jd_rag_service.py`)."""

from __future__ import annotations

import pytest

from src.services.jd_rag_service import (
    build_structured_rag_query,
    cosine_similarity,
    format_rag_context_for_jd_parser,
    format_rag_context_for_screening,
    infer_level,
    infer_role_family,
    load_standard_jd_library,
    retrieve_standard_jds,
    serialize_rag_references,
)


def test_load_standard_jd_library_has_structured_entries():
    entries = load_standard_jd_library()
    assert len(entries) >= 16
    slugs = {e["slug"] for e in entries}
    assert "backend-python-senior" in slugs
    assert "ai-ml-engineer-llm" in slugs
    assert "software-engineer-intern-ojt" in slugs
    assert {
        "senior-frontend-architect",
        "senior-fullstack-lead",
        "senior-devops-cloud-architect",
        "senior-ai-data-engineer",
    }.issubset(slugs)


def test_cosine_similarity_bounds():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([], []) == 0.0


@pytest.mark.asyncio
async def test_retrieve_standard_jds_lexical_ranks_relevant_role_first():
    matches = await retrieve_standard_jds(
        "Senior Backend Engineer Python FastAPI PostgreSQL Docker Microservices",
        level="senior",
        top_k=3,
        use_embeddings=False,
    )
    assert len(matches) >= 1
    assert matches[0].slug == "backend-python-senior"
    assert matches[0].retrieval_mode == "lexical_fallback"
    assert matches[0].similarity > 0.2

    screening_ctx = format_rag_context_for_screening(matches)
    assert "Senior Backend Engineer" in screening_ctx
    assert "Rubric đánh giá chuẩn" in screening_ctx

    jd_ctx = format_rag_context_for_jd_parser(matches)
    assert "Senior Backend Engineer" in jd_ctx

    refs = serialize_rag_references(matches)
    assert refs[0]["slug"] == "backend-python-senior"
    assert "similarity" in refs[0]


@pytest.mark.asyncio
async def test_retrieve_standard_jds_ojt_intern_boost():
    matches = await retrieve_standard_jds(
        "Software Engineer Intern OJT Git SQL OOP Data Structures",
        role_family="intern_ojt",
        level="intern",
        top_k=2,
        use_embeddings=False,
    )
    assert matches
    assert matches[0].slug == "software-engineer-intern-ojt"


def test_structured_rag_query_and_role_level_inference():
    assert infer_role_family("Senior Frontend Engineer (React / TypeScript)") == "frontend"
    assert infer_role_family("Backend Python Developer", mandatory_skills=["Python", "FastAPI"]) == "backend"
    assert infer_role_family("Thực tập sinh lập trình", scoring_mode="ojt") == "intern_ojt"
    assert infer_level("Senior Backend Engineer", experience_years_min=5) == "senior"
    assert infer_level("Backend Developer", scoring_mode="ojt") == "intern"

    query = build_structured_rag_query(
        "Senior Backend Engineer",
        role_family="backend",
        level="senior",
        mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
        domain="SaaS",
    )
    assert query == "Role: Senior Backend Engineer | Family: backend | Level: senior | Core Skills: Python, FastAPI, PostgreSQL | Domain: SaaS"


@pytest.mark.asyncio
async def test_retrieve_standard_jds_prefilters_by_role_family_and_differentiates_scores():
    fe_query = build_structured_rag_query(
        "Senior Frontend Engineer",
        role_family="frontend",
        level="senior",
        mandatory_skills=["React", "TypeScript", "CSS"],
        domain="Web App",
    )
    fe_matches = await retrieve_standard_jds(
        fe_query,
        role_family="frontend",
        level="senior",
        top_k=3,
        use_embeddings=False,
    )
    assert len(fe_matches) == 1
    assert fe_matches[0].role_family == "frontend"

    be_query = build_structured_rag_query(
        "Senior Backend Engineer",
        role_family="backend",
        level="senior",
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
        domain="SaaS",
    )
    be_matches = await retrieve_standard_jds(
        be_query,
        role_family="backend",
        level=None,
        top_k=3,
        use_embeddings=False,
    )
    assert len(be_matches) >= 2
    assert all(m.role_family == "backend" for m in be_matches)
    # Điểm similarity phải phân hóa rõ, không bị phẳng cùng 1 giá trị
    assert be_matches[0].similarity > be_matches[-1].similarity


@pytest.mark.asyncio
async def test_retrieve_standard_jds_pgvector_sql_prefilter_passes_metadata(monkeypatch):
    from contextlib import asynccontextmanager

    import src.services.jd_rag_service as rag_mod

    async def fake_embed(_text: str):
        return [0.1, 0.2, 0.3]

    monkeypatch.setattr(rag_mod, "embed_text", fake_embed)

    captured_sql: list[str] = []
    captured_params: list[dict] = []

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return [
                {
                    "slug": "backend-python-senior",
                    "title": "Senior Backend Engineer (Python / FastAPI)",
                    "role_family": "backend",
                    "level": "senior",
                    "domain": "SaaS",
                    "summary": "Backend",
                    "structured_criteria": {"mandatory_skills": ["Python", "FastAPI"]},
                    "rubric_notes": "Rubric",
                    "similarity": 0.8742,
                }
            ]

    class FakeDB:
        @asynccontextmanager
        async def begin_nested(self):
            yield

        async def execute(self, stmt, params):
            captured_sql.append(str(stmt))
            captured_params.append(dict(params))
            return FakeResult()

    matches = await retrieve_standard_jds(
        "Role: Senior Backend Engineer | Family: backend | Level: senior | Core Skills: Python, FastAPI | Domain: SaaS",
        db=FakeDB(),  # type: ignore[arg-type]
        role_family="backend",
        level="senior",
        top_k=3,
        use_embeddings=True,
    )

    assert len(matches) == 1
    assert matches[0].retrieval_mode == "pgvector"
    assert matches[0].similarity == pytest.approx(0.8742)
    assert captured_params[0]["role_family"] == "backend"
    assert captured_params[0]["level"] == "senior"
    assert "IS NULL" not in captured_sql[0]
    assert "LOWER(level) NOT IN ('intern', 'fresher', 'ojt')" in captured_sql[0]


def test_infer_level_maps_architect_lead_principal_and_years_to_senior():
    assert infer_level("Frontend Architect (React / TypeScript)") == "senior"
    assert infer_level("Principal Cloud Engineer") == "senior"
    assert infer_level("Tech Lead Fullstack") == "senior"
    assert infer_level("Software Engineer - 5+ years experience") == "senior"
    assert infer_level("Backend Developer (4+ years)") == "senior"
    assert infer_level("Lập trình viên Python từ 4 năm kinh nghiệm") == "senior"


@pytest.mark.asyncio
async def test_senior_query_never_matches_intern_template():
    # Ngay cả khi query chứa các từ chung với Intern (Git, SQL, OOP, Software Engineer) và không truyền role_family
    queries = [
        ("Senior Software Engineer 5+ years Git SQL OOP System Design", None, "senior"),
        ("Cloud Architect 5+ years Kubernetes AWS Terraform FinOps", None, None),
        ("Lead Frontend Architect React TypeScript Micro-frontends Web Vitals", "frontend", "lead"),
        ("Senior Fullstack Tech Lead React Node.js Python PostgreSQL", "fullstack", "senior"),
        ("Senior AI Engineer LLMOps Distributed RAG pgvector FastAPI", "ai_ml", "senior"),
    ]
    for query, rf, lv in queries:
        matches = await retrieve_standard_jds(
            query,
            role_family=rf,
            level=lv,
            top_k=5,
            use_embeddings=False,
        )
        assert matches, f"Expected matches for query: {query}"
        assert all(m.level not in ("intern", "fresher", "ojt") for m in matches), (
            f"Senior query '{query}' leaked entry-level template: {[m.slug for m in matches]}"
        )
        assert all(m.slug != "software-engineer-intern-ojt" for m in matches)
