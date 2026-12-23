"""Deterministic (0 LLM tokens) causal L2-Gate 3b evaluator for ExperienceLibrary admission.

Addresses two structural defects identified in the frozen V2/V3 L2-Gate 3b
(`src/eval/harness_runtime.py:983-992` and `1132`):

1. **Universal vs. Existential Base Failure:**
   The frozen gate sets `base_had_static_failure = True` if *any* single base
   rollout fails `g_hard` or reports `undefined_names` (existential quantifier).
   On step `p03` of `V3_Green` (`holdout_s3`), one base rollout passed cleanly
   while the other contained a single `undefined_name`, causing the gate to treat
   the task as a base-failure contrast. This module requires *all* base rollouts
   to exhibit a static failure (`all_bases_failed_static`).

2. **Causal Linkage Verification:**
   Even when all base rollouts fail statically, a prohibitive harness edit or
   distilled lesson is only justified by that failure if the prohibitive rule
   lines or the distilled `lesson:` / `evidence:` text explicitly reference at
   least one observed base static failure token (`causal_static_link`), or if an
   explicit verified ablation contrast (`had_ablation_contrast and cites_contrast`)
   is present.

ANTI-LEAKAGE INVARIANT:
Never imports `evaluator_runner`, never reads `eval_hidden/` or `manifest.json`,
never inspects `task_id`.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

from ..selector.static_delivery_gate import evaluate_candidate_static
from .skep_prompts import strip_prohibitive_experience_lines

_KNOWN_G_HARD_CATEGORIES: frozenset[str] = frozenset(
    {
        "empty_deliverable",
        "unclosed_code_fence",
        "empty_code_block",
        "syntax_error",
        "unclosed_json_fence",
        "invalid_or_missing_json",
        "invalid_json",
        "too_short_markdown",
        "missing_required_symbol",
    }
)

_G_HARD_CATEGORY_PATTERNS: dict[str, re.Pattern[str]] = {
    "empty_deliverable": re.compile(
        r"(?<![a-z0-9_])empty[_\s]deliverables?(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "unclosed_code_fence": re.compile(
        r"(?<![a-z0-9_])unclosed[_\s](?:code[_\s])?fences?(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "empty_code_block": re.compile(
        r"(?<![a-z0-9_])empty[_\s]code[_\s]blocks?(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "syntax_error": re.compile(
        r"(?<![a-z0-9_])(?:syntax[_\s]errors?|syntaxerror|indentationerror|taberror)(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "unclosed_json_fence": re.compile(
        r"(?<![a-z0-9_])unclosed[_\s]json[_\s]fences?(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "invalid_or_missing_json": re.compile(
        r"(?<![a-z0-9_])(?:invalid[_\s](?:or[_\s]missing[_\s])?json|invalid_or_missing_json|missing[_\s]json)(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "invalid_json": re.compile(
        r"(?<![a-z0-9_])(?:invalid[_\s](?:or[_\s]missing[_\s])?json|invalid_or_missing_json|missing[_\s]json)(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "too_short_markdown": re.compile(
        r"(?<![a-z0-9_])too[_\s]short[_\s]markdown(?![a-z0-9_])",
        re.IGNORECASE,
    ),
    "missing_required_symbol": re.compile(
        r"(?<![a-z0-9_])missing[_\s](?:required|explicit)[_\s]symbols?(?![a-z0-9_])",
        re.IGNORECASE,
    ),
}

_SECTION_HEADER_RE = re.compile(
    r"^(cue|lesson|evidence|verdict|confidence)\s*:(.*)$",
    re.IGNORECASE,
)

_CONTRAST_CITE_RE = re.compile(
    r"\b(?:ablat\w*|skep\w*|without|base\s+rollouts?|contrast\w*|versus|vs\.?)\b",
    re.IGNORECASE,
)


def _normalize_g_hard_reason(reason: str) -> str:
    """Normalize a raw `g_hard_reasons` entry into its canonical category token."""
    raw = str(reason).strip()
    if ":" in raw:
        return raw.split(":", 1)[0].strip()
    return raw


def _extract_base_tokens(ev: Mapping[str, Any]) -> tuple[set[str], set[str]]:
    """Return `(undefined_name_tokens, g_hard_category_tokens)` for one base rollout."""
    f_static = ev.get("f_static") or {}
    undef_tokens = {
        str(name).strip()
        for name in f_static.get("undefined_names", [])
        if str(name).strip()
    }
    g_hard_tokens = {
        _normalize_g_hard_reason(reason)
        for reason in ev.get("g_hard_reasons", [])
        if str(reason).strip()
    }
    return undef_tokens, g_hard_tokens


def _extract_lesson_and_evidence_text(entry_body: str) -> tuple[str, str]:
    """Extract `(lesson_and_evidence_text, evidence_only_text)` from a structured entry body."""
    sections: dict[str, list[str]] = {"lesson": [], "evidence": []}
    current_field: str | None = None
    for line in (entry_body or "").splitlines():
        m = _SECTION_HEADER_RE.match(line)
        if m:
            current_field = m.group(1).lower()
            if current_field in sections:
                sections[current_field].append(m.group(2))
        elif current_field in sections:
            sections[current_field].append(line)

    lesson_text = "\n".join(sections["lesson"]).strip()
    evidence_text = "\n".join(sections["evidence"]).strip()
    combined = "\n".join(part for part in (lesson_text, evidence_text) if part)
    return combined, evidence_text


def _token_matches_text(token: str, text: str, *, is_g_hard_category: bool) -> bool:
    """Check whether a specific failure token is explicitly cited in `text`."""
    if not token or not text:
        return False
    if is_g_hard_category:
        pat = _G_HARD_CATEGORY_PATTERNS.get(token)
        if pat is None:
            escaped = re.escape(token).replace("_", r"[_\s]")
            pat = re.compile(rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_])", re.IGNORECASE)
        return bool(pat.search(text))

    # Undefined identifier: match exact identifier with strict word/identifier boundaries.
    id_pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])")
    return bool(id_pat.search(text))


def analyze_base_static_failures(
    base_deliverables: Mapping[str, str],
    task_md_text: str,
) -> dict[str, Any]:
    """Evaluate base deliverables with `G_hard` + `F_static` and summarize static failures.

    Computes both the universal predicate (`all_bases_failed_static`) and the
    legacy existential predicate (`any_base_failed_static`) together with
    `common_base_failure_tokens` (intersection across all bases when
    `all_bases_failed_static` is True, or union across failing bases for
    diagnostics otherwise).
    """
    base_evals: dict[str, dict[str, Any]] = {}
    per_base_tokens: dict[str, set[str]] = {}
    failing_labels: list[str] = []
    passing_labels: list[str] = []
    undef_union: set[str] = set()
    g_hard_union: set[str] = set()
    union_tokens: set[str] = set()

    for label in sorted(base_deliverables):
        ev = evaluate_candidate_static(base_deliverables[label], task_md_text)
        base_evals[label] = ev
        undef_toks, g_hard_toks = _extract_base_tokens(ev)
        failed = (not bool(ev.get("g_hard"))) or bool(undef_toks)
        toks = undef_toks | g_hard_toks
        per_base_tokens[label] = toks
        if failed:
            failing_labels.append(label)
            undef_union.update(undef_toks)
            g_hard_union.update(g_hard_toks)
            union_tokens.update(toks)
        else:
            passing_labels.append(label)

    any_base_failed_static = bool(base_evals) and any(
        (not bool(ev.get("g_hard"))) or bool((ev.get("f_static") or {}).get("undefined_names"))
        for ev in base_evals.values()
    )
    all_bases_failed_static = bool(base_evals) and all(
        (not bool(ev.get("g_hard"))) or bool((ev.get("f_static") or {}).get("undefined_names"))
        for ev in base_evals.values()
    )

    if all_bases_failed_static:
        token_sets = [per_base_tokens[lbl] for lbl in sorted(base_evals)]
        common_tokens = sorted(set.intersection(*token_sets)) if token_sets else []
    else:
        common_tokens = sorted(union_tokens)

    return {
        "base_evals": base_evals,
        "all_bases_failed_static": all_bases_failed_static,
        "any_base_failed_static": any_base_failed_static,
        "failing_base_labels": failing_labels,
        "passing_base_labels": passing_labels,
        "common_base_failure_tokens": common_tokens,
        "union_base_failure_tokens": sorted(union_tokens),
        "base_undefined_names_union": sorted(undef_union),
        "base_g_hard_reasons_union": sorted(g_hard_union),
    }


def evaluate_l2_causal_gate3b(
    diff_metrics: Mapping[str, Any],
    entry_body: str,
    base_failure_summary: Mapping[str, Any],
    had_ablation_contrast: bool = False,
    max_files: int = 2,
    max_expansion_ratio: float = 2.5,
) -> dict[str, Any]:
    """Evaluate deterministic causal L2-Gate 3b admission criteria (0 LLM tokens).

    Quarantines an entry if it violates parsimony (`files_modified > max_files` or
    `max_component_expansion_ratio > max_expansion_ratio`), or if it adds any
    prohibitive rule (`diff_metrics["prohibitive_hits_count"] > 0` or
    `body_prohib_cnt > 0`) without a valid causal contrast:
      - `(had_ablation_contrast and cites_contrast)`, OR
      - `(all_bases_failed_static and causal_static_link)`.
    """
    files_modified = int(diff_metrics.get("files_modified", 0))
    max_ratio = float(diff_metrics.get("max_component_expansion_ratio", 1.0))
    exceeds_parsimony = files_modified > max_files or max_ratio > max_expansion_ratio

    _, body_prohib_cnt = strip_prohibitive_experience_lines(entry_body or "")
    prohibitive_hits_count = int(diff_metrics.get("prohibitive_hits_count", 0))
    adds_prohibitive = prohibitive_hits_count > 0 or body_prohib_cnt > 0

    if "all_bases_failed_static" in base_failure_summary:
        all_bases_failed_static = bool(base_failure_summary["all_bases_failed_static"])
        any_base_failed_static = bool(
            base_failure_summary.get("any_base_failed_static", all_bases_failed_static)
        )
        common_tokens = [
            str(t).strip()
            for t in base_failure_summary.get("common_base_failure_tokens", [])
            if str(t).strip()
        ]
        g_hard_union = {
            str(t).strip()
            for t in base_failure_summary.get("base_g_hard_reasons_union", [])
            if str(t).strip()
        }
        undef_union = {
            str(t).strip()
            for t in base_failure_summary.get("base_undefined_names_union", [])
            if str(t).strip()
        }
    else:
        base_evals = base_failure_summary.get("base_evals") or {}
        any_base_failed_static = bool(base_evals) and any(
            (not bool(ev.get("g_hard"))) or bool((ev.get("f_static") or {}).get("undefined_names"))
            for ev in base_evals.values()
        )
        all_bases_failed_static = bool(base_evals) and all(
            (not bool(ev.get("g_hard"))) or bool((ev.get("f_static") or {}).get("undefined_names"))
            for ev in base_evals.values()
        )
        per_base: list[set[str]] = []
        g_hard_union = set()
        undef_union = set()
        for ev in base_evals.values():
            u_toks, g_toks = _extract_base_tokens(ev)
            undef_union.update(u_toks)
            g_hard_union.update(g_toks)
            per_base.append(u_toks | g_toks)
        if all_bases_failed_static and per_base:
            common_tokens = sorted(set.intersection(*per_base))
        elif per_base:
            common_tokens = sorted(set.union(*per_base))
        else:
            common_tokens = []

    lesson_evidence_text, evidence_text = _extract_lesson_and_evidence_text(entry_body or "")
    cites_contrast = bool(_CONTRAST_CITE_RE.search(evidence_text))

    prohib_lines = [
        str(hit.get("line", ""))
        for hit in (diff_metrics.get("prohibitive_hits") or [])
        if str(hit.get("line", "")).strip()
    ]
    candidate_texts = prohib_lines + ([lesson_evidence_text] if lesson_evidence_text else [])

    matched_failure_tokens: list[str] = []
    if all_bases_failed_static and common_tokens and candidate_texts:
        for tok in common_tokens:
            is_g_hard = (tok in g_hard_union) or (
                tok not in undef_union and tok in _KNOWN_G_HARD_CATEGORIES
            )
            if any(_token_matches_text(tok, txt, is_g_hard_category=is_g_hard) for txt in candidate_texts):
                matched_failure_tokens.append(tok)

    causal_static_link = bool(all_bases_failed_static and matched_failure_tokens)
    has_causal_contrast = bool(
        (had_ablation_contrast and cites_contrast)
        or (all_bases_failed_static and causal_static_link)
    )

    quarantine = False
    reason: str | None = None
    if exceeds_parsimony:
        quarantine = True
        reason = f"parsimony_exceeded(files={files_modified},ratio={max_ratio})"
    elif adds_prohibitive and not has_causal_contrast:
        quarantine = True
        if any_base_failed_static and not all_bases_failed_static:
            reason = "prohibitive_rule_partial_base_failure_without_causal_contrast"
        elif all_bases_failed_static and not causal_static_link:
            reason = "prohibitive_rule_universal_base_failure_without_causal_static_link"
        else:
            reason = "prohibitive_rule_without_causal_contrast"

    return {
        "quarantine": quarantine,
        "reason": reason,
        "exceeds_parsimony": exceeds_parsimony,
        "adds_prohibitive": adds_prohibitive,
        "body_prohib_cnt": body_prohib_cnt,
        "all_bases_failed_static": all_bases_failed_static,
        "any_base_failed_static": any_base_failed_static,
        "causal_static_link": causal_static_link,
        "matched_failure_tokens": matched_failure_tokens,
        "cites_contrast": cites_contrast,
        "has_causal_contrast": has_causal_contrast,
    }
