"""Clean read-only overlay hooks over upstream/harness2 (Inviolability Rule 4)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UPSTREAM_ROOT = PROJECT_ROOT / "upstream" / "harness2"


def import_upstream_selection():
    """Import upstream `harness2.core.selection` without modifying upstream files."""
    if str(UPSTREAM_ROOT) not in sys.path:
        sys.path.insert(0, str(UPSTREAM_ROOT))
    from harness2.core import selection as upstream_selection  # type: ignore

    return upstream_selection


def verify_prompt5_parser_compatibility(reply_text: str, valid_ids: set[str]) -> tuple[str, str]:
    """Parse an aggregator reply using the EXACT upstream regexes from `core/selection.py`."""
    sel_mod = import_upstream_selection()
    m_choice = sel_mod._CHOICE.search(reply_text)
    if not m_choice:
        raise ValueError("Reply failed upstream core/selection.py _CHOICE parser")
    chosen = m_choice.group(1).strip()
    if chosen not in valid_ids:
        raise ValueError(f"Parsed choice {chosen!r} not in valid_ids {sorted(valid_ids)}")
    m_why = sel_mod._WHY.search(reply_text)
    why = m_why.group(1).strip() if m_why else ""
    if not why:
        raise ValueError("Reply failed upstream core/selection.py _WHY parser")
    return chosen, why


def build_p1_parallel_plan(
    k: int,
    shared_constraints: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Return exact iso-rollout stage assignment for parallel recursion (4k total rollouts)."""
    from .skep_prompts import should_activate_skep

    propose_slots: list[dict[str, Any]] = []
    for i in range(1, k + 1):
        propose_slots.append({"label": f"inv{i}", "dim": "INV", "role": "standard"})
        dom_role = (
            "skep_propose"
            if should_activate_skep(k=k, stage="DOM", slot_index=i)
            else "standard"
        )
        propose_slots.append({"label": f"dom{i}", "dim": "DOM", "role": dom_role})

    compose_slots: list[dict[str, Any]] = []
    for i in range(1, k + 1):
        comp_role = (
            "skep_compose"
            if should_activate_skep(
                k=k, stage="COMPOSE", slot_index=i, shared_constraints=shared_constraints
            )
            else "standard"
        )
        compose_slots.append({"label": f"agg{i}", "dim": "AGG", "role": comp_role})

    return {
        "k": k,
        "total_rollouts": 4 * k,
        "propose_slots": propose_slots,
        "compose_slots": compose_slots,
    }
