"""Legacy SQL SELECT builder for reporting endpoints."""

from __future__ import annotations


def _join_columns(columns: list[str]) -> str:
    return ", ".join(columns)


def build_select(
    table: str,
    columns: list[str],
    filters: dict[str, object] | None = None,
    order_by: tuple[str, str] | None = None,
    limit: int | None = None,
) -> tuple[str, list]:
    """Construct a SELECT query and positional parameter list."""
    cols = _join_columns(columns)
    sql = f"SELECT {cols} FROM {table}"
    params: list = []
    if filters:
        keys = sorted(filters)
        clauses = [f"{k} = ?" for k in keys]
        sql += " WHERE " + " AND ".join(clauses)
        params = [filters[k] for k in keys]
    if order_by:
        sql += f" ORDER BY {order_by[0]} {order_by[1]}"
    if limit is not None:
        sql += f" LIMIT {limit}"
    return sql, params
