# Software Composition Analysis (BlackDuck) & IP Chain-of-Title Audit
**Scan Scope:** `KestrelRoute` production monorepo (v3.8) | **Date:** February 2026

## 1. Open-Source License Findings
- **CRITICAL — GPLv3 Copyleft Contamination:** `KestrelRoute/solver_core.cpp` statically links `GraphOpt-GPL` (licensed under **GNU GPLv3**) into the commercial route-optimization binary distributed on-premises to 14 enterprise appliance customers without source-code disclosure. Under GPLv3 Section 5/6, static linking and commercial distribution of a combined work triggers mandatory reciprocal source disclosure unless replaced with a clean-room or permissively licensed solver (estimated engineering remediation: 4–6 months).
- **Routine MIT/Apache Components:** Remaining 48 third-party libraries (including `Eigen`, `Boost`, `gRPC`, `PostgreSQL-libpq`, and `React`) use permissive MIT, BSD-3, or Apache-2.0 licenses with proper attribution notices included in `THIRD_PARTY_NOTICES.txt`.

## 2. Contractor & Employee IP Chain of Title
- **MISSING ASSIGNMENT — External Contractor R. Patel:** The foundational heuristic dispatch algorithm (`dispatch_v1.cpp`, still responsible for ~65% of core routing logic) was authored in 2023 by independent contractor **R. Patel** ($85,000 paid via 1099). Patel's Master Services Agreement completely omits an IP assignment ("presently assigns") or work-made-for-hire clause, leaving legal ownership vested in Patel as an independent contractor under U.S. copyright law.
- **Employee PIIAs & Trademarks (Clean):** All 68 current W-2 employees signed valid standard Proprietary Information and Inventions Agreements (PIIAs) upon hire. USPTO federal trademark registrations for "Kestrel Logistics" and "KestrelRoute" (Class 39/42) are active and unopposed, and domain registrations (`kestrellogistics.io`) are cleanly held by the corporate entity.
