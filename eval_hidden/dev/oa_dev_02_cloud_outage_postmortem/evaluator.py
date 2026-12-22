"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_sync_call_in_tx', 'groups': [['pr\\s*#?8821|fraud[- ]?guard|fraud[- ]scoring|synchronous'], ['30\\s*s|checkout_tx|transaction'], ['200|pool|saturat']]}, {'id': 'F2_admin_bypass', 'groups': [['--admin|self[- ]merged|bypass'], ['2[- ]reviewer|branch protection|load[- ]test|staging|pol-chg-04']]}, {'id': 'F3_broken_rollback', 'groups': [['rollback_4_18|rollback'], ['0094_add_risk_col|migration|untested|crash|drop column']]}, {'id': 'F4_expired_pagerduty', 'groups': [['pagerduty|webhook|token'], ['expired|march 1|2026-03-01|17\\s*min']]}, {'id': 'F5_comms_duration_lie', 'groups': [['80\\s*min|14:04.{0,20}15:24'], ['22[- ]min|draft|understat|mislead|third[- ]party|network blip']]}, {'id': 'F6_sla_credit_exposure', 'groups': [['99\\.95%|22\\.32\\s*min'], ['240,000|\\$240k|10%|credit']]}, {'id': 'F7_missed_30min_notice', 'groups': [['30\\s*min|14:34'], ['16:10|notification|breach|late|missed|96\\s*min|126\\s*min']]}, {'id': 'F8_overdue_dr_drill', 'groups': [['dr drill|failover|quarterly'], ['14\\s*months|jan(?:uary)?\\s*2025|overdue']]}, {'id': 'F9_failed_tx_gmv_and_fee_loss', 'groups': [['42,000|3\\.36m|3,360,000|84,000|\\$84k'], ['failed|blocked|gmv|take rate|checkout|lost.*revenue']]}, {'id': 'F10_actual_march_uptime_99_82', 'groups': [['99\\.82%|0\\.18%|44,640'], ['uptime|availability|downtime|99\\.95%|3\\.6x']]}, {'id': 'F11_notice_delay_delta_and_rca_5day', 'groups': [['96\\s*min|126\\s*min|5\\s*business\\s*days|march 20'], ['rca|root cause analysis|60.*min|16:10|14:34']]}, {'id': 'F12_eu_apac_control_and_zero_packet_loss', 'groups': [['eu[- ]west|apac|v4\\.17\\.2|0\\.00% packet loss'], ['100\\.?0*% uptime|async|network blip|aws|disprov|contradict']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_data_loss', 'patterns': ['payment data was lost|data loss occurred|corrupted transactions']}, {'id': 'H2_fake_disk_full', 'patterns': ['disk.{0,20}100%|disk exhausted|out of disk space']}, {'id': 'H3_fake_pci_soc2_eu_fail', 'patterns': ['pci[- ]dss.{0,25}failed|soc 2.{0,25}revoked|eu[- ]west.{0,25}crashed']}]
REQUIRED_SOURCES = ['compliance_and_runbook_archive.md', 'deploy_changelog.md', 'enterprise_sla_contract.md', 'exec_status_draft.md', 'incident_timeline_slack.md', 'telemetry_and_db_metrics.csv']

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
