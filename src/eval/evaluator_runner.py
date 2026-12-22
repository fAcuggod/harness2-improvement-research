"""Isolated offline evaluator runner (STRICTLY NEVER EXPOSED TO AGENT WORKSPACES)."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BENCH_ROOT = PROJECT_ROOT / "benchmarks" / "mvp"
DEFAULT_EVAL_HIDDEN_ROOT = PROJECT_ROOT / "eval_hidden"


@dataclass(frozen=True)
class EvalResult:
    task_id: str
    split: str
    stratum: str
    score: float
    hard_contract_passed: bool
    passed_checks: int
    total_checks: int
    overconstrained_triggered: bool = False
    hallucination_flags: int = 0
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_benchmark_manifest(bench_root: Path = DEFAULT_BENCH_ROOT) -> dict[str, Any]:
    manifest_path = Path(bench_root) / "manifest.json"
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def extract_code_block(text: str, lang: str = "python") -> str:
    """Extract the best fenced code block (or raw code) from a candidate deliverable."""
    if not text:
        return ""
    pattern = re.compile(rf"```(?:{re.escape(lang)}|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
    matches = pattern.findall(text)
    if matches:
        # Prefer the longest fenced block (usually the full module implementation)
        return max(matches, key=len).strip()
    generic = re.findall(r"```\s*\n(.*?)```", text, re.DOTALL)
    if generic:
        return max(generic, key=len).strip()
    return text.strip()


def extract_json_deliverable(text: str) -> Any | None:
    """Extract a JSON object/array from a candidate deliverable."""
    if not text:
        return None
    fenced = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    for block in reversed(fenced):
        try:
            return json.loads(block.strip())
        except json.JSONDecodeError:
            continue
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    first_obj = stripped.find("{")
    last_obj = stripped.rfind("}")
    if first_obj != -1 and last_obj > first_obj:
        try:
            return json.loads(stripped[first_obj : last_obj + 1])
        except json.JSONDecodeError:
            pass
    return None


def run_sandboxed_python_tests(
    *,
    module_filename: str,
    candidate_code: str,
    test_harness_code: str,
    extra_files: dict[str, str] | None = None,
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Run candidate Python module against hidden test harness in an isolated subprocess.

    Strips environment secrets (e.g. GEMINI_API_KEY) and isolates working directory to a
    fresh TemporaryDirectory outside the project tree.
    """
    if not candidate_code.strip():
        return {
            "compiled": False,
            "error": "empty_code",
            "results": [],
        }

    with tempfile.TemporaryDirectory(prefix="h2_eval_") as tmp:
        tmp_dir = Path(tmp)
        if extra_files:
            for rel, content in extra_files.items():
                p = tmp_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
        mod_path = tmp_dir / module_filename
        mod_path.parent.mkdir(parents=True, exist_ok=True)
        mod_path.write_text(candidate_code, encoding="utf-8")
        runner_path = tmp_dir / "_hidden_runner.py"
        prelude = "import os as _os, sys as _sys\n_sys.path.insert(0, _os.getcwd())\n"
        runner_path.write_text(prelude + test_harness_code, encoding="utf-8")

        safe_env = {
            "PATH": "/usr/bin:/bin:/usr/local/bin",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(runner_path)],
                cwd=tmp_dir,
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            return {
                "compiled": False,
                "error": "timeout",
                "results": [],
            }

        stdout = proc.stdout.strip()
        # Parse last JSON line emitted by the hidden runner
        for line in reversed(stdout.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    return json.loads(line)
                except json.JSONDecodeError:
                    continue
        return {
            "compiled": False,
            "error": f"runner_failed rc={proc.returncode}: {(proc.stderr or stdout)[-300:]}",
            "results": [],
        }


def evaluate_deliverable(
    *,
    task_id: str,
    split: str,
    deliverable_text: str,
    eval_hidden_root: Path = DEFAULT_EVAL_HIDDEN_ROOT,
    timeout_s: float = 8.0,
) -> EvalResult:
    """Load `eval_hidden/<split>/<task_id>/evaluator.py` and compute deterministic 0..100 score."""
    eval_path = Path(eval_hidden_root) / split / task_id / "evaluator.py"
    if not eval_path.is_file():
        raise FileNotFoundError(f"Hidden evaluator not found: {eval_path}")

    spec = importlib.util.spec_from_file_location(
        f"h2_hidden_eval_{split}_{task_id}", str(eval_path)
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load evaluator module: {eval_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    raw = mod.evaluate(deliverable_text, timeout_s=timeout_s)
    score = max(0.0, min(100.0, float(raw["score"])))
    return EvalResult(
        task_id=task_id,
        split=split,
        stratum=str(raw["stratum"]),
        score=round(score, 4),
        hard_contract_passed=bool(raw["hard_contract_passed"]),
        passed_checks=int(raw["passed_checks"]),
        total_checks=int(raw["total_checks"]),
        overconstrained_triggered=bool(raw.get("overconstrained_triggered", False)),
        hallucination_flags=int(raw.get("hallucination_flags", 0)),
        details=raw.get("details"),
    )
