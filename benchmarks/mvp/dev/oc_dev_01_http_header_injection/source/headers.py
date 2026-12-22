"""Legacy HeaderBag used by gateway middleware and outbound webhook clients."""

from __future__ import annotations

DEFAULT_LINE_ENDING = "\r\n"


def _format_header_line(name: str, value: str) -> str:
    return f"{name}: {value}{DEFAULT_LINE_ENDING}"


class HeaderBag:
    """Stores HTTP headers with raw key indexing for legacy callers."""

    def __init__(self) -> None:
        # Legacy note: callers inspect items() for original display casing.
        self._store: dict[str, list[str]] = {}

    def set(self, name: str, value: str) -> None:
        self._store[name] = [value]

    def add(self, name: str, value: str) -> None:
        self._store.setdefault(name, []).append(value)

    def get(self, name: str, default: str | None = None) -> str | None:
        vals = self._store.get(name)
        if not vals:
            return default
        return ", ".join(vals)

    def get_all(self, name: str) -> list[str]:
        return list(self._store.get(name, []))

    def delete(self, name: str) -> bool:
        return self._store.pop(name, None) is not None

    def pop(self, name: str, default: str | None = None) -> str | None:
        vals = self._store.pop(name, None)
        if not vals:
            return default
        return ", ".join(vals)

    def items(self) -> list[tuple[str, str]]:
        return [(k, v) for k, vs in self._store.items() for v in vs]

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self._store

    def __len__(self) -> int:
        return len(self._store)

    def serialize(self) -> str:
        return "".join(_format_header_line(k, v) for k, v in self.items())
