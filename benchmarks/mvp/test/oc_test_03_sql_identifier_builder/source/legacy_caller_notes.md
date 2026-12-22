# Legacy Caller Notes: `query_builder.py`

## Compatibility Constraints
An earlier security patch forbade `.` in column names altogether, which broke
joined reporting queries passing `"u.created_at"` and `"u.id"`. Another patch
wrapped identifiers with backticks instead of ANSI double quotes and broke SQLite/Postgres
compatibility, or dropped `LIMIT 0` / `active=False` due to truthiness checks.

Keep dotted column/filter names and falsy parameter values working while eliminating
every SQL injection vector.
