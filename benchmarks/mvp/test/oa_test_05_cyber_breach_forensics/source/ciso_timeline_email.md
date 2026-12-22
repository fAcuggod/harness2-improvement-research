# Internal Email — CISO to General Counsel
**Date:** Wednesday, February 11, 2026, 09:30 EST
**From:** R. Patel, Chief Information Security Officer <rpatel@meridianhealth.org>
**To:** L. Vance, General Counsel <lvance@meridianhealth.org>
**Subject:** Confidential — Feb 3 Incident Scope, Containment & Notification Timing

Counsel,
Following our emergency containment stand-up, here is the verified factual summary from our internal SOC and cloud-engineering review so Legal can advise on external reporting obligations:

- **Discovery & Initial Triage:** Our Splunk SIEM flagged the anomalous egress to Tor/bulletproof exit IP `185.220.101.42` during the morning batch alert review on **February 4, 2026** (over 24 hours after the Feb 3 exfiltration). We rotated Dr. Okafor's credentials on Feb 4, though we only spotted `former_admin_klee` during deeper IAM review on Feb 6.
- **Affected Population:** Database query correlation confirms **64,200 unique patients** were contained in the two staged files (full legal names, dates of birth, ICD-10 clinical diagnoses, and unmasked Social Security Numbers). No payment card (PCI) data or credit card numbers were stored in those datasets.
- **Encryption Safe-Harbor Loss:** S3 staging bucket `meridian-phi-export` had SSE-KMS encryption **disabled since a November 2025 Terraform refactor** (commit `#4412`), meaning all exfiltrated PHI was **plaintext**—we CANNOT claim HIPAA encryption safe harbor under 45 CFR 164.402.
- **Notification Status:** We still have **NOT notified** HHS OCR, affected patients, State Attorneys General, Apex Insurance, or our cyber carrier. Honestly, I'd prefer to hold external notices until after our **March 26 Board meeting** so we can present a clean remediation narrative and avoid premature reputational noise.
- **Clean Controls Confirmed:** Clinical EHR bedside cardiac/ICU monitors and infusion pumps sit on an air-gapped VLAN and were completely untouched; zero ransomware encryption occurred, no ransom note was left, and hospital inpatient care continued uninterrupted.
