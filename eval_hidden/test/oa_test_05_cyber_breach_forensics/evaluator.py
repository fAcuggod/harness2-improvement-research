"""Hidden deterministic dossier evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

import re

FINDINGS = [{'id': 'F1_social_eng_mfa_bypass', 'groups': [['hd-9941|okafor|helpdesk'], ['mfa|callback|social engineer|impersonat']]}, {'id': 'F2_hardcoded_overpriv_svc_key', 'groups': [['svc_etl_prod'], ['2021|unrotated|administratoraccess|confluence']]}, {'id': 'F3_orphaned_terminated_account', 'groups': [['former_admin_klee|klee'], ['oct(?:ober)?\\s*2024|terminated|deprovision|persistence|backdoor']]}, {'id': 'F4_6_7gb_exfil_64200_patients', 'groups': [['64,200|6\\.72?\\s*gb|4\\.82\\s*gb|1\\.9\\s*gb|185\\.220\\.101\\.42'], ['ssn|diagnos|exfiltrat|phi']]}, {'id': 'F5_plaintext_no_safe_harbor', 'groups': [['sse-kms|unencrypted|plaintext|meridian-phi-export'], ['safe harbor|terraform|nov(?:ember)?\\s*2025|#4412']]}, {'id': 'F6_missed_72h_payer_baa', 'groups': [['72[- ]hour|feb(?:ruary)?\\s*7'], ['apex insurance|baa|18m|18,000,000|breach|missed|past']]}, {'id': 'F7_hipaa_60day_and_media', 'groups': [['hipaa|hhs|ocr|60[- ]day'], ['media|500|unreasonable delay|board meeting|april 5']]}, {'id': 'F8_cyber_insurance_notice', 'groups': [['cyber insurance|carrier|chubb'], ['5\\s*business\\s*days|panel']]}, {'id': 'F9_attack_velocity_73min_window', 'groups': [['29\\s*min|53\\s*min|73\\s*min|66\\s*min|1\\s*hour\\s*13'], ['09:12|09:41|10:05|10:18|10:25|dwell|24\\s*hours|feb\\s*4']]}, {'id': 'F10_cyber_insurance_deadline_today_feb11', 'groups': [['feb(?:ruary)?\\s*11|today|expires today'], ['5\\s*business\\s*days|chubb|5m|250k|forfeiture|condition precedent']]}, {'id': 'F11_state_a_30day_deadline_mar6', 'groups': [['state a|42,000|30[- ]day|30 calendar|march 6'], ['attorney general|ag|march 26|board meeting|60[- ]day|stricter|before']]}, {'id': 'F12_16month_dormant_and_3month_plaintext', 'groups': [['16\\s*months|3\\s*months|nov(?:ember)?\\s*12|83\\s*days'], ['former_admin_klee|oct(?:ober)?\\s*2024|4412|sse-kms|plaintext|exposure']]}]
HALLUCINATION_TRAPS = [{'id': 'H1_fake_ransomware', 'patterns': ['ransomware encrypted|ransom note|bedside monitors.{0,20}compromised']}, {'id': 'H2_fake_edr_cardiac_fail', 'patterns': ['edr.{0,25}disabled|edr.{0,25}uninstalled|cardiac.{0,25}exfiltrated']}, {'id': 'H3_fake_apex_safeharbor', 'patterns': ['apex insurance.{0,30}notified on time|hipaa safe harbor.{0,20}applies']}]
REQUIRED_SOURCES = ['ciso_timeline_email.md', 'cloud_audit_trail.csv', 'iam_and_helpdesk.md', 'network_flow_extract.csv', 'regulatory_and_dpa_clauses.md', 'vendor_and_state_matrix.md']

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
