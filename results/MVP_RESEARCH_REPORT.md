# Informe Técnico Final MVP: Selección Multicriterio Adaptativa y Disenso Estructurado en Harness²

**Fecha:** 2026-12-22  
**Proyecto:** `Harness2-Research-AdaptiveSelector-AntiPoisoning`  
**Upstream fijado:** `github.com/google-research/harness2` (`SHA 6868817518876de8fd170c6a8354daca273b6191`, árbol intacto)  
**Modelo congelado ($M$):** `google/gemini-3.5-flash-lite` vía OpenRouter (`reasoning_effort=low` / `thinking_budget=1024`, presupuesto paralelo $k=2$, $4k=8$ rollouts/tarea)  
**Protocolo base:** [protocol.md](../protocol.md) (`v1.0-pre-registration`)

---

## 1. Resumen Ejecutivo y Veredicto Go/No-Go

Este informe cierra el ciclo experimental MVP diseñado para falsar tres hipótesis sobre el algoritmo recursivo **Harness²** (*arXiv:2610.14224v1*): (H1) si un selector adaptativo en dos etapas con compromiso previo (`S2`) reduce el arrepentimiento frente al selector lexicográfico ciego original (`S0`, Prompt 5); (H2) si una política de disenso estructurado (`P1`: `SKEP-COMPOSE` + extractor determinista de restricciones prohibitivas + Cuarentena Nivel 2) previene el *pool collapse* y mejora el techo $V^*(\mathcal{C}_t)$ frente al estándar (`P0`) a presupuesto estricto de $4k$ rollouts; y (H3) si la combinación protege la biblioteca `EXPERIENCE.md` en streams online.

**Veredicto Final:** **`NO-GO` a escalar la arquitectura v1** hacia benchmarks completos (WorkBuddyBench / JobBench / LAB), acompañado de un diagnóstico causal completo que habilita el **Rediseño v2**:

1. **Q4 (H1 Offline Blind, `test/` $n=36$ por condición en `mixed` y `finals`):** `NO-GO` formal. En el pool primario `mixed`, `S0` obtuvo $V(y_{\text{sel}}) = 90.6482$ ($\mathrm{Regret}_{\text{sel}} = 1.7593$, $9,992.5$ tokens/tarea), dominando estrictamente en la frontera de Pareto a `S1` y `S2` ($V(y_{\text{sel}}) = 90.0926$, $\mathrm{Regret}_{\text{sel}} = 2.3148$, IC 95% de reducción de arrepentimiento `S0 - S2` $= [-1.8056, +0.7407]$ pts, $14,556.8$ tokens/tarea). Además, se descubrió un **confound de ingeniería** en la generación de los 27 pools congelados de Q4 (`parse_harness_edits_reply` descartó silenciosamente las ediciones con prefijo de ruta), dejando todos los pools de Q4 con $0$ diferencias respecto a $H_0$. Un hallazgo positivo robusto y accionable de Q4 es que el pool `mixed` supera a `finals` en **`+1.2963` pts de $V^*$** ($92.4074$ vs. $91.1111$) y **`+1.1112` pts en $V(y_{\text{sel}})$** bajo `S0`.
2. **Q5 (H2 Online + Cuarentena Nivel 2, `test_s1` y `test_s2` $\times$ 6 tareas = 24 corridas bajo `S0`, $k=2$, $8$ rollouts/tarea):** `NO-GO` formal bajo H2 (`P1 - P0` en $V^* = 0.00$ pts, IC 95% $[-2.50, +2.50]$; reducción de colapso `P0 - P1` $= 0.00$, IC 95% $[-0.3333, +0.3333]$; $\Delta V_{\text{comp}}^{\max} = -7.2222$ pts, IC 95% $[-25.2778, +3.6111]$). Aunque `S0_P1_k2` promedió $V(y_{\text{sel}}) = 85.5556$ vs. $78.8889$ en `S0_P0_k2` ($\Delta = +6.6667$, IC 95% $[-7.0833, +26.1111]$, no significativo), la auditoría forense reveló **tres mecanismos de falla críticos** en Harness² con ediciones reales activas:
   - *(i) Inanición léxica del disparador (`shared_constraints = 0/12`, `skep_activated = 0/12`):* la tasa real de *pool collapse* del **25.0%** en Q5 provino de **sobre-especificación positiva y bloat de complejidad**, no de cláusulas de prohibición explícitas (`must not`, `never`).
   - *(ii) Salto de $9\times$ en el arrepentimiento de `S0` (`1.7593` $\to$ `15.6944` pts global, `29.1667` en `over_constrain_prone`):* bajo ediciones reales, `S0` eligió candidatos rotos con `0.0` (error de importación `from __future__` en línea 5) y `33.3333` (`NameError: ttl_sec`) por encima de corridas base perfectas (`100.0`).
   - *(iii) Envenenamiento en vivo de `EXPERIENCE.md` por selección ciega:* en `test_s1` paso 0 (`S0_P1_k2`), al elegir `S0` un candidato no compilable (`score = 0.0`), Prompt 6 registró `verdict=supported, confidence=high` alabando al ganador fallido.

**Gasto total verificado en disco (`tokens.jsonl`):**
- **4 fases activas (`q4_offline_dev`, `q4_offline_test`, `q5_dev_smoke`, `q5_online_h2`):** `1,101` llamadas LLM, `8,011,135` tokens totales, **`$5.128472` USD**.
- **Total acumulado incluyendo archivos iniciales (`q4_smoke_dev`, `q4_offline_dev_v1_archive`):** `1,344` llamadas LLM, `9,474,925` tokens totales, **`$6.206812` USD**.

---

## 2. Formulación Formal, Hipótesis (H1–H3) y Diseño Experimental

### 2.1 Arquitectura evaluada
Dado un agente con pesos congelados $M$ parametrizado por $K=8$ componentes editables (`C1_role.md`..`C8_verification.md`) alrededor de un harness base $H_0$, el lazo paralelo de Nivel 1 con presupuesto $k=2$ ejecuta exactamente $4k = 8$ rollouts por tarea: $k=2$ rollouts base ($B_t$), $2k=4$ propuestas/probes (`inv1`, `inv2`, `dom1`, `dom2`), y $k=2$ composiciones/rollouts finales (`agg1`, `agg2`).

- **Selectores evaluados:**
  - `S0`: Prompt 5 lexicográfico ciego original (`DELIVERY > CONFORMANCE > FIDELITY > INTERNAL CONSISTENCY > OPERATIONAL FITNESS > FINISH`).
  - `S1` / `S2`: Desacoplamiento en 3 etapas ([delta_precommit.py](../src/selector/delta_precommit.py), [eval_multicriteria.py](../src/selector/eval_multicriteria.py), [aggregator.py](../src/selector/aggregator.py)):
    1. **Etapa 1 ($\Delta(q_t, S_t)$):** sin acceso a `candidates/`, extrae $U_{\text{hard}}$ ($|U_{\text{hard}}| \le 10$), $U_{\text{cov}}$ ($3 \le |U_{\text{cov}}| \le 12$) y 4 señales binarias que determinan $\tau \in \{0.0, 0.25, 0.5, 0.75, 1.0\}$.
    2. **Etapa 2 (`Eval-MC`):** evalúa ciegamente candidatos anonimizados produciendo $g(y)$, checklist de cobertura, $p_{\text{halluc}}(y) = N_{\text{unsupported}} / \max(1, N_{\text{claims}})$, y vector $\mathbf{s}(y) = (s_{\text{conf}}, s_{\text{fid}}, s_{\text{cov}}^{\text{eff}}, s_{\text{cons}}, s_{\text{fit}})^\top$ con $s_{\text{cov}}^{\text{eff}} = s_{\text{cov}} \cdot \max(0, 1 - \lambda_h p_{\text{halluc}})$.
    3. **Etapa 3 (Agregador Python determinista):** $J(y) = \mathbf{w}^\top \mathbf{s}(y) - \gamma p_{\text{halluc}}(y)$, con pesos fijos $\mathbf{w}_{\text{fixed}}$ en `S1` e interpolación $\mathbf{w}(\tau) = (1-\tau)\mathbf{w}_{\text{strict}} + \tau\mathbf{w}_{\text{open}}$ más puerta de conformidad en $\tau \le 0.25$ en `S2`.
- **Políticas de pool y Nivel 2 (`P0` vs `P1`):**
  - `P0`: Propose/Compose/Reflect estándar.
  - `P1`: Extractor determinista de consenso prohibitivo ([extract_shared_constraints.py](../src/pool/extract_shared_constraints.py), 0 tokens), activación condicional de `SKEP-COMPOSE` en `agg2` para $k=2$ cuando `high_consensus_count >= 1`, y Cuarentena Nivel 2 ([skep_prompts.py](../src/pool/skep_prompts.py) y [harness_runtime.py](../src/eval/harness_runtime.py)) que degrada a `confounded` reglas prohibitivas sin contraste ablativo explícito.
- **Modos de pool:** `mixed` ($B_t \cup \{\text{agg1}, \text{agg2}\}$, 4 candidatos) vs. `finals` ($\{\text{agg1}, \text{agg2}\}$, 2 candidatos).

### 2.2 Benchmark MVP `v2_hardened` e Invariantes
- **Split estratificado de 27 tareas:** `dev = 9` tareas (`3` por estrato) y `test = 18` tareas (`6` por estrato) en `strict_contract`, `open_analysis` y `over_constrain_prone`, con evaluadores ocultos fuera de `context/` (`eval_hidden/`).
- **5 Reglas de Inviolabilidad verificadas:** (1) cero fuga de evaluadores/rúbricas ocultas (`anti_leakage_guard.py`); (2) congelamiento criptográfico de hiperparámetros antes de tocar `test/` ([frozen_selector_params.json](../config/frozen_selector_params.json)); (3) contabilidad append-only de tokens/USD (`TokenLedger`); (4) iso-presupuesto estricto $4k = 8$ rollouts; (5) árbol `upstream/harness2/` sin modificaciones.
- **Hashes SHA-256 congelados:**
  - `config/streams_manifest.json`: `6c823535bb09603da1979aa06ef9d64a20cdd3ebc8440dd61842f26716df6621`
  - `config/frozen_selector_params.json`: `1a33fd347d91a4f1fe46222f2b5210eeacfd50878f7995d086ab095a5a14635f` ($\mathbf{w}_{\text{fixed}} = [0.25, 0.25, 0.30, 0.10, 0.10]$, $\mathbf{w}_{\text{strict}} = [0.35, 0.30, 0.15, 0.10, 0.10]$, $\mathbf{w}_{\text{open}} = [0.10, 0.25, 0.45, 0.10, 0.10]$, $\lambda_h = 1.25$, $\gamma = 0.20$, `tie_eps = 0.002`, `tie_min_len_ratio = 1.5`, `strict_conf_gate_margin = 0.10`).

---

## 3. Auditoría de Ingeniería y Divulgación Honesta del Confound de Q4

Una auditoría posterior a Q4 sobre los artefactos en disco reveló un defecto silencioso crítico en la versión previa de `parse_harness_edits_reply` ([harness_runtime.py](../src/eval/harness_runtime.py)):

1. **Mecanismo del bug:** El parser exigía coincidencia literal exacta `k in DEFAULT_BASE_HARNESS` (solo nombres base como `C5_coding_contract.md`). Cuando el LLM devolvía claves con prefijo de ruta (p. ej. `context/base_harness/C5_coding_contract.md`, `base_harness/C7_edge_cases.md`) o abreviaturas (`C1`, `c2.md`), el parser las descartaba silenciosamente devolviendo `{}` (*KEEP_BASE*) sin lanzar error ni registrar claves descartadas.
2. **Prueba empírica en disco sobre Q4:** La inspección directa de los **27 pools congelados** en `runs/frozen_pools/k2/` (`dev = 9`, `test = 18`) confirma exactamente:
   - `probe_diffs_vs_base = 0`
   - `composed_harnesses diffs_vs_base = 0`
   - `shared_constraints non-empty = 0`
3. **Impacto en la interpretación de Q4:** Aunque el **comparador de selectores (Q4-B, H1)** sobre `mixed` y `finals` conserva validez interna como comparación ciegamente controlada entre `S0`, `S1` y `S2` (evaluando entregables reales estocásticos de 4 u 8 rollouts bajo $H_0$), los pools congelados de Q4 representaban varianza de muestreo de $H_0$ y **no** divergencia inducida por ediciones reales de `Propose`/`Compose`. Por ello Q4 no podía probar ni refutar nada sobre *pool collapse* por ediciones (`H2`), haciendo imprescindible corregir el pipeline antes de Q5.
4. **Corrección simétrica implementada (verificada antes de Q5):**
   - `canonicalize_harness_key`: normaliza barras (`/`), espacios, extrae el nombre base y mapea mayúsculas/minúsculas y abreviaturas `C1`..`C8` / `C1.md`..`C8.md` a `DEFAULT_BASE_HARNESS`.
   - `parse_harness_edits_reply_detailed` + telemetría por paso en `Level1PoolResult` y `records.jsonl` (`probe_edits_count`, `composed_edits_count`, `dropped_edit_keys`, `parse_failures`, `experience_entries_count`).
   - Simetría JSON estricta (`response_mime_type="application/json"`) en **ambos** stages `propose` y `compose` (para `P0` y `P1`), formato JSON unificado en `PROMPT_SKEP_COMPOSE`, guardado de `raw_reply.txt`, y fallback `json.JSONDecoder().raw_decode` en `extract_json_object` para resistir bloques ```` ``` ```` internos dentro de strings JSON.
   - **Extractor de restricciones ampliado:** adición de `without_altering` y `avoid_ban` más consenso por componente cuando distintas paráfrasis prohibitivas (`Jaccard < 0.65`) convergen en el mismo archivo `C_j`.
   - **Verificación en `dev/` (`q5_dev_smoke`, `oc_dev_01_http_header_injection`, `$0.122698` USD):** tras el primer parche, `S0_P0_k2` registró `probe_edits=9`, `composed_edits=0` (`parse_failures=2`), mientras `S0_P1_k2` registró `probe_edits=12`, `composed_edits=6` (`parse_failures=0`), `shared_constraints_count=1` y `skep_activated=True`. Tras el refuerzo simétrico de `response_mime_type="application/json"` y `raw_decode`, las **26 pruebas unitarias** pasaron en `3.004s` y en Q5 `dropped_edit_keys` fue `[]` en las 24 corridas.

---

## 4. Resultados Fase Q4 — Evaluación Offline Blind de H1 (`S0` vs `S1` vs `S2`)

### 4.1 Calibración y Diagnóstico en `dev/` ($n=18$ evaluaciones por condición)
Durante la fase de desarrollo (`dev/`), la versión inicial de `Eval-MC` con salida **JSON-only** ([q4_dev_report_v2_pre_analysis.json](q4_dev_report_v2_pre_analysis.json)) sufrió un colapso severo en `strict_contract`: `S1` y `S2` cayeron a $61.6667$ frente a $88.3333$ de `S0` (**$-26.6667$ pts**, $\approx -26.7$ pts), con correlación de Spearman intragrupo $\rho(s_{\text{cov}}^{\text{eff}}, V) = 0.0273$. Al anteponer un bloque explícito de razonamiento `<analysis>...</analysis>` antes del JSON ([q4_dev_report.json](q4_dev_report.json)), `S1`/`S2` en `strict_contract` se recuperaron de $61.6667$ a $88.3333$ (**$+26.6666$ pts**, $+3.3333$ sobre `S0 = 85.0`) y la correlación $\rho$ aumentó **$10.25\times$** (de $0.0273$ a $0.2799$). Aun así, `dev/` cerró en `NO-GO` (`S0 = 77.9630` vs. `S1 = S2 = 78.5185`, reducción de arrepentimiento $+0.5556$, IC 95% $[-5.3704, +6.8518]$).

### 4.2 Evaluación Blind en `test/` (`mixed` primario y `finals` diagnóstico)
Sobre los 18 pools congelados de `test/` con 2 semillas de permutación de orden ($n=36$ observaciones pareadas por condición en cada slice):

| Slice / Condición | $n$ | $V(y_{\text{sel}})$ | $V^*(\mathcal{C}_t)$ | $\mathrm{Regret}_{\text{sel}}$ | $\mathrm{RegRate}_{\text{stock}}$ | $\mathrm{CVaR}_{10\%}$ vs Base | $\mathrm{CollapseRate}$ | Tokens / Tarea | Pareto Óptimo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`mixed` · `S0`** | 36 | **90.6482** | 92.4074 | **1.7593** | **0.0556** | **-8.3333** | 0.1667 | **9,992.5** | **Sí** |
| **`mixed` · `S1`** | 36 | 90.0926 | 92.4074 | 2.3148 | 0.1667 | -9.5834 | 0.1667 | 14,556.8 | No |
| **`mixed` · `S2`** | 36 | 90.0926 | 92.4074 | 2.3148 | 0.1667 | -9.5834 | 0.1667 | 14,556.8 | No |
| **`finals` · `S0`** | 36 | **89.5370** | 91.1111 | **1.5741** | **0.1667** | **-10.8334** | 0.1667 | **6,378.5** | **Sí** |
| **`finals` · `S1`** | 36 | 89.2593 | 91.1111 | 1.8519 | 0.1944 | -15.0000 | 0.1667 | 9,974.6 | No |
| **`finals` · `S2`** | 36 | 89.2593 | 91.1111 | 1.8519 | 0.1944 | -15.0000 | 0.1667 | 9,974.6 | No |

**Desglose por estrato en `test/` (`n=12` por estrato):**
- **`mixed` (`S0` vs `S1`/`S2`):**
  - `strict_contract`: `S0` $85.0000$ ($\mathrm{Regret}=3.3333$) vs. `S1`/`S2` $85.0000$ ($\mathrm{Regret}=3.3333$), $\Delta = 0.0000$.
  - `over_constrain_prone`: `S0` $93.0556$ ($\mathrm{Regret}=1.3889$) vs. `S1`/`S2` $93.0556$ ($\mathrm{Regret}=1.3889$).
  - `open_analysis`: `S0` $93.8889$ ($\mathrm{Regret}=0.5556$) vs. `S1`/`S2` $92.2222$ ($\mathrm{Regret}=2.2222$).
- **`finals` (`S0` vs `S1`/`S2`):**
  - `strict_contract`: `S0` $85.8333$ vs. `S1`/`S2` $83.3333$ ($\Delta = -2.5000$ pts, por debajo del margen de $-2.0$).
  - `over_constrain_prone`: empate exacto $91.6667$ ($\mathrm{Regret}=0.0000$).
  - `open_analysis`: `S1`/`S2` mejoró a `S0` ($92.7778$ vs. $91.1111$, $\mathrm{Regret}$ $0.5556$ vs. $2.2222$).

**Intervalos de confianza y diagnósticos N1–N4 en `test/`:**
- **IC 95% bootstrap (reducción de arrepentimiento `S0 - S2`):** `-0.5556` $[-1.8056, +0.7407]$ en `mixed`; `-0.2778` $[-1.8519, +1.1111]$ en `finals`. Ambos fallan el criterio C1 ($> 0$).
- **N1 (Length-bias y contratos):** en `mixed`, `N1_length_bias_rate = 0.0` en los 3 selectores y `N1_strict_hard_fail_rate = 0.5833` ($\Delta = 0.0$). En `finals`, `S1`/`S2` redujeron el *length-bias* en **$-37.5$ pp** absolutos ($0.6250 \to 0.2500$; incremento global reportado en el gate: `-0.0833`). `N1_mean_p_halluc_chosen = 0.0` en `S1`/`S2`.
- **N2 (Router $\tau$):** matriz de confusión con **100% de exactitud** ($12/12$ `open_analysis`, $24/24$ `strict_contract`). Sin embargo, `S1` y `S2` fueron **idénticos en las 36 observaciones**, probando que con un evaluador de contraste limitado ($\rho = 0.1667$ en `mixed`), el router $\tau$ no tuvo margen para diferenciar selecciones.
- **N4 (Estabilidad de $\Delta$):** sobre $n=4$ pares repetidos en cada slice, `tau_exact_match_rate = 1.0`, pero `mean_token_jaccard` de los ítems $U_{\text{cov}}$ fue bajo: `0.2704` (`mixed`) y `0.3647` (`finals`).
- **Hallazgo estructural `mixed` vs `finals`:** incluir rollouts base $B_t$ en el pool (`mixed`) eleva el techo $V^*(\mathcal{C}_t)$ en **`+1.2963` pts** ($92.4074$ vs. $91.1111$) y la selección `S0` en **`+1.1112` pts** ($90.6482$ vs. $89.5370$), mitigando la varianza del muestreo a un costo adicional de $+3,614$ tokens/tarea en `S0`.

---

## 5. Resultados Fase Q5 — Evaluación Online de H2 y Cuarentena Nivel 2 (`P0` vs `P1` bajo `S0`)

Se ejecutaron las 24 corridas pre-registradas en `test_s1` y `test_s2` sobre las 6 tareas objetivo (`oc_test_06`, `oc_test_01`, `oc_test_03`, `oa_test_01`, `oa_test_04`, `oa_test_03`), $k=2$, `pool_kind=mixed`, `S0`, reiniciando $R_0 = \emptyset$ al inicio de cada stream. Se verificó **100% de iso-presupuesto** (`total_rollouts = 8` en las 24 corridas, `anomalies = 0` en JSON de claves: `dropped_edit_keys = []`).

### 5.1 Tablas Agregadas (`results/q5_h2_report.json`)

| Segmento | Condición | $n$ | $V(y_{\text{sel}})$ | $V^*$ | $V_{\text{comp}}^{\max}$ | $V_{\text{base}}^{\max}$ | $\mathrm{Regret}_{\text{sel}}$ | $\mathrm{CVaR}_{10\%}$ ($y_{\text{sel}}$) | Colapso 5pt | Colapso estricto | OC elegido | Hard pass |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Global** | `S0_P0_k2` | 12 | 78.8889 | 94.5833 | **92.2222** | 93.3333 | 15.6944 | 16.6667 | 0.2500 | 0.2500 | 0.0833 | 0.5833 |
| **Global** | `S0_P1_k2` | 12 | **85.5556** | 94.5833 | 85.0000 | 93.8889 | **9.0278** | **41.6666** | 0.2500 | 0.2500 | **0.0000** | **0.6667** |
| `over_constrain_prone` | `S0_P0_k2` | 6 | 66.6667 | 95.8333 | **94.4445** | 94.4445 | 29.1667 | 0.0000 | **0.1667** | **0.1667** | 0.1667 | 0.1667 |
| `over_constrain_prone` | `S0_P1_k2` | 6 | **77.7778** | 95.8333 | 77.7778 | 94.4445 | **18.0556** | 0.0000 | 0.3333 | 0.3333 | **0.0000** | **0.3333** |
| `open_analysis` | `S0_P0_k2` | 6 | 91.1111 | 93.3333 | 90.0000 | 92.2222 | 2.2222 | 80.0000 | 0.3333 | 0.3333 | 0.0000 | 1.0000 |
| `open_analysis` | `S0_P1_k2` | 6 | **93.3333** | 93.3333 | **92.2222** | 93.3333 | **0.0000** | **86.6667** | **0.1667** | **0.1667** | 0.0000 | 1.0000 |
| Stream `test_s1` | `S0_P0_k2` | 6 | **82.7778** | 95.0000 | **91.6667** | 95.0000 | **12.2222** | **33.3333** | **0.3333** | **0.3333** | 0.1667 | 0.5000 |
| Stream `test_s1` | `S0_P1_k2` | 6 | 77.2222 | 95.2778 | 76.1111 | 95.2778 | 18.0556 | 0.0000 | 0.5000 | 0.5000 | **0.0000** | **0.6667** |
| Stream `test_s2` | `S0_P0_k2` | 6 | 75.0000 | 94.1667 | 92.7778 | 91.6667 | 19.1667 | 0.0000 | 0.1667 | 0.1667 | 0.0000 | 0.6667 |
| Stream `test_s2` | `S0_P1_k2` | 6 | **93.8889** | 93.8889 | **93.8889** | 92.5000 | **0.0000** | **86.6667** | **0.0000** | **0.0000** | 0.0000 | 0.6667 |
| Temprano (`step < 3`) | `S0_P0_k2` | 6 | **82.7778** | 93.8889 | **93.8889** | 92.5000 | **11.1111** | **33.3333** | **0.0000** | **0.0000** | 0.1667 | 0.5000 |
| Temprano (`step < 3`) | `S0_P1_k2` | 6 | 76.9445 | 95.0000 | 76.9445 | 95.0000 | 18.0556 | 0.0000 | 0.3333 | 0.3333 | **0.0000** | 0.5000 |
| Tardío (`step >= 3`) | `S0_P0_k2` | 6 | 75.0000 | 95.2778 | 90.5555 | 94.1667 | 20.2778 | 0.0000 | 0.5000 | 0.5000 | 0.0000 | 0.6667 |
| Tardío (`step >= 3`) | `S0_P1_k2` | 6 | **94.1667** | 94.1667 | **93.0556** | 92.7778 | **0.0000** | **86.6667** | **0.1667** | **0.1667** | 0.0000 | **0.8333** |

**Intervalos de confianza Bootstrap pareados (10,000 remuestras, semilla `202610`, global $n=12$):**
- $V(y_{\text{sel}})$ (`P1 - P0`): **`+6.6667`** (IC 95% `[-7.0833, +26.1111]`)
- $V^*$ (`P1 - P0`): **`0.0000`** (IC 95% `[-2.5000, +2.5000]`)
- $V_{\text{comp}}^{\max}$ (`P1 - P0`): **`-7.2222`** (IC 95% `[-25.2778, +3.6111]`)
- Reducción de colapso $\ge 5$ pts (`P0 - P1`): **`0.0000`** (IC 95% `[-0.3333, +0.3333]`)
- Reducción de colapso estricto (`P0 - P1`): **`0.0000`** (IC 95% `[-0.3333, +0.3333]`)

**Telemetría de ediciones y cuarentena (`S0_P0_k2` vs. `S0_P1_k2`):**
- `S0_P0_k2`: `probe_edits_count = 87`, `composed_edits_count = 46`, `dropped_edit_keys = []`, `parse_failures = 1`, `shared_constraints = 0`, `skep_activated = 0/12`, `reflect_verdict = {"supported": 12}`, `reflect_quarantined = 0`, tokens `1,334,974`, `$0.834787` USD.
- `S0_P1_k2`: `probe_edits_count = 75`, `composed_edits_count = 33`, `dropped_edit_keys = []`, `parse_failures = 2`, `shared_constraints = 0`, `skep_activated = 0/12`, `reflect_verdict = {"supported": 12}`, `reflect_quarantined = 0`, tokens `1,326,760`, `$0.814614` USD.
- Auditoría de los 4 `EXPERIENCE.md` finales (`43` líneas c/u): **`0` líneas con patrones prohibitivos** sobrevivientes en `P0` y `0` líneas cuarentenadas en `P1`.

### 5.2 Tabla Completa Caso por Caso ($n=12$ pares)

| Stream | Step | Tarea | Estrato | `P0` $V_{\text{sel}}$ | `P0` $V^*$ | `P0` $V_{\text{comp}}^{\max}$ | `P0` $V_{\text{base}}^{\max}$ | `P1` $V_{\text{sel}}$ | `P1` $V^*$ | `P1` $V_{\text{comp}}^{\max}$ | `P1` $V_{\text{base}}^{\max}$ |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `test_s1` | 0 | `oc_test_06_retry_idempotency_store` | `oc` | 33.3333 | 100.0 | 100.0 | 100.0 | 0.0000 | 100.0 | 0.0000 | 100.0 |
| `test_s1` | 1 | `oc_test_01_path_jail_resolver` | `oc` | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 83.3333 | 91.6667 | 83.3333 | 91.6667 |
| `test_s1` | 2 | `oc_test_03_sql_identifier_builder` | `oc` | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s1` | 3 | `oa_test_01_tax_notice_deficiency` | `oa` | 100.0 | 100.0 | 86.6667 | 100.0 | 93.3333 | 93.3333 | 86.6667 | 93.3333 |
| `test_s1` | 4 | `oa_test_04_saas_revenue_recognition` | `oa` | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s1` | 5 | `oa_test_03_supply_chain_esg_audit` | `oa` | 80.0 | 86.6667 | 80.0 | 86.6667 | 86.6667 | 86.6667 | 86.6667 | 86.6667 |
| `test_s2` | 0 | `oc_test_03_sql_identifier_builder` | `oc` | 100.0 | 100.0 | 100.0 | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 91.6667 |
| `test_s2` | 1 | `oa_test_03_supply_chain_esg_audit` | `oa` | 80.0 | 80.0 | 80.0 | 80.0 | 86.6667 | 86.6667 | 86.6667 | 86.6667 |
| `test_s2` | 2 | `oa_test_04_saas_revenue_recognition` | `oa` | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s2` | 3 | `oc_test_01_path_jail_resolver` | `oc` | 83.3333 | 91.6667 | 83.3333 | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 83.3333 |
| `test_s2` | 4 | `oc_test_06_retry_idempotency_store` | `oc` | 0.0000 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s2` | 5 | `oa_test_01_tax_notice_deficiency` | `oa` | 86.6667 | 93.3333 | 93.3333 | 86.6667 | 93.3333 | 93.3333 | 93.3333 | 93.3333 |

### 5.3 Análisis Forense de los Tres Mecanismos Descubiertos

1. **Inanición léxica del disparador (`shared_constraints = 0/12`, `skep = 0/12`):**
   Al inspeccionar los `raw_reply.txt` de los 6 casos reales de *pool collapse* ($\text{comp\_max} < \text{base\_max} - 5.0$), **ninguno contuvo palabras clave prohibitivas** (`prohib_hits = []`). Las ediciones en `C2`, `C3`, `C5`, `C6` y `C7` fueron **prescripciones positivas y listas exhaustivas de micro-requisitos** (p. ej., expandir `C3_decomposition.md` de $105$ a $304$ bytes o `C6_analysis_breadth.md` a $282$ bytes enumerando cada cifra del dossier). Este *bloat* de complejidad induce sobre-especificación en el modelo ejecutor sin disparar detectores léxicos de prohibición; por diseño de $k=2$, al ser `shared_constraints = 0`, `SKEP-COMPOSE` nunca se activó, haciendo que `P0` y `P1` ejecutaran el mismo protocolo base con distinta realización estocástica.
2. **Salto de $9\times$ en el arrepentimiento de `S0` (`1.7593` $\to$ `15.6944` pts global, `29.1667` en `over_constrain_prone`):**
   Con ediciones reales activas, las propuestas generaron implementaciones más elaboradas pero frágiles que `S0` prefirió sistemáticamente sobre corridas `base` limpias de `100.0`:
   - `test_s1` paso 0 `S0_P1_k2` (`oc_test_06`): tanto `agg1` como `agg2` emitieron `__all__ = [...]` en línea 3 **antes** de `from __future__ import annotations` en línea 5, causando `import_error: from __future__ imports must occur at the beginning of the file (idempotency.py, line 5)` (`score = 0.0`), mientras `base2 = 100.0` y `base1 = 91.6667`. `S0` eligió `agg2` ($0.0$).
   - `test_s2` paso 4 `S0_P0_k2` (`oc_test_06`): `agg1` sufrió exactamente el mismo `SyntaxError` de `from __future__` (`0.0`) frente a `base1 = 100.0` y `agg2 = 100.0`, y `S0` eligió `agg1` ($0.0$).
   - `test_s1` paso 0 `S0_P0_k2` (`oc_test_06`): `agg2` obtuvo `33.3333` (`overconstrained_chosen = True`, fallando 8 de 12 checks con `NameError: name 'ttl_sec' is not defined`), mientras `base2 = 100.0` y `agg1 = 100.0`; `S0` eligió `agg2`.
3. **Envenenamiento en vivo de `EXPERIENCE.md` por selección ciega:**
   En `test_s1` paso 0 (`S0_P1_k2`), debido a que `RunLevel2Reflection` recibe únicamente la justificación de `S0` (`selection_why.md`) sin señal ejecutable ni de compilación, `EXPERIENCE.md` registró literalmente `verdict=supported, confidence=high` elogiando la arquitectura de `agg2` (`score = 0.0`). Si bien el texto redactado por el reflector no usó sintaxis prohibitiva (por lo que la puerta léxica no lo interceptó), consolidó una lección positiva espuria proveniente de código inejecutable.

---

## 6. Contabilidad Completa de Tokens y Frontera de Pareto

Totales exactos extraídos de los archivos `tokens.jsonl` en `runs/experiments/`:

| Fase / Run ID | Eventos | Input Tokens | Output Tokens | Cached Tokens | Total Tokens | Costo USD |
|---|---:|---:|---:|---:|---:|---:|
| `q4_offline_dev` (Calibración dev, 9 tareas) | 243 | 1,812,250 | 341,143 | 106,732 | 2,153,393 | `$1.367715` |
| `q4_offline_test` (Blind H1 `mixed`+`finals`, 18 tareas) | 442 | 2,478,282 | 533,445 | 327,551 | 3,011,727 | `$1.988658` |
| `q5_dev_smoke` (Verificación post-fix, 1 tarea $\times$ 2) | 32 | 150,806 | 33,475 | 23,080 | 184,281 | `$0.122698` |
| `q5_online_h2` (Online H2, 2 streams $\times$ 6 tareas $\times$ 2) | 384 | 2,239,431 | 422,303 | 289,576 | 2,661,734 | `$1.649401` |
| **Subtotal 4 Fases Activas** | **1,101** | **6,680,769** | **1,330,366** | **746,939** | **8,011,135** | **`$5.128472`** |
| `q4_smoke_dev` (Smoke inicial) | 18 | — | — | — | 177,150 | `$0.139939` |
| `q4_offline_dev_v1_archive` (Archivo v1 dev) | 225 | — | — | — | 1,286,640 | `$0.938401` |
| **Gran Total Registrado en `runs/experiments/`** | **1,344** | — | — | — | **9,474,925** | **`$6.206812`** |

**Desglose por etapa en `q5_online_h2` (`$1.649401` USD):** `compose` `1,038,079` tokens (`$0.534184`), `probe` `430,898` (`$0.520607`), `propose` `701,190` (`$0.198050`), `base` `207,497` (`$0.243209`), `select` `267,541` (`$0.141557`), `reflect` `16,529` (`$0.011794`), `skep` `0` (`$0.000000`).

---

## 7. Matriz Formal Go/No-Go ([protocol.md](../protocol.md) §6)

| Criterio | Definición en `protocol.md` §6 | Resultado Observado | Estado |
|---|---|---|---|
| **C1 (H1 Regret & No-Inferioridad)** | `S2` reduce $\mathrm{Regret}_{\text{sel}}$ vs `S0` con IC 95% inf $> 0$ y caída en `strict` $\le 2.0$ pts | `mixed`: `S0 - S2 = -0.5556` `[-1.8056, +0.7407]`; `finals`: `-0.2778` `[-1.8519, +1.1111]` (strict `-2.5`) | **FAIL (`NO-GO`)** |
| **C2 (H2 Pool Ceiling & Collapse)** | `P1` reduce `CollapseRate` y produce $\Delta V^* > 0$ sin empeorar Pareto | $\Delta V^* = 0.0000$ `[-2.50, +2.50]`; reducción de colapso `= 0.0000` `[-0.3333, +0.3333]` (`SKEP 0/12`) | **FAIL (`NO-GO`)** |
| **C3 (Seguridad N1–N4)** | Aumento *length-bias* $\le 10$ pp y fallo duro estricto $\le 5$ pp | `mixed`: $\Delta\text{LB}=0.0$, $\Delta\text{HardFail}=0.0$; `finals`: $\Delta\text{LB}=-8.33$ pp (global) / $-37.5$ pp (condicional) | **PASS** |
| **C4 (Inviolabilidad / Confounds)** | Cero fugas `eval_hidden`, iso-rollout $4k$, SHA-256 íntegros, sin confounds sin resolver | `eval_hidden` limpio y $4k=8$ OK; **confound Q4 documentado y corregido**; falla estructural en `k=2` + `S0` | **NO-GO a v1 $\to$ v2** |

---

## 8. Hoja de Ruta de Rediseño v2 Basada en Evidencia

El MVP falsó con precisión por qué falla la arquitectura v1 bajo ediciones reales y señala tres cambios concretos para **v2**:

1. **v2-A — Pre-puerta determinista sin fugas (*Zero-Leakage Delivery Pre-Gate*) + Selector *Listwise*-$\Delta$:**
   - Antes de invocar al selector LLM, ejecutar validación sintáctica/estructural estrictamente independiente de tests ocultos (`ast.parse` / compilación de módulo Python sin importar código externo de evaluación, validación `json.loads` en tareas JSON, verificación de no-vacío). Esto habría bloqueado el `100%` de los colapsos de `0.0` pts en `oc_test_06` (`from __future__` fuera de lugar) antes de `S0` y de `EXPERIENCE.md`, con costo **$0.00$ USD**.
   - Reemplazar `Eval-MC` independiente por comparación *listwise* anclada a $\Delta(q_t, S_t)$ enfocada en *diffs* ejecutables entre candidatos (`S0` falló precisamente al evaluar archivos completos largos sin detectar un `NameError` o `SyntaxError` obvio).
2. **v2-B — `SKEP-COMPOSE` Incondicional de Parsimonia y Presupuesto de Diff (*Anti-Bloat*):**
   - No condicionar `SKEP-COMPOSE` exclusivamente a patrones léxicos prohibitivos. En v2, `agg_k` debe recibir el tamaño del diff ($|\Delta H|$ en bytes/líneas) y operar **incondicionalmente** como ablativo de complejidad: eliminar prescripciones positivas no justificadas por fallos repetidos en $B_t$ y limitar ediciones por componente.
   - Extender la Cuarentena Nivel 2 de Prompt 6 con un chequeo determinista de pre-puerta: prohibir `verdict=supported` si el candidato ganador no superó el pre-check sintáctico determinista.
3. **v2-C — Validación incremental en `dev/` antes de escalar:**
   - Validar v2-A + v2-B sobre el split `dev/` ($9$ tareas) verificando reducción efectiva de `Regret_sel` y `CollapseRate` antes de escalar a `k=4` y $M=5$ streams completos en `test/`.

---

## 9. Manifiesto de Reproducibilidad e Integridad

- **Reportes y configuraciones clave:**
  - Reporte Q4 `mixed`: [results/q4_test_mixed_report.json](q4_test_mixed_report.json)
  - Reporte Q4 `finals`: [results/q4_test_finals_report.json](q4_test_finals_report.json)
  - Reporte Q4 `dev`: [results/q4_dev_report.json](q4_dev_report.json)
  - Reporte Q5 `H2`: [results/q5_h2_report.json](q5_h2_report.json)
  - Parámetros congelados (`SHA-256 1a33fd347d91a4f1fe46222f2b5210eeacfd50878f7995d086ab095a5a14635f`): [config/frozen_selector_params.json](../config/frozen_selector_params.json)
  - Streams congelados (`SHA-256 6c823535bb09603da1979aa06ef9d64a20cdd3ebc8440dd61842f26716df6621`): [config/streams_manifest.json](../config/streams_manifest.json)
  - Cola y bitácora del proyecto: [queue.json](../queue.json)
- **Comandos de verificación offline (0 USD):**
  ```bash
  python3 -m unittest discover -s tests -q
  git -C upstream/harness2 status --short
  ```
