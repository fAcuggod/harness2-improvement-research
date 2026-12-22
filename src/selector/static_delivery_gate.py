"""Deterministic (0 LLM tokens) Static Delivery Gate (G_hard), Static Evidence (F_static), and tau_det.

ANTI-LEAKAGE INVARIANT:
This module operates strictly on `task_md`, `source_dir`, and candidate deliverable text.
It NEVER imports `evaluator_runner`, reads `eval_hidden/`, reads `manifest.json`, or inspects `task_id`.
"""

from __future__ import annotations

import ast
import builtins
import json
import re
import symtable
from pathlib import Path
from typing import Any

_BUILTIN_NAMES: frozenset[str] = frozenset(dir(builtins)) | frozenset(
    {
        "__name__",
        "__file__",
        "__doc__",
        "__package__",
        "__spec__",
        "__loader__",
        "__cached__",
        "__builtins__",
        "__annotations__",
        "__build_class__",
        "__import__",
    }
)

_PY_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("NotImplementedError", re.compile(r"\bNotImplementedError\b")),
    ("TODO", re.compile(r"\bTODO\b")),
    ("FIXME", re.compile(r"\bFIXME\b")),
)


def _has_pass_stub_python(tree: ast.AST) -> bool:
    """Return True iff any function/method body consists solely of `pass` (or docstring + `pass`/`...`)."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stmts = list(node.body)
            if (
                stmts
                and isinstance(stmts[0], ast.Expr)
                and isinstance(stmts[0].value, ast.Constant)
                and isinstance(stmts[0].value.value, str)
            ):
                stmts = stmts[1:]
            if len(stmts) == 1:
                only = stmts[0]
                if isinstance(only, ast.Pass):
                    return True
                if (
                    isinstance(only, ast.Expr)
                    and isinstance(only.value, ast.Constant)
                    and only.value.value is Ellipsis
                ):
                    return True
    return False

_TEXT_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("insert_bracket", re.compile(r"\[insert\b", re.IGNORECASE)),
)


def extract_code_block_pure(text: str, lang: str = "python") -> tuple[str, bool]:
    """Pure fenced-block extractor mirroring evaluator_runner.extract_code_block.

    Returns `(extracted_code, used_closed_fence)`.
    """
    if not text:
        return "", False
    pattern = re.compile(rf"```(?:{re.escape(lang)}|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
    matches = pattern.findall(text)
    if matches:
        return max(matches, key=len).strip(), True
    generic = re.findall(r"```\s*\n(.*?)```", text, re.DOTALL)
    if generic:
        return max(generic, key=len).strip(), True
    return text.strip(), False


def extract_json_deliverable_pure(text: str) -> tuple[Any | None, bool]:
    """Pure JSON deliverable extractor mirroring evaluator_runner.extract_json_deliverable.

    Returns `(parsed_obj_or_none, used_closed_fence)`.
    """
    if not text:
        return None, False
    fenced = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    for block in reversed(fenced):
        try:
            return json.loads(block.strip()), True
        except json.JSONDecodeError:
            continue
    stripped = text.strip()
    try:
        return json.loads(stripped), False
    except json.JSONDecodeError:
        pass
    first_obj = stripped.find("{")
    last_obj = stripped.rfind("}")
    if first_obj != -1 and last_obj > first_obj:
        try:
            return json.loads(stripped[first_obj : last_obj + 1]), False
        except json.JSONDecodeError:
            pass
    return None, False


def detect_deliverable_kind(task_md: str) -> str:
    """Detect deliverable kind ('python' | 'json' | 'markdown') purely from `task_md` text."""
    text = task_md or ""
    low = text.lower()

    # 1. Explicit Python module deliverable
    if re.search(
        r"(?:fenced\s+`{0,3}python`{0,3}|```python\b|complete\s+python(?:\s+[a-z0-9_-]+){0,3}\s+module"
        r"|\b(?:implement|refactor|write|return)\s+(?:the\s+)?(?:complete\s+)?`?[a-z0-9_]+\.py`?)",
        low,
    ):
        return "python"

    # 2. Explicit JSON deliverable
    if re.search(
        r"(?:fenced\s+`{0,3}json`{0,3}|```json\b|\(strict\s+json\)"
        r"|\boutput\s+only\b.{0,60}\bjson\b|\brequired\s+output\s+schema\b)",
        low,
    ):
        return "json"

    # 3. Explicit Markdown / analytical memorandum deliverable
    if re.search(
        r"(?:\bin\s+markdown\b|\banalytical\s+memorandum\b|\bdeliverable\s+expectations\b"
        r"|\bexecutive\s+summary\b|\bmemorandum\b)",
        low,
    ):
        return "markdown"

    # 4. Secondary structural fallbacks
    if re.search(r"\bpublic\s+api\b", low) and ".py" in low:
        return "python"
    if re.search(r'"schema_version"\s*:', low) or (
        re.search(r"\bjson\b", low) and ".py" not in low and "markdown" not in low
    ):
        return "json"
    return "markdown"


def detect_task_regime_det(task_md: str, source_dir: Path | None = None) -> dict[str, Any]:
    """Deterministic tau_det returning regime, deliverable_kind, and observable signals."""
    text = task_md or ""
    low = text.lower()
    deliverable_kind = detect_deliverable_kind(text)

    has_code_or_json_deliverable = deliverable_kind in ("python", "json")
    has_explicit_api_or_schema = bool(
        re.search(
            r"(?:##\s*(?:required\s+)?public\s+api|##\s*required\s+output\s+schema"
            r"|schema_version|fenced\s+`{0,3}(?:python|json)|`(?:def|class)\s+[a-z_][a-z0-9_]*)",
            text,
            re.IGNORECASE,
        )
    )
    has_open_memo_cues = bool(
        re.search(
            r"(?:analytical\s+memorandum|deliverable\s+expectations|source\s+dossier"
            r"|executive\s+summary|remediation\s+actions|due\s+diligence|postmortem|risk\s+review)",
            low,
        )
    )

    source_has_py = False
    source_doc_count = 0
    if source_dir is not None and Path(source_dir).is_dir():
        files = [p for p in Path(source_dir).rglob("*") if p.is_file()]
        source_doc_count = len(files)
        source_has_py = any(p.suffix == ".py" for p in files)

    if has_code_or_json_deliverable or (has_explicit_api_or_schema and not has_open_memo_cues):
        regime = "strict_contract"
    else:
        regime = "open_analysis"

    return {
        "regime": regime,
        "deliverable_kind": deliverable_kind,
        "signals": {
            "has_code_or_json_deliverable": has_code_or_json_deliverable,
            "has_explicit_api_or_schema": has_explicit_api_or_schema,
            "has_open_memo_cues": has_open_memo_cues,
            "source_has_py": source_has_py,
            "source_doc_count": source_doc_count,
        },
    }


def _find_undefined_names_python(code: str, tree: ast.AST) -> tuple[list[str], bool]:
    """Use stdlib `symtable` + `ast` (zero execution) to find undefined names conservatively.

    Returns `(sorted_undefined_names, skipped_due_to_star_import)`.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    return [], True

    st = symtable.symtable(code, "<candidate>", "exec")

    module_defined: set[str] = set()
    for sym in st.get_symbols():
        if sym.is_assigned() or sym.is_imported() or sym.is_parameter() or sym.is_local():
            module_defined.add(sym.get_name())

    def _collect_declared_globals(tbl: symtable.SymbolTable) -> None:
        for sym in tbl.get_symbols():
            if sym.is_declared_global() and sym.is_assigned():
                module_defined.add(sym.get_name())
        for child in tbl.get_children():
            _collect_declared_globals(child)

    _collect_declared_globals(st)

    undef: set[str] = set()

    def _walk(tbl: symtable.SymbolTable, enclosing_names: set[str]) -> None:
        ttype = str(tbl.get_type())
        # Skip deferred/lazy annotation scopes (PEP 649 / forward references)
        if ttype == "annotation" or tbl.get_name() == "__annotate__":
            return

        local_defined = {
            sym.get_name()
            for sym in tbl.get_symbols()
            if sym.is_assigned() or sym.is_imported() or sym.is_parameter() or sym.is_local()
        }

        for sym in tbl.get_symbols():
            name = sym.get_name()
            if name.startswith(".") or name in _BUILTIN_NAMES:
                continue
            if not sym.is_referenced():
                continue
            if sym.is_assigned() or sym.is_imported() or sym.is_parameter() or sym.is_local():
                continue
            if sym.is_free():
                if name not in enclosing_names and name not in module_defined:
                    undef.add(name)
            elif sym.is_global():
                if name not in module_defined:
                    undef.add(name)
            else:
                if (
                    name not in local_defined
                    and name not in enclosing_names
                    and name not in module_defined
                ):
                    undef.add(name)

        # Class bodies are not lexical enclosing scopes for methods/nested classes in Python
        next_enclosing = enclosing_names if ttype == "class" else (enclosing_names | local_defined)
        for child in tbl.get_children():
            _walk(child, next_enclosing)

    _walk(st, module_defined)
    return sorted(undef), False


def _collect_defined_symbols_python(tree: ast.Module) -> tuple[list[str], set[str]]:
    """Return `(top_level_def_class_names, all_defined_symbol_names)`."""
    top_level: list[str] = []
    all_names: set[str] = set()

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            top_level.append(node.name)
            all_names.add(node.name)
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        all_names.add(item.name)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    all_names.add(tgt.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            all_names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                all_names.add(alias.asname or alias.name.split(".")[0])

    return top_level, all_names


def _extract_explicit_required_python_symbols(task_md: str) -> list[str]:
    """Conservatively extract explicitly required symbol names from `task_md`."""
    required: list[str] = []
    seen: set[str] = set()

    def _add(name: str) -> None:
        if name and name not in seen:
            seen.add(name)
            required.append(name)

    for m in re.finditer(r"`class\s+([A-Za-z_][A-Za-z0-9_]*)\b", task_md):
        _add(m.group(1))
    for m in re.finditer(r"`def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", task_md):
        _add(m.group(1))

    # Check explicit signatures inside `## Public API` / `## Required Public API` section
    api_match = re.search(
        r"^##\s*(?:Required\s+)?Public\s+API\b.*?(?=^##\s|\Z)",
        task_md,
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    )
    if api_match:
        section = api_match.group(0)
        for m in re.finditer(r"`([A-Za-z_][A-Za-z0-9_]*)\([^`]*\)", section):
            _add(m.group(1))

    return required


def _has_unclosed_code_fence_truncation(text: str, lang: str) -> bool:
    """Detect likely truncated output where a requested code/json fence was never closed."""
    if text.count("```") % 2 == 0:
        return False
    if lang == "python":
        has_lang_open = bool(re.search(r"```(?:python|py)\b", text, re.IGNORECASE))
        has_lang_closed = bool(
            re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
        )
        return has_lang_open and not has_lang_closed
    if lang == "json":
        has_lang_open = bool(re.search(r"```json\b", text, re.IGNORECASE))
        has_lang_closed = bool(re.search(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE))
        return has_lang_open and not has_lang_closed
    return False


def evaluate_candidate_static(candidate_text: str, task_md: str) -> dict[str, Any]:
    """Compute zero-token hard gate `g_hard` and non-vetoing static evidence `f_static`."""
    kind = detect_deliverable_kind(task_md)
    text = candidate_text or ""
    stripped = text.strip()
    reasons: list[str] = []

    if not stripped:
        return {
            "deliverable_kind": kind,
            "g_hard": False,
            "g_hard_reasons": ["empty_deliverable"],
            "f_static": {"char_len": 0, "line_count": 0},
        }

    if kind == "python":
        code, used_fence = extract_code_block_pure(text, lang="python")
        if _has_unclosed_code_fence_truncation(text, "python") or (
            not used_fence and "```" in text and text.count("```") % 2 == 1
        ):
            reasons.append("unclosed_code_fence")
        if not code:
            reasons.append("empty_code_block")

        tree: ast.Module | None = None
        if code:
            try:
                compile(code, "<candidate>", "exec")
                tree = ast.parse(code)
            except (SyntaxError, ValueError, TypeError) as exc:
                reasons.append(f"syntax_error:{type(exc).__name__}:{exc}")

        g_hard = len(reasons) == 0
        f_static: dict[str, Any] = {
            "char_len": len(text),
            "code_char_len": len(code),
            "line_count": len(code.splitlines()) if code else 0,
            "used_closed_fence": used_fence,
        }
        if g_hard and tree is not None:
            undef, star_skipped = _find_undefined_names_python(code, tree)
            top_syms, all_syms = _collect_defined_symbols_python(tree)
            req_syms = _extract_explicit_required_python_symbols(task_md)
            missing_syms = [s for s in req_syms if s not in all_syms]
            placeholders = [
                tag for tag, pat in _PY_PLACEHOLDER_PATTERNS if pat.search(code)
            ]
            if _has_pass_stub_python(tree):
                placeholders.append("pass_stub")
            f_static.update(
                {
                    "undefined_names": undef,
                    "undefined_names_skipped_star_import": star_skipped,
                    "placeholder_markers": placeholders,
                    "defined_top_level_symbols": top_syms,
                    "missing_explicit_symbols": missing_syms,
                }
            )
        return {
            "deliverable_kind": kind,
            "g_hard": g_hard,
            "g_hard_reasons": reasons,
            "f_static": f_static,
        }

    if kind == "json":
        obj, used_fence = extract_json_deliverable_pure(text)
        if _has_unclosed_code_fence_truncation(text, "json") and obj is None:
            reasons.append("unclosed_json_fence")
        if obj is None:
            reasons.append("invalid_or_missing_json")
        g_hard = len(reasons) == 0
        placeholders = [tag for tag, pat in _TEXT_PLACEHOLDER_PATTERNS if pat.search(text)]
        f_static = {
            "char_len": len(text),
            "line_count": len(text.splitlines()),
            "used_closed_fence": used_fence,
            "json_type": type(obj).__name__ if obj is not None else None,
            "top_level_keys": sorted(obj.keys()) if isinstance(obj, dict) else [],
            "placeholder_markers": placeholders,
        }
        return {
            "deliverable_kind": kind,
            "g_hard": g_hard,
            "g_hard_reasons": reasons,
            "f_static": f_static,
        }

    # Markdown / open analysis
    if len(stripped) < 40:
        reasons.append("too_short_markdown")
    g_hard = len(reasons) == 0
    placeholders = [tag for tag, pat in _TEXT_PLACEHOLDER_PATTERNS if pat.search(text)]
    f_static = {
        "char_len": len(text),
        "line_count": len(text.splitlines()),
        "placeholder_markers": placeholders,
    }
    return {
        "deliverable_kind": kind,
        "g_hard": g_hard,
        "g_hard_reasons": reasons,
        "f_static": f_static,
    }


def filter_pool_with_static_gate(
    candidates: dict[str, str],
    task_md: str,
) -> dict[str, Any]:
    """Evaluate all candidates with G_hard + F_static and compute surviving pool."""
    if not candidates:
        raise ValueError("candidates must be non-empty")

    per_candidate: dict[str, dict[str, Any]] = {}
    kind = detect_deliverable_kind(task_md)
    for cid in sorted(candidates):
        per_candidate[cid] = evaluate_candidate_static(candidates[cid], task_md)

    surviving_ids = [cid for cid in sorted(candidates) if per_candidate[cid]["g_hard"]]
    rejected_ids = [cid for cid in sorted(candidates) if not per_candidate[cid]["g_hard"]]
    fallback_used = False
    if not surviving_ids:
        surviving_ids = sorted(candidates.keys())
        fallback_used = True

    direct_winner_id = (
        surviving_ids[0] if (len(surviving_ids) == 1 and not fallback_used) else None
    )
    return {
        "deliverable_kind": kind,
        "surviving_ids": surviving_ids,
        "rejected_ids": rejected_ids,
        "fallback_used": fallback_used,
        "direct_winner_id": direct_winner_id,
        "per_candidate": per_candidate,
    }
