"""Budgeted Level-1 Proposal & Composition (P_budget) for V3 Green-Zone Learning.

ANTI-LEAKAGE INVARIANT:
Never imports `evaluator_runner`, never reads `eval_hidden/` or `manifest.json`,
never inspects `task_id` prefixes.
"""

from __future__ import annotations

import math
import re
from typing import Any, Mapping

from ..eval.harness_runtime import DEFAULT_BASE_HARNESS, canonicalize_harness_key
from .harness_diff_metrics import compute_harness_diff_metrics

PROMPT_PROPOSE_BUDGETED = """\
You are proposing a surgical, high-leverage harness improvement (8 editable files C1..C8) for one task.
Inspect `context/task.md`, `context/source/`, the base harness in `context/base_harness/`, the base rollouts in `context/base_rollouts/`, and any prior durable lessons in `context/library/`.
Dimension: {dim} ({dim_desc}).
Identify concrete failure modes or missed requirements visible in the base rollouts against `context/task.md` / `context/source/`.

STRICT DIFF-BUDGET & QUALITY RULES:
1. Modify ONLY 1 to 2 harness files (`files_modified` in {{1, 2}}). Choose the highest-leverage component(s).
2. Keep every modified file concise: <= 2.2x its base character length (about 210-250 characters total per file, strictly below the 2.5x Level-2 admission ceiling). Write crisp, high-signal positive guidance rather than long checklists.
3. Focus on positive, generalizable engineering or verification guidance grounded in observable base-rollout gaps. Avoid ungrounded prohibitive phrasing (e.g., "do not fix", "never modify", "must not", "keep unchanged").
4. Whenever improvement opportunities exist in the base rollouts, emit a non-empty budgeted edit (do NOT return empty `{{"edits": {{}}}}` when concrete gaps can be fixed).

Output ONLY a single JSON object inside ```json ... ``` with keys:
{{"edits": {{"<exact C1..C8 bare filename>": "<full updated markdown content>"}}, "notes": "<brief justification>"}}
Valid `"edits"` keys are ONLY these exact bare filenames (no directory prefix): `C1_role.md`, `C2_plan.md`, `C3_decomposition.md`, `C4_source_reading.md`, `C5_coding_contract.md`, `C6_analysis_breadth.md`, `C7_edge_cases.md`, `C8_verification.md`.
"""

PROMPT_COMPOSE_BUDGETED = """\
You are Composer {slot} of {k} for one task.
Inspect `context/task.md`, `context/source/`, `context/base_harness/`, `context/base_rollouts/`, and the candidate probes in `context/probes/`.
Synthesize ONE surgical composed harness combining only edits backed by trajectory-level evidence against `context/task.md` / `context/source/`.

STRICT DIFF-BUDGET & QUALITY RULES:
1. Retain only edits from delivering, well-formed probes; omit any edit linked to a broken or incomplete probe.
2. Modify ONLY 1 to 2 harness files (`files_modified` in {{1, 2}}). Consolidate the highest-leverage positive guidance into those 1-2 files.
3. Keep every modified file concise: <= 2.2x its base character length (about 210-250 characters total per file, strictly below the 2.5x Level-2 admission ceiling).
4. Focus on positive, generalizable guidance and avoid ungrounded prohibitions ("do not fix", "never modify", "must not", "keep unchanged").
5. Whenever probe or base-rollout evidence shows room to improve delivery, accuracy, or verification, emit a non-empty budgeted edit (do NOT default to empty `{{"edits": {{}}}}` when improvements exist).

Output ONLY a single JSON object inside ```json ... ```:
{{"edits": {{"<exact C1..C8 bare filename>": "<full updated markdown content>"}}, "notes": "<one line per decision>"}}
Valid `"edits"` keys are ONLY these exact bare filenames (no directory prefix): `C1_role.md`, `C2_plan.md`, `C3_decomposition.md`, `C4_source_reading.md`, `C5_coding_contract.md`, `C6_analysis_breadth.md`, `C7_edge_cases.md`, `C8_verification.md`.
"""

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_BULLET_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def _line_signal_score(line: str, idx: int) -> tuple[int, int]:
    """Heuristic zero-token signal ranking for structured harness lines."""
    score = 0
    if _BULLET_LINE_RE.match(line):
        score += 4
    if re.search(r"`|[A-Z_]{2,}|\d+", line):
        score += 2
    if len(line) <= 120:
        score += 1
    return (score, -idx)


def _compact_to_budget(val: str, max_chars: int, base_val: str) -> str:
    """Cleanly compact/truncate a harness component on line/sentence boundaries <= max_chars."""
    text = val.strip()
    if len(text) <= max_chars:
        return text
    if max_chars < 40:
        return ""

    base_clean = base_val.strip()
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]

    # 1. Multi-line / bullet compaction preserving header + highest-signal structured lines
    if len(lines) >= 2 and len(lines[0]) <= max_chars:
        selected = {0}
        used = len(lines[0])
        ranked_rest = sorted(
            range(1, len(lines)),
            key=lambda i: _line_signal_score(lines[i], i),
            reverse=True,
        )
        for idx in ranked_rest:
            cand_len = used + 1 + len(lines[idx])
            if cand_len <= max_chars:
                selected.add(idx)
                used = cand_len
        if len(selected) >= 2 or len(lines[0]) >= 40:
            joined = "\n".join(lines[i] for i in sorted(selected)).strip()
            if 20 <= len(joined) <= max_chars and joined != base_clean:
                return joined

    # 2. Sentence-boundary compaction (handles dense single-paragraph or long first-line edits)
    flat = " ".join(lines)
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(flat) if s.strip()]
    if len(sentences) >= 2:
        kept_sents: list[str] = []
        used = 0
        for s in sentences:
            add_len = len(s) if not kept_sents else len(s) + 1
            if used + add_len <= max_chars:
                kept_sents.append(s)
                used += add_len
            else:
                break
        if kept_sents:
            joined = " ".join(kept_sents).strip()
            if 20 <= len(joined) <= max_chars and joined != base_clean:
                return joined

    # 3. Clause-boundary fallback (; or ,) then clean word boundary
    clauses = [c.strip() for c in re.split(r"\s*;\s*", flat) if c.strip()]
    if len(clauses) >= 2 and len(clauses[0]) <= max_chars:
        kept_clauses: list[str] = []
        used = 0
        for c in clauses:
            add_len = len(c) if not kept_clauses else len(c) + 2
            if used + add_len <= max_chars:
                kept_clauses.append(c)
                used += add_len
            else:
                break
        if kept_clauses:
            joined = "; ".join(kept_clauses).strip().rstrip(";,:") + "."
            if len(joined) > max_chars:
                joined = joined[:-1]
            if 20 <= len(joined) <= max_chars and joined != base_clean:
                return joined

    clipped = flat[:max_chars]
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    clipped = clipped.strip().rstrip(",;:-")
    if clipped and clipped[-1] not in ".!?" and len(clipped) + 1 <= max_chars:
        clipped += "."
    if len(clipped) < 20 or len(clipped) > max_chars or clipped == base_clean:
        return ""
    return clipped


def project_edits_to_budget(
    base_harness: Mapping[str, str],
    edits: Mapping[str, Any],
    *,
    max_files: int = 2,
    max_expansion_ratio: float = 2.40,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Deterministically project edits to (files_modified <= max_files, expansion <= max_expansion_ratio).

    Returns ``(projected_edits, budget_audit_dict)``.
    """
    base_map = dict(base_harness) if base_harness else dict(DEFAULT_BASE_HARNESS)
    raw_canon: dict[str, str] = {}
    invalid_keys: list[str] = []

    if isinstance(edits, Mapping):
        for raw_k, raw_v in edits.items():
            canon = canonicalize_harness_key(str(raw_k))
            if canon is None or canon not in base_map:
                invalid_keys.append(str(raw_k))
                continue
            if not isinstance(raw_v, str):
                continue
            val = raw_v.strip()
            base_val = base_map.get(canon, "").strip()
            if not val or val == base_val:
                continue
            raw_canon[canon] = val

    raw_merged = dict(base_map)
    raw_merged.update(raw_canon)
    raw_metrics = compute_harness_diff_metrics(base_map, raw_merged)

    kept: dict[str, str] = {}
    truncated_files: list[str] = []
    reverted_files: list[str] = []

    for key in sorted(raw_canon):
        val = raw_canon[key]
        base_txt = base_map.get(key, "")
        base_len = len(base_txt)
        max_chars = int(math.floor(max(1, base_len) * max_expansion_ratio + 1e-9))
        # Ensure rounded ratio in compute_harness_diff_metrics strictly <= max_expansion_ratio
        while max_chars > 0 and round(max_chars / max(1, base_len), 4) > max_expansion_ratio:
            max_chars -= 1

        if len(val) > max_chars:
            if max_chars < 40:
                reverted_files.append(key)
                continue
            compacted = _compact_to_budget(val, max_chars, base_txt)
            if not compacted or compacted.strip() == base_txt.strip():
                reverted_files.append(key)
                continue
            kept[key] = compacted
            truncated_files.append(key)
        else:
            kept[key] = val

    dropped_files: list[str] = []
    if len(kept) > max_files:
        truncated_set = set(truncated_files)
        ranked = sorted(
            kept.keys(),
            key=lambda k: (
                1 if k in truncated_set else 0,
                round(1.0 - (len(kept[k]) / max(1, len(raw_canon[k]))), 6),
                -abs(len(kept[k]) - len(base_map.get(k, "").strip())),
                k,
            ),
        )
        keep_set = set(ranked[:max_files])
        for k in sorted(kept.keys()):
            if k not in keep_set:
                dropped_files.append(k)
        kept = {k: kept[k] for k in sorted(keep_set)}
        truncated_files = [k for k in truncated_files if k in keep_set]

    proj_merged = dict(base_map)
    proj_merged.update(kept)
    proj_metrics = compute_harness_diff_metrics(base_map, proj_merged)

    if kept:
        assert 1 <= proj_metrics["files_modified"] <= max_files, (
            f"Projected files_modified={proj_metrics['files_modified']} outside [1, {max_files}]"
        )
        assert proj_metrics["max_component_expansion_ratio"] <= max_expansion_ratio, (
            f"Projected expansion {proj_metrics['max_component_expansion_ratio']} > {max_expansion_ratio}"
        )
        if max_expansion_ratio < 2.50:
            assert proj_metrics["max_component_expansion_ratio"] < 2.50

    audit = {
        "raw_files_modified": int(raw_metrics["files_modified"]),
        "projected_files_modified": int(proj_metrics["files_modified"]),
        "raw_max_expansion_ratio": float(raw_metrics["max_component_expansion_ratio"]),
        "projected_max_expansion_ratio": float(proj_metrics["max_component_expansion_ratio"]),
        "truncated_files": sorted(truncated_files),
        "dropped_files": sorted(dropped_files),
        "reverted_files": sorted(reverted_files),
        "invalid_keys": sorted(invalid_keys),
        "natural_compliance": (
            raw_metrics["files_modified"] <= max_files
            and raw_metrics["max_component_expansion_ratio"] <= max_expansion_ratio
            and not reverted_files
        ),
    }
    return kept, audit
