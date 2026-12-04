import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_judge_script_imports_from_repo_root():
    # Chạy đúng như docstring hướng dẫn: `python eval/judge.py` từ repo root.
    proc = subprocess.run(
        [sys.executable, "eval/judge.py"], cwd=ROOT, capture_output=True, text=True
    )
    assert "ModuleNotFoundError" not in proc.stderr
    assert proc.returncode == 2  # thiếu argument -> in Usage


def test_screening_eval_offline_meets_thresholds(tmp_path):
    """Regression gate Vòng 1: eval offline (không LLM, không DB) phải đạt mọi ngưỡng trong thresholds.yaml."""
    proc = subprocess.run(
        [sys.executable, "eval/screening/run_screening_eval.py", "--mode", "offline", "--strict",
         "--out-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"},
        timeout=300,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert "[FAIL]" not in proc.stdout
