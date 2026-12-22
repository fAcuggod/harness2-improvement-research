# Arquitectura del Proyecto de Investigación (`research Harness²`)

Este documento define la ingeniería del proyecto, el flujo de trabajo orientado a **CPT (Cost Per Token)**, el ruteo de subagentes, las **Reglas de Inviolabilidad** y la **Cola de Ejecución Automática** para garantizar rigor científico y reproducibilidad con presupuesto controlado.

---

## 1. Estructura de Directorios Objetivo

```text
research Harness²/
├── 2610.14224v1.pdf                 # Paper fuente (solo lectura)
├── protocol.md                      # Protocolo experimental pre-registrado (algoritmos, prompts, H1-H3)
├── ARCHITECTURE.md                  # Este documento (workflow, CPT, guardrails, subagentes)
├── queue.json                       # Cola de ejecución automática con estados, presupuestos y checkpoints
├── upstream/
│   └── harness2/                    # Clon limpio de github.com/google-research/harness2 (NO editar directo)
├── src/
│   ├── selector/
│   │   ├── delta_precommit.py       # Etapa 1: Δ(q_t, S_t) con aislamiento físico de candidates/
│   │   ├── eval_multicriteria.py    # Etapa 2: Evaluador ciego estructurado (scores_matrix.json)
│   │   └── aggregator.py            # Etapa 3: Reglas deterministas S1 / S2 (0 tokens) + formatter Prompt 5
│   ├── pool/
│   │   ├── extract_shared_constraints.py  # Diff determinista sobre ΔH (0 tokens)
│   │   ├── skep_prompts.py          # Prompts SKEP-PROPOSE, SKEP-COMPOSE y Quarantine Gate (Prompt 6)
│   │   └── patch_hooks.py           # Adaptadores limpios sobre upstream/harness2 sin contaminar el repo base
│   ├── guards/
│   │   ├── anti_leakage_guard.py    # Verificación automática previa a cada sesión LLM
│   │   └── token_ledger.py          # Contabilidad estricta por etapa (T_base..T_reflect) y hard caps
│   └── eval/
│       ├── offline_selector_bench.py # Ablación offline de S0/S1/S2 sobre pools congelados
│       ├── stream_runner.py         # Runner 2x2 / 3x2 con shuffled streams y seeds fijas
│       └── stats_pareto.py          # Paired bootstrap, CVaR-10%, Regret, CollapseRate, N1-N4, Pareto
├── config/
│   ├── frozen_selector_params.json  # Hiperparámetros congelados tras dev split (+ sha256)
│   └── streams_manifest.json        # Permutaciones de tareas y semillas fijas
├── benchmarks/
│   └── mvp/
│       ├── dev/                     # 8-9 tareas (3 por estrato) — único set de calibración
│       └── test/                    # 16-21 tareas (5-7 por estrato) — evaluación blind final
├── runs/
│   ├── frozen_pools/                # Pools C_t y trazas P0/P1 guardados en disco para reutilización CPT
│   └── experiments/                 # Logs append-only (JSONL) con git commit, config hash y tokens
└── results/                         # Tablas, gráficos de Pareto y reportes finales
```

---

## 2. Reglas de Inviolabilidad (Hard Guardrails)

Estas reglas tienen prioridad absoluta sobre cualquier optimización de velocidad o conveniencia. Violar cualquiera invalida la corrida y detiene la cola automáticamente.

1. **Inviolabilidad 1 — Anti-Leakage Guard (físico + programático):**
   - **Aislamiento de evaluación:** Los archivos de rúbricas, tests ocultos y scripts de puntuación (`eval_hidden/`) viven **fuera** del directorio de contexto del agente y nunca se montan en el workspace de ninguna sesión (`Propose`, `Probe`, `Compose`, `Delta`, `Selector`, `Reflect`).
   - **Aislamiento de Etapa 1 ($\Delta$):** El runner de $\Delta(q_t, S_t)$ crea un directorio temporal que monta **únicamente** `context/task.md` y `context/source/`; `context/candidates/` no existe en ese filesystem.
   - **Pre-flight assertion (`anti_leakage_guard.py`):** Antes de cada invocación LLM, un chequeo determinista verifica el árbol de archivos montado y aborta con `LeakageViolationError` si detecta rutas de evaluación, candidatos en Etapa 1 o strings prohibidos (`rubric`, `answer_key`, `ground_truth`, `hidden_tests`).

2. **Inviolabilidad 2 — Higiene Estricta Dev / Test:**
   - Toda calibración de prompts, regex de `extract_shared_constraints.py` y pesos $(\mathbf{w}_{\text{strict}}, \mathbf{w}_{\text{open}}, \lambda_h, \gamma)$ ocurre **exclusivamente** en `benchmarks/mvp/dev/`.
   - Antes de ejecutar cualquier tarea de `benchmarks/mvp/test/`, se congela `config/frozen_selector_params.json` y se registra su hash SHA-256 en `runs/experiments/manifest.jsonl`. Prohibido modificar parámetros tras ver resultados de `test/`.

3. **Inviolabilidad 3 — Contabilidad Iso-Token y Cero Cherry-Picking:**
   - Cada llamada LLM registra `(task_id, stage, model, input_tokens, output_tokens, cached_tokens, latency_ms)` en `token_ledger.py`.
   - Los logs de experimentos son **append-only**: ninguna corrida fallida, timeout o regresión se borra ni se filtra. Los fallos de entrega cuentan con $V(y) = 0$ (o el score real del evaluador) y se reportan explícitamente.
   - Ninguna mejora se declara superior si solo gana gastando más cómputo fuera de la frontera de Pareto.

4. **Inviolabilidad 4 — Pureza de Upstream:**
   - `upstream/harness2/` se mantiene limpio (commit fijado y registrado). Todas las modificaciones experimentales se implementan como módulos/adaptadores en `src/` o parches reproducibles versionados, nunca editando `upstream/` sin trazabilidad.

5. **Inviolabilidad 5 — Control Humano en Checkpoints de Alto Impacto:**
   - La cola automática ejecuta de forma autónoma tareas de inspección, ingeniería, tests unitarios y validaciones baratas, pero se **detiene obligatoriamente** en checkpoints marcados `requires_human_checkpoint: true` (antes de congelar el dev split, antes de lanzar corridas pagas de API en el test split, o si cambia una hipótesis).

---

## 3. Disciplina Dual de Tokens: Usage Quota (Antigravity) vs. Pareto Experimental (Harness²)

Separamos explícitamente dos capas independientes para no confundir la optimización del flujo de trabajo personal con el rigor científico del experimento:

### 3.1 Capa A — CPT de Usage Quota Personal (Orquestación en Antigravity)
Objetivo: ahorrar cuota del modelo principal pesado sin perder rigor ni profundidad científica.
1. **Separación Arquitecto vs. Ejecutor:** El modelo principal (orquestador) **solo** hace diseño de contratos/algoritmos, análisis científico de resultados (H1–H3, N1–N4), auditoría adversarial de diffs y decisiones en checkpoints.
2. **Delegación obligatoria a `flash` / `flash_lite`:** Toda ejecución de scripts experimentales (Q4/Q5), edición mecánica, parseo de logs JSONL, armado de tablas y corrida de tests se delega a subagentes con `Model: "flash"` (o `"flash_lite"` para inspecciones mecánicas), exigiendo **respuestas acotadas de ≤15–20 líneas** con métricas y rutas (`archivo:línea`), sin volcar archivos ni logs largos al contexto principal.
3. **Lectura Quirúrgica y Mapa Persistente:** Consultar `docs/upstream_map.md` en lugar de re-escanear `upstream/harness2/`; leer solo rangos de líneas puntuales.
4. **Tests Incrementales y `/compact` por Hito:** Correr tests con flags silenciosos (`unittest` / `pytest -q`) y persistir todo el estado en `queue.json` y reportes en disco para poder ejecutar `/compact` tras cada fase.

### 3.2 Capa B — Presupuesto Iso-Token del Experimento Científico (Frontera de Pareto)
Objetivo: validez metodológica en la comparación de `(S0, P0)` vs. `(S2, P1)` bajo un modelo congelado $M$ elegido por criterio científico (independiente de la cuota de Antigravity).
1. **Congelamiento de Pools (*Freeze-Once, Score-Many*):** En Fase 2 (`Q4`), generamos los pools `P0` una sola vez en `runs/frozen_pools/` para evaluar `S0`, `S1`, `S2` (en `mixed` y corte diagnóstico `finals`) sobre exactamente los mismos candidatos sin varianza estocástica.
2. **Cálculo Determinista en Python (0 tokens LLM de experimento):** `extract_shared_constraints.py`, cálculo de $\tau$, y agregación de `S1`/`S2` desde la misma `scores_matrix.json`.
3. **Contabilidad Exacta + Hard Caps (`token_ledger.py`):** Registra `input_tokens`, `output_tokens` (incluyendo `thoughtsTokenCount` en modelos razonadores), `cached_tokens` y `cost_usd` en JSONL append-only con topes duros (`max_tokens_per_task`, `max_usd_per_run`).

---

## 4. Política de Delegación y Ruteo de Subagentes

| Tipo de tarea | Modelo / Agente | Regla de salida y alcance |
| :--- | :--- | :--- |
| Búsquedas mecánicas, conteo de archivos, inventario de rutas/símbolos en `upstream/harness2/` | `research` con `Model: "flash_lite"` | Máx. 15–20 líneas con `archivo:línea`. Nunca volcar archivos enteros. |
| Exploración de módulos de `upstream/harness2/`, revisión de logs/traces, chequeo de duplicados o schema linting | `research` / `self` con `Model: "flash"` | Respuestas estructuradas breves; solo delegar si requiere >3 lecturas/comandos. |
| Lookups puntuales (1–3 archivos o comandos) | Agente principal directo (sin subagente) | Batch en paralelo en un solo turno. |
| Diseño de algoritmos, integración crítica (`patch_hooks.py`), análisis de causa raíz, revisión estadística y auditoría adversarial del diff final | Agente principal (`inherit`) o subagente con `Model: "inherit"` / `"pro"` | Para revisión adversarial, pasar únicamente el `.patch` y el contrato de inviolabilidad. |

---

## 5. Arquitectura de la Cola de Ejecución Automática (`queue.json`)

La ejecución del proyecto sigue una máquina de estados persistida en `queue.json`:

- **Estados posibles por ítem:** `pending` → `in_progress` → `awaiting_checkpoint` → `done` | `blocked` | `failed`.
- **Regla de avance automático:** Al recibir luz verde del usuario, el orquestador toma el siguiente ítem `pending` cuyas `depends_on` estén en `done`, ejecuta sus subtareas encadenando validaciones y tests, actualiza `queue.json` con los artefactos producidos y el costo real de tokens, y continúa automáticamente con el siguiente ítem **hasta alcanzar un ítem con `requires_human_checkpoint: true` o un error bloqueante**.
- **Regla de Checkpoint Educativo + Técnico:** Cada vez que la cola se detiene en un checkpoint, se presenta:
  1. Qué se ejecutó y qué evidencia concreta arrojó (archivos, hashes, métricas).
  2. Explicación clara de los patrones técnicos/estadísticos clave involucrados.
  3. 2 preguntas cortas de criterio para validar el entendimiento y el riesgo antes de destrabar el siguiente bloque.
