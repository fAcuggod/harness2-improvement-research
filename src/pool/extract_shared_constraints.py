"""Deterministic (0 LLM tokens) shared-constraint extractor over ΔH candidate diffs."""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Mapping, Sequence

# Patterns matching prescriptive / prohibitive / lock-in harness rules
PROHIBITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("must_not", re.compile(r"\bmust\s+not\b|\bmustn['’]t\b", re.IGNORECASE)),
    ("never", re.compile(r"\bnever\s+[a-z]", re.IGNORECASE)),
    ("do_not_fix_change", re.compile(r"\bdo\s+not\s+(?:fix|change|modify|alter|normalize|lowercase|uppercase|strip|convert|refactor)\b", re.IGNORECASE)),
    ("keep_unchanged", re.compile(r"\bkeep\b.{0,45}\b(?:unchanged|as[- ]is|literal|intact|storage|exact)\b", re.IGNORECASE)),
    ("preserve_literal", re.compile(r"\bpreserve\s+(?:the\s+)?(?:exact|literal|raw|original)\b", re.IGNORECASE)),
    ("forbid_ban", re.compile(r"\b(?:forbid|prohibit|disallow|ban|anti[- ]pattern)\b", re.IGNORECASE)),
    ("always_lock", re.compile(r"\balways\s+(?:keep|preserve|use\s+exact|return\s+raw)\b", re.IGNORECASE)),
    ("without_altering", re.compile(r"\bwithout\s+(?:flattening|lowercasing|uppercasing|altering|modifying|normalizing|stripping|changing|converting)\b", re.IGNORECASE)),
    ("avoid_ban", re.compile(r"\b(?:avoid|refrain\s+from|do\s+not\s+use|never\s+use|must\s+preserve|strictly\s+preserve)\b", re.IGNORECASE)),
)

_WHITESPACE = re.compile(r"\s+")
_PUNCT_TRIM = re.compile(r"^[\-\*\d\.\)\s`\"'#>]+|[\s`\"'.,;:]+$")


@dataclass(frozen=True)
class SharedConstraint:
    rule_id: str
    normalized_clause: str
    sample_verbatim: str
    pattern_tags: list[str]
    component_paths: list[str]
    candidate_labels: list[str]
    dimensions: list[str]
    support_count: int
    total_candidates: int
    support_ratio: float
    is_high_consensus: bool


def _normalize_clause(line: str) -> str:
    cleaned = _PUNCT_TRIM.sub("", line.strip())
    cleaned = _WHITESPACE.sub(" ", cleaned).lower()
    return cleaned


def _added_lines_diff(base_text: str, cand_text: str) -> list[str]:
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
        if len(content) >= 12:
            added.append(content)
    return added


def _match_prohibitive_tags(line: str) -> list[str]:
    tags = [name for name, pat in PROHIBITIVE_PATTERNS if pat.search(line)]
    return tags


def _infer_dim(label: str) -> str:
    low = label.lower()
    if low.startswith("inv"):
        return "INV"
    if low.startswith("dom"):
        return "DOM"
    if low.startswith("agg") or low.startswith("c"):
        return "COMPOSE"
    return "OTHER"


def _token_jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9_]+", a))
    tb = set(re.findall(r"[a-z0-9_]+", b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def extract_shared_constraints(
    base_tree: Mapping[str, str],
    candidate_trees: Mapping[str, Mapping[str, str]],
    *,
    consensus_threshold: float = 0.50,
    similarity_merge_threshold: float = 0.65,
) -> dict:
    """Extract high-consensus prohibitive/over-constraining rules across ΔH = H_cand \\ H_base.

    Runs in 0 LLM tokens. A clause is marked `is_high_consensus` if:
      - it appears in >= `consensus_threshold` of edited candidates, OR
      - it appears in >= 2 candidates spanning both INV and DOM dimensions.
    """
    total_cands = len(candidate_trees)
    if total_cands == 0:
        return {
            "schema_version": "shared-constraints-v1",
            "total_candidates": 0,
            "consensus_threshold": consensus_threshold,
            "high_consensus_count": 0,
            "constraints": [],
        }

    # Each cluster groups semantically near-identical added prohibitive lines
    clusters: list[dict] = []
    # Track per-component prohibitive additions across distinct candidates/dimensions
    comp_prohib: dict[str, dict] = {}

    for label in sorted(candidate_trees):
        cand_tree = candidate_trees[label]
        dim = _infer_dim(label)
        all_paths = sorted(set(base_tree.keys()) | set(cand_tree.keys()))
        for path in all_paths:
            added = _added_lines_diff(base_tree.get(path, ""), cand_tree.get(path, ""))
            for line in added:
                tags = _match_prohibitive_tags(line)
                if not tags:
                    continue
                norm = _normalize_clause(line)
                if not norm:
                    continue
                c_entry = comp_prohib.setdefault(
                    path,
                    {
                        "tags": set(),
                        "labels": set(),
                        "dims": set(),
                        "norms": [],
                        "verbatims": [],
                    },
                )
                c_entry["tags"].update(tags)
                c_entry["labels"].add(label)
                c_entry["dims"].add(dim)
                if norm not in c_entry["norms"]:
                    c_entry["norms"].append(norm)
                    c_entry["verbatims"].append(line)

                matched_cluster = None
                for cl in clusters:
                    if norm == cl["norm"] or _token_jaccard(norm, cl["norm"]) >= similarity_merge_threshold:
                        matched_cluster = cl
                        break
                if matched_cluster is None:
                    clusters.append(
                        {
                            "norm": norm,
                            "verbatim": line,
                            "tags": set(tags),
                            "paths": {path},
                            "labels": {label},
                            "dims": {dim},
                        }
                    )
                else:
                    matched_cluster["tags"].update(tags)
                    matched_cluster["paths"].add(path)
                    matched_cluster["labels"].add(label)
                    matched_cluster["dims"].add(dim)

    items: list[SharedConstraint] = []
    # Sort by support descending, then normalized clause deterministically
    clusters.sort(key=lambda c: (-len(c["labels"]), c["norm"]))
    for idx, cl in enumerate(clusters, start=1):
        support = len(cl["labels"])
        ratio = support / total_cands
        cross_dim = ("INV" in cl["dims"] and "DOM" in cl["dims"]) and support >= 2
        high = (ratio >= consensus_threshold and support >= 2) or cross_dim
        items.append(
            SharedConstraint(
                rule_id=f"R{idx}",
                normalized_clause=cl["norm"],
                sample_verbatim=cl["verbatim"][:240],
                pattern_tags=sorted(cl["tags"]),
                component_paths=sorted(cl["paths"]),
                candidate_labels=sorted(cl["labels"]),
                dimensions=sorted(cl["dims"]),
                support_count=support,
                total_candidates=total_cands,
                support_ratio=round(ratio, 4),
                is_high_consensus=high,
            )
        )

    # Component-level prohibitive consensus for paraphrased rules across candidates
    existing_high = [it for it in items if it.is_high_consensus]
    for path in sorted(comp_prohib):
        c_entry = comp_prohib[path]
        support = len(c_entry["labels"])
        if support < 2:
            continue
        ratio = support / total_cands
        cross_dim = ("INV" in c_entry["dims"] and "DOM" in c_entry["dims"]) and support >= 2
        if not ((ratio >= consensus_threshold and support >= 2) or cross_dim):
            continue
        already_covered = any(
            path in it.component_paths and it.support_count >= support for it in existing_high
        )
        if already_covered:
            continue
        summary_norm = f"[component:{path}] " + " | ".join(c_entry["norms"])
        summary_verbatim = " | ".join(c_entry["verbatims"])
        items.append(
            SharedConstraint(
                rule_id="R0",
                normalized_clause=summary_norm[:240],
                sample_verbatim=summary_verbatim[:240],
                pattern_tags=sorted(c_entry["tags"]),
                component_paths=[path],
                candidate_labels=sorted(c_entry["labels"]),
                dimensions=sorted(c_entry["dims"]),
                support_count=support,
                total_candidates=total_cands,
                support_ratio=round(ratio, 4),
                is_high_consensus=True,
            )
        )

    items.sort(key=lambda it: (not it.is_high_consensus, -it.support_count, it.normalized_clause))
    items = [replace(it, rule_id=f"R{idx}") for idx, it in enumerate(items, start=1)]
    high_items = [it for it in items if it.is_high_consensus]
    return {
        "schema_version": "shared-constraints-v1",
        "total_candidates": total_cands,
        "consensus_threshold": consensus_threshold,
        "high_consensus_count": len(high_items),
        "constraints": [asdict(it) for it in items],
    }


def write_shared_constraints(
    base_tree: Mapping[str, str],
    candidate_trees: Mapping[str, Mapping[str, str]],
    out_path: Path,
    *,
    consensus_threshold: float = 0.50,
) -> dict:
    """Run extraction and persist `shared_constraints.json`."""
    payload = extract_shared_constraints(
        base_tree,
        candidate_trees,
        consensus_threshold=consensus_threshold,
    )
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload
