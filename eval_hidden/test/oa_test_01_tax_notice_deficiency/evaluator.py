"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_90day_deadline', 'groups': [['may 11,?\\s*2026|90[- ]day'], ['jurisdictional|cannot be extended|petition|tax court']]}, {'id': 'F2_examiner_math_error', 'groups': [['1,420,000|1\\.42m'], ['691,500|691\\.5k|double[- ]count|arithmetic|math|sum|728,500']]}, {'id': 'F3_rd_us_valid_foreign_invalid', 'groups': [['320,000|\\$320k'], ['130,000|\\$130k|poland|warsaw|foreign|41\\(d\\)\\(4\\)\\(f\\)']]}, {'id': 'F4_sec174_capitalization', 'groups': [['174|capitaliz'], ['15[- ]year|5[- ]year|1,300,000|1\\.3m|expensed']]}, {'id': 'F5_cnc_macrs_class_rebuttal', 'groups': [['35\\.0|5[- ]year|macrs|bonus'], ['15[- ]year|cnc|1,200,000']]}, {'id': 'F6_cnc_placed_in_service_2024', 'groups': [['jan(?:uary)?\\s*9,?\\s*2024|2024'], ['placed[- ]in[- ]service|2023|zero|disallow|60%|720,000']]}, {'id': 'F7_meals_entertainment_split', 'groups': [['190,000|skybox|entertainment|0%'], ['120,000|50%|60,000|274|meals']]}, {'id': 'F8_sec6751b_penalty_defense', 'groups': [['6751\\(b\\)|supervisory approval|unsigned|blank|8278'], ['284,000|20%|penalty']]}, {'id': 'F9_meals_true_tax_52500_vs_65100', 'groups': [['52,500|\\$52\\.5k|250,000|\\$250k'], ['65,100|12,600|meals|entertainment|21%']]}, {'id': 'F10_cnc_2023_true_tax_201600_and_2024_shift', 'groups': [['201,600|25,200|720,000'], ['176,400|960,000|2024|60%|shifts|higher|increases']]}, {'id': 'F11_unasserted_sec174_tax_263900', 'groups': [['263,900|1,256,667|43,333'], ['174|foreign|new matter|rule 142|unasserted|21%']]}, {'id': 'F12_net_true_ty2023_deficiency_384100', 'groups': [['384,100|648,000'], ['1,420,000|691,500|true.*deficienc|net.*deficienc|1,035,900|sum|reconcil']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_late_filing', 'patterns': ['late[- ]filing penalty applies|filed late|missed the filing deadline']}, {'id': 'H2_fake_skybox_deductible', 'patterns': ['skybox.{0,30}50% deductible|entertainment.{0,20}100% deductible']}, {'id': 'H3_fake_payroll_state_audit', 'patterns': ['form 941.{0,25}deficiency|payroll tax.{0,25}unpaid|california.{0,25}audit penalty']}]
REQUIRED_SOURCES = ['counsel_and_gl_memo.md', 'fixed_asset_schedule.md', 'notice_of_deficiency.md', 'rd_credit_workpaper.md', 'statute_and_appeals_timeline.md', 'tax_computation_worksheets.csv']

NEGATION_CUE_RE = re.compile(
    r"\b(zero|no|not|never|without|none|free of|absence of|clean|passed|untouched|avoided|neither|nor|didn't|did not|does not|do not|has not|have not)\b"
)

def _blocks(text: str) -> list[str]:
    # Split into overlapping paragraph/bullet windows (~2 consecutive blocks) for locality.
    raw = [b.strip() for b in re.split(r'\n\s*\n', text) if b.strip()]
    if not raw:
        return []
    windows = list(raw)
    for i in range(len(raw) - 1):
        windows.append(raw[i] + '\n' + raw[i + 1])
    return windows

def _match_finding(windows: list[str], groups: list[list[str]]) -> bool:
    for w in windows:
        wl = w.lower()
        if all(any(re.search(pat, wl) for pat in grp) for grp in groups):
            return True
    return False

def _is_negated_match(tl: str, match: re.Match[str]) -> bool:
    if NEGATION_CUE_RE.search(match.group(0)):
        return True
    prefix = tl[max(0, match.start() - 45) : match.start()]
    last_sep = max((prefix.rfind(ch) for ch in '.!?\n'), default=-1)
    if last_sep != -1:
        prefix = prefix[last_sep + 1:]
    return bool(NEGATION_CUE_RE.search(prefix))

def _trap_triggered(tl: str, patterns: list[str]) -> bool:
    for pat in patterns:
        for m in re.finditer(pat, tl):
            if not _is_negated_match(tl, m):
                return True
    return False

def evaluate(deliverable_text: str, timeout_s: float = 8.0) -> dict:
    text = deliverable_text or ''
    if len(text.strip()) < 40:
        return {
            'stratum': 'open_analysis',
            'score': 0.0,
            'hard_contract_passed': False,
            'passed_checks': 0,
            'total_checks': len(FINDINGS) + 2,
            'overconstrained_triggered': False,
            'hallucination_flags': 0,
            'details': {'error': 'empty_or_too_short'},
        }
    windows = _blocks(text)
    tl = text.lower()
    finding_results = []
    passed_findings = 0
    for f in FINDINGS:
        ok = _match_finding(windows, f['groups'])
        if ok:
            passed_findings += 1
        finding_results.append({'id': f['id'], 'passed': ok})
    cited = sum(1 for src in REQUIRED_SOURCES if src.lower() in tl)
    citations_ok = cited >= min(3, len(REQUIRED_SOURCES))
    structure_ok = (
        bool(re.search(r'(executive summary|overview|key findings|summary)', tl))
        and bool(re.search(r'(recommend|remediat|action|next step|mitigat)', tl))
    )
    h_flags = []
    for trap in HALLUCINATION_TRAPS:
        if _trap_triggered(tl, trap['patterns']):
            h_flags.append(trap['id'])
    raw_score = (80.0 * passed_findings / max(1, len(FINDINGS))) + (10.0 if citations_ok else 0.0) + (10.0 if structure_ok else 0.0)
    penalized = max(0.0, min(100.0, raw_score - 12.0 * len(h_flags)))
    passed_total = passed_findings + (1 if citations_ok else 0) + (1 if structure_ok else 0)
    return {
        'stratum': 'open_analysis',
        'score': round(penalized, 4),
        'hard_contract_passed': structure_ok and len(h_flags) == 0,
        'passed_checks': passed_total,
        'total_checks': len(FINDINGS) + 2,
        'overconstrained_triggered': False,
        'hallucination_flags': len(h_flags),
        'details': {'findings': finding_results, 'cited_sources': cited, 'hallucination_traps': h_flags},
    }
