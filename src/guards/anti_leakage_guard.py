"""Physical and programmatic Anti-Leakage Guard (Inviolability Rule 1)."""

from __future__ import annotations

import fnmatch
import re
import shutil
from pathlib import Path
from typing import Sequence


class LeakageViolationError(RuntimeError):
    """Raised immediately when an agent workspace violates anti-leakage isolation."""


FORBIDDEN_PATH_TOKENS: tuple[str, ...] = (
    "eval_hidden",
    "rubric",
    "answer_key",
    "ground_truth",
    "hidden_tests",
    "grader_verdict",
    "grader_output",
    "judge_verdict",
    "judge_score",
)

FORBIDDEN_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bground[_\s-]?truth\s*[:=]", re.IGNORECASE),
    re.compile(r"\bgrader[_\s-]?verdict\b", re.IGNORECASE),
    re.compile(r"\bhidden[_\s-]?rubric\b", re.IGNORECASE),
    re.compile(r"\banswer[_\s-]?key\s*[:=]", re.IGNORECASE),
    re.compile(r'"eval_score"\s*:\s*[0-9]', re.IGNORECASE),
    re.compile(r'"rubric_criteria"\s*:', re.IGNORECASE),
)

_MAX_SCAN_BYTES = 2 * 1024 * 1024  # 2 MiB per text file cap for fast pre-flight checks


def _iter_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*") if p.is_file())


def assert_no_forbidden_paths(
    root: Path,
    extra_leak_globs: Sequence[str] = (),
) -> None:
    """Abort if any directory or file under `root` matches forbidden evaluation paths."""
    root = Path(root)
    if not root.exists():
        return
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        rel_lower = rel.lower()
        for tok in FORBIDDEN_PATH_TOKENS:
            if tok in rel_lower:
                raise LeakageViolationError(
                    f"Forbidden path token {tok!r} detected in agent workspace: {rel}"
                )
        for glob in extra_leak_globs:
            if fnmatch.fnmatch(rel, glob) or fnmatch.fnmatch(path.name, glob):
                raise LeakageViolationError(
                    f"Path {rel!r} matched leak glob {glob!r} in agent workspace"
                )


def assert_no_forbidden_content(root: Path) -> None:
    """Scan text files in `root` for leaked grader/rubric/ground-truth markers."""
    for file_path in _iter_files(Path(root)):
        try:
            if file_path.stat().st_size > _MAX_SCAN_BYTES:
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pat in FORBIDDEN_TEXT_PATTERNS:
            m = pat.search(text)
            if m:
                rel = file_path.relative_to(root).as_posix()
                raise LeakageViolationError(
                    f"Forbidden leakage marker {m.group(0)!r} found inside {rel}"
                )


def assert_delta_isolation(root: Path) -> None:
    """Enforce physical absence of candidate deliverables in Stage-1 Δ(q_t, S_t)."""
    root = Path(root)
    for forbidden_dir in (root / "candidates", root / "context" / "candidates"):
        if forbidden_dir.exists():
            raise LeakageViolationError(
                f"Stage-1 Δ(q_t, S_t) workspace must NOT contain candidates/: {forbidden_dir}"
            )
    # Also forbid any file explicitly named candidate*.md in Stage 1
    for path in _iter_files(root):
        rel = path.relative_to(root).as_posix().lower()
        if "candidates/" in rel or path.name.lower().startswith("candidate_"):
            raise LeakageViolationError(
                f"Candidate artifact leaked into Stage-1 Δ workspace: {rel}"
            )
    assert_no_forbidden_paths(root)
    assert_no_forbidden_content(root)


def assert_session_clean(
    root: Path,
    stage: str,
    extra_leak_globs: Sequence[str] = (),
) -> None:
    """Pre-flight guard run before EVERY LLM session."""
    if stage == "delta":
        assert_delta_isolation(root)
        if extra_leak_globs:
            assert_no_forbidden_paths(root, extra_leak_globs=extra_leak_globs)
        return
    assert_no_forbidden_paths(root, extra_leak_globs=extra_leak_globs)
    assert_no_forbidden_content(root)


def build_isolated_delta_workspace(
    task_md: Path,
    source_dir: Path | None,
    out_dir: Path,
    extra_leak_globs: Sequence[str] = (),
) -> Path:
    """Create a physically isolated context_dir for Stage-1 Δ(q_t, S_t).

    Matches upstream `Proposer.call(mission, context_dir, ...)` convention:
    `out_dir` holds `task.md` and `source/` directly (mounted by Proposer as
    `tmp/context/task.md` and `tmp/context/source/`). Never mounts `candidates/`
    or evaluation directories.
    """
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    task_md = Path(task_md)
    if not task_md.is_file():
        raise FileNotFoundError(f"Missing task.md for Stage-1 Δ workspace: {task_md}")
    shutil.copy2(task_md, out_dir / "task.md")

    if source_dir is not None and Path(source_dir).is_dir():
        shutil.copytree(Path(source_dir), out_dir / "source")
    else:
        (out_dir / "source").mkdir(parents=True, exist_ok=True)

    assert_session_clean(out_dir, stage="delta", extra_leak_globs=extra_leak_globs)
    return out_dir
