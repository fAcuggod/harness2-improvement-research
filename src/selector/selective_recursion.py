"""Zero-leakage Selective Level-1 Recursion trigger (V3 Stage E3).

ANTI-LEAKAGE INVARIANT:
This module inspects ONLY the two base candidate deliverables (`base1`, `base2`)
and `task_text` using deterministic static checks (`G_hard`, `F_static`) and
structural agreement between `base1` and `base2`.
It NEVER imports `evaluator_runner`, reads `eval_hidden/`, reads `manifest.json`,
reads `pool_scores` or `agg*` candidates, or inspects `task_id` prefixes.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Mapping
from difflib import SequenceMatcher
from typing import Any

from src.selector.static_delivery_gate import (
    evaluate_candidate_static,
    extract_code_block_pure,
    extract_json_deliverable_pure,
)

_NUMBER_OR_PATH_RE = re.compile(
    r"(?:\b\d[\d,]*(?:\.\d+)?%?\b|[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)"
)
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$", re.MULTILINE)
_WORD_RE = re.compile(r"[a-z0-9_]{3,}")


def _coerce_deliverable_text(deliverable: str | Mapping[str, str]) -> str:
    """Convert a string deliverable or filename->content mapping into canonical text."""
    if isinstance(deliverable, str):
        return deliverable
    if isinstance(deliverable, Mapping):
        parts = [f"### {k}\n{deliverable[k]}" for k in sorted(deliverable)]
        return "\n\n".join(parts)
    raise TypeError(f"Expected str or Mapping[str, str], got {type(deliverable).__name__}")


def _jaccard_distance(a: set[str], b: set[str]) -> float:
    """Return 1 - |a & b| / |a | b| (0.0 when both sets are empty)."""
    if not a and not b:
        return 0.0
    union = a | b
    return 1.0 - (len(a & b) / len(union))


def _python_structural_divergence(text1: str, text2: str) -> dict[str, float]:
    """Compute canonical AST + symbol + token divergence in [0, 1] for Python deliverables."""
    code1, _ = extract_code_block_pure(text1, lang="python")
    code2, _ = extract_code_block_pure(text2, lang="python")
    try:
        tree1 = ast.parse(code1)
        tree2 = ast.parse(code2)
    except (SyntaxError, ValueError, TypeError):
        seq_dist = 1.0 - SequenceMatcher(None, code1.strip(), code2.strip()).ratio()
        return {
            "structural_divergence": round(seq_dist, 6),
            "ast_seq_distance": round(seq_dist, 6),
            "symbol_jaccard_distance": 1.0 if bool(code1.strip()) != bool(code2.strip()) else round(seq_dist, 6),
        }

    canon1 = ast.unparse(tree1)
    canon2 = ast.unparse(tree2)
    seq_dist = 1.0 - SequenceMatcher(None, canon1.splitlines(), canon2.splitlines()).ratio()

    def _defined_names(tree: ast.AST) -> set[str]:
        names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
        return names

    syms1 = _defined_names(tree1)
    syms2 = _defined_names(tree2)
    sym_dist = _jaccard_distance(syms1, syms2)
    div = max(0.0, min(1.0, 0.70 * seq_dist + 0.30 * sym_dist))
    return {
        "structural_divergence": round(div, 6),
        "ast_seq_distance": round(seq_dist, 6),
        "symbol_jaccard_distance": round(sym_dist, 6),
    }


def _flatten_json_paths(obj: Any, prefix: str = "$") -> tuple[set[str], dict[str, str]]:
    """Collect structural JSON paths and canonical leaf value representations."""
    paths: set[str] = {prefix}
    leaves: dict[str, str] = {}
    if isinstance(obj, dict):
        for k in sorted(obj):
            sub_p, sub_l = _flatten_json_paths(obj[k], f"{prefix}.{k}")
            paths |= sub_p
            leaves.update(sub_l)
    elif isinstance(obj, list):
        paths.add(f"{prefix}[len={len(obj)}]")
        for idx, item in enumerate(obj):
            sub_p, sub_l = _flatten_json_paths(item, f"{prefix}[{idx}]")
            paths |= sub_p
            leaves.update(sub_l)
    else:
        leaves[prefix] = json.dumps(obj, sort_keys=True)
    return paths, leaves


def _json_structural_divergence(text1: str, text2: str) -> dict[str, float]:
    """Compute canonical JSON path + value divergence in [0, 1]."""
    obj1, _ = extract_json_deliverable_pure(text1)
    obj2, _ = extract_json_deliverable_pure(text2)
    if obj1 is None or obj2 is None:
        seq_dist = 1.0 - SequenceMatcher(None, text1.strip(), text2.strip()).ratio()
        return {
            "structural_divergence": round(seq_dist, 6),
            "json_path_distance": 1.0 if (obj1 is None) != (obj2 is None) else round(seq_dist, 6),
            "json_leaf_mismatch": round(seq_dist, 6),
        }

    canon1 = json.dumps(obj1, sort_keys=True, indent=2)
    canon2 = json.dumps(obj2, sort_keys=True, indent=2)
    seq_dist = 1.0 - SequenceMatcher(None, canon1.splitlines(), canon2.splitlines()).ratio()

    paths1, leaves1 = _flatten_json_paths(obj1)
    paths2, leaves2 = _flatten_json_paths(obj2)
    path_dist = _jaccard_distance(paths1, paths2)

    all_leaves = set(leaves1) | set(leaves2)
    if all_leaves:
        mismatches = sum(1 for k in all_leaves if leaves1.get(k) != leaves2.get(k))
        leaf_dist = mismatches / len(all_leaves)
    else:
        leaf_dist = 0.0

    div = max(0.0, min(1.0, 0.40 * seq_dist + 0.30 * path_dist + 0.30 * leaf_dist))
    return {
        "structural_divergence": round(div, 6),
        "json_path_distance": round(path_dist, 6),
        "json_leaf_mismatch": round(leaf_dist, 6),
    }


def _markdown_structural_divergence(text1: str, text2: str) -> dict[str, float]:
    """Compute heading, quantitative/citation claim, and lexical divergence in [0, 1]."""
    h1 = {re.sub(r"\s+", " ", h.lower().strip()) for h in _HEADING_RE.findall(text1)}
    h2 = {re.sub(r"\s+", " ", h.lower().strip()) for h in _HEADING_RE.findall(text2)}
    heading_dist = _jaccard_distance(h1, h2)

    claims1 = {m.group(0).lower() for m in _NUMBER_OR_PATH_RE.finditer(text1)}
    claims2 = {m.group(0).lower() for m in _NUMBER_OR_PATH_RE.finditer(text2)}
    claim_dist = _jaccard_distance(claims1, claims2)

    words1 = set(_WORD_RE.findall(text1.lower()))
    words2 = set(_WORD_RE.findall(text2.lower()))
    lexical_dist = _jaccard_distance(words1, words2)

    len1 = len(text1.strip())
    len2 = len(text2.strip())
    len_asym = abs(len1 - len2) / max(len1, len2, 1)

    div = max(
        0.0,
        min(1.0, 0.25 * heading_dist + 0.35 * claim_dist + 0.25 * lexical_dist + 0.15 * len_asym),
    )
    return {
        "structural_divergence": round(div, 6),
        "heading_distance": round(heading_dist, 6),
        "claim_distance": round(claim_dist, 6),
        "lexical_distance": round(lexical_dist, 6),
        "length_asymmetry": round(len_asym, 6),
    }


def _extract_f_static_flags(static_res: dict[str, Any]) -> list[str]:
    """Return conservative F_static flags (symtable undefined_names or AST pass_stub)."""
    f_static = static_res.get("f_static", {})
    flags: list[str] = []
    undef = f_static.get("undefined_names") or []
    if undef:
        flags.append(f"undefined_names:{','.join(undef)}")
    placeholders = f_static.get("placeholder_markers") or []
    if "pass_stub" in placeholders:
        flags.append("pass_stub")
    return flags


def compute_base_agreement_signals(
    base1_files: str | Mapping[str, str],
    base2_files: str | Mapping[str, str],
    task_text: str,
) -> dict[str, Any]:
    """Compute zero-token, zero-leakage signals strictly from `(base1, base2, task_text)`."""
    text1 = _coerce_deliverable_text(base1_files)
    text2 = _coerce_deliverable_text(base2_files)

    eval1 = evaluate_candidate_static(text1, task_text)
    eval2 = evaluate_candidate_static(text2, task_text)
    kind = eval1["deliverable_kind"]

    g_hard_1 = bool(eval1["g_hard"])
    g_hard_2 = bool(eval2["g_hard"])
    any_g_hard_fail = (not g_hard_1) or (not g_hard_2)

    f_flags_1 = _extract_f_static_flags(eval1)
    f_flags_2 = _extract_f_static_flags(eval2)
    any_f_static_flag = bool(f_flags_1 or f_flags_2)

    if kind == "python":
        div_metrics = _python_structural_divergence(text1, text2)
    elif kind == "json":
        div_metrics = _json_structural_divergence(text1, text2)
    else:
        div_metrics = _markdown_structural_divergence(text1, text2)

    return {
        "deliverable_kind": kind,
        "base1_g_hard": g_hard_1,
        "base2_g_hard": g_hard_2,
        "any_g_hard_fail": any_g_hard_fail,
        "base1_f_static_flags": f_flags_1,
        "base2_f_static_flags": f_flags_2,
        "any_f_static_flag": any_f_static_flag,
        "structural_divergence": div_metrics["structural_divergence"],
        "divergence_breakdown": div_metrics,
        "base1_char_len": len(text1.strip()),
        "base2_char_len": len(text2.strip()),
    }


def should_trigger_recursion(signals: Mapping[str, Any], theta: float = 0.20) -> bool:
    """Return True iff static failures or structural divergence >= `theta` warrant Level-1 recursion."""
    if theta < 0.0 or theta > 1.0:
        raise ValueError(f"theta must be in [0.0, 1.0], got {theta}")
    if bool(signals.get("any_g_hard_fail")):
        return True
    if bool(signals.get("any_f_static_flag")):
        return True
    return float(signals.get("structural_divergence", 1.0)) >= float(theta)


def select_base_when_skipped(signals: Mapping[str, Any]) -> str:
    """Deterministic zero-LLM-token tie-break between `base1` and `base2` when recursion is skipped."""
    g1 = bool(signals.get("base1_g_hard", True))
    g2 = bool(signals.get("base2_g_hard", True))
    if g1 != g2:
        return "base1" if g1 else "base2"
    f1 = bool(signals.get("base1_f_static_flags"))
    f2 = bool(signals.get("base2_f_static_flags"))
    if f1 != f2:
        return "base1" if not f1 else "base2"
    return "base1"
