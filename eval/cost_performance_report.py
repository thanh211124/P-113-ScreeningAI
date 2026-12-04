"""Báo cáo Cost & Performance + Reliability từ telemetry PRODUCTION (chỉ đọc).

Nguồn dữ liệu (đã có sẵn trong DB, không thêm bảng):
  - ai_usage_logs          → token, chi phí, latency, lỗi của mọi lượt gọi LLM/Embedding/Vision
  - cv_extraction_items    → thời gian xử lý 1 CV end-to-end (từ lúc upload tới khi chấm xong), số lần thử lại, lỗi
  - cv_extraction_batches  → thông lượng theo batch
  - screenings             → engine chấm (hybrid_llm / deterministic_fallback / stage1_short_circuit), phân bố verdict
  - interview_generation_jobs → tỉ lệ sinh kế hoạch phỏng vấn thành công / thất bại

An toàn: phiên DB đặt `SET TRANSACTION READ ONLY`; chỉ chạy câu SELECT tổng hợp (không đọc PII);
không in DATABASE_URL. Chạy được trên Neon dùng chung.

Chạy: python eval/cost_performance_report.py [--days 30] [--cv-per-month 1000]
Output: eval/results/cost_performance/<timestamp>/{report.md, metrics.json}
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from src.config import get_settings  # noqa: E402
from src.db.session import async_session_factory  # noqa: E402

OUT_DIR = ROOT / "eval" / "results" / "cost_performance"

Q_USAGE_BY_FEATURE = """
SELECT feature, model,
       COUNT(*)                                   AS calls,
       COUNT(*) FILTER (WHERE status <> 'success') AS errors,
       COALESCE(SUM(prompt_tokens), 0)            AS prompt_tokens,
       COALESCE(SUM(completion_tokens), 0)        AS completion_tokens,
       COALESCE(SUM(estimated_cost_usd), 0)       AS cost_usd,
       COALESCE(SUM((extra_metadata->>'cached_tokens')::int), 0) AS cached_tokens,
       COUNT(latency_ms)                          AS n_latency,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms
FROM ai_usage_logs
WHERE created_at >= now() - make_interval(days => :days)
GROUP BY feature, model
ORDER BY cost_usd DESC
"""

Q_USAGE_DAILY = """
SELECT date_trunc('day', created_at)::date AS day, COUNT(*) AS calls, COALESCE(SUM(estimated_cost_usd), 0) AS cost_usd
FROM ai_usage_logs
WHERE created_at >= now() - make_interval(days => :days)
GROUP BY 1 ORDER BY 1
"""

Q_SCREENING_ENGINE = """
SELECT COALESCE(score_breakdown->>'evaluation_engine', 'unknown') AS engine, COUNT(*) AS n
FROM screenings
WHERE created_at >= now() - make_interval(days => :days)
GROUP BY 1 ORDER BY 2 DESC
"""

Q_SCREENING_VERDICT = """
SELECT ai_verdict::text AS verdict, COUNT(*) AS n
FROM screenings
WHERE created_at >= now() - make_interval(days => :days)
GROUP BY 1 ORDER BY 2 DESC
"""

Q_SCREENING_QUALITY = """
SELECT COUNT(*) AS n,
       AVG(NULLIF(score_breakdown->>'pruned_evidence_count', '')::float) AS avg_pruned,
       SUM(jsonb_array_length(COALESCE(score_breakdown->'verified_evidence_quotes', '[]'::jsonb))) AS verified,
       SUM(NULLIF(score_breakdown->>'pruned_evidence_count', '')::int) AS pruned,
       COUNT(*) FILTER (WHERE (flags->>'prompt_injection_suspected')::boolean) AS injection_flagged
FROM screenings
WHERE created_at >= now() - make_interval(days => :days)
  AND score_breakdown->>'evaluation_engine' = 'hybrid_llm'
"""

Q_ITEMS = """
SELECT status,
       COUNT(*) AS n,
       COUNT(*) FILTER (WHERE attempts > 1) AS retried,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (updated_at - created_at))) AS p50_s,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (updated_at - created_at))) AS p95_s
FROM cv_extraction_items
WHERE created_at >= now() - make_interval(days => :days)
GROUP BY status ORDER BY n DESC
"""

Q_ITEM_ERRORS = """
SELECT COALESCE(error_code, 'UNKNOWN') AS error_code, COUNT(*) AS n
FROM cv_extraction_items
WHERE created_at >= now() - make_interval(days => :days) AND status = 'failed'
GROUP BY 1 ORDER BY 2 DESC LIMIT 10
"""

Q_BATCHES = """
SELECT COUNT(*) AS batches,
       COALESCE(SUM(total_files), 0) AS files,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY total_files) AS p50_files,
       MAX(total_files) AS max_files,
       percentile_cont(0.5) WITHIN GROUP (
         ORDER BY total_files / GREATEST(EXTRACT(EPOCH FROM (updated_at - created_at)) / 60.0, 0.01)
       ) AS p50_cv_per_min
FROM cv_extraction_batches
WHERE created_at >= now() - make_interval(days => :days)
  AND status IN ('completed', 'completed_with_errors')
"""

Q_INTERVIEW_JOBS = """
SELECT state, COUNT(*) AS n, COUNT(*) FILTER (WHERE attempts > 1) AS retried
FROM interview_generation_jobs
WHERE available_at >= now() - make_interval(days => :days)
GROUP BY state ORDER BY n DESC
"""

Q_INTERVIEW_ERRORS = """
SELECT COALESCE(error_code, 'UNKNOWN') AS error_code, COUNT(*) AS n
FROM interview_generation_jobs
WHERE available_at >= now() - make_interval(days => :days) AND state = 'failed'
GROUP BY 1 ORDER BY 2 DESC LIMIT 10
"""

Q_JD_COUNT = """
SELECT COUNT(*) AS n,
       COUNT(*) FILTER (WHERE parsed_criteria->>'parser' = 'llm_hybrid_v2') AS ai_parsed
FROM job_descriptions
WHERE created_at >= now() - make_interval(days => :days)
"""


def _rows(result) -> list[dict[str, Any]]:
    out = []
    for r in result.mappings().all():
        row = {}
        for k, v in r.items():
            if hasattr(v, "isoformat"):
                v = v.isoformat()
            elif v is not None and not isinstance(v, (int, str, bool)):
                v = float(v)
            row[k] = v
        out.append(row)
    return out


async def collect(days: int) -> dict[str, Any]:
    data: dict[str, Any] = {}
    queries = {
        "usage_by_feature": Q_USAGE_BY_FEATURE,
        "usage_daily": Q_USAGE_DAILY,
        "screening_engine": Q_SCREENING_ENGINE,
        "screening_verdict": Q_SCREENING_VERDICT,
        "screening_quality": Q_SCREENING_QUALITY,
        "items": Q_ITEMS,
        "item_errors": Q_ITEM_ERRORS,
        "batches": Q_BATCHES,
        "interview_jobs": Q_INTERVIEW_JOBS,
        "interview_errors": Q_INTERVIEW_ERRORS,
        "jd_count": Q_JD_COUNT,
    }
    async with async_session_factory() as session:
        for name, sql in queries.items():
            # Mỗi truy vấn 1 transaction read-only riêng: bảng nào chưa có (migration chưa chạy) thì bỏ qua.
            try:
                await session.execute(text("SET TRANSACTION READ ONLY"))
                data[name] = _rows(await session.execute(text(sql), {"days": days}))
            except Exception as exc:  # noqa: BLE001
                data[name] = {"error": type(exc).__name__}
            finally:
                await session.rollback()
    return data


def _f(v: Any, nd: int = 0) -> str:
    if v is None:
        return "—"
    return f"{float(v):,.{nd}f}"


def summarize(data: dict[str, Any], cv_per_month: int, budget: float) -> dict[str, Any]:
    usage = data.get("usage_by_feature") if isinstance(data.get("usage_by_feature"), list) else []
    total_cost = sum(r["cost_usd"] or 0 for r in usage)
    total_calls = sum(r["calls"] for r in usage)
    total_errors = sum(r["errors"] for r in usage)
    cv_cost = sum(r["cost_usd"] or 0 for r in usage if r["feature"] in ("cv_screening", "cv_screening_repair", "ocr_vision"))
    jd_cost = sum(r["cost_usd"] or 0 for r in usage if r["feature"] == "jd_parsing")
    iv_cost = sum(r["cost_usd"] or 0 for r in usage if r["feature"] == "interview_plan")
    iv_calls = sum(r["calls"] for r in usage if r["feature"] == "interview_plan")
    jd_calls = sum(r["calls"] for r in usage if r["feature"] == "jd_parsing")

    engines = {r["engine"]: r["n"] for r in data.get("screening_engine") or [] if isinstance(r, dict)}
    n_screen = sum(engines.values())
    n_llm = engines.get("hybrid_llm", 0)
    n_fallback = engines.get("deterministic_fallback", 0)
    n_gate = engines.get("stage1_short_circuit", 0)

    items = data.get("items") if isinstance(data.get("items"), list) else []
    n_items = sum(r["n"] for r in items)
    n_failed = sum(r["n"] for r in items if r["status"] == "failed")
    n_retried = sum(r["retried"] for r in items)
    processed = next((r for r in items if r["status"] == "processed"), None)

    iv_jobs = data.get("interview_jobs") if isinstance(data.get("interview_jobs"), list) else []
    iv_done = sum(r["n"] for r in iv_jobs if r["state"] in ("succeeded", "failed"))
    iv_ok = sum(r["n"] for r in iv_jobs if r["state"] == "succeeded")
    cost_per_cv = cv_cost / n_screen if n_screen else None
    return {
        "total_cost_usd": round(total_cost, 6),
        "total_llm_calls": total_calls,
        "llm_error_rate": round(total_errors / total_calls, 4) if total_calls else None,
        "cost_per_cv_usd": round(cost_per_cv, 6) if cost_per_cv is not None else None,
        "cost_per_jd_parse_usd": round(jd_cost / jd_calls, 6) if jd_calls else None,
        "cost_per_interview_plan_usd": round(iv_cost / iv_calls, 6) if iv_calls else None,
        "screenings": n_screen,
        "gate_short_circuit_rate": round(n_gate / n_screen, 4) if n_screen else None,
        "llm_fallback_rate": round(n_fallback / (n_llm + n_fallback), 4) if (n_llm + n_fallback) else None,
        "cv_items": n_items,
        "cv_item_failure_rate": round(n_failed / n_items, 4) if n_items else None,
        "cv_item_retry_rate": round(n_retried / n_items, 4) if n_items else None,
        "cv_end_to_end_p50_s": processed and processed.get("p50_s"),
        "cv_end_to_end_p95_s": processed and processed.get("p95_s"),
        "interview_plan_success_rate": round(iv_ok / iv_done, 4) if iv_done else None,
        "projected_monthly_usd": round(cost_per_cv * cv_per_month, 2) if cost_per_cv is not None else None,
        "monthly_budget_usd": budget,
        "cv_per_month_assumption": cv_per_month,
    }


def render(data: dict[str, Any], s: dict[str, Any], days: int, env: str) -> str:
    lines = [
        "# Cost & Performance — telemetry production",
        "",
        f"> Tạo lúc {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %z')} · cửa sổ **{days} ngày** · "
        f"môi trường `{env}` · nguồn: bảng `ai_usage_logs`, `screenings`, `cv_extraction_*`, `interview_generation_jobs` "
        "(truy vấn read-only, `eval/cost_performance_report.py`).",
        "",
        "## Tóm tắt",
        "",
        "| Chỉ số | Giá trị |",
        "|---|---|",
        f"| Tổng chi phí AI | **${_f(s['total_cost_usd'], 4)}** / {s['total_llm_calls']} lượt gọi |",
        f"| Chi phí trung bình / CV (gồm CV loại ở gate) | ${_f(s['cost_per_cv_usd'], 5)} |",
        f"| Chi phí / lần bóc tách JD bằng AI | ${_f(s['cost_per_jd_parse_usd'], 5)} |",
        f"| Chi phí / lần sinh kế hoạch phỏng vấn | ${_f(s['cost_per_interview_plan_usd'], 5)} |",
        f"| Ước tính / tháng ở {s['cv_per_month_assumption']:,} CV | ${_f(s['projected_monthly_usd'], 2)} "
        f"(ngân sách `AI_MONTHLY_BUDGET_USD` = ${_f(s['monthly_budget_usd'], 0)}) |",
        f"| CV đã chấm | {s['screenings']} — loại ở gate (0 token): {_pct(s['gate_short_circuit_rate'])} |",
        f"| Tỉ lệ lỗi lượt gọi LLM | {_pct(s['llm_error_rate'])} |",
        f"| Tỉ lệ chấm phải lùi về deterministic | {_pct(s['llm_fallback_rate'])} |",
        f"| CV xử lý lỗi / phải thử lại | {_pct(s['cv_item_failure_rate'])} / {_pct(s['cv_item_retry_rate'])} "
        f"(trên {s['cv_items']} file) |",
        f"| Job sinh kế hoạch phỏng vấn thành công | {_pct(s['interview_plan_success_rate'])} |",
        f"| Thời gian 1 CV end-to-end (upload → có điểm) | p50 {_f(s['cv_end_to_end_p50_s'], 1)} s · "
        f"p95 {_f(s['cv_end_to_end_p95_s'], 1)} s |",
        "",
        "## Chi phí & latency theo tính năng",
        "",
        "| Feature | Model | Lượt | Lỗi | Prompt tok | Cached tok | Output tok | USD | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    usage = data.get("usage_by_feature")
    if isinstance(usage, list):
        for r in usage:
            lines.append(
                f"| {r['feature']} | {r['model']} | {r['calls']} | {r['errors']} | {_f(r['prompt_tokens'])} | "
                f"{_f(r['cached_tokens'])} | {_f(r['completion_tokens'])} | {_f(r['cost_usd'], 5)} | "
                f"{_f(r['p50_ms'])} | {_f(r['p95_ms'])} |"
            )
    else:
        lines.append(f"| (không đọc được: {usage}) |||||||||")
    lines += ["", "Latency trống (—) = điểm gọi đó chưa ghi `latency_ms` (CV scoring ghi từ bản này trở đi).", ""]

    for title, key, cols in (
        ("Engine chấm CV", "screening_engine", ("engine", "n")),
        ("Phân bố verdict", "screening_verdict", ("verdict", "n")),
        ("Trạng thái xử lý file CV", "items", ("status", "n", "retried", "p50_s", "p95_s")),
        ("Lỗi xử lý CV (top 10)", "item_errors", ("error_code", "n")),
        ("Batch upload", "batches", ("batches", "files", "p50_files", "max_files", "p50_cv_per_min")),
        ("Job sinh kế hoạch phỏng vấn", "interview_jobs", ("state", "n", "retried")),
        ("Lỗi sinh kế hoạch phỏng vấn (top 10)", "interview_errors", ("error_code", "n")),
        ("Chất lượng trích dẫn (CV chấm bằng LLM)", "screening_quality",
         ("n", "verified", "pruned", "avg_pruned", "injection_flagged")),
        ("JD", "jd_count", ("n", "ai_parsed")),
        ("Chi phí theo ngày", "usage_daily", ("day", "calls", "cost_usd")),
    ):
        lines += [f"## {title}", ""]
        rows = data.get(key)
        if not isinstance(rows, list):
            lines += [f"Không đọc được ({rows}).", ""]
            continue
        if not rows:
            lines += ["Chưa có dữ liệu trong cửa sổ thời gian.", ""]
            continue
        lines.append("| " + " | ".join(cols) + " |")
        lines.append("|" + "---|" * len(cols))
        for r in rows:
            lines.append("| " + " | ".join(
                _f(r.get(c), 5 if "cost" in c else 2) if isinstance(r.get(c), float) else str(r.get(c) if r.get(c) is not None else "—")
                for c in cols
            ) + " |")
        lines.append("")
    return "\n".join(lines) + "\n"


def _pct(v: Any) -> str:
    return "—" if v is None else f"{float(v) * 100:.1f}%"


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--cv-per-month", type=int, default=1000)
    args = ap.parse_args()
    settings = get_settings()

    data = await collect(args.days)
    summary = summarize(data, args.cv_per_month, settings.ai_monthly_budget_usd)
    out = OUT_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(
        json.dumps({"days": args.days, "summary": summary, "data": data}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8", newline="\n",
    )
    (out / "report.md").write_text(render(data, summary, args.days, settings.app_env), encoding="utf-8", newline="\n")
    print(f"Report: {(out / 'report.md').relative_to(ROOT)}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
