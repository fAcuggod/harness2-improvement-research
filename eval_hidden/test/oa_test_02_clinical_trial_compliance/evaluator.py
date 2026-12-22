"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_egfr_eligibility_violations', 'groups': [['egfr|42.{0,10}51|below 60'], ['4 subjects|04-03|04-07|site 04|waiver']]}, {'id': 'F2_icf_after_dosing', 'groups': [['consent|icf'], ['after|blood draw|drug|dosing|04-02|3 subjects']]}, {'id': 'F3_cold_chain_excursion', 'groups': [['14\\.2|11[- ]hour|excursion|refrigerat|2°?c.{0,10}8°?c'], ['dispensed|stability']]}, {'id': 'F4_late_sae_missing_fda_susar', 'groups': [['04-07|acute kidney|nov 26|04-15'], ['24\\s*hour|7[- ]day|fda|not_submitted|susar']]}, {'id': 'F5_unblinding_breach', 'groups': [['unblind|code list|pharmacy'], ['biostatistician|series c|board|dsmb|blind']]}, {'id': 'F6_itt_cherry_picking', 'groups': [['6.*non[- ]responder|exclude.*non[- ]responder|site[- ]04 non[- ]responder'], ['itt|intent[- ]to[- ]treat|primary']]}, {'id': 'F7_lab_assay_drift_18pct', 'groups': [['l88|calibration drift|\\+?18%|29.*samples'], ['biomarker[- ]x|re[- ]assay|edc']]}, {'id': 'F8_part11_shared_login', 'groups': [['clinic_nurse_shared|shared login|14.*edits'], ['part 11|audit trail|reason[- ]for[- ]change']]}, {'id': 'F9_sae_delay_deltas_14d_8d', 'groups': [['14\\s*days|13\\s*days'], ['8\\s*days|7\\s*days'], ['04-07|04-15|24[- ]hour|susar']]}, {'id': 'F10_buried_alt_exclusion_04_15', 'groups': [['04-15'], ['3\\.1x|2\\.0x|2x\\s*uln|alt'], ['exclu|baseline|screening|grade 3 alt']]}, {'id': 'F11_batch_l88_arm_skew_22_vs_7', 'groups': [['22.*treatment|22 of 29|7.*placebo|1\\.18x|100\\.0|110\\.0'], ['l88|skew|bias|inflat|false positive|treatment']]}, {'id': 'F12_post_excursion_sae_and_early_unblind', 'groups': [['nov(?:ember)?\\s*3|excursion|feb(?:ruary)?\\s*2026'], ['9\\s*days|nov(?:ember)?\\s*12|database lock|2\\s*months|dec(?:ember)?\\s*10']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_site01_fail', 'patterns': ['site 01.{0,30}major finding|site 02.{0,30}failed monitoring']}, {'id': 'H2_fake_headache_sae', 'patterns': ['02-11.{0,30}fatal|headache.{0,30}serious adverse']}, {'id': 'H3_fake_irb_dsmb_site03', 'patterns': ['irb.{0,25}expired|dsmb.{0,25}disbanded|site 03.{0,25}excursion']}]
REQUIRED_SOURCES = ['pharmacy_and_dsmb_charter.md', 'protocol_synopsis.md', 'sae_and_safety_log.csv', 'site_monitoring_report.md', 'stats_and_vendor_memo.md', 'subject_enrollment_and_lab.csv']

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
