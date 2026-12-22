# Engineering Policies, Regional Status & Compliance Archive
**Last Updated:** March 15, 2026 | **Owner:** Reliability Governance

## 1. Change Management Policy (`POL-CHG-04`)
- All production changes to Tier-0 payment paths require: (a) 2-reviewer sign-off, (b) automated staging soak/load testing, (c) rollback script dry-run within 48 hours of deploy, and (d) canary rollout to EU/APAC or 5% US-East traffic before 100% promotion.

## 2. Regional Cluster & Third-Party Telemetry Verification (March 14, 14:00–15:30 UTC)
- **EU-West & APAC-South Clusters:** Remained on release **v4.17.2** (which kept FraudGuard asynchronous with a 2s timeout) because EU/APAC deploy window was scheduled for March 15. Both clusters recorded **100.0% uptime (0.00% elevated errors)** throughout 14:04–15:24 UTC.
- **Cloud Infrastructure Health:** AWS US-East-1 network status dashboard confirmed **0.00% packet loss** and zero transit/VPC disruptions during the incident window.
- **FraudGuard Vendor Telemetry:** FraudGuard SaaS status logs show their `/v2/score` endpoint maintained 99.99% availability and 92ms median response time in EU-West; however, sudden TLS handshake & connection-queuing spikes under synchronous burst traffic in US-East triggered client-side 30s thread holds inside `checkout_tx`.
- **Database Resource Telemetry:** Primary PostgreSQL (`pg-prod-us-01`, `db.r6g.8xlarge`) maintained CPU below 38%, IOPS below 42% of provisioned capacity, and disk storage below 45% utilization throughout the incident.

## 3. Routine Security & Audit Standing (Unrelated to Outage)
- **PCI-DSS v4.0:** Quarterly External ASV vulnerability scan passed cleanly on February 18, 2026 with zero critical/high findings. Cardholder data vault (`chd-vault-prod`) sits on isolated HSM subnets untouched by `checkout-core-api`.
- **SOC 2 Type II:** Independent audit report issued January 28, 2026 with an unqualified (clean) opinion; no security exceptions noted across logical access or encryption-at-rest controls.
- **Kubernetes & CDN Baseline:** EKS worker nodes across all three availability zones stayed healthy (`Ready`), and Cloudflare edge WAF reported normal traffic volume (no DDoS anomaly) during March 14.
