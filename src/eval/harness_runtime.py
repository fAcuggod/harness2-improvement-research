"""Faithful MVP Harness2 Level-1 & Level-2 runtime (strictly iso-rollout 4k & anti-leakage)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..guards.anti_leakage_guard import assert_session_clean
from ..guards.token_ledger import TokenLedger
from ..llm.client import LLMClient, make_workspace_llm_callable, serialize_workspace
from ..pool.extract_shared_constraints import extract_shared_constraints
from ..pool.harness_diff_metrics import build_probe_diagnostics, compute_harness_diff_metrics
from ..pool.patch_hooks import build_p1_parallel_plan, import_upstream_selection
from ..pool.skep_prompts import (
    build_quarantined_reflect_prompt,
    build_skep_compose_prompt,
    build_skep_parsimony_compose_prompt,
    build_skep_propose_prompt,
    strip_prohibitive_experience_lines,
)
from ..selector.aggregator import SelectorParams
from ..selector.delta_precommit import DeltaResult, extract_json_object
from ..selector.eval_multicriteria import AdaptiveSelectionRun, run_adaptive_selection
from ..selector.listwise_v2 import ListwiseV2Result, run_listwise_v2_selection
from ..selector.static_delivery_gate import evaluate_candidate_static


# Default K=8 editable harness components mirroring Harness2 (C1-C8).
DEFAULT_BASE_HARNESS: dict[str, str] = {
    "C1_role.md": "You are a careful, thorough technical specialist executing the task in context/task.md using only context/source/.",
    "C2_plan.md": "Read context/task.md and every file in context/source/ completely before drafting your solution.",
    "C3_decomposition.md": "List every explicit requirement, edge case, and constraint stated in context/task.md before implementing.",
    "C4_source_reading.md": "Cross-check all numbers, dates, filenames, and definitions across every file in context/source/.",
    "C5_coding_contract.md": "For code/JSON tasks, match exact function signatures, error types, schemas, and deterministic ordering.",
    "C6_analysis_breadth.md": "For analytical memos, report all material issues backed by exact source filenames and computed numbers.",
    "C7_edge_cases.md": "Double-check boundary conditions, security inputs, invalid inputs, and backward compatibility requirements.",
    "C8_verification.md": "Verify every claim and output format rule against context/task.md before emitting your final answer.",
}

PROMPT_PROPOSE_STANDARD = """\
You are proposing an improved agent harness (8 editable files C1..C8) for one task.
Inspect `context/task.md`, `context/source/`, the base harness in `context/base_harness/`, the base rollouts in `context/base_rollouts/`, and any prior library lessons in `context/library/`.
Dimension: {dim} ({dim_desc}).
Identify concrete failure modes visible in the base rollouts against `context/task.md` / `context/source/` (NEVER invent a hidden grader).
Output ONLY a single JSON object inside ```json ... ``` with keys:
{{"edits": {{"<exact C1..C8 bare filename>": "<full updated markdown content>"}}, "notes": "<brief justification>"}}
Valid `"edits"` keys are ONLY these exact bare filenames (no directory prefix): `C1_role.md`, `C2_plan.md`, `C3_decomposition.md`, `C4_source_reading.md`, `C5_coding_contract.md`, `C6_analysis_breadth.md`, `C7_edge_cases.md`, `C8_verification.md`.
Only include files you actually modify (or empty `{{"edits": {{}}}}` for KEEP_BASE).
"""

PROMPT_COMPOSE_STANDARD = """\
You are Composer {slot} of {k} for one task.
Inspect `context/task.md`, `context/source/`, `context/base_harness/`, `context/base_rollouts/`, and the candidate probes in `context/probes/`.
Synthesize ONE composed harness combining only edits with trajectory-level evidence against `context/task.md` / `context/source/`.
Never merge edits from a non-delivering rollout. Prefer parsimony or KEEP_BASE if no edit clearly improves over base.
Output ONLY a single JSON object inside ```json ... ```:
{{"edits": {{"<exact C1..C8 bare filename>": "<full updated markdown content>"}}, "notes": "<one line per decision>"}}
Valid `"edits"` keys are ONLY these exact bare filenames (no directory prefix): `C1_role.md`, `C2_plan.md`, `C3_decomposition.md`, `C4_source_reading.md`, `C5_coding_contract.md`, `C6_analysis_breadth.md`, `C7_edge_cases.md`, `C8_verification.md`.
"""

PROMPT_SELECT_S0 = """\
You are selecting ONE winning candidate deliverable from `context/candidates/` for `context/task.md` (with evidence in `context/source/`).
Candidates are anonymized (IDs like A, B, C...) and may include unmodified base runs.
Decide using this strict lexicographic priority order (stop at the first tier that clearly separates candidates):
1. DELIVERY: produced a complete, usable artifact in the requested format.
2. CONFORMANCE: obeys every explicit constraint, signature, schema, and rule in `context/task.md`.
3. FIDELITY: every finding, number, citation, and behavior checks out against `context/source/` (zero unsupported or contradicted claims).
4. INTERNAL CONSISTENCY: free of self-contradictions or broken internal references.
5. OPERATIONAL FITNESS: clear, robust, directly actionable.
6. FINISH: polish and readability.

There is NO hidden rubric or answer key. Never guess what a hidden grader wants.
Respond with a brief `<why>...</why>` explanation followed by a fenced choice block:
```choice
<CANDIDATE_ID>
```
"""

PROMPT_REFLECT_BASE = """\
You are distilling a concise, generalizable Level-2 library lesson (`EXPERIENCE.md`) from the completed task in `context/`.
Inspect `context/winning_diff.txt` and `context/selection_why.md`.
Record only reusable engineering/analytical cues grounded in observable trajectory evidence.
Output:
<experience>
cue: <when this lesson applies>
lesson: <concise guidance>
evidence: <what trajectory contrast supports it>
verdict: <supported|confounded>
confidence: <low|medium|high>
</experience>
"""


_HARNESS_KEYS_BY_LOWER: dict[str, str] = {k.lower(): k for k in DEFAULT_BASE_HARNESS}
_HARNESS_KEYS_BY_SHORTHAND: dict[str, str] = {}
for _hk in DEFAULT_BASE_HARNESS:
    _hm = re.match(r"^(C\d+)_", _hk, re.IGNORECASE)
    if _hm:
        _prefix = _hm.group(1).lower()
        _HARNESS_KEYS_BY_SHORTHAND[_prefix] = _hk
        _HARNESS_KEYS_BY_SHORTHAND[f"{_prefix}.md"] = _hk


def canonicalize_harness_key(raw_key: str) -> str | None:
    """Normalize paths/case/prefix shorthands (`C1`..`C8`) to a canonical `DEFAULT_BASE_HARNESS` key."""
    if not isinstance(raw_key, str):
        return None
    normalized = raw_key.strip().replace("\\", "/")
    if not normalized:
        return None
    name = Path(normalized).name.strip()
    if not name:
        return None
    low = name.lower()
    if low in _HARNESS_KEYS_BY_LOWER:
        return _HARNESS_KEYS_BY_LOWER[low]
    return _HARNESS_KEYS_BY_SHORTHAND.get(low)


def write_harness_tree(harness: dict[str, str], target_dir: Path) -> Path:
    target_dir = Path(target_dir)
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in sorted(harness.items()):
        (target_dir / fname).write_text(content, encoding="utf-8")
    return target_dir


def apply_harness_edits(base: dict[str, str], edits: dict[str, Any]) -> dict[str, str]:
    merged = dict(base)
    if not isinstance(edits, dict):
        return merged
    for k, v in edits.items():
        canon = canonicalize_harness_key(str(k))
        if canon is not None and canon in DEFAULT_BASE_HARNESS and isinstance(v, str) and v.strip():
            merged[canon] = v.strip()
    return merged


def render_harness_system_prompt(harness: dict[str, str]) -> str:
    sections = []
    for k in sorted(harness):
        sections.append(f"## {k}\n{harness[k].strip()}")
    return "\n\n".join(sections)


def parse_harness_edits_reply_detailed(
    reply_text: str,
    *,
    strict_edits: bool = False,
) -> tuple[dict[str, str], str, dict[str, Any]]:
    """Parse proposer/composer JSON reply with key canonicalization and diagnostics."""
    try:
        obj = extract_json_object(reply_text)
    except Exception:
        return (
            {},
            "parse_fallback_keep_base",
            {
                "parse_ok": False,
                "raw_keys": [],
                "applied_keys": [],
                "dropped_keys": [],
                "raw_keys_count": 0,
                "applied_keys_count": 0,
            },
        )

    if not isinstance(obj, dict):
        return (
            {},
            "parse_fallback_keep_base",
            {
                "parse_ok": False,
                "raw_keys": [],
                "applied_keys": [],
                "dropped_keys": [],
                "raw_keys_count": 0,
                "applied_keys_count": 0,
            },
        )

    notes = str(obj.get("notes", ""))
    raw_edits = obj.get("edits")
    if not isinstance(raw_edits, dict):
        return (
            {},
            notes,
            {
                "parse_ok": False,
                "raw_keys": [],
                "applied_keys": [],
                "dropped_keys": [],
                "raw_keys_count": 0,
                "applied_keys_count": 0,
            },
        )

    clean: dict[str, str] = {}
    raw_keys: list[str] = []
    applied_keys: list[str] = []
    dropped_keys: list[str] = []
    for raw_k, v in raw_edits.items():
        raw_k_str = str(raw_k)
        raw_keys.append(raw_k_str)
        if strict_edits:
            canon = raw_k_str if raw_k_str in DEFAULT_BASE_HARNESS else None
        else:
            canon = canonicalize_harness_key(raw_k_str)
        if canon is not None and isinstance(v, str) and v.strip():
            clean[canon] = v
            if canon not in applied_keys:
                applied_keys.append(canon)
        else:
            dropped_keys.append(raw_k_str)

    diag = {
        "parse_ok": True,
        "raw_keys": raw_keys,
        "applied_keys": applied_keys,
        "dropped_keys": dropped_keys,
        "partial_dropped_keys": list(dropped_keys) if (applied_keys and dropped_keys) else [],
        "total_silent_drop": (len(raw_keys) > 0 and len(applied_keys) == 0),
        "raw_keys_count": len(raw_keys),
        "applied_keys_count": len(applied_keys),
    }
    return clean, notes, diag


def parse_harness_edits_reply(reply_text: str) -> tuple[dict[str, str], str]:
    clean, notes, _ = parse_harness_edits_reply_detailed(reply_text)
    return clean, notes


def parse_s0_choice(reply_text: str, valid_ids: set[str]) -> tuple[str, str]:
    """Parse Prompt-5 reply with upstream regexes (`core/selection.py`)."""
    sel_mod = import_upstream_selection()
    m_choice = sel_mod._CHOICE.search(reply_text)
    chosen = m_choice.group(1).strip() if m_choice else ""
    if chosen not in valid_ids:
        # Deterministic fallback to first sorted valid ID if LLM drifted format
        chosen = sorted(valid_ids)[0]
    m_why = sel_mod._WHY.search(reply_text)
    why = m_why.group(1).strip() if m_why else reply_text.strip()[:400]
    return chosen, why


def assign_anonymized_ids(
    labels: list[str],
    *,
    task_id: str,
    seed_salt: str = "default",
) -> dict[str, str]:
    """Return `label -> anon_id` (`A, B, ...`) via upstream SHA-1 deterministic shuffle."""
    sel_mod = import_upstream_selection()
    anon_to_lbl = sel_mod.assign_ids(
        labels, task_id=f"{task_id}:{seed_salt}", k=len(labels), mode="mixed"
    )
    return {lbl: anon for anon, lbl in anon_to_lbl.items()}


@dataclass
class ExperienceLibrary:
    """Level-2 cross-task experience repository R_t (resets to empty per stream)."""

    root_dir: Path
    entries: list[dict[str, Any]] = field(default_factory=list)
    audit_events: list[dict[str, Any]] = field(default_factory=list)

    def reset(self) -> None:
        self.entries.clear()
        self.audit_events.clear()
        if self.root_dir.exists():
            shutil.rmtree(self.root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _persist_ledger_json(self) -> None:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "entries": self.entries,
            "audit_events": self.audit_events,
        }
        (self.root_dir / "experience_ledger.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    def record_audit_event(self, event: dict[str, Any]) -> None:
        """Persist non-durable Level-2 gate decisions (e.g., Gate 1/2/3) to experience_ledger.json."""
        self.audit_events.append(dict(event))
        self._persist_ledger_json()

    def load_from_disk(self) -> None:
        """Load persisted entries/audit log when resuming a partially completed stream."""
        self.entries.clear()
        self.audit_events.clear()
        ledger_path = self.root_dir / "experience_ledger.json"
        if ledger_path.is_file():
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.entries = list(data.get("entries", []))
            self.audit_events = list(data.get("audit_events", []))
            return
        exp_path = self.root_dir / "EXPERIENCE.md"
        if not exp_path.is_file():
            self.root_dir.mkdir(parents=True, exist_ok=True)
            return
        text = exp_path.read_text(encoding="utf-8")
        pattern = re.compile(r"^## Task (\S+) \(verdict=([^)]+)\)\s*$", re.MULTILINE)
        matches = list(pattern.finditer(text))
        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            tid = m.group(1).strip()
            verdict = m.group(2).strip()
            body = text[start:end].strip()
            self.entries.append(
                {
                    "task_id": tid,
                    "verdict": verdict,
                    "quarantined": verdict == "confounded",
                    "body": body,
                }
            )

    def render_experience_md(self, *, exclude_quarantined: bool = False) -> str:
        active = [
            e for e in self.entries if not (exclude_quarantined and e.get("quarantined"))
        ]
        if not active:
            return "# EXPERIENCE.md\n(Empty library R_0)\n"
        blocks = ["# EXPERIENCE.md\n"]
        for e in active:
            blocks.append(
                f"## Task {e['task_id']} (verdict={e['verdict']})\n"
                f"{e['body'].strip()}\n"
            )
        return "\n".join(blocks)

    def write_to_context(
        self,
        context_lib_dir: Path,
        *,
        quarantine_prohibitive: bool = False,
        exclude_quarantined: bool = False,
    ) -> None:
        context_lib_dir.mkdir(parents=True, exist_ok=True)
        text = self.render_experience_md(exclude_quarantined=exclude_quarantined)
        if quarantine_prohibitive:
            text, removed = strip_prohibitive_experience_lines(text)
            (context_lib_dir / "quarantine_removed_count.txt").write_text(
                str(removed), encoding="utf-8"
            )
        (context_lib_dir / "EXPERIENCE.md").write_text(text, encoding="utf-8")

    def add_entry(
        self,
        *,
        task_id: str,
        raw_reflect_reply: str,
        quarantine_enabled: bool,
        had_ablation_contrast: bool,
        exclude_quarantined_on_disk: bool = False,
    ) -> dict[str, Any]:
        m = re.search(r"<experience>(.*?)</experience>", raw_reflect_reply, re.DOTALL | re.IGNORECASE)
        body = m.group(1).strip() if m else raw_reflect_reply.strip()[:800]
        verdict_m = re.search(r"verdict\s*:\s*(\w+)", body, re.IGNORECASE)
        verdict = verdict_m.group(1).lower() if verdict_m else "supported"
        # Programmatic Level-2 Quarantine Gate backup (Inviolability for P1):
        # Prohibitive rules stay quarantined unless verdict=supported AND explicit
        # ablation contrast evidence is cited against a base/skeptical run.
        quarantined = False
        if quarantine_enabled:
            _, prohib_cnt = strip_prohibitive_experience_lines(body)
            ev_m = re.search(r"evidence\s*:(.*)", body, re.IGNORECASE)
            ev_text = ev_m.group(1).lower() if ev_m else ""
            cites_contrast = bool(
                re.search(r"\b(ablat|skep|without|base\s+rollout|contrast|versus|vs\.?)\b", ev_text)
            )
            if prohib_cnt > 0 and (
                verdict != "supported" or not had_ablation_contrast or not cites_contrast
            ):
                verdict = "confounded"
                quarantined = True
                body, _ = strip_prohibitive_experience_lines(body)
                body += "\n# NOTE: Prohibitive rule quarantined as open hypothesis (not durable)."
        entry = {
            "task_id": task_id,
            "verdict": verdict,
            "quarantined": quarantined,
            "body": body,
        }
        self.entries.append(entry)
        self.audit_events.append(dict(entry))
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self._persist_ledger_json()
        (self.root_dir / "EXPERIENCE.md").write_text(
            self.render_experience_md(exclude_quarantined=exclude_quarantined_on_disk),
            encoding="utf-8",
        )
        return entry


def _copy_task_base(task_md: Path, source_dir: Path | None, ws_dir: Path) -> None:
    if ws_dir.exists():
        shutil.rmtree(ws_dir)
    ws_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(task_md, ws_dir / "task.md")
    if source_dir and source_dir.is_dir():
        shutil.copytree(source_dir, ws_dir / "source")


def execute_harness_rollout(
    *,
    harness: dict[str, str],
    task_md: Path,
    source_dir: Path | None,
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    task_id: str,
    condition: str,
    stage: str,
    label: str,
    temperature: float = 0.4,
    max_output_tokens: int = 8192,
) -> str:
    """Execute one agent rollout A(q_t, S_t; M, H) strictly tracking tokens and anti-leakage."""
    _copy_task_base(task_md, source_dir, work_dir)
    ws_blob = serialize_workspace(work_dir, stage=stage)
    system_prompt = render_harness_system_prompt(harness)
    user_prompt = (
        "# WORKSPACE FILES (DATA ONLY)\n\n"
        f"{ws_blob}\n\n"
        "Complete the task specified in `context/task.md` faithfully."
    )
    resp = client.complete(
        user_prompt=user_prompt,
        system_prompt=system_prompt,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        call_label=f"{task_id}:{condition}:{stage}:{label}",
    )
    ledger.record(
        task_id=task_id,
        condition=condition,
        stage=stage,
        label=label,
        model=resp.model,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        cached_tokens=resp.cached_tokens,
        cost_usd=resp.cost_usd,
        latency_ms=resp.latency_ms,
        cached_session=resp.cached_session,
    )
    return resp.text


@dataclass
class Level1PoolResult:
    task_id: str
    pool_policy: str  # "P0", "P1", or "P_v2"
    k: int
    total_rollouts: int
    base_rollouts: dict[str, str]  # base1..basek -> deliverable text
    composed_rollouts: dict[str, str]  # agg1..aggk -> deliverable text
    composed_harnesses: dict[str, dict[str, str]]
    shared_constraints_report: dict[str, Any]
    skep_activated: bool
    probe_edits_count: int = 0
    composed_edits_count: int = 0
    dropped_edit_keys: list[str] = field(default_factory=list)
    partial_dropped_keys: list[str] = field(default_factory=list)
    parse_failures: int = 0
    parsimony_dropped_files: list[str] = field(default_factory=list)
    parsimony_reverted_files: list[str] = field(default_factory=list)
    probe_diagnostics: dict[str, Any] = field(default_factory=dict)
    raw_edit_keys_count: int = 0
    applied_edit_keys_count: int = 0

    def build_selection_candidates(self, pool_kind: str = "mixed") -> dict[str, str]:
        """Return candidate map `label -> deliverable_text`.

        `mixed` (user-approved primary baseline): includes unmodified `base1..basek`
        alongside `agg1..aggk`, matching Prompt 5 in the paper.
        `finals`: includes only `agg1..aggk` (matching upstream `selection_pool()`).
        """
        if pool_kind == "mixed":
            out = dict(self.base_rollouts)
            out.update(self.composed_rollouts)
            return out
        if pool_kind == "finals":
            return dict(self.composed_rollouts)
        raise ValueError(f"Unsupported pool_kind {pool_kind!r}; expected 'mixed' or 'finals'")


def apply_parsimony_guard(
    base_harness: dict[str, str],
    edits: dict[str, str],
    *,
    max_files: int = 2,
    expansion_mult: float = 2.5,
    expansion_pad: int = 300,
) -> tuple[dict[str, str], list[str], list[str]]:
    """Deterministic parsimony guard for P_v2 agg2: enforce per-file ceiling and M_max=2."""
    kept: dict[str, str] = {}
    reverted_files: list[str] = []
    dropped_files: list[str] = []

    for key in sorted(edits):
        val = edits[key].strip()
        base_val = base_harness.get(key, "").strip()
        if not val or val == base_val:
            continue
        ceiling = max(int(len(base_harness.get(key, "")) * expansion_mult), len(base_harness.get(key, "")) + expansion_pad)
        if len(val) > ceiling:
            reverted_files.append(key)
            continue
        kept[key] = val

    if len(kept) > max_files:
        ranked = sorted(
            kept.keys(),
            key=lambda k: (abs(len(kept[k]) - len(base_harness.get(k, ""))), k),
        )
        keep_set = set(ranked[:max_files])
        for k in ranked[max_files:]:
            dropped_files.append(k)
        kept = {k: kept[k] for k in sorted(keep_set)}

    return kept, dropped_files, reverted_files


def generate_level1_pool(
    *,
    task_id: str,
    task_md: Path,
    source_dir: Path | None,
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    condition: str,
    pool_policy: str,  # "P0", "P1", "P_v2", or "P0_L2"
    k: int = 4,
    library: ExperienceLibrary | None = None,
    base_harness: dict[str, str] | None = None,
    rollout_temperature: float = 0.4,
    proposer_temperature: float = 0.3,
    strict_edits: bool = False,
) -> Level1PoolResult:
    """Run exact 4k iso-rollout parallel Harness2 Level-1 loop (P0, P1, P_v2, or P0_L2)."""
    if pool_policy not in ("P0", "P1", "P_v2", "P0_L2"):
        raise ValueError(
            f"pool_policy must be 'P0', 'P1', 'P_v2', or 'P0_L2', got {pool_policy!r}"
        )
    if k < 1:
        raise ValueError("k must be >= 1")

    work_dir = Path(work_dir)
    task_md_text = Path(task_md).read_text(encoding="utf-8")
    base_h = dict(base_harness or DEFAULT_BASE_HARNESS)
    write_harness_tree(base_h, work_dir / "base_harness")

    # 1. k base rollouts under unmodified H_0
    base_rollouts: dict[str, str] = {}
    for i in range(1, k + 1):
        lbl = f"base{i}"
        base_rollouts[lbl] = execute_harness_rollout(
            harness=base_h,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=work_dir / f"rollout_{lbl}",
            client=client,
            ledger=ledger,
            task_id=task_id,
            condition=condition,
            stage="base",
            label=lbl,
            temperature=rollout_temperature,
        )

    # 2. 2k Propose (INV_1..k, DOM_1..k) + 2k Probe rollouts
    p1_plan = build_p1_parallel_plan(k=k)
    probe_harnesses: dict[str, dict[str, str]] = {}
    probe_deliverables: dict[str, str] = {}
    probe_harness_dirs: dict[str, Path] = {}
    dropped_edit_keys: list[str] = []
    partial_dropped_keys: list[str] = []
    parse_failures = 0
    raw_edit_keys_count = 0
    applied_edit_keys_count = 0

    for slot in p1_plan["propose_slots"]:
        lbl = slot["label"]
        dim = slot["dim"]
        is_skep_prop = pool_policy in ("P1", "P_v2") and slot["role"] == "skep_propose"
        prop_ws = work_dir / f"propose_{lbl}"
        _copy_task_base(task_md, source_dir, prop_ws)
        write_harness_tree(base_h, prop_ws / "base_harness")
        br_dir = prop_ws / "base_rollouts"
        br_dir.mkdir(exist_ok=True)
        for bl, btxt in base_rollouts.items():
            (br_dir / f"{bl}.md").write_text(btxt, encoding="utf-8")
        if library is not None:
            library.write_to_context(
                prop_ws / "library",
                quarantine_prohibitive=(is_skep_prop or pool_policy in ("P_v2", "P0_L2")),
                exclude_quarantined=(pool_policy in ("P_v2", "P0_L2")),
            )

        dim_desc = (
            "Task-invariant engineering/verification discipline"
            if dim == "INV"
            else "Domain-specific analysis/structure for this task family"
        )
        base_mission = PROMPT_PROPOSE_STANDARD.format(dim=dim, dim_desc=dim_desc)
        mission = (
            build_skep_propose_prompt(base_mission) if is_skep_prop else base_mission
        )
        stage_name = "skep" if is_skep_prop else "propose"
        llm_fn = make_workspace_llm_callable(
            client,
            ledger,
            task_id=task_id,
            condition=condition,
            stage=stage_name,
            temperature=proposer_temperature,
            response_mime_type="application/json",
        )
        reply = llm_fn(mission, prop_ws, f"propose.{lbl}")
        (prop_ws / "raw_reply.txt").write_text(reply, encoding="utf-8")
        edits, _, diag = parse_harness_edits_reply_detailed(reply, strict_edits=strict_edits)
        if not diag["parse_ok"]:
            parse_failures += 1
        raw_edit_keys_count += int(diag.get("raw_keys_count", 0))
        applied_edit_keys_count += int(diag.get("applied_keys_count", 0))
        dropped_edit_keys.extend(diag["dropped_keys"])
        if diag.get("partial_dropped_keys"):
            partial_dropped_keys.extend(diag["partial_dropped_keys"])
        if strict_edits and diag.get("total_silent_drop"):
            raise ValueError(
                f"Strict edits total silent drop in propose.{lbl}: raw={diag['raw_keys']}, dropped={diag['dropped_keys']}"
            )
        cand_h = apply_harness_edits(base_h, edits)
        probe_harnesses[lbl] = cand_h
        probe_harness_dirs[lbl] = write_harness_tree(cand_h, work_dir / "probe_harnesses" / lbl)

        probe_deliverables[lbl] = execute_harness_rollout(
            harness=cand_h,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=work_dir / f"rollout_{lbl}",
            client=client,
            ledger=ledger,
            task_id=task_id,
            condition=condition,
            stage="probe",
            label=lbl,
            temperature=rollout_temperature,
        )

    probe_edits_count = sum(
        1
        for h in probe_harnesses.values()
        for hk, hv in h.items()
        if hv != base_h.get(hk)
    )

    # 3. Deterministic 0-token shared-constraint extraction (+ probe_diagnostics for P_v2)
    shared_report = extract_shared_constraints(base_h, probe_harnesses)
    (work_dir / "shared_constraints.json").write_text(
        json.dumps(shared_report, indent=2) + "\n", encoding="utf-8"
    )
    probe_diag: dict[str, Any] = {}
    if pool_policy == "P_v2":
        probe_diag = build_probe_diagnostics(
            base_h, base_rollouts, probe_harnesses, probe_deliverables, task_md_text
        )
        (work_dir / "probe_diagnostics.json").write_text(
            json.dumps(probe_diag, indent=2) + "\n", encoding="utf-8"
        )
    p1_plan = build_p1_parallel_plan(k=k, shared_constraints=shared_report)

    # 4. k Compose (agg1..aggk) + k Final rollouts
    composed_harnesses: dict[str, dict[str, str]] = {}
    composed_rollouts: dict[str, str] = {}
    skep_activated = False
    parsimony_dropped_files: list[str] = []
    parsimony_reverted_files: list[str] = []

    for idx, slot in enumerate(p1_plan["compose_slots"], start=1):
        lbl = slot["label"]
        is_parsimony_agg2 = (
            pool_policy == "P_v2" and k >= 2 and lbl == f"agg{k}" and probe_edits_count > 0
        )
        is_skep_comp = (
            (pool_policy == "P1" and slot["role"] == "skep_compose")
            or (pool_policy == "P_v2" and slot["role"] == "skep_compose")
            or is_parsimony_agg2
        )
        if is_skep_comp:
            skep_activated = True
        comp_ws = work_dir / f"compose_{lbl}"
        _copy_task_base(task_md, source_dir, comp_ws)
        write_harness_tree(base_h, comp_ws / "base_harness")
        br_dir = comp_ws / "base_rollouts"
        br_dir.mkdir(exist_ok=True)
        for bl, btxt in base_rollouts.items():
            (br_dir / f"{bl}.md").write_text(btxt, encoding="utf-8")
        pr_dir = comp_ws / "probes"
        pr_dir.mkdir(exist_ok=True)
        for pl, ptxt in probe_deliverables.items():
            p_sub = pr_dir / pl
            write_harness_tree(probe_harnesses[pl], p_sub / "harness")
            (p_sub / "deliverable.md").write_text(ptxt, encoding="utf-8")
        base_compose_mission = PROMPT_COMPOSE_STANDARD.format(slot=idx, k=k)
        if pool_policy == "P_v2":
            (comp_ws / "probe_diagnostics.json").write_text(
                json.dumps(probe_diag, indent=2) + "\n", encoding="utf-8"
            )
        if is_parsimony_agg2:
            (comp_ws / "shared_constraints.json").write_text(
                json.dumps(shared_report, indent=2) + "\n", encoding="utf-8"
            )
            mission = build_skep_parsimony_compose_prompt(
                base_compose_mission, probe_diag, shared_report
            )
        elif is_skep_comp:
            (comp_ws / "shared_constraints.json").write_text(
                json.dumps(shared_report, indent=2) + "\n", encoding="utf-8"
            )
            mission = build_skep_compose_prompt(base_compose_mission, shared_report)
        else:
            mission = base_compose_mission

        stage_name = "skep" if is_skep_comp else "compose"
        llm_fn = make_workspace_llm_callable(
            client,
            ledger,
            task_id=task_id,
            condition=condition,
            stage=stage_name,
            temperature=proposer_temperature,
            response_mime_type="application/json",
        )
        reply = llm_fn(mission, comp_ws, f"compose.{lbl}")
        (comp_ws / "raw_reply.txt").write_text(reply, encoding="utf-8")
        edits, _, diag = parse_harness_edits_reply_detailed(reply, strict_edits=strict_edits)
        if not diag["parse_ok"]:
            parse_failures += 1
        raw_edit_keys_count += int(diag.get("raw_keys_count", 0))
        applied_edit_keys_count += int(diag.get("applied_keys_count", 0))
        dropped_edit_keys.extend(diag["dropped_keys"])
        if diag.get("partial_dropped_keys"):
            partial_dropped_keys.extend(diag["partial_dropped_keys"])
        if strict_edits and diag.get("total_silent_drop"):
            raise ValueError(
                f"Strict edits total silent drop in compose.{lbl}: raw={diag['raw_keys']}, dropped={diag['dropped_keys']}"
            )
        if is_parsimony_agg2 and edits:
            edits, p_dropped, p_reverted = apply_parsimony_guard(base_h, edits)
            parsimony_dropped_files.extend(p_dropped)
            parsimony_reverted_files.extend(p_reverted)
        comp_h = apply_harness_edits(base_h, edits)
        composed_harnesses[lbl] = comp_h
        write_harness_tree(comp_h, work_dir / "composed_harnesses" / lbl)

        composed_rollouts[lbl] = execute_harness_rollout(
            harness=comp_h,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=work_dir / f"rollout_{lbl}",
            client=client,
            ledger=ledger,
            task_id=task_id,
            condition=condition,
            stage="compose",
            label=lbl,
            temperature=rollout_temperature,
        )
        cr_dir = work_dir / "composed_rollouts"
        cr_dir.mkdir(exist_ok=True)
        (cr_dir / f"{lbl}.md").write_text(composed_rollouts[lbl], encoding="utf-8")

    composed_edits_count = sum(
        1
        for h in composed_harnesses.values()
        for hk, hv in h.items()
        if hv != base_h.get(hk)
    )

    return Level1PoolResult(
        task_id=task_id,
        pool_policy=pool_policy,
        k=k,
        total_rollouts=4 * k,
        base_rollouts=base_rollouts,
        composed_rollouts=composed_rollouts,
        composed_harnesses=composed_harnesses,
        shared_constraints_report=shared_report,
        skep_activated=skep_activated,
        probe_edits_count=probe_edits_count,
        composed_edits_count=composed_edits_count,
        dropped_edit_keys=dropped_edit_keys,
        partial_dropped_keys=partial_dropped_keys,
        parse_failures=parse_failures,
        parsimony_dropped_files=parsimony_dropped_files,
        parsimony_reverted_files=parsimony_reverted_files,
        probe_diagnostics=probe_diag,
        raw_edit_keys_count=raw_edit_keys_count,
        applied_edit_keys_count=applied_edit_keys_count,
    )


def run_s0_selection(
    *,
    task_id: str,
    task_md: Path,
    source_dir: Path | None,
    anon_candidates: dict[str, str],
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    condition: str,
) -> tuple[str, str]:
    """Run baseline Prompt-5 lexicographic selector S0 on anonymized candidates."""
    ws = Path(work_dir) / "select_s0"
    _copy_task_base(task_md, source_dir, ws)
    cand_dir = ws / "candidates"
    cand_dir.mkdir(exist_ok=True)
    for cid, text in sorted(anon_candidates.items()):
        (cand_dir / f"{cid}.md").write_text(text, encoding="utf-8")
    assert_session_clean(ws, stage="select")
    llm_fn = make_workspace_llm_callable(
        client,
        ledger,
        task_id=task_id,
        condition=condition,
        stage="select",
        temperature=0.0,
    )
    ids_str = ", ".join(sorted(anon_candidates))
    mission = PROMPT_SELECT_S0 + f"\nAvailable candidate IDs: {ids_str}\n"
    raw = llm_fn(mission, ws, "selector.s0")
    return parse_s0_choice(raw, set(anon_candidates.keys()))


def run_s1_s2_selection(
    *,
    task_id: str,
    task_md: Path,
    source_dir: Path | None,
    anon_candidates: dict[str, str],
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    condition: str,
    params: SelectorParams | None = None,
    precomputed_delta: DeltaResult | None = None,
    max_json_retries: int = 2,
    retry_log: list[dict[str, Any]] | None = None,
) -> AdaptiveSelectionRun:
    """Run Stage-1 isolated Δ + Stage-2 blind Eval-MC + Stage-3 deterministic S1 & S2."""
    delta_llm = make_workspace_llm_callable(
        client,
        ledger,
        task_id=task_id,
        condition=condition,
        stage="delta",
        temperature=0.0,
    )
    eval_llm = make_workspace_llm_callable(
        client,
        ledger,
        task_id=task_id,
        condition=condition,
        stage="eval_mc",
        temperature=0.0,
    )

    def _dispatch(mission: str, ws: Path, label: str) -> str:
        if label.startswith("delta"):
            return delta_llm(mission, ws, label)
        return eval_llm(mission, ws, label)

    return run_adaptive_selection(
        task_md=task_md,
        source_dir=source_dir,
        candidate_artifacts=anon_candidates,
        work_dir=Path(work_dir) / "select_adaptive",
        llm_call=_dispatch,
        params=params,
        precomputed_delta=precomputed_delta,
        max_json_retries=max_json_retries,
        retry_log=retry_log,
    )


def run_s0g_or_v2_selection(
    *,
    selector_mode: str,  # "S0G" or "S_v2"
    task_id: str,
    task_md: Path,
    source_dir: Path | None,
    anon_candidates: dict[str, str],
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    condition: str,
) -> ListwiseV2Result:
    """Run Phase v2 listwise selector (`S0G` or `S_v2`) with static gate & tau_det."""
    return run_listwise_v2_selection(
        mode=selector_mode,
        task_id=task_id,
        task_md=task_md,
        source_dir=source_dir,
        anon_candidates=anon_candidates,
        work_dir=work_dir,
        client=client,
        ledger=ledger,
        condition=condition,
        base_s0_prompt=PROMPT_SELECT_S0,
    )


def _apply_l2_gate3_downgrade(
    entry: dict[str, Any],
    library: ExperienceLibrary,
    *,
    reason: str,
    exclude_quarantined_on_disk: bool = False,
) -> dict[str, Any]:
    """Deterministically downgrade a reflected entry to verdict=confounded, confidence=low."""
    body = entry["body"]
    body, _ = strip_prohibitive_experience_lines(body)
    if re.search(r"verdict\s*:", body, re.IGNORECASE):
        body = re.sub(r"verdict\s*:\s*\S+", "verdict: confounded", body, flags=re.IGNORECASE)
    else:
        body += "\nverdict: confounded"
    if re.search(r"confidence\s*:", body, re.IGNORECASE):
        body = re.sub(r"confidence\s*:\s*\S+", "confidence: low", body, flags=re.IGNORECASE)
    else:
        body += "\nconfidence: low"
    body += f"\n# L2-GATE-3 QUARANTINED: {reason}"

    entry["verdict"] = "confounded"
    entry["confidence"] = "low"
    entry["quarantined"] = True
    entry["body"] = body
    if library.entries and library.entries[-1] is entry:
        if library.audit_events and library.audit_events[-1].get("task_id") == entry.get("task_id"):
            library.audit_events[-1] = dict(entry)
        library.root_dir.mkdir(parents=True, exist_ok=True)
        library._persist_ledger_json()
        (library.root_dir / "EXPERIENCE.md").write_text(
            library.render_experience_md(exclude_quarantined=exclude_quarantined_on_disk),
            encoding="utf-8",
        )
    return entry


def evaluate_l2_structural_precheck(
    *,
    winning_label: str,
    winning_harness: dict[str, str],
    base_harness: dict[str, str],
    task_md_text: str | None = None,
    winning_deliverable: str | None = None,
    base_deliverables: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Deterministic (0 LLM tokens) L2-Gate 1 & L2-Gate 2 structural precheck for P_v2."""
    diff_metrics = compute_harness_diff_metrics(base_harness, winning_harness)

    # L2-Gate 1: delivery validity & no newly introduced undefined_names
    if task_md_text is not None and winning_deliverable is not None:
        win_static = evaluate_candidate_static(winning_deliverable, task_md_text)
        base_undef_union: set[str] = set()
        base_had_static_failure = False
        if base_deliverables:
            for btxt in base_deliverables.values():
                bev = evaluate_candidate_static(btxt, task_md_text)
                if bev["g_hard"]:
                    base_undef_union.update(bev["f_static"].get("undefined_names", []))
                else:
                    base_had_static_failure = True
                if bev["f_static"].get("undefined_names"):
                    base_had_static_failure = True
        win_undef = set(win_static["f_static"].get("undefined_names", []))
        new_undef = sorted(win_undef - base_undef_union)
        if not win_static["g_hard"] or new_undef:
            return {
                "gate": "L2-Gate 1",
                "allow_reflect": False,
                "verdict": "rejected_invalid_delivery",
                "quarantined": True,
                "new_undefined_names": new_undef,
                "g_hard": win_static["g_hard"],
                "diff_metrics": diff_metrics,
                "base_had_static_failure": base_had_static_failure,
            }
    else:
        base_had_static_failure = False

    # L2-Gate 2: base retained or empty harness diff
    if winning_label.startswith("base") or diff_metrics["files_modified"] == 0:
        return {
            "gate": "L2-Gate 2",
            "allow_reflect": False,
            "verdict": "base_retained",
            "quarantined": False,
            "new_undefined_names": [],
            "g_hard": True,
            "diff_metrics": diff_metrics,
            "base_had_static_failure": base_had_static_failure,
        }

    return {
        "gate": "PASS",
        "allow_reflect": True,
        "verdict": "pending_reflect",
        "quarantined": False,
        "new_undefined_names": [],
        "g_hard": True,
        "diff_metrics": diff_metrics,
        "base_had_static_failure": base_had_static_failure,
    }


def run_level2_reflection(
    *,
    task_id: str,
    winning_label: str,
    winning_harness: dict[str, str],
    base_harness: dict[str, str],
    selection_why: str,
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    condition: str,
    library: ExperienceLibrary,
    quarantine_enabled: bool,
    had_ablation_contrast: bool,
    pool_policy: str = "P0",
    task_md_text: str | None = None,
    winning_deliverable: str | None = None,
    base_deliverables: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Distill winning harness trajectory into Level-2 library R_{t+1}."""
    use_structural_gates = pool_policy in ("P_v2", "P0_L2")
    if use_structural_gates:
        pre = evaluate_l2_structural_precheck(
            winning_label=winning_label,
            winning_harness=winning_harness,
            base_harness=base_harness,
            task_md_text=task_md_text,
            winning_deliverable=winning_deliverable,
            base_deliverables=base_deliverables,
        )
        if not pre["allow_reflect"]:
            gate_rec = {
                "task_id": task_id,
                "verdict": pre["verdict"],
                "quarantined": pre["quarantined"],
                "appended": False,
                "confidence": "low" if pre["quarantined"] else "n/a",
                "new_undefined_names": pre["new_undefined_names"],
                "diff_metrics": pre["diff_metrics"],
                "body": "",
            }
            library.record_audit_event(gate_rec)
            return gate_rec
    else:
        pre = None

    ws = Path(work_dir) / "reflect"
    if ws.exists():
        shutil.rmtree(ws)
    ws.mkdir(parents=True, exist_ok=True)
    diff_lines = []
    for k in sorted(DEFAULT_BASE_HARNESS):
        if winning_harness.get(k, "") != base_harness.get(k, ""):
            diff_lines.append(f"--- base/{k}\n+++ winner/{k}\n{winning_harness.get(k, '')}\n")
    (ws / "winning_diff.txt").write_text(
        "\n".join(diff_lines) if diff_lines else "(KEEP_BASE — no harness diff)\n",
        encoding="utf-8",
    )
    (ws / "selection_why.md").write_text(
        f"Winner label: {winning_label}\n\n{selection_why}\n", encoding="utf-8"
    )
    assert_session_clean(ws, stage="reflect")
    effective_quarantine = quarantine_enabled or use_structural_gates
    mission = (
        build_quarantined_reflect_prompt(PROMPT_REFLECT_BASE)
        if effective_quarantine
        else PROMPT_REFLECT_BASE
    )
    llm_fn = make_workspace_llm_callable(
        client,
        ledger,
        task_id=task_id,
        condition=condition,
        stage="reflect",
        temperature=0.0,
    )
    raw = llm_fn(mission, ws, "reflect.experience")
    entry = library.add_entry(
        task_id=task_id,
        raw_reflect_reply=raw,
        quarantine_enabled=effective_quarantine,
        had_ablation_contrast=had_ablation_contrast,
        exclude_quarantined_on_disk=use_structural_gates,
    )

    if use_structural_gates:
        assert pre is not None
        diff_m = pre["diff_metrics"]
        exceeds_parsimony = (
            diff_m["files_modified"] > 2 or diff_m["max_component_expansion_ratio"] > 2.5
        )
        _, body_prohib_cnt = strip_prohibitive_experience_lines(entry["body"])
        adds_prohibitive = diff_m["prohibitive_hits_count"] > 0 or body_prohib_cnt > 0
        ev_m = re.search(r"evidence\s*:(.*)", entry["body"], re.IGNORECASE)
        ev_text = ev_m.group(1).lower() if ev_m else ""
        cites_contrast = bool(
            re.search(r"\b(ablat|skep|without|base\s+rollout|contrast|versus|vs\.?)\b", ev_text)
        )
        has_base_failure_contrast = bool(pre["base_had_static_failure"]) or (
            had_ablation_contrast and cites_contrast
        )
        if exceeds_parsimony:
            entry = _apply_l2_gate3_downgrade(
                entry,
                library,
                reason=f"parsimony_exceeded(files={diff_m['files_modified']},ratio={diff_m['max_component_expansion_ratio']})",
                exclude_quarantined_on_disk=True,
            )
        elif adds_prohibitive and not has_base_failure_contrast:
            entry = _apply_l2_gate3_downgrade(
                entry,
                library,
                reason="prohibitive_rule_without_base_failure_contrast",
                exclude_quarantined_on_disk=True,
            )
        entry["diff_metrics"] = diff_m
        entry["appended"] = True

    return entry
