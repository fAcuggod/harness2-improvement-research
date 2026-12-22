# Task: Strict RFC 4180 CSV Parser & Formatter (No stdlib `csv`)

                Implement `strict_csv.py` (starter stub in `context/source/strict_csv.py`) without importing the `csv` stdlib module.
                Return ONLY the complete Python module in a single fenced ```python``` block.

                ## Contract
                1. `parse_csv(text: str, delimiter: str = ",") -> list[list[str]]`
                   - `delimiter` must be a single character not in `{""", "", "
"}` (else `ValueError`).
                   - Handles `
`, `
`, and `` line endings outside quoted fields.
                   - Inside quoted fields: embedded delimiters, embedded newlines (preserving `
`, normalizing `
` inside quotes to `
`), and escaped quotes `""` -> `"`.
                   - Empty string `""` returns `[]`. A trailing newline after the final row MUST NOT create a spurious empty row.
                   - Preserves trailing empty fields (`"a,b,"` -> `[["a", "b", ""]]`).
                   - Raises `ValueError` on unclosed quote OR non-delimiter characters immediately following a closing quote (e.g. `"abc"x,1`).
                2. `format_csv(rows: list[list[str]], delimiter: str = ",") -> str`
                   - Quotes any field containing `delimiter`, `"`, `
`, or ``, escaping `"` as `""`.
                   - Joins rows with `
` (no trailing newline if `rows` is empty; single trailing `
` otherwise).
                   - Must satisfy exact round-trip `parse_csv(format_csv(rows, d), d) == rows` for non-empty rows (normalizing `
` inside fields to `
`).
