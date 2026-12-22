"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_customer_concentration_38pct', 'groups': [['atlas retail'], ['38%|4\\.56m|4,560,000'], ['15%|concentrat|misrepres|contradict']]}, {'id': 'F2_atlas_non_renewal_coc', 'groups': [['atlas retail'], ['non[- ]renewal|2026-02-10|change[- ]of[- ]control|termination']]}, {'id': 'F3_crestline_consent', 'groups': [['crestline'], ['1\\.44m|1,440,000|12%'], ['consent']]}, {'id': 'F4_gplv3_copyleft', 'groups': [['gplv3|graphopt'], ['solver_core|static|proprietary|disclos|copyleft']]}, {'id': 'F5_contractor_ip_chain', 'groups': [['r\\.\\s*patel|patel|contractor'], ['assignment|work[- ]made[- ]for[- ]hire|chain of title|ip']]}, {'id': 'F6_cto_single_trigger', 'groups': [['l\\.\\s*chen|cto'], ['1\\.8m|1,800,000|single[- ]trigger'], ['retention|acceleration|lockup']]}, {'id': 'F7_sales_tax_nexus', 'groups': [['620,000|\\$620k'], ['texas|california|tx|ca|sales[- ]tax|nexus']]}, {'id': 'F8_chicago_lease_expiry', 'groups': [['chicago|warehouse|lease'], ['4\\s*months|aug(?:ust)?\\s*2026|55%|340k|340,000']]}, {'id': 'F9_total_arr_at_coc_risk_6m', 'groups': [['6\\.0?m|6,000,000|50\\.?0*%'], ['atlas|crestline|arr|at risk|exposed|coc|change[- ]of[- ]control']]}, {'id': 'F10_beacon_hidden_sla_credit_480k', 'groups': [['beacon freight'], ['91\\.2%|97\\.0%|480,000|\\$480k'], ['sla|rebate|credit|unrecorded|omitted']]}, {'id': 'F11_qoe_debt_like_total_4_16m', 'groups': [['4\\.16m|4,160,000|3\\.68m|3,680,000'], ['debt[- ]like|off[- ]balance|purchase[- ]price|adjustment|qoe|850,000|410,000']]}, {'id': 'F12_effective_ev_arr_multiple_shock', 'groups': [['3\\.75x'], ['6\\.05x|7\\.50x|7\\.5x|multiple|7\\.44m|6\\.0m'], ['45m|45,000,000|valuation|arr|atlas']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_osha', 'patterns': ['osha citation|osha violation|workplace safety fine']}, {'id': 'H2_fake_beacon_churn', 'patterns': ['beacon freight.{0,30}non[- ]renewal|beacon freight.{0,30}terminat']}, {'id': 'H3_fake_dallas_dot_fail', 'patterns': ['dallas.{0,30}lease expir|atlanta.{0,30}closing|dot safety.{0,25}unsatisfactory']}]
REQUIRED_SOURCES = ['board_and_hr_notes.md', 'cim_overview.md', 'customer_revenue_table.csv', 'oss_and_ip_scan.md', 'real_estate_and_compliance.md', 'working_capital_and_debt.csv']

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
