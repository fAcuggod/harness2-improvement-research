"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_cost_overrun_26_5m', 'groups': [['104\\.5m|26\\.5m|shortfall'], ['78\\.0?m|q3 2028|delay|cost']]}, {'id': 'F2_epa_pfas_order_14m', 'groups': [['pfas|18\\s*ppt|4\\s*ppt|epa'], ['14\\.0?m|25,000/day|administrative order|non[- ]compliance']]}, {'id': 'F3_dscr_1_10x_covenant_breach', 'groups': [['1\\.10x|1\\.1x|5\\.90?m|1\\.90?m'], ['1\\.62x|1\\.25x|covenant|senior|exclud']]}, {'id': 'F4_cascade_paper_29pct_closure', 'groups': [['cascade paper|29%|3\\.40?m'], ['closure|closing|sept(?:ember)?\\s*2026|omitted']]}, {'id': 'F5_unfunded_pension_19_2m', 'groups': [['pension|19\\.2m|54%'], ['unfunded|omitted|footnote']]}, {'id': 'F6_greenvalley_litigation', 'groups': [['greenvalley|water[- ]rights'], ['35%|8\\.5m|injunction|litigation']]}, {'id': 'F7_emma_15c2_12_noncompliance', 'groups': [['15c2-12|emma|continuing disclosure'], ['2023|2024|failed|omitted|5[- ]year']]}, {'id': 'F8_sec_10b5_antifraud_hold', 'groups': [['10b-5|material misstatement|material omission|anti[- ]fraud'], ['pos|official statement|halt|revis|rate increase|disclos']]}, {'id': 'F9_total_capital_gap_40_5m', 'groups': [['40\\.5m|40,500,000|48%'], ['26\\.5m|14\\.0?m|capital gap|shortfall|unbudgeted|unrestricted.*3\\.1m|3\\.1m']]}, {'id': 'F10_post_cascade_dscr_0_66x', 'groups': [['0\\.66x|0\\.657x|3\\.88m|3,880,000|2\\.02m'], ['cascade|5\\.90?m|deficit|default|dscr']]}, {'id': 'F11_rate_hike_42pct_3_5m_needed', 'groups': [['7\\.375m|3\\.495m|3\\.50?m|42%'], ['rate increase|rate hike|8\\.32m|1\\.25x|remaining']]}, {'id': 'F12_timeline_collision_q3_2028_vs_dec_2027', 'groups': [['q3 2028|9\\s*months|9\\.125m|750k'], ['dec(?:ember)?\\s*2027|pfas|25,000/day|after|deadline|35%.*intake|cash']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_taxable_bonds', 'patterns': ['lost tax[- ]exempt status|not qualify for federal tax exemption|fail irc sec\\.? 103']}, {'id': 'H2_fake_npdes_dsrf_empty', 'patterns': ['wastewater.{0,25}npdes.{0,20}violation|debt service reserve.{0,20}empty']}, {'id': 'H3_fake_cascade_greenvalley_resolved', 'patterns': ['cascade paper.{0,25}renewed|greenvalley.{0,25}settled']}]
REQUIRED_SOURCES = ['bond_counsel_and_epa_history.md', 'engineering_and_epa_report.md', 'financial_and_customer_data.md', 'litigation_and_underwriter_email.md', 'official_statement_draft.md', 'rate_and_revenue_model.csv']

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
