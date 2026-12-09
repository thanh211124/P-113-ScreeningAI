"""Integration test UC-02 — CRUD đợt tuyển dụng + upload JD, chạy trên PostgreSQL thật.

Mỗi đợt = 1 dòng job_descriptions (không có bảng riêng). Tự skip nếu DB không kết nối được.
Dùng app tối giản (auth + campaigns) để không phụ thuộc LangGraph khi chỉ test API này.
"""

import io
import uuid
import zipfile

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from src.api.auth import router as auth_router
from src.api.campaigns import register_campaign_error_handlers
from src.api.campaigns import router as campaigns_router
from src.config import get_settings
from src.db.session import async_session_factory, engine

pytestmark = pytest.mark.asyncio

RUN_ID = uuid.uuid4().hex[:8]
EMAILS = {
    "recruiter_a": f"uc02.a.{RUN_ID}@example.com",
    "recruiter_b": f"uc02.b.{RUN_ID}@example.com",
    "hr": f"uc02.hr.{RUN_ID}@example.com",
}

JD_TEXT = """Vị trí: Data Analyst Intern
Yêu cầu:
- Sinh viên năm cuối, không yêu cầu kinh nghiệm.
- Biết SQL, Excel, Python cơ bản.
Ưu tiên:
- Power BI
"""


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.include_router(campaigns_router, prefix="/api")
    register_campaign_error_handlers(app)
    return app


def _docx(paragraphs: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


async def _cleanup() -> None:
    emails = tuple(EMAILS.values())
    async with async_session_factory() as session:
        await session.execute(
            text(
                "DELETE FROM job_descriptions WHERE created_by_id IN "
                "(SELECT id FROM users WHERE email = ANY(:emails))"
            ),
            {"emails": list(emails)},
        )
        await session.execute(text("DELETE FROM users WHERE email = ANY(:emails)"), {"emails": list(emails)})
        await session.commit()


@pytest_asyncio.fixture
async def api(monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_public_registration", True)
    monkeypatch.setattr(get_settings(), "app_env", "test")
    try:
        async with async_session_factory() as session:
            exists = await session.scalar(text("SELECT to_regclass('public.job_descriptions') IS NOT NULL"))
    except Exception as exc:  # noqa: BLE001 — DB không sẵn sàng thì skip, không fail cả suite
        pytest.skip(f"Database không khả dụng: {exc}")
    if not exists:
        pytest.skip("Chưa có schema (python -m src.db.init_db hoặc alembic upgrade head)")

    await _cleanup()
    transport = ASGITransport(app=_make_app())
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tokens = {}
        for key, email in EMAILS.items():
            role = "hr_manager" if key == "hr" else "recruiter"
            res = await client.post(
                "/api/auth/register",
                json={"fullName": key, "email": email, "password": "Password@2026", "role": role},
            )
            assert res.status_code == 201, res.text
            tokens[key] = {"Authorization": f"Bearer {res.json()['accessToken']}"}
        yield client, tokens
    await _cleanup()
    await engine.dispose()


async def test_campaign_crud_lifecycle(api):
    client, h = api

    # --- Scoring modes
    res = await client.get("/api/campaigns/scoring-modes", headers=h["recruiter_a"])
    assert res.status_code == 200
    assert {m["mode"] for m in res.json()} == {"experienced", "ojt"}

    # --- Preview (không ghi DB)
    res = await client.post("/api/campaigns/jd/preview", data={"jdText": JD_TEXT}, headers=h["recruiter_a"])
    assert res.status_code == 200, res.text
    assert res.json()["parsed"]["level"] == "intern"

    # --- Create bằng text, mode OJT
    res = await client.post(
        "/api/campaigns",
        data={"name": "OJT Data 2026", "scoringMode": "ojt", "jdText": JD_TEXT, "startDate": "2026-12-01"},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 201, res.text
    ojt = res.json()
    assert ojt["status"] == "draft"
    assert ojt["scoringMode"] == "ojt"
    assert ojt["jdSourceType"] == "text"
    assert ojt["job"]["level"] == "intern"
    assert ojt["job"]["experienceIsHardFilter"] is False
    assert ojt["job"]["weights"]["education_weight"] == 0.30
    assert "SQL" in ojt["job"]["mandatorySkills"]

    # --- Create bằng DOCX, mode Experienced
    docx = _docx(
        [
            "Vị trí: Senior Python Engineer",
            "Yêu cầu:",
            "Tối thiểu 4 năm kinh nghiệm với Python, FastAPI, PostgreSQL",
        ]
    )
    res = await client.post(
        "/api/campaigns",
        data={"name": "Backend Q1", "scoringMode": "experienced", "department": "Engineering"},
        files={"jdFile": ("jd.docx", docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 201, res.text
    exp = res.json()
    assert exp["jdSourceType"] == "docx"
    assert exp["jdSourceFilename"] == "jd.docx"
    assert exp["name"] == "Backend Q1" and exp["job"]["title"] == "Backend Q1"
    assert exp["job"]["department"] == "Engineering"
    assert exp["job"]["experienceYearsMin"] == 4.0

    # --- Validation
    res = await client.post(
        "/api/campaigns", data={"name": "x", "scoringMode": "ojt"}, headers=h["recruiter_a"]
    )
    assert res.status_code == 422 and res.json()["code"] == "JD_SOURCE_REQUIRED"
    res = await client.post(
        "/api/campaigns",
        data={"name": "x", "scoringMode": "ojt"},
        files={"jdFile": ("a.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 415 and res.json()["code"] == "UNSUPPORTED_JD_FORMAT"
    res = await client.post(
        "/api/campaigns",
        data={"name": "x", "scoringMode": "ojt", "jdText": JD_TEXT, "startDate": "2026-12-10", "endDate": "2026-12-01"},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 422 and res.json()["code"] == "INVALID_DATE_RANGE"

    # --- List & phân quyền
    res = await client.get("/api/campaigns", headers=h["recruiter_a"])
    assert res.json()["total"] == 2
    res = await client.get("/api/campaigns?scoringMode=ojt", headers=h["recruiter_a"])
    assert [c["id"] for c in res.json()["items"]] == [ojt["id"]]
    res = await client.get("/api/campaigns?q=Backend", headers=h["recruiter_a"])
    assert [c["id"] for c in res.json()["items"]] == [exp["id"]]
    res = await client.get("/api/campaigns", headers=h["recruiter_b"])
    assert res.json()["total"] == 0
    res = await client.get(f"/api/campaigns/{ojt['id']}", headers=h["recruiter_b"])
    assert res.status_code == 404
    res = await client.get(f"/api/campaigns/{ojt['id']}", headers=h["hr"])
    assert res.status_code == 200
    res = await client.get("/api/campaigns")
    assert res.status_code == 401

    # --- Update: đổi mode → đổi trọng số
    res = await client.patch(
        f"/api/campaigns/{ojt['id']}", json={"scoringMode": "experienced"}, headers=h["recruiter_a"]
    )
    assert res.status_code == 200, res.text
    assert res.json()["job"]["weights"]["experience_weight"] == 0.30
    assert res.json()["job"]["experienceIsHardFilter"] is True

    # --- Update: recruiter chỉnh tiêu chí (HITL)
    res = await client.patch(
        f"/api/campaigns/{ojt['id']}",
        json={"jd": {"mandatorySkills": ["SQL", "sql", "Python"], "experienceYearsMin": 0}},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 200, res.text
    assert res.json()["job"]["mandatorySkills"] == ["SQL", "Python"]
    assert res.json()["job"]["editedByRecruiter"] is True
    assert res.json()["startDate"] == "2026-12-01"  # metadata đợt không mất khi chỉnh tiêu chí

    # --- Update: chỉnh toàn bộ tiêu chí đã bóc tách
    res = await client.patch(
        f"/api/campaigns/{ojt['id']}",
        json={
            "jd": {
                "title": "Data Analyst Intern 2026",
                "level": "junior",
                "employmentType": "part_time",
                "location": "Hà Nội",
                "educationLevel": "Đại học",
                "experienceYearsMax": 1,
                "minSalary": 5000000,
                "maxSalary": 8000000,
                "department": "Data",
                "requirements": ["  Biết SQL  ", "", "Biết Excel"],
                "benefits": ["Phụ cấp 5 triệu"],
            }
        },
        headers=h["recruiter_a"],
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["name"] == "Data Analyst Intern 2026"
    assert body["department"] == "Data"
    job = body["job"]
    assert (job["level"], job["employmentType"], job["location"]) == ("junior", "part_time", "Hà Nội")
    assert (job["minSalary"], job["maxSalary"], job["experienceYearsMax"]) == (5000000, 8000000, 1)
    assert job["requirements"] == ["Biết SQL", "Biết Excel"]
    assert job["benefits"] == ["Phụ cấp 5 triệu"]
    assert job["mandatorySkills"] == ["SQL", "Python"]  # không gửi -> giữ nguyên

    res = await client.patch(
        f"/api/campaigns/{ojt['id']}",
        json={"jd": {"location": None, "minSalary": None, "maxSalary": None}},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 200, res.text
    assert res.json()["job"]["location"] is None and res.json()["job"]["minSalary"] is None

    res = await client.patch(
        f"/api/campaigns/{ojt['id']}",
        json={"jd": {"minSalary": 9000000, "maxSalary": 1000000}},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 422

    # --- Status transitions
    res = await client.patch(f"/api/campaigns/{ojt['id']}", json={"status": "closed"}, headers=h["recruiter_a"])
    assert res.status_code == 409 and res.json()["code"] == "INVALID_STATUS_TRANSITION"
    res = await client.patch(f"/api/campaigns/{ojt['id']}", json={"status": "published"}, headers=h["recruiter_a"])
    assert res.status_code == 200 and res.json()["status"] == "published"

    # --- Thay JD
    res = await client.put(
        f"/api/campaigns/{exp['id']}/jd",
        data={"jdText": "Vị trí: Lead Engineer\nYêu cầu:\n- 6 năm kinh nghiệm Java, Spring Boot, Kubernetes"},
        headers=h["recruiter_a"],
    )
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "Backend Q1"  # thay JD không đổi tên đợt
    assert res.json()["job"]["experienceYearsMin"] == 6.0
    assert res.json()["jdSourceType"] == "text"
    assert res.json()["jdSourceFilename"] is None

    # --- Recruiter khác không sửa / xoá được
    res = await client.delete(f"/api/campaigns/{exp['id']}", headers=h["recruiter_b"])
    assert res.status_code == 404

    # --- Đợt đã có hồ sơ sàng lọc → khoá JD/mode, không cho xoá
    async with async_session_factory() as session:
        cand_id, resume_id = uuid.uuid4(), uuid.uuid4()
        await session.execute(
            text("INSERT INTO candidates (id, masked_code, full_name, email) VALUES (:id, :code, 'X', 'x@example.com')"),
            {"id": cand_id, "code": f"CAND-{RUN_ID}"},
        )
        await session.execute(
            text(
                "INSERT INTO resumes (id, candidate_id, original_filename, storage_path, file_hash, file_size_bytes) "
                "VALUES (:id, :cid, 'cv.pdf', 'x', 'h', 1)"
            ),
            {"id": resume_id, "cid": cand_id},
        )
        await session.execute(
            text("INSERT INTO screenings (job_id, candidate_id, resume_id) VALUES (:j, :c, :r)"),
            {"j": uuid.UUID(ojt["id"]), "c": cand_id, "r": resume_id},
        )
        await session.commit()
    try:
        res = await client.get(f"/api/campaigns/{ojt['id']}", headers=h["recruiter_a"])
        assert res.json()["isLocked"] is True and res.json()["screeningCount"] == 1
        res = await client.patch(f"/api/campaigns/{ojt['id']}", json={"scoringMode": "ojt"}, headers=h["recruiter_a"])
        assert res.status_code == 409 and res.json()["code"] == "CAMPAIGN_LOCKED"
        res = await client.put(f"/api/campaigns/{ojt['id']}/jd", data={"jdText": JD_TEXT}, headers=h["recruiter_a"])
        assert res.status_code == 409 and res.json()["code"] == "CAMPAIGN_LOCKED"
        res = await client.patch(f"/api/campaigns/{ojt['id']}", json={"name": "Renamed"}, headers=h["recruiter_a"])
        assert res.status_code == 200 and res.json()["name"] == "Renamed"
        res = await client.delete(f"/api/campaigns/{ojt['id']}", headers=h["recruiter_a"])
        assert res.status_code == 409 and res.json()["code"] == "CAMPAIGN_HAS_SCREENINGS"
    finally:
        async with async_session_factory() as session:
            await session.execute(text("DELETE FROM candidates WHERE id = :id"), {"id": cand_id})
            await session.commit()

    # --- Delete
    res = await client.delete(f"/api/campaigns/{exp['id']}", headers=h["recruiter_a"])
    assert res.status_code == 204
    res = await client.get(f"/api/campaigns/{exp['id']}", headers=h["recruiter_a"])
    assert res.status_code == 404


async def test_expired_campaign_auto_closes_and_archive_removed(api):
    """Đợt quá ngày kết thúc mà vẫn "Đang tuyển" → tự "Đã đóng"; không còn trạng thái "Lưu trữ"."""
    from datetime import timedelta

    from src.api.campaigns import _today

    client, h = api
    today = _today()
    iso = lambda d: d.isoformat()  # noqa: E731
    res = await client.post(
        "/api/campaigns",
        data={
            "name": "Expiring",
            "scoringMode": "ojt",
            "jdText": JD_TEXT,
            "startDate": iso(today - timedelta(days=30)),
            "endDate": iso(today + timedelta(days=5)),
        },
        headers=h["recruiter_a"],
    )
    assert res.status_code == 201, res.text
    cid = res.json()["id"]
    url = f"/api/campaigns/{cid}"

    res = await client.patch(url, json={"status": "published"}, headers=h["recruiter_a"])
    assert res.status_code == 200 and res.json()["status"] == "published"

    # Sửa ngày kết thúc về quá khứ khi đang tuyển → tự đóng
    res = await client.patch(url, json={"endDate": iso(today - timedelta(days=1))}, headers=h["recruiter_a"])
    assert res.status_code == 200 and res.json()["status"] == "closed"

    # Không mở lại được khi chưa gia hạn; gia hạn cùng lúc thì được
    res = await client.patch(url, json={"status": "published"}, headers=h["recruiter_a"])
    assert res.status_code == 422 and res.json()["code"] == "CAMPAIGN_EXPIRED"
    res = await client.patch(
        url, json={"status": "published", "endDate": iso(today + timedelta(days=3))}, headers=h["recruiter_a"]
    )
    assert res.status_code == 200 and res.json()["status"] == "published"

    # Thời gian trôi qua (giả lập bằng SQL) → danh sách & chi tiết đều thấy "closed"
    async with async_session_factory() as session:
        await session.execute(
            text(
                "UPDATE job_descriptions SET parsed_criteria = jsonb_set(parsed_criteria, '{campaign,end_date}', "
                "to_jsonb(CAST(:d AS text))) WHERE id = :id"
            ),
            {"d": iso(today - timedelta(days=2)), "id": uuid.UUID(cid)},
        )
        await session.commit()
    res = await client.get("/api/campaigns", params={"status": "published"}, headers=h["recruiter_a"])
    assert cid not in {c["id"] for c in res.json()["items"]}
    res = await client.get("/api/campaigns", params={"status": "closed"}, headers=h["recruiter_a"])
    assert cid in {c["id"] for c in res.json()["items"]}
    res = await client.get(url, headers=h["recruiter_a"])
    assert res.json()["status"] == "closed"

    # Không còn chuyển sang "archived"; dòng archived cũ được đọc thành "closed"
    res = await client.patch(url, json={"status": "archived"}, headers=h["recruiter_a"])
    assert res.status_code == 409 and res.json()["code"] == "INVALID_STATUS_TRANSITION"
    async with async_session_factory() as session:
        await session.execute(
            text("UPDATE job_descriptions SET status = 'archived' WHERE id = :id"), {"id": uuid.UUID(cid)}
        )
        await session.commit()
    res = await client.get(url, headers=h["recruiter_a"])
    assert res.status_code == 200 and res.json()["status"] == "closed"
