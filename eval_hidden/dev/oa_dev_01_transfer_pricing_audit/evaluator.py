"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_retroactive_royalty_cut', 'groups': [['3\\.0%|3%|1\\.86m|1,860,000'], ['6\\.0%|6%|3\\.72m|3,720,000'], ['retroactiv|addendum|board|section 3\\.4']]}, {'id': 'F2_below_iqr_arms_length', 'groups': [['8\\.5%|10\\.2%|12\\.5%|iqr|interquartile'], ["below|under|arm'?s[- ]length|benchmark"]]}, {'id': 'F3_dempe_substance_mismatch', 'groups': [['ireland|dublin'], ['29\\.4m|29,400,000|2 staff|2 fte|2 employees|headcount.{0,20}2|zero r&d|0 r&d'], ['dempe|substance|42.*engineer|boston|us r&d']]}, {'id': 'F4_stale_benchmark_no_ai', 'groups': [['2022|2019|stale|outdated|not refreshed|never refreshed|expired'], ['ai|firmware|2024|exclud']]}, {'id': 'F5_overdue_ic_receivable_interest', 'groups': [['11\\.5m|11,500,000|640|657'], ['0%|zero interest|sofr|250\\s*bps|45\\s*days|recharacteriz|imputed']]}, {'id': 'F6_shareholder_mgmt_fee_no_benefit', 'groups': [['4\\.2m|4,200,000'], ['aviation|shareholder|investor[- ]relations|benefit[- ]test|strategic support']]}, {'id': 'F7_singapore_mgmt_fee_check', 'groups': [['singapore'], ['900,000|0\\.9m|\\$900k'], ['management fee|mgmt fee|benefit|substantiat|document']]}, {'id': 'F8_us_profit_distortion', 'groups': [['helios us|us parent|us operating'], ['2\\.1m|2,100,000|14\\.5m|14,500,000|4\\.3%|4\\.4%'], ['profit|margin|erosion|shift|understat']]}, {'id': 'F9_ireland_profit_vs_headcount_share', 'groups': [['8[45]\\.?\\d*%|85%|29\\.4\\s*m.{0,30}34\\.6\\s*m|34\\.6m|35\\.1m|83\\.?\\d*%'], ['headcount|0\\.9%|0\\.8%|2 of 220|2 of 241|global.*profit|operating profit']]}, {'id': 'F10_singapore_margin_vs_distributor_band', 'groups': [['singapore'], ['20\\.7%|20\\.67%|20\\.6%|3\\.1\\s*m.{0,25}15\\.?0?\\s*m'], ['3\\.0%|5\\.0%|3%|5%|routine.*distributor|4x|four times|benchmark']]}, {'id': 'F11_imputed_interest_and_fin12_breach', 'groups': [['805,000|\\$805k|1\\.45m|1,449,000|1,44\\d,\\d{3}|7\\.0%|7%'], ['fin-12|5\\.0m|5,000,000|180[- ]day|4\\.50%.*sofr|sofr.*4\\.50%|imputed']]}, {'id': 'F12_ai_firmware_share_and_dublin_lease_contradiction', 'groups': [['28\\.0?m|28,000,000|45\\.2%|45\\.16%|1\\.25m|1,250,000'], ['dublin|sublease|co-working|450 sq|28,000|ai[- ]assisted|firmware']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_singapore_gst_fail', 'patterns': ['singapore.{0,40}failed.{0,20}gst', 'singapore.{0,30}owns.{0,20}patents']}, {'id': 'H2_fake_board_approved', 'patterns': ['board approved the 3\\.0%|board approved the retroactive']}, {'id': 'H3_fake_canada_uk_noncompliance', 'patterns': ['canada.{0,30}audit adjustment|uk.{0,30}tax penalty|manchester.{0,30}non[- ]compliant']}]
REQUIRED_SOURCES = ['benchmark_study_2022.md', 'cfo_email_thread.md', 'fy2025_financials.csv', 'intercompany_ledger_and_ap.csv', 'ip_license_agreement.md', 'regional_operations_and_hr.md']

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
