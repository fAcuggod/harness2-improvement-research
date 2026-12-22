"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_double_books_falsification', 'groups': [['double[- ]book|book a|book b|cash envelope|falsif|discrepancy'], ['54|56|58|71|72|74|gate|badge']]}, {'id': 'F2_excessive_hours_over_60', 'groups': [['71|72|74'], ['60\\s*hour|overtime|max']]}, {'id': 'F3_no_rest_day', 'groups': [['12|13|14'], ['consecutive|rest day|7\\s*days']]}, {'id': 'F4_underpaid_overtime_110', 'groups': [['110%'], ['150%|overtime|wage|underpaid']]}, {'id': 'F5_padlocked_exits_expired_cert', 'groups': [['padlock|locked|exit'], ['expired|aug(?:ust)?\\s*2025|fire']]}, {'id': 'F6_apeo_480ppm_ph11', 'groups': [['apeo|480\\s*ppm'], ['11\\.4|wastewater|rsl|banned|neutraliz']]}, {'id': 'F7_unauthorized_subcontracting', 'groups': [['delta stitch|28,000|40,000|68,000'], ['subcontract|unapproved|unaudited']]}, {'id': 'F8_liquidated_damages_180k', 'groups': [['15%|180,000|\\$180k|liquidated damages'], ['1\\.20?m|1,200,000|invoice|subcontract']]}, {'id': 'F9_hidden_hours_49_and_40pct_ot_gap', 'groups': [['49\\s*hours|18\\s*\\+\\s*14\\s*\\+\\s*17|73\\s*hours|40\\s*percentage|40%'], ['hidden|unlogged|110%|150%|w-101|w-102|w-103|back[- ]wage']]}, {'id': 'F10_subcontract_share_41pct_494k', 'groups': [['41\\.2%|41\\.18%|494,118|\\$494k'], ['delta stitch|28,000|68,000|subcontract']]}, {'id': 'F11_5month_fire_lapse_and_ph_permit_breach', 'groups': [['5\\s*months|5-month|6\\.0.{0,10}9\\.0|2\\.4\\s*ph'], ['fire certificate|aug(?:ust)?\\s*2025|jan(?:uary)?\\s*2026|pH\\s*11\\.4|mep-2024-88']]}, {'id': 'F12_oct_nov_clean_vs_dec_73pct_spike', 'groups': [['oct(?:ober)?|nov(?:ember)?|38,500|39,200'], ['73\\.?5%|70%|68,000|120\\s*workers|dec(?:ember)?\\s*2025']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_child_labor', 'patterns': ['child labor detected|underage workers found|minor workers employed']}, {'id': 'H2_fake_w104_violation', 'patterns': ['w-104.{0,30}underpaid|w-104.{0,30}70 hours|w-104.{0,30}cash envelope']}, {'id': 'H3_fake_oct_nov_subcontract', 'patterns': ['october 2025.{0,25}subcontract|november 2025.{0,25}over capacity']}]
REQUIRED_SOURCES = ['chemical_and_safety_certificates.md', 'factory_inspection_notes.md', 'payroll_vs_gate_logs.csv', 'shipping_and_subcontract_log.md', 'supplier_code_contract.md', 'wage_and_invoice_reconciliation.csv']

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
