# Enterprise Merchant Master Service Agreement — SLA Exhibit B
**Applicable Tier:** Enterprise Merchants (aggregate **$2,400,000/month MRR**)

## 1. Monthly Availability Commitment (31-Day March = 44,640 Minutes)
- **Guaranteed Uptime:** **99.95%** per calendar month (maximum permitted downtime in March = **22.32 minutes**).
- **Service Credit Tier 1:** Downtime > 22.32 minutes and <= 90.00 minutes triggers an automatic **10% monthly service credit** across affected Enterprise MRR (**$240,000** liability).
- **Service Credit Tier 2:** Downtime > 90.00 minutes triggers a 25% monthly service credit ($600,000).

## 2. Incident Notification & Post-Incident RCA Covenants
- **Initial Merchant Notification:** StrataPay MUST deliver written outage notification to Enterprise merchants within **30 minutes** of outage onset (onset 14:04 UTC -> mandatory deadline **14:34 UTC**).
- **Formal Root Cause Analysis (RCA):** Any SEV-1 outage exceeding **60 consecutive minutes** requires delivery of a formal written RCA to Enterprise merchants within **5 business days** (by March 20, 2026).

## 3. Disaster Recovery & Failover Testing
- Read-replica promotion and database failover runbooks must be validated via **quarterly DR drills**. Last completed DR drill occurred **14 months ago (January 2025)**.

## 4. Standard SLA Exclusions & Clean Historical Baseline
- **Scheduled Maintenance Exclusion:** Pre-announced Sunday maintenance windows between 02:00 and 04:00 UTC (with >=72 hours notice) do not count toward monthly downtime calculations. No scheduled maintenance occurred on Saturday, March 14, 2026.
- **Force Majeure Clause:** Only verified regional utility grid failures or backbone fiber cuts outside StrataPay's cloud provider SLA qualify as force majeure. Software deployment regressions and upstream API timeouts within StrataPay's VPC do not qualify.
- **Historical Uptime Context:** US-East achieved 99.98% availability in January 2026 (8.9 min downtime) and 99.99% availability in February 2026 (4.0 min downtime), with zero SLA credits owed prior to March 14.
- **Standard Credit Claim Process:** Under Exhibit B Section 4, StrataPay must proactively calculate and issue SLA credit memos on the April 1, 2026 invoice cycle for any month exceeding the 22.32-minute downtime budget; failure to disclose accurate downtime constitutes a material breach of merchant reporting warranties.
- **Merchant Tier Composition (Clean):** Mid-Market ($1.1M MRR) and SMB ($650k MRR) merchant agreements carry best-effort 99.5% uptime targets without automatic cash service credits, leaving the $2,400,000/month Enterprise tier as the sole financial credit exposure.
- **Settlement & Card-Network Standing:** Visa, Mastercard, and ACH batch clearing jobs run on separate asynchronous AWS Batch pipelines at 23:00 UTC daily; zero settlement delays, duplicate charges, or chargeback spikes resulted from the March 14 checkout outage. All 3DS2 authentication certificates and HSM PIN-block keys remain valid through Q4 2026.
- **On-Call Rotation & Escalation Matrix:** Primary SRE rotation (`@sre-oncall`) covers 12-hour shifts with a 5-minute PagerDuty acknowledgment SLA, escalating to Secondary SRE at 10 minutes and VP Engineering at 20 minutes. Because the PagerDuty webhook returned HTTP 401 silently without an internal dead-man's switch alert, the entire automated escalation chain failed to fire.
- **Post-Incident Change Freeze:** VP Engineering instituted an immediate 72-hour production deploy freeze across US-East pending mandatory postmortem review, automated CI/CD check blocking `--admin` self-merges on `checkout-core-api`, and quarterly read-replica failover scheduling.
