"""Deterministic (0 LLM tokens) harness diff metrics & probe diagnostics for P_v2.

ANTI-LEAKAGE INVARIANT:
Never imports `evaluator_runner`, never reads `eval_hidden/` or `manifest.json`, never inspects `task_id`.
"""

from __future__ import annotations

import difflib
from typing import Any, Mapping

from ..selector.static_delivery_gate import detect_deliverable_kind, evaluate_candidate_static
from .extract_shared_constraints import _match_prohibitive_tags


def _added_lines_for_prohibitive_scan(base_text: str, cand_text: str) -> list[str]:
    diff = difflib.unified_diff(
        base_text.splitlines(),
        cand_text.splitlines(),
        lineterm="",
        n=0,
    )
    added: list[str] = []
    for raw in diff:
        if raw.startswith("+++") or not raw.startswith("+"):
            continue
        content = raw[1:].strip()
        if content:
            added.append(content)
    return added


def compute_harness_diff_metrics(
    base_harness: Mapping[str, str],
    candidate_harness: Mapping[str, str],
) -> dict[str, Any]:
    """Compute structural diff metrics & prohibitive-pattern hits for ΔH = H_cand - H_base."""
    all_keys = sorted(set(base_harness.keys()) | set(candidate_harness.keys()))
    modified_keys: list[str] = []
    delta_bytes_total = 0
    abs_delta_bytes_total = 0
    per_file_expansion_ratio: dict[str, float] = {}
    prohibitive_hits: list[dict[str, Any]] = []

    for key in all_keys:
        base_txt = base_harness.get(key, "")
        cand_txt = candidate_harness.get(key, "")
        base_chars = len(base_txt)
        cand_chars = len(cand_txt)
        ratio = round(cand_chars / max(1, base_chars), 4)
        per_file_expansion_ratio[key] = ratio

        base_bytes = len(base_txt.encode("utf-8"))
        cand_bytes = len(cand_txt.encode("utf-8"))
        delta_b = cand_bytes - base_bytes
        delta_bytes_total += delta_b
        abs_delta_bytes_total += abs(delta_b)

        if cand_txt.strip() != base_txt.strip():
            modified_keys.append(key)
            for line in _added_lines_for_prohibitive_scan(base_txt, cand_txt):
                tags = _match_prohibitive_tags(line)
                if tags:
                    prohibitive_hits.append(
                        {
                            "file": key,
                            "tags": tags,
                            "line": line[:200],
                        }
                    )

    max_ratio = max(per_file_expansion_ratio.values(), default=1.0)
    return {
        "files_modified": len(modified_keys),
        "modified_keys": modified_keys,
        "delta_bytes_total": delta_bytes_total,
        "abs_delta_bytes_total": abs_delta_bytes_total,
        "per_file_expansion_ratio": per_file_expansion_ratio,
        "max_component_expansion_ratio": max_ratio,
        "prohibitive_hits": prohibitive_hits,
        "prohibitive_hits_count": len(prohibitive_hits),
    }


def build_probe_diagnostics(
    base_harness: Mapping[str, str],
    base_deliverables: Mapping[str, str],
    probe_harnesses: Mapping[str, Mapping[str, str]],
    probe_deliverables: Mapping[str, str],
    task_md: str,
) -> dict[str, Any]:
    """Build zero-token `probe_diagnostics.json` combining G_hard, F_static, and diff metrics."""
    kind = detect_deliverable_kind(task_md)
    base_static: dict[str, Any] = {}
    base_undef_union: set[str] = set()

    for blbl in sorted(base_deliverables):
        ev = evaluate_candidate_static(base_deliverables[blbl], task_md)
        base_static[blbl] = {
            "g_hard": ev["g_hard"],
            "g_hard_reasons": ev["g_hard_reasons"],
            "f_static": ev["f_static"],
        }
        if ev["g_hard"]:
            base_undef_union.update(ev["f_static"].get("undefined_names", []))

    probes_diag: dict[str, Any] = {}
    blocked_probes: list[str] = []
    for plbl in sorted(set(probe_harnesses.keys()) | set(probe_deliverables.keys())):
        p_txt = probe_deliverables.get(plbl, "")
        p_h = probe_harnesses.get(plbl, base_harness)
        ev = evaluate_candidate_static(p_txt, task_md)
        diff_m = compute_harness_diff_metrics(base_harness, p_h)
        p_undef = set(ev["f_static"].get("undefined_names", []))
        new_undef = sorted(p_undef - base_undef_union)
        block_reasons: list[str] = []
        if not ev["g_hard"]:
            block_reasons.extend(ev["g_hard_reasons"])
        if new_undef:
            block_reasons.append(f"new_undefined_names:{','.join(new_undef)}")
        inherit_blocked = bool(block_reasons)
        if inherit_blocked:
            blocked_probes.append(plbl)

        probes_diag[plbl] = {
            "g_hard": ev["g_hard"],
            "g_hard_reasons": ev["g_hard_reasons"],
            "new_undefined_names": new_undef,
            "inherit_blocked": inherit_blocked,
            "block_reasons": block_reasons,
            "f_static": ev["f_static"],
            "diff_metrics": diff_m,
        }

    return {
        "schema_version": "probe-diag-v1",
        "deliverable_kind": kind,
        "base_deliverables": base_static,
        "blocked_probes": blocked_probes,
        "probes": probes_diag,
    }
