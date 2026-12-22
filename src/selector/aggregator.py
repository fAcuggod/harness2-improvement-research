"""Stage 3: Deterministic Multi-Criteria Aggregator (S1 fixed vs S2 adaptive, 0 LLM tokens)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..guards.token_ledger import sha256_file

COVERAGE_STATUS_SCORE: dict[str, float] = {
    "verified": 1.0,
    "partial": 0.5,
    "missing": 0.0,
    "contradicted": 0.0,
}


@dataclass(frozen=True)
class SelectorParams:
    """Pre-registered a priori weights (tunable ONLY on dev/, then frozen via SHA-256)."""

    # Order: (s_conf, s_fid, s_cov_eff, s_cons, s_fit)
    w_fixed: tuple[float, float, float, float, float] = (0.25, 0.25, 0.30, 0.10, 0.10)
    w_strict: tuple[float, float, float, float, float] = (0.35, 0.30, 0.15, 0.10, 0.10)
    w_open: tuple[float, float, float, float, float] = (0.10, 0.25, 0.45, 0.10, 0.10)
    lambda_h: float = 1.5
    gamma: float = 0.25
    tie_eps: float = 0.002
    tie_min_len_ratio: float = 1.5
    strict_conf_gate_margin: float = 0.10

    def validate(self) -> None:
        for name, vec in (
            ("w_fixed", self.w_fixed),
            ("w_strict", self.w_strict),
            ("w_open", self.w_open),
        ):
            if len(vec) != 5 or any(w < 0 for w in vec):
                raise ValueError(f"{name} must be 5 non-negative weights")
            if abs(sum(vec) - 1.0) > 1e-6:
                raise ValueError(f"{name} must sum to 1.0, got {sum(vec):.6f}")
        if (
            self.lambda_h < 0
            or self.gamma < 0
            or self.tie_eps < 0
            or self.tie_min_len_ratio < 1.0
            or self.strict_conf_gate_margin < 0
        ):
            raise ValueError(
                "lambda_h, gamma, tie_eps, strict_conf_gate_margin must be non-negative and tie_min_len_ratio >= 1.0"
            )

    def weights_for(self, mode: str, tau: float) -> tuple[float, float, float, float, float]:
        if mode == "S1":
            return self.w_fixed
        if mode == "S2":
            if not (0.0 <= tau <= 1.0):
                raise ValueError(f"tau must be in [0, 1], got {tau}")
            return tuple(
                (1.0 - tau) * ws + tau * wo for ws, wo in zip(self.w_strict, self.w_open)
            )
        raise ValueError(f"Unknown deterministic selector mode {mode!r}; expected 'S1' or 'S2'")

    @classmethod
    def from_frozen_json(cls, path: Path, expected_sha256: str | None = None) -> "SelectorParams":
        path = Path(path)
        if expected_sha256 is not None:
            actual = sha256_file(path)
            if actual != expected_sha256:
                raise ValueError(
                    f"Frozen selector params SHA-256 mismatch: expected {expected_sha256}, got {actual}"
                )
        data = json.loads(path.read_text(encoding="utf-8"))
        params = cls(
            w_fixed=tuple(data["w_fixed"]),
            w_strict=tuple(data["w_strict"]),
            w_open=tuple(data["w_open"]),
            lambda_h=float(data["lambda_h"]),
            gamma=float(data["gamma"]),
            tie_eps=float(data.get("tie_eps", 0.002)),
            tie_min_len_ratio=float(data.get("tie_min_len_ratio", 1.5)),
            strict_conf_gate_margin=float(data.get("strict_conf_gate_margin", 0.10)),
        )
        params.validate()
        return params

    def save(self, path: Path) -> str:
        self.validate()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        return sha256_file(path)


@dataclass(frozen=True)
class CandidateScore:
    anon_id: str
    g_viable: bool
    s_conf: float
    s_fid: float
    s_cov: float
    p_halluc: float
    s_cov_eff: float
    s_cons: float
    s_fit: float
    total_score: float
    length_chars: int
    key_strength: str
    key_defect: str


@dataclass(frozen=True)
class AggregationResult:
    mode: str
    tau: float
    task_regime: str
    weights: tuple[float, float, float, float, float]
    chosen_id: str
    runner_up_id: str | None
    used_tie_breaker: bool
    scores: dict[str, CandidateScore]

    def render_prompt5_compatible_reply(self) -> str:
        """Render exact `<why>...</why>` + fenced ```choice``` block parsed by core/selection.py."""
        win = self.scores[self.chosen_id]
        lines = [
            f"Mode={self.mode} (tau={self.tau:.2f}, regime={self.task_regime}), "
            f"weights(conf,fid,cov,cons,fit)={tuple(round(w, 3) for w in self.weights)}.",
            f"Winner {win.anon_id}: J={win.total_score:.4f} "
            f"(conf={win.s_conf:.2f}, fid={win.s_fid:.2f}, cov_eff={win.s_cov_eff:.2f}, "
            f"halluc={win.p_halluc:.2f}). Strength: {win.key_strength or 'n/a'}.",
        ]
        if self.runner_up_id is not None:
            ru = self.scores[self.runner_up_id]
            tb = " (resolved by anti-verbosity tie-breaker)" if self.used_tie_breaker else ""
            lines.append(
                f"Runner-up {ru.anon_id}: J={ru.total_score:.4f} "
                f"(conf={ru.s_conf:.2f}, fid={ru.s_fid:.2f}, cov_eff={ru.s_cov_eff:.2f}, "
                f"halluc={ru.p_halluc:.2f}){tb}. Cost: {ru.key_defect or 'lower weighted score'}."
            )
        why_body = "\n".join(lines[:6])
        return f"<why>\n{why_body}\n</why>\n\n```choice\n{self.chosen_id}\n```\n"


def _clamp01(value: float, field: str) -> float:
    v = float(value)
    if not (0.0 <= v <= 1.0):
        raise ValueError(f"{field} must be in [0, 1], got {v}")
    return v


def aggregate_scores(
    precommit_spec: dict[str, Any],
    scores_matrix: dict[str, Any],
    *,
    mode: str = "S2",
    params: SelectorParams | None = None,
    candidate_lengths: dict[str, int] | None = None,
) -> AggregationResult:
    """Deterministically rank anonymized candidates from Stage-1 spec + Stage-2 scores."""
    params = params or SelectorParams()
    params.validate()

    if scores_matrix.get("schema_version") != "eval-mc-v1":
        raise ValueError(f"Unexpected scores_matrix schema: {scores_matrix.get('schema_version')!r}")

    tau = float(precommit_spec["tau"])
    regime = str(precommit_spec["task_regime"])
    u_cov_ids = [item["id"] for item in precommit_spec["U_cov"]]
    if not u_cov_ids:
        raise ValueError("precommit_spec.U_cov must be non-empty")

    weights = params.weights_for(mode, tau)
    raw_cands = scores_matrix.get("candidates")
    if not isinstance(raw_cands, dict) or not raw_cands:
        raise ValueError("scores_matrix.candidates must be a non-empty dict")

    lengths = candidate_lengths or {}
    computed: dict[str, CandidateScore] = {}

    for anon_id, entry in raw_cands.items():
        g_viable = bool(entry["g_viable"])
        checklist = entry.get("coverage_checklist") or {}
        cov_sum = 0.0
        for cid in u_cov_ids:
            cell = checklist.get(cid)
            status = str(cell.get("status", "missing")).strip().lower() if isinstance(cell, dict) else "missing"
            if status not in COVERAGE_STATUS_SCORE:
                raise ValueError(f"Invalid coverage status {status!r} for {anon_id}.{cid}")
            cov_sum += COVERAGE_STATUS_SCORE[status]
        s_cov = cov_sum / len(u_cov_ids)

        claims_checked = max(1, int(entry["claims_checked"]))
        claims_unsupported = max(0, int(entry["claims_unsupported"]))
        p_halluc = min(1.0, claims_unsupported / claims_checked)
        s_cov_eff = s_cov * max(0.0, 1.0 - params.lambda_h * p_halluc)

        s_conf = _clamp01(entry["s_conf"], f"{anon_id}.s_conf")
        s_fid = _clamp01(entry["s_fid"], f"{anon_id}.s_fid")
        s_cons = _clamp01(entry["s_cons"], f"{anon_id}.s_cons")
        s_fit = _clamp01(entry["s_fit"], f"{anon_id}.s_fit")

        vec = (s_conf, s_fid, s_cov_eff, s_cons, s_fit)
        total = sum(w * s for w, s in zip(weights, vec)) - params.gamma * p_halluc

        computed[anon_id] = CandidateScore(
            anon_id=anon_id,
            g_viable=g_viable,
            s_conf=s_conf,
            s_fid=s_fid,
            s_cov=s_cov,
            p_halluc=p_halluc,
            s_cov_eff=s_cov_eff,
            s_cons=s_cons,
            s_fit=s_fit,
            total_score=total,
            length_chars=int(lengths.get(anon_id, 0)),
            key_strength=str(entry.get("key_strength", "")).strip()[:120],
            key_defect=str(entry.get("key_defect", "")).strip()[:120],
        )

    # Hard Viability Gate: restrict to viable candidates if at least one exists
    viable = [cs for cs in computed.values() if cs.g_viable]
    active = viable if viable else list(computed.values())
    # S2 strict-contract conformance gate: prevent high s_cov/s_fit from overriding strict compliance
    if mode == "S2" and tau <= 0.25 and active:
        max_conf = max(c.s_conf for c in active)
        gated = [
            c
            for c in active
            if c.s_conf >= max_conf - params.strict_conf_gate_margin - 1e-12
        ]
        if gated:
            active = gated
    active.sort(key=lambda c: (-c.total_score, c.anon_id))

    top_cand = active[0]
    top_score = top_cand.total_score
    near_top = [
        c
        for c in active
        if (top_score - c.total_score) <= params.tie_eps
        or (
            (top_score - c.total_score) <= 0.01
            and (top_cand.length_chars / max(1, c.length_chars)) >= params.tie_min_len_ratio
        )
    ]

    used_tie_breaker = len(near_top) > 1
    if used_tie_breaker:
        # Anti-verbosity deterministic tie-breaker: higher s_fid -> higher s_conf -> shorter length -> anon_id
        near_top.sort(key=lambda c: (-c.s_fid, -c.s_conf, c.length_chars, c.anon_id))
        winner = near_top[0]
        remaining = [c for c in active if c.anon_id != winner.anon_id]
        runner_up = remaining[0].anon_id if remaining else None
    else:
        winner = active[0]
        runner_up = active[1].anon_id if len(active) > 1 else None

    return AggregationResult(
        mode=mode,
        tau=tau,
        task_regime=regime,
        weights=weights,
        chosen_id=winner.anon_id,
        runner_up_id=runner_up,
        used_tie_breaker=used_tie_breaker,
        scores=computed,
    )
