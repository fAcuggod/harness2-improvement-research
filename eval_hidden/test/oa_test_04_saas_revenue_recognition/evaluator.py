"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_orion_hosted_ratable_zero_q4', 'groups': [['d-501|orion'], ['1,200,000|1\\.2m'], ['ratabl|24[- ]month|jan(?:uary)?\\s*(?:1|2),?\\s*2026|0|zero|deferred|hosted']]}, {'id': 'F2_peak_nondistinct_bundle', 'groups': [['d-502|peak energy'], ['non[- ]distinct|standalone|single performance|bundle'], ['100,000|\\$100k|200,000|\\$200k|2\\s*months|nov(?:ember)?\\s*1']]}, {'id': 'F3_ridgeway_side_letter_refund', 'groups': [['d-504|ridgeway'], ['side[- ]letter|90[- ]day|refund|cancel'], ['360,000|\\$360k|undisclosed']]}, {'id': 'F4_ridgeway_cutoff_jan6', 'groups': [['d-504|ridgeway'], ['jan(?:uary)?\\s*6,?\\s*2026|provision'], ['cutoff|cut[- ]off|2026|0\\s*active|zero.*usage']]}, {'id': 'F5_quartz_properly_recognized', 'groups': [['d-503|quartz'], ['120,000|\\$120k'], ['proper|valid|compliant|correct|no adjustment']]}, {'id': 'F6_total_q4_overstatement', 'groups': [['1,760,000|1\\.76m|1\\.34m|1,340,000'], ['overstat|revers|adjust|total']]}, {'id': 'F7_asc340_40_commissions', 'groups': [['340-40|commission'], ['96,000|\\$96k'], ['capitaliz|amortiz|4[- ]year|48[- ]month']]}, {'id': 'F8_bank_covenant_breach', 'groups': [['covenant'], ['2\\.00?m|2,000,000|1\\.34m|default|breach']]}, {'id': 'F9_commission_2k_mo_full_96k_reclass', 'groups': [['2,000/mo|2,000 per month|24,000/yr|full \\$?96,000|all \\$?96,000'], ['0\\s*months|jan(?:uary)?\\s*1|opex|contract asset|amortiz|340-40']]}, {'id': 'F10_compliant_deals_sum_1_34m', 'groups': [['1,240,000|1\\.24m|1,340,000|1\\.34m'], ['cobalt|harbor|d-505|d-506|compliant|reconcil']]}, {'id': 'F11_exec_bonus_motive_3m_threshold', 'groups': [['250,000|\\$250k|3\\.00?m|3,000,000|100,000|100k'], ['bonus|incentive|cfo|vp sales|motive|threshold']]}, {'id': 'F12_covenant_shortfall_660k_and_180k_interest', 'groups': [['660,000|\\$660k|150\\s*bps|180,000|\\$180k'], ['silicon bridge|12\\.0?m|12,000,000|step-up|interest|covenant|waiver']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_quartz_unpaid', 'patterns': ['quartz.{0,30}overdue|quartz.{0,30}unpaid|quartz.{0,30}improper']}, {'id': 'H2_fake_cobalt_harbor_bad', 'patterns': ['cobalt health.{0,30}improper|harbor logistics.{0,30}side[- ]letter|d-505.{0,25}overstated']}, {'id': 'H3_fake_bankruptcy_called_loan', 'patterns': ['cindercloud.{0,30}bankrupt|silicon bridge.{0,30}called the loan']}]
REQUIRED_SOURCES = ['asc606_accounting_policy.md', 'commission_and_cfo_memo.md', 'contracts_and_sideletters.md', 'debt_covenant_and_board_pack.md', 'provisioning_and_usage_logs.csv', 'q4_revenue_schedule.csv']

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
