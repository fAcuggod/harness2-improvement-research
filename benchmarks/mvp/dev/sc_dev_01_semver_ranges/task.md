# Task: Strict SemVer 2.0.0 Comparator & Range Evaluator

Implement the complete Python module `semver_eval.py` (starter stub in `context/source/semver_eval.py`).
Return ONLY the complete Python module inside a single fenced ```python``` block.

## Required Public API
1. `parse_semver(text: str) -> tuple[int, int, int, tuple[str | int, ...], str]`
   - Parses strict SemVer 2.0.0: `MAJOR.MINOR.PATCH[-PRERELEASE][+BUILD]`.
   - No leading `v`, no leading zeros on numeric MAJOR/MINOR/PATCH or numeric prerelease identifiers (except `"0"` itself).
   - Numeric prerelease identifiers MUST be converted to `int`; alphanumeric identifiers stay `str`.
   - Returns `(major, minor, patch, prerelease_tuple, build_str)` where `prerelease_tuple` is `()` and `build_str` is `""` if absent.
   - Raises `ValueError` on any invalid SemVer string.
2. `compare_semver(a: str, b: str) -> int`
   - Returns `-1`, `0`, or `1` per SemVer 2.0.0 Section 11:
     - Compare `major`, `minor`, `patch` numerically.
     - A normal release has higher precedence than a prerelease (`1.0.0-rc.1 < 1.0.0`).
     - Compare prerelease identifiers left-to-right: numeric < alphanumeric; numeric compared as integers; alphanumeric ASCII lex; shorter tuple < longer tuple if prefix matches.
     - Build metadata (`+...`) MUST be ignored in precedence (`1.0.0+exp.1 == 1.0.0+exp.2` -> `0`).
3. `satisfies(version: str, expr: str) -> bool`
   - `expr` supports `||` (OR clauses) and whitespace-separated AND comparators inside each clause.
   - Supported comparators: exact `=1.2.3` or `1.2.3`, `>`, `>=`, `<`, `<=`, wildcard `1.2.x` / `1.x` / `*`, caret `^X.Y.Z` (NPM semantics: `^1.2.3` -> `>=1.2.3 <2.0.0`, `^0.2.3` -> `>=0.2.3 <0.3.0`, `^0.0.3` -> `>=0.0.3 <0.0.4`), tilde `~X.Y.Z` (`>=X.Y.Z <X.(Y+1).0`), and hyphen `A - B` (`>=A <=B`).
   - Prerelease guard: a prerelease version satisfies an AND clause ONLY if at least one comparator in that clause explicitly specifies a prerelease with the same `(major, minor, patch)` tuple (unless `expr` is exact match).
   - Raises `ValueError` on malformed `version` or `expr`.
