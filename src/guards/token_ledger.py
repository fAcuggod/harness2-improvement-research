"""Strict append-only ISO-Token & Cost Ledger with hard caps (Inviolability Rule 3)."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


VALID_STAGES: tuple[str, ...] = (
    "base",
    "propose",
    "probe",
    "compose",
    "skep",
    "delta",
    "eval_mc",
    "select",
    "reflect",
)


class TokenCapExceededError(RuntimeError):
    """Raised when a task or run exceeds its configured hard token budget."""


class BudgetCapExceededError(RuntimeError):
    """Raised when cumulative USD spend exceeds the configured hard dollar cap."""


def sha256_file(path: Path) -> str:
    """Compute canonical SHA-256 hex digest of a file (for frozen configs & manifests)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class TokenEvent:
    ts_utc: float
    run_id: str
    task_id: str
    condition: str
    stage: str
    label: str
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    cached_session: bool = False

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class TokenLedger:
    """Append-only token & cost tracker with hard caps and Pareto summaries."""

    def __init__(
        self,
        log_path: Path,
        *,
        run_id: str,
        max_tokens_per_task: int | None = None,
        max_usd_per_run: float | None = None,
    ) -> None:
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.max_tokens_per_task = max_tokens_per_task
        self.max_usd_per_run = max_usd_per_run
        self._events: list[TokenEvent] = []
        self._tokens_by_task: dict[str, int] = {}
        self._usd_total: float = 0.0
        self._lock = threading.Lock()

    def record(
        self,
        *,
        task_id: str,
        condition: str,
        stage: str,
        label: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int = 0,
        cost_usd: float = 0.0,
        latency_ms: int = 0,
        cached_session: bool = False,
    ) -> TokenEvent:
        if stage not in VALID_STAGES:
            raise ValueError(f"Unknown stage {stage!r}; expected one of {VALID_STAGES}")
        if input_tokens < 0 or output_tokens < 0 or cached_tokens < 0 or cost_usd < 0:
            raise ValueError("Token counts and USD cost must be non-negative")

        ev = TokenEvent(
            ts_utc=time.time(),
            run_id=self.run_id,
            task_id=task_id,
            condition=condition,
            stage=stage,
            label=label,
            model=model,
            input_tokens=int(input_tokens),
            output_tokens=int(output_tokens),
            cached_tokens=int(cached_tokens),
            cost_usd=float(cost_usd),
            latency_ms=int(latency_ms),
            cached_session=bool(cached_session),
        )
        with self._lock:
            # Always persist append-only BEFORE raising cap errors so spend is never hidden.
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(ev), sort_keys=True) + "\n")

            self._events.append(ev)
            scope_key = f"{condition}::{task_id}"
            self._tokens_by_task[scope_key] = self._tokens_by_task.get(scope_key, 0) + ev.total_tokens
            self._usd_total += ev.cost_usd

            if (
                self.max_tokens_per_task is not None
                and self._tokens_by_task[scope_key] > self.max_tokens_per_task
            ):
                raise TokenCapExceededError(
                    f"Task {scope_key!r} exceeded hard token cap: "
                    f"{self._tokens_by_task[scope_key]} > {self.max_tokens_per_task}"
                )
            if self.max_usd_per_run is not None and self._usd_total > self.max_usd_per_run:
                raise BudgetCapExceededError(
                    f"Run {self.run_id!r} exceeded hard USD cap: "
                    f"{self._usd_total:.4f} > {self.max_usd_per_run:.4f}"
                )
            return ev

    def summary_by_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            by_stage: dict[str, int] = {s: 0 for s in VALID_STAGES}
            usd = 0.0
            for ev in self._events:
                if ev.task_id == task_id:
                    by_stage[ev.stage] += ev.total_tokens
                    usd += ev.cost_usd
            return {
                "task_id": task_id,
                "total_tokens": sum(by_stage.values()),
                "total_usd": round(usd, 6),
                "by_stage": by_stage,
            }

    def summary(self) -> dict[str, Any]:
        with self._lock:
            by_stage: dict[str, int] = {s: 0 for s in VALID_STAGES}
            for ev in self._events:
                by_stage[ev.stage] += ev.total_tokens
            return {
                "run_id": self.run_id,
                "num_events": len(self._events),
                "total_tokens": sum(e.total_tokens for e in self._events),
                "total_usd": round(self._usd_total, 6),
                "by_stage": by_stage,
            }

    def total_usd(self) -> float:
        with self._lock:
            return self._usd_total

    def total_tokens(self) -> int:
        with self._lock:
            return sum(e.total_tokens for e in self._events)
