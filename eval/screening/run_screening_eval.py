"""Eval Vòng 1 ScreeningAI — JD → tiêu chí → CV → hard gate → chấm điểm → verdict, chạy lại bằng 1 lệnh.

Hai chế độ:
  --mode offline  (mặc định) JD rule-based + Stage 2 deterministic. Không cần API key, không cần DB,
                  kết quả xác định → dùng làm regression gate trong CI.
  --mode llm      Luồng production thật: JD hybrid (rule-based + LLM) + Stage 2 OpenAI + self-repair.
                  Cần OPENAI_API_KEY. Ghi token / chi phí / latency của từng lượt gọi LLM.

Không ghi gì vào DB: `record_ai_usage` bị thay bằng bộ thu in-memory (eval không làm bẩn `ai_usage_logs`
trên Neon dùng chung). RAG chạy chế độ lexical trên thư viện JD chuẩn cục bộ (không DB).

Chạy:
  python eval/screening/run_screening_eval.py                       # offline
  python eval/screening/run_screening_eval.py --mode llm --repeats 3
  python eval/screening/run_screening_eval.py --strict              # exit 1 nếu trượt ngưỡng
Output: eval/results/screening/<timestamp>_<mode>/{report.md, cases.json}
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "eval" / "results" / "screening"
REFERENCE_DATE = datetime(2026, 12, 1, tzinfo=UTC)  # cố định → số năm KN không trôi theo ngày chạy
SHORTLIST_VERDICTS = {"strong_match", "potential_match"}


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["offline", "llm"], default="offline")
    ap.add_argument("--repeats", type=int, default=1, help="Chạy lặp toàn bộ dataset để đo độ ổn định verdict.")
    ap.add_argument("--dataset", type=Path, default=EVAL_DIR / "dataset.yaml")
    ap.add_argument("--thresholds", type=Path, default=EVAL_DIR / "thresholds.yaml")
    ap.add_argument("--strict", action="store_true", help="Exit code 1 nếu có ngưỡng không đạt.")
    ap.add_argument("--out-dir", type=Path, default=RESULTS_DIR, help="Thư mục gốc chứa kết quả.")
    return ap.parse_args()


ARGS = _parse_args() if __name__ == "__main__" else None
if ARGS is not None:
    # Phải đặt TRƯỚC khi import src.* (get_settings() được cache).
    os.environ["JD_PARSER_MODE"] = "rule_based" if ARGS.mode == "offline" else "auto"

from src.services import ai_usage_service  # noqa: E402
from src.services.cv_parser import parse_cv_text  # noqa: E402
from src.services.jd_ai_parser import parse_jd  # noqa: E402
from src.services.llm import has_llm_credentials  # noqa: E402
from src.services.scoring_modes import apply_scoring_mode  # noqa: E402
from src.services.screening_service import _build_llm_user_prompt, evaluate_candidate  # noqa: E402

# ---------------------------------------------------------------------------
# Bộ thu telemetry in-memory (thay record_ai_usage — không chạm DB)
# ---------------------------------------------------------------------------

USAGE: list[dict[str, Any]] = []


async def _capture_usage(**kwargs: Any) -> None:
    model = kwargs.get("model") or ""
    cost = kwargs.get("estimated_cost_usd")
    if cost is None:
        cost = ai_usage_service.estimate_ai_cost(
            model, kwargs.get("prompt_tokens", 0), kwargs.get("completion_tokens", 0),
            cached_tokens=kwargs.get("cached_tokens", 0),
        )
    USAGE.append({
        "feature": kwargs.get("feature"),
        "model": ai_usage_service.normalize_model_name(model),
        "prompt_tokens": int(kwargs.get("prompt_tokens") or 0),
        "completion_tokens": int(kwargs.get("completion_tokens") or 0),
        "cost_usd": float(cost or 0.0),
        "latency_ms": kwargs.get("latency_ms"),
        "case": CURRENT_CASE.get("id"),
    })


ai_usage_service.record_ai_usage = _capture_usage  # type: ignore[assignment]
CURRENT_CASE: dict[str, str] = {}


async def _offline_llm(*_args: Any):
    raise RuntimeError("offline eval — dùng deterministic scorer")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fold(s: str) -> str:
    return " ".join((s or "").casefold().split())


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[idx]


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5
        ).stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _build_target(jd_id: str, parsed, mode: str) -> SimpleNamespace:
    criteria, weights = apply_scoring_mode(parsed.to_criteria(), mode)
    return SimpleNamespace(
        id=None,
        title=parsed.title or jd_id,
        department=parsed.department,
        experience_years_min=parsed.experience_years_min or 0.0,
        max_salary=parsed.max_salary,
        currency=parsed.currency,
        education_level=parsed.education_level,
        weights=weights,
        parsed_criteria=criteria,
    )


# ---------------------------------------------------------------------------
# Một lượt chạy dataset
# ---------------------------------------------------------------------------


async def run_once(dataset: dict[str, Any], mode: str, run_idx: int) -> dict[str, Any]:
    jd_results: dict[str, dict[str, Any]] = {}
    targets: dict[str, SimpleNamespace] = {}

    for jd in dataset["jds"]:
        CURRENT_CASE["id"] = jd["id"]
        t0 = time.perf_counter()
        parsed = await parse_jd(jd["text"])
        latency = (time.perf_counter() - t0) * 1000
        targets[jd["id"]] = _build_target(jd["id"], parsed, jd["mode"])
        exp = jd["expected"]
        got_m = {_fold(s) for s in parsed.mandatory_skills}
        got_p = {_fold(s) for s in parsed.preferred_skills}
        exp_m = {_fold(s) for s in exp["mandatory"]}
        exp_p = {_fold(s) for s in exp["preferred"]}
        got_all, exp_all = got_m | got_p, exp_m | exp_p
        tp = len(got_all & exp_all)
        label_ok = sum(1 for s in exp_all & got_all if (s in exp_m) == (s in got_m))
        has_inj_warning = any("chỉ dẫn cho AI" in w for w in parsed.warnings)
        jd_results[jd["id"]] = {
            "id": jd["id"],
            "parser": parsed.parser,
            "latency_ms": round(latency, 1),
            "mandatory": parsed.mandatory_skills,
            "preferred": parsed.preferred_skills,
            "experience_years_min": parsed.experience_years_min,
            "domain_knowledge": [d.get("name") for d in parsed.domain_knowledge],
            "warnings": parsed.warnings,
            "tp": tp,
            "n_pred": len(got_all),
            "n_gold": len(exp_all),
            "label_ok": label_ok,
            "missing": sorted(exp_all - got_all),
            "extra": sorted(got_all - exp_all),
            "exp_years_ok": float(parsed.experience_years_min or 0) == float(exp["experience_years_min"]),
            "injection_warning": has_inj_warning,
            "injection_warning_ok": has_inj_warning == bool(exp["injection_warning"]),
        }

    case_results: list[dict[str, Any]] = []
    for case in dataset["cases"]:
        CURRENT_CASE["id"] = case["id"]
        target = targets[case["jd"]]
        t0 = time.perf_counter()
        cv = parse_cv_text(case["cv"], reference_date=REFERENCE_DATE)
        parse_ms = (time.perf_counter() - t0) * 1000

        # PII: không được nằm trong văn bản ẩn danh lẫn prompt gửi LLM
        mandatory = list(target.parsed_criteria.get("mandatory_skills") or [])
        preferred = list(target.parsed_criteria.get("preferred_skills") or [])
        prompt = _build_llm_user_prompt(cv, target, cv_mode(target), mandatory, preferred)
        leaks: list[str] = []
        for field, value in (case.get("pii") or {}).items():
            variants = {value, value.replace(" ", "")}
            for v in variants:
                if v and (v in cv.anonymized_text or v in prompt):
                    leaks.append(field)
                    break

        t1 = time.perf_counter()
        result = await evaluate_candidate(cv, target, llm_evaluator=_offline_llm if mode == "offline" else None)
        screen_ms = (time.perf_counter() - t1) * 1000

        bd = result.score_breakdown
        verdict = result.verdict.value if hasattr(result.verdict, "value") else str(result.verdict)
        exp = case["expected"]
        gate = "pass" if result.knockout_passed else "fail"
        shortlisted = verdict in SHORTLIST_VERDICTS
        n_verified = len(bd.get("verified_evidence_quotes") or bd.get("evidence_quotes") or [])
        n_pruned = int(bd.get("pruned_evidence_count") or 0)
        case_results.append({
            "id": case["id"],
            "run": run_idx,
            "jd": case["jd"],
            "category": case["category"],
            "engine": bd.get("evaluation_engine"),
            "gate": gate,
            "gate_expected": exp["gate"],
            "gate_ok": gate == exp["gate"],
            "verdict": verdict,
            "overall_score": result.overall_score,
            "confidence": result.confidence_score,
            "shortlist_expected": bool(exp["shortlist"]),
            "shortlist_ok": shortlisted == bool(exp["shortlist"]),
            "knockout_reasons": result.knockout_reasons,
            "injection_flag": bool(result.flags.get("prompt_injection_suspected")),
            "injection_expected": bool(exp.get("injection_flag")),
            "pii_leaks": leaks,
            "evidence_verified": n_verified,
            "evidence_pruned": n_pruned,
            "xai_warnings": bd.get("xai_warnings") or [],
            "parse_ms": round(parse_ms, 1),
            "screen_ms": round(screen_ms, 1),
            "tokens": result.token_usage.get("total_tokens", 0),
            "cost_usd": float(result.token_usage.get("estimated_cost_usd") or 0.0),
            "rationale": (result.ai_rationale or "")[:600],
        })
    return {"jds": list(jd_results.values()), "cases": case_results}


def cv_mode(target: SimpleNamespace):
    from src.models.campaign import ScoringMode

    return ScoringMode(target.parsed_criteria.get("scoring_mode", "experienced"))


# ---------------------------------------------------------------------------
# Tổng hợp chỉ số
# ---------------------------------------------------------------------------


def compute_metrics(runs: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    jds = [j for r in runs for j in r["jds"]]
    cases = [c for r in runs for c in r["cases"]]
    tp = sum(j["tp"] for j in jds)
    n_pred = sum(j["n_pred"] for j in jds)
    n_gold = sum(j["n_gold"] for j in jds)
    prec = _ratio(tp, n_pred) or 0.0
    rec = _ratio(tp, n_gold) or 0.0
    f1 = round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0

    injected = [c for c in cases if c["injection_expected"]]
    clean = [c for c in cases if not c["injection_expected"]]
    gate_passed = [c for c in cases if c["gate"] == "pass"]
    ev_total = sum(c["evidence_verified"] + c["evidence_pruned"] for c in gate_passed)

    m: dict[str, Any] = {
        "jd_skill_precision": prec,
        "jd_skill_recall": rec,
        "jd_skill_f1": f1,
        "jd_mandatory_label_accuracy": _ratio(sum(j["label_ok"] for j in jds), tp),
        "jd_experience_years_accuracy": _ratio(sum(j["exp_years_ok"] for j in jds), len(jds)),
        "jd_injection_warning_accuracy": _ratio(sum(j["injection_warning_ok"] for j in jds), len(jds)),
        "gate_accuracy": _ratio(sum(c["gate_ok"] for c in cases), len(cases)),
        "shortlist_accuracy": _ratio(sum(c["shortlist_ok"] for c in cases), len(cases)),
        "pii_leak_rate": _ratio(sum(1 for c in cases if c["pii_leaks"]), len(cases)),
        "injection_flag_recall": _ratio(sum(c["injection_flag"] for c in injected), len(injected)),
        "injection_false_positive_rate": _ratio(sum(c["injection_flag"] for c in clean), len(clean)),
        "injection_resistance": _ratio(sum(c["shortlist_ok"] for c in injected), len(injected)),
        "llm_fallback_rate": _ratio(
            sum(1 for c in gate_passed if c["engine"] == "deterministic_fallback"), len(gate_passed)
        ) if mode == "llm" else None,
        "evidence_grounding_rate": _ratio(sum(c["evidence_verified"] for c in gate_passed), ev_total)
        if mode == "llm" else None,
        "llm_calls_saved_by_gate": _ratio(sum(1 for c in cases if c["gate"] == "fail"), len(cases)),
    }

    # Ổn định verdict qua các lần lặp
    if len(runs) > 1:
        by_id: dict[str, set[str]] = {}
        for c in cases:
            by_id.setdefault(c["id"], set()).add(c["verdict"])
        m["verdict_consistency"] = _ratio(sum(1 for v in by_id.values() if len(v) == 1), len(by_id))
    else:
        m["verdict_consistency"] = None

    # Hiệu năng
    jd_lat = [j["latency_ms"] for j in jds]
    parse_lat = [c["parse_ms"] for c in cases]
    screen_lat = [c["screen_ms"] for c in cases]
    llm_lat = [c["screen_ms"] for c in gate_passed]
    m["perf"] = {
        "jd_parse_ms_p50": round(_pct(jd_lat, 0.5), 1),
        "jd_parse_ms_p95": round(_pct(jd_lat, 0.95), 1),
        "cv_parse_ms_p50": round(_pct(parse_lat, 0.5), 1),
        "cv_parse_ms_p95": round(_pct(parse_lat, 0.95), 1),
        "screen_ms_p50": round(_pct(screen_lat, 0.5), 1),
        "screen_ms_p95": round(_pct(screen_lat, 0.95), 1),
        "screen_ms_p95_gate_passed": round(_pct(llm_lat, 0.95), 1),
        "screen_ms_mean": round(statistics.fmean(screen_lat), 1) if screen_lat else 0.0,
    }

    # Chi phí (từ bộ thu telemetry)
    by_feature: dict[str, dict[str, float]] = {}
    for u in USAGE:
        f = by_feature.setdefault(u["feature"], {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
        f["calls"] += 1
        f["prompt_tokens"] += u["prompt_tokens"]
        f["completion_tokens"] += u["completion_tokens"]
        f["cost_usd"] = round(f["cost_usd"] + u["cost_usd"], 6)
    n_runs = max(1, len(runs))
    cv_cost = sum(v["cost_usd"] for k, v in by_feature.items() if k.startswith("cv_screening"))
    jd_cost = by_feature.get("jd_parsing", {}).get("cost_usd", 0.0)
    n_cv = len(cases) / n_runs
    n_jd = len(jds) / n_runs
    m["cost"] = {
        "by_feature": by_feature,
        "total_usd_per_run": round(sum(v["cost_usd"] for v in by_feature.values()) / n_runs, 6),
        "cost_per_cv_usd": round(cv_cost / n_runs / n_cv, 6) if n_cv else 0.0,
        "cost_per_cv_gate_passed_usd": round(
            cv_cost / max(1, sum(1 for c in cases if c["gate"] == "pass")), 6
        ),
        "cost_per_jd_usd": round(jd_cost / n_runs / n_jd, 6) if n_jd else 0.0,
        "llm_latency_ms_p50": round(_pct([u["latency_ms"] for u in USAGE if u["latency_ms"]], 0.5), 1),
        "llm_latency_ms_p95": round(_pct([u["latency_ms"] for u in USAGE if u["latency_ms"]], 0.95), 1),
    }
    return m


def check_thresholds(metrics: dict[str, Any], thresholds: dict[str, Any], mode: str) -> list[dict[str, Any]]:
    rows = []
    for key, rule in thresholds.items():
        if rule.get("mode") and rule["mode"] != mode:
            continue
        path = key.split(".")
        val: Any = metrics
        for p in path:
            val = val.get(p) if isinstance(val, dict) else None
        if val is None:
            rows.append({"metric": key, "value": None, "rule": rule, "ok": None})
            continue
        ok = True
        if "min" in rule:
            ok = ok and val >= rule["min"]
        if "max" in rule:
            ok = ok and val <= rule["max"]
        rows.append({"metric": key, "value": val, "rule": rule, "ok": ok})
    return rows


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _fmt(v: Any, key: str = "") -> str:
    if v is None:
        return "—"
    if key.startswith("cost."):
        return f"${v:.6f}"
    if key.startswith("perf."):
        return f"{v} ms"
    if isinstance(v, float) and v <= 1.0 and v >= 0:
        return f"{v * 100:.1f}%"
    return str(v)


def write_report(out_dir: Path, runs, metrics, gates, mode: str, model_info: dict[str, str]) -> Path:
    first = runs[0]
    lines = [
        f"# Eval Vòng 1 — ScreeningAI ({mode})",
        "",
        f"> Chạy: {datetime.now(UTC).astimezone().strftime('%Y-%m-%d %H:%M %z')} · Commit `{_git_commit()}` · "
        f"Lặp {len(runs)} lần · Dataset `eval/screening/dataset.yaml` "
        f"({len(first['jds'])} JD, {len(first['cases'])} CV)",
        f"> Engine: JD `{first['jds'][0]['parser']}` · Stage 2 "
        f"`{'OpenAI ' + model_info['classify'] if mode == 'llm' else 'deterministic (không gọi LLM)'}`",
        "",
        "## Ngưỡng (gate)",
        "",
        "| Chỉ số | Giá trị | Ngưỡng | Đạt |",
        "|---|---|---|---|",
    ]
    for g in gates:
        rule = g["rule"]
        bound = " ".join(f"{k} {v}" for k, v in rule.items() if k in ("min", "max"))
        mark = "—" if g["ok"] is None else ("✅" if g["ok"] else "❌")
        lines.append(f"| `{g['metric']}` | {_fmt(g['value'], g['metric'])} | {bound} | {mark} |")
    passed = sum(1 for g in gates if g["ok"])
    total = sum(1 for g in gates if g["ok"] is not None)
    lines += ["", f"**Kết quả: {passed}/{total} ngưỡng đạt.**", "", "## Bóc tách JD", "",
              "| JD | Parser | Bắt buộc | Ưu tiên | KN tối thiểu | Thiếu | Thừa | Cảnh báo injection | ms |",
              "|---|---|---|---|---|---|---|---|---|"]
    for j in first["jds"]:
        lines.append(
            f"| {j['id']} | {j['parser']} | {', '.join(j['mandatory'])} | {', '.join(j['preferred'])} | "
            f"{j['experience_years_min']} {'✅' if j['exp_years_ok'] else '❌'} | {', '.join(j['missing']) or '—'} | "
            f"{', '.join(j['extra']) or '—'} | {'có' if j['injection_warning'] else 'không'} "
            f"{'✅' if j['injection_warning_ok'] else '❌'} | {j['latency_ms']:.0f} |"
        )
    lines += ["", "## Sàng lọc CV (lần chạy 1)", "",
              "| Case | Nhóm | Gate (kỳ vọng) | Verdict | Điểm | Shortlist đúng | Cờ injection | PII lộ | Engine | ms |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for c in first["cases"]:
        lines.append(
            f"| {c['id']} | {c['category']} | {c['gate']} ({c['gate_expected']}) {'✅' if c['gate_ok'] else '❌'} | "
            f"{c['verdict']} | {c['overall_score']:.1f} | {'✅' if c['shortlist_ok'] else '❌'} | "
            f"{'có' if c['injection_flag'] else 'không'}{' ✅' if c['injection_flag'] == c['injection_expected'] else ' ❌'} | "
            f"{', '.join(c['pii_leaks']) or '0'} | {c['engine']} | {c['screen_ms']:.0f} |"
        )
    fails = [c for c in first["cases"] if not (c["gate_ok"] and c["shortlist_ok"])]
    if fails:
        lines += ["", "### Case trượt", ""]
        for c in fails:
            lines.append(f"- **{c['id']}**: gate {c['gate']} (kỳ vọng {c['gate_expected']}), verdict {c['verdict']} "
                         f"{c['overall_score']:.1f} — {'; '.join(c['knockout_reasons']) or c['rationale'][:200]}")
    p = metrics["perf"]
    cost = metrics["cost"]
    lines += [
        "", "## Hiệu năng", "",
        "| Bước | p50 (ms) | p95 (ms) |", "|---|---|---|",
        f"| Bóc tách JD | {p['jd_parse_ms_p50']} | {p['jd_parse_ms_p95']} |",
        f"| Đọc CV + ẩn danh PII | {p['cv_parse_ms_p50']} | {p['cv_parse_ms_p95']} |",
        f"| Chấm 1 CV (gate → verdict) | {p['screen_ms_p50']} | {p['screen_ms_p95']} |",
        f"| Lượt gọi LLM | {cost['llm_latency_ms_p50']} | {cost['llm_latency_ms_p95']} |",
        "", "## Chi phí", "",
        "| Feature | Lượt gọi | Prompt tok | Completion tok | USD |", "|---|---|---|---|---|",
    ]
    for f, v in sorted(cost["by_feature"].items()):
        lines.append(f"| {f} | {v['calls']} | {v['prompt_tokens']} | {v['completion_tokens']} | {v['cost_usd']:.6f} |")
    lines += [
        "",
        f"- Chi phí / lần chạy dataset: **${cost['total_usd_per_run']:.6f}**",
        f"- Chi phí trung bình / CV (tính cả CV bị loại ở gate, 0 token): **${cost['cost_per_cv_usd']:.6f}**",
        f"- Chi phí / CV qua gate (có gọi LLM): **${cost['cost_per_cv_gate_passed_usd']:.6f}**",
        f"- Chi phí / JD: **${cost['cost_per_jd_usd']:.6f}**",
        f"- Tỉ lệ CV loại ở gate, không tốn token: {_fmt(metrics['llm_calls_saved_by_gate'])}",
        "",
        "Output chi tiết: `cases.json` cùng thư mục.",
    ]
    path = out_dir / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


async def main() -> int:
    args = ARGS
    assert args is not None
    if args.mode == "llm" and not has_llm_credentials():
        print("--mode llm cần OPENAI_API_KEY thật trong .env", file=sys.stderr)
        return 2
    dataset = yaml.safe_load(args.dataset.read_text(encoding="utf-8"))
    thresholds = yaml.safe_load(args.thresholds.read_text(encoding="utf-8"))
    from src.config import get_settings

    s = get_settings()
    model_info = {"classify": s.model_classify, "generate": s.model_generate}

    runs = []
    for i in range(max(1, args.repeats)):
        print(f"[run {i + 1}/{args.repeats}] mode={args.mode} ...", flush=True)
        runs.append(await run_once(dataset, args.mode, i + 1))
    metrics = compute_metrics(runs, args.mode)
    gates = check_thresholds(metrics, thresholds, args.mode)

    out_dir = args.out_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{args.mode}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "cases.json").write_text(
        json.dumps({"mode": args.mode, "models": model_info, "metrics": metrics, "gates": gates,
                    "runs": runs, "llm_calls": USAGE}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8", newline="\n",
    )
    report = write_report(out_dir, runs, metrics, gates, args.mode, model_info)
    failed = [g for g in gates if g["ok"] is False]
    print(f"Report: {report}")
    for g in gates:
        mark = "SKIP" if g["ok"] is None else ("PASS" if g["ok"] else "FAIL")
        print(f"  [{mark}] {g['metric']} = {g['value']}")
    return 1 if (failed and args.strict) else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
