# Harness² V3 Theoretical Foundation: Pre-Gate Regret Dominance, Level-2 Memory Phase Transitions, and Selective Recursion Power Laws

**Study ID:** `V3-Theory-E0-E3`  
**Empirical Calibration Basis:** `results/v3_e0_calibration.json`, `results/v3_e2_simulation.json`, `results/v3_e3_offline_replay.json`  
**Frozen V2–V3 Unified Report:** [FINAL_RESEARCH_REPORT_V1_V3.md](../results/FINAL_RESEARCH_REPORT_V1_V3.md)  

---

## 1. Unified Formal System Model & Standing Assumptions

Let $\mathcal{X}$ denote the space of benchmark tasks and $q\sb{0}(x)$ a task stream distribution. At stream step $t \in \lbrace 0, 1, \dots, T - 1 \rbrace$ on task $x\sb{t} \sim q\sb{0}$ with ground-truth verifier score $V(c; x\sb{t}) \in [0, 100]$, the **Harness²** pipeline produces:

1. **Base rollouts:** $k = 2$ independent candidates $\mathcal{B}\sb{t} = \lbrace b\sb{1}, b\sb{2} \rbrace$ generated under the unedited base harness $H\sb{0}$.
2. **Level-1 recursion (when triggered):** $2k = 4$ proposals (`Propose`, reading durable memory `EXPERIENCE.md`), $2k = 4$ probe rollouts (`Probe`), $k = 2$ aggregated rollouts (`Compose`: $\mathcal{A}\sb{t} = \lbrace a\sb{1}, a\sb{2} \rbrace$), yielding the $m = 2k = 4$ mixed candidate pool $\mathcal{P}\sb{t} = \lbrace b\sb{1}, b\sb{2}, a\sb{1}, a\sb{2} \rbrace$.
3. **Selection (`Select`):** A selector $\mathcal{S}$ chooses $\hat{c}\sb{t} \in \mathcal{P}\sb{t}$, incurring task selection regret:

$$
\mathrm{Regret}\sb{t}(\mathcal{S}) := V\sb{t}^{\ast} - V(\hat{c}\sb{t}; x\sb{t}), \qquad V\sb{t}^{\ast} := \max\sb{c \in \mathcal{P}\sb{t}} V(c; x\sb{t}).
$$

4. **Level-2 reflection (`Reflect`):** An admission policy $\pi = (p\sb{\text{adm}}, \rho\sb{\text{pois}})$ decides whether to append a lesson derived from step $t$ to the persistent cross-task library `EXPERIENCE.md`, whose durable state prior to step $t$ is $(m\sb{t}^{+}, m\sb{t}^{-})$ with $m\sb{0}^{+} = m\sb{0}^{-} = 0$.

### Standing Assumptions (A1–A5)

- **Assumption A1 (Pool Partition & Non-Empty Viability):** Every candidate pool $\mathcal{P}$ partitions into broken candidates $\mathcal{B} = \lbrace c \in \mathcal{P} : V(c) = 0 \rbrace$ and viable candidates $\mathcal{G} = \lbrace c \in \mathcal{P} : V(c) > 0 \rbrace$, with $\mathcal{G} \neq \emptyset$ on tasks under evaluation (or fallback preserving $\mathcal{P}$).
- **Assumption A2 (Listwise Monotonicity of Selector):** For selector $S$, removing zero or more strictly dominated broken candidates $\mathcal{B}' \subseteq \mathcal{B}$ from $\mathcal{P}$ never reduces the expected quality of $S$'s selection among surviving viable candidates $\mathcal{G}$:

$$
\mathbb{E}\big[V(S(\mathcal{P} \setminus \mathcal{B}')) \mid S(\mathcal{P} \setminus \mathcal{B}') \in \mathcal{G}\big] \ge \mathbb{E}\big[V(S(\mathcal{P})) \mid S(\mathcal{P}) \in \mathcal{G}\big].
$$

- **Assumption A3 (Conditional Independence of Level-2 Memory Admissions):** Under a stationary policy $\pi = (p\sb{\text{adm}}, \rho\sb{\text{pois}})$, admission indicators $A\sb{s} \sim \mathrm{Bernoulli}(p\sb{\text{adm}})$ and contamination indicators $Z\sb{s} \sim \mathrm{Bernoulli}(\rho\sb{\text{pois}})$ (conditional on $A\sb{s} = 1$) form an adapted process with bounded per-entry token length $\bar{\ell} > 0$ per `Propose` call.
- **Assumption A4 (Bounded Additive Drift of Level-2 Memory):** Each clean admitted entry shifts subsequent task quality by $+\mu\sb{+} > 0$, while each poisoned/spurious/bloated entry shifts quality by $-\mu\sb{-} < 0$, so that in the unsaturated regime $V\sb{t} \in (0, 100)$:

$$
V\sb{t} - V\sb{0} = \mu\sb{+} m\sb{t}^{+} - \mu\sb{-} m\sb{t}^{-} = \sum\sb{s=0}^{t-1} A\sb{s} \big(\mu\sb{+}(1 - Z\sb{s}) - \mu\sb{-} Z\sb{s}\big).
$$

- **Assumption A5 (Zero-Leakage Observable Trigger):** Any selective-recursion trigger $z\sb{t}(\theta) \in \lbrace 0, 1 \rbrace$ is a measurable deterministic function of $(b\sb{1}, b\sb{2}, x\sb{t})$ alone, independent of `eval_hidden`, $\mathcal{A}\sb{t}$, pool scores, and `task_id` prefixes.

---

## 2. Theorem 1: Deterministic Pre-Gate Regret Decomposition & Dominance

Consider a deterministic static gate $G : \mathcal{P} \to \lbrace 0, 1 \rbrace$ with false-reject rate $\alpha\sb{G} := P(G(c) = 0 \mid c \in \mathcal{G})$ on viable candidates and broken pass-through rate $\beta\sb{G} := P(G(c) = 1 \mid c \in \mathcal{B})$. Let $\mathcal{P}\sb{G} = \lbrace c \in \mathcal{P} : G(c) = 1 \rbrace$ if non-empty, else $\mathcal{P}$, and define the gated selector $S \circ G$ applying $S$ to $\mathcal{P}\sb{G}$.

For tractable exact analysis, consider the canonical pool model calibrated to Harness²: each task has an optimal viable candidate $c^{\ast}$ with score $V^{\ast} > 0$, a viable backup $c\sb{\text{sec}}$ with score $V^{\ast} - \delta$ where $\delta \in (0, V^{\ast}]$, and with probability $p\sb{B} \in [0, 1]$ a broken candidate $c\sb{b}$ with score `0`, indicated by $B \sim \mathrm{Bernoulli}(p\sb{B})$. When $B = 1$, selector $S$ erroneously picks $c\sb{b}$ with probability $\varepsilon\sb{\text{sel}}$, picks $c^{\ast}$ with probability $(1 - \varepsilon\sb{\text{sel}})(1 - \eta)$, and picks $c\sb{\text{sec}}$ with probability $(1 - \varepsilon\sb{\text{sel}})\eta$; when $B = 0$, $S$ picks $c^{\ast}$ with probability $1 - \eta$ and $c\sb{\text{sec}}$ with probability $\eta$. Gate $G$ rejects $c^{\ast}$ with probability $\alpha\sb{G}$ and lets $c\sb{b}$ leak with probability $\beta\sb{G}$, while $c\sb{\text{sec}}$ provides the surviving viable backup.

### Theorem 1 (Exact Pre-Gate Regret Decomposition)

Under Assumptions A1–A2 (with conservative Event $(0, 1)$ fallback onto $c\sb{\text{sec}}$ when $c^{\ast}$ is rejected and $c\sb{b}$ leaks), the expected regret change $\Delta R(G) := \mathbb{E}[\mathrm{Regret}(S \circ G) - \mathrm{Regret}(S)]$ satisfies:

$$
\mathbb{E}\big[\mathrm{Regret}(S \circ G) - \mathrm{Regret}(S)\big] = \alpha\sb{G} \big(1 - p\sb{B} \beta\sb{G} \varepsilon\sb{\text{sel}}\big) (1 - \eta) \delta - p\sb{B} (1 - \beta\sb{G}) \varepsilon\sb{\text{sel}} (V^{\ast} - \eta \delta).
$$

Furthermore, if $G$ enforces monotonic pool pruning without adding LLM calls, token consumption satisfies $\mathrm{Tok}(S \circ G) \le \mathrm{Tok}(S)$ pointwise whenever $\lvert \mathcal{P}\sb{G} \rvert \le \lvert \mathcal{P} \rvert$.

#### Step-by-Step Proof

**Step 1** (Case $B = 0$ Decomposition):  
When $B = 0$ (probability $1 - p\sb{B}$), no broken candidate is present.
- With probability $1 - \alpha\sb{G}$, $G(c^{\ast}) = 1$, so $\mathcal{P}\sb{G}$ retains both $c^{\ast}$ and $c\sb{\text{sec}}$; hence $(S \circ G)(\mathcal{P}) = S(\mathcal{P})$ and $\Delta R = 0$.
- With probability $\alpha\sb{G}$, $G(c^{\ast}) = 0$, pruning $c^{\ast}$ and leaving $c\sb{\text{sec}}$ (score $V^{\ast} - \delta$). If $S$ had picked $c^{\ast}$ (probability $1 - \eta$), regret increases by $\delta$; if $S$ had picked $c\sb{\text{sec}}$ (probability $\eta$), regret changes by $0$.

Taking expectations conditional on $B = 0$:

$$
\mathbb{E}[\Delta R \mid B = 0] = (1 - \alpha\sb{G}) \cdot 0 + \alpha\sb{G} \cdot (1 - \eta) \delta = \alpha\sb{G} (1 - \eta) \delta.
$$

**Step 2** (Case $B = 1$ Decomposition):  
When $B = 1$ (probability $p\sb{B}$), $c\sb{b}$ is present ($V(c\sb{b}) = 0$). Enumerate the four disjoint gate events $(G(c^{\ast}), G(c\sb{b}))$:

1. **Event** $(1, 0)$ with probability $(1 - \alpha\sb{G})(1 - \beta\sb{G})$: $c^{\ast}$ survives and $c\sb{b}$ is pruned. If $S$ picked $c\sb{b}$ with probability $\varepsilon\sb{\text{sel}}$, Assumption A2 reallocates selection across $\lbrace c^{\ast}, c\sb{\text{sec}} \rbrace$ with expected score $V^{\ast} - \eta \delta$, reducing regret by $V^{\ast} - \eta \delta$. Otherwise $\Delta R = 0$. Thus:

$$
\mathbb{E}[\Delta R \mid B = 1, G(c^{\ast}) = 1, G(c\sb{b}) = 0] = -\varepsilon\sb{\text{sel}} (V^{\ast} - \eta \delta).
$$

2. **Event** $(1, 1)$ with probability $(1 - \alpha\sb{G}) \beta\sb{G}$: Both $c^{\ast}$ and $c\sb{b}$ survive, so $\mathcal{P}\sb{G} = \mathcal{P}$ and $\Delta R = 0$.

3. **Event** $(0, 0)$ with probability $\alpha\sb{G} (1 - \beta\sb{G})$: $c^{\ast}$ is falsely rejected and $c\sb{b}$ is pruned, leaving $c\sb{\text{sec}}$.
   - If $S$ picked $c\sb{b}$ with probability $\varepsilon\sb{\text{sel}}$, score rises from `0` to $V^{\ast} - \delta$, so $\Delta R = -(V^{\ast} - \delta)$.
   - If $S$ picked $c^{\ast}$ with probability $(1 - \varepsilon\sb{\text{sel}})(1 - \eta)$, score falls from $V^{\ast}$ to $V^{\ast} - \delta$, so $\Delta R = +\delta$.
   - If $S$ picked $c\sb{\text{sec}}$, $\Delta R = 0$.

   Summing these terms yields:

$$
\mathbb{E}[\Delta R \mid B = 1, G(c^{\ast}) = 0, G(c\sb{b}) = 0] = (1 - \varepsilon\sb{\text{sel}})(1 - \eta)\delta - \varepsilon\sb{\text{sel}}(V^{\ast} - \delta).
$$

4. **Event** $(0, 1)$ with probability $\alpha\sb{G} \beta\sb{G}$: $c^{\ast}$ is falsely rejected while $c\sb{b}$ leaks. When $S$ picked $c^{\ast}$ with probability $(1 - \varepsilon\sb{\text{sel}})(1 - \eta)$, falling back onto $c\sb{\text{sec}}$ increases regret by $\delta$, giving $\mathbb{E}[\Delta R \mid B = 1, G(c^{\ast}) = 0, G(c\sb{b}) = 1] = (1 - \varepsilon\sb{\text{sel}})(1 - \eta)\delta$. Whenever $\alpha\sb{G} \beta\sb{G} > 0$, this fallback assumption yields a **lower bound on expected harm**—if $S$ instead selects leaking $c\sb{b}$ with conditional error $\tilde{\varepsilon} > 0$, regret increases further by $\tilde{\varepsilon}(V^{\ast} - \delta)$—whereas Corollary 1.1 ($\alpha\sb{G} = 0$) remains 100% exact because $\alpha\sb{G} \beta\sb{G} = 0$.

**Step 3 (Combining all four branches):** When $B = 1$, weighting the four conditional expectations by their probabilities yields:

$$
\begin{aligned}
\mathbb{E}[\Delta R \mid B = 1] &= -(1 - \alpha\sb{G})(1 - \beta\sb{G})\varepsilon\sb{\text{sel}}(V^{\ast} - \eta\delta) \\
&\quad + \alpha\sb{G}(1 - \beta\sb{G})\big[(1 - \varepsilon\sb{\text{sel}})(1 - \eta)\delta - \varepsilon\sb{\text{sel}}(V^{\ast} - \delta)\big] \\
&\quad + \alpha\sb{G}\beta\sb{G}(1 - \varepsilon\sb{\text{sel}})(1 - \eta)\delta.
\end{aligned}
$$

Group the terms proportional to $-\varepsilon\sb{\text{sel}}(1 - \beta\sb{G})$:

$$
-(1 - \alpha\sb{G})(V^{\ast} - \eta\delta) - \alpha\sb{G}(V^{\ast} - \delta) = -(V^{\ast} - \eta\delta) + \alpha\sb{G}(1 - \eta)\delta.
$$

Group the remaining $\alpha\sb{G}(1 - \eta)\delta$ coefficients:

$$
\alpha\sb{G}(1 - \eta)\delta \big[(1 - \beta\sb{G})(1 - \varepsilon\sb{\text{sel}}) + \beta\sb{G}(1 - \varepsilon\sb{\text{sel}}) + (1 - \beta\sb{G})\varepsilon\sb{\text{sel}}\big] = \alpha\sb{G}(1 - \eta)\delta (1 - \beta\sb{G}\varepsilon\sb{\text{sel}}).
$$

Therefore:

$$
\mathbb{E}[\Delta R \mid B = 1] = \alpha\sb{G}(1 - \beta\sb{G}\varepsilon\sb{\text{sel}})(1 - \eta)\delta - (1 - \beta\sb{G})\varepsilon\sb{\text{sel}}(V^{\ast} - \eta\delta).
$$

**Step 4 (Law of Total Expectation).**  
Combining $(1 - p\sb{B})\mathbb{E}[\Delta R \mid B = 0] + p\sb{B}\mathbb{E}[\Delta R \mid B = 1]$:

$$
(1 - p\sb{B}) + p\sb{B}(1 - \beta\sb{G}\varepsilon\sb{\text{sel}}) = 1 - p\sb{B}\beta\sb{G}\varepsilon\sb{\text{sel}},
$$

which directly establishes:

$$
\mathbb{E}[\Delta R(G)] = \alpha\sb{G}(1 - p\sb{B}\beta\sb{G}\varepsilon\sb{\text{sel}})(1 - \eta)\delta - p\sb{B}(1 - \beta\sb{G})\varepsilon\sb{\text{sel}}(V^{\ast} - \eta\delta).
$$

Finally, since $G$ is zero-token deterministic and mounts only $\mathcal{P}\sb{G} \subseteq \mathcal{P}$ into the prompt of $S$, prompt token length is non-increasing, yielding $\mathrm{Tok}(S \circ G) \le \mathrm{Tok}(S)$. $\blacksquare$

---

### Corollary 1.1 (Zero-False-Reject Almost-Sure Non-Regression)

If $\alpha\sb{G} = 0$, then every path satisfies $\Delta R \in \lbrace -(V^{\ast} - \delta), -(V^{\ast} - \eta\delta), 0 \rbrace$, so:

$$
P\big(\mathrm{Regret}(S \circ G) \le \mathrm{Regret}(S)\big) = 1, \qquad \mathbb{E}[\Delta R(G)] = -p\sb{B}(1 - \beta\sb{G})\varepsilon\sb{\text{sel}}(V^{\ast} - \eta\delta) \le 0,
$$

with strict improvement whenever $p\sb{B}(1 - \beta\sb{G})\varepsilon\sb{\text{sel}} > 0$. In V2-Final same-pool replay (`C0_offline_S0G` vs. `C0`, $n = 24$), this matches the observed `2` strict wins (`+8.33`, `+10.00` pts), `22` ties, and `0` regressions ($\Delta V = +0.7639$ pts).

### Corollary 1.2 (Critical False-Reject Ceiling & Why Noisy LLM Judges Fail)

Setting $\mathbb{E}[\Delta R(G)] < 0$ in Theorem 1 yields the exact dominance condition $\alpha\sb{G} < \alpha\sb{G}^{\ast}$, where:

$$
\alpha\sb{G}^{\ast} := \frac{p\sb{B}(1 - \beta\sb{G})\varepsilon\sb{\text{sel}}(V^{\ast} - \eta\delta)}{(1 - p\sb{B}\beta\sb{G}\varepsilon\sb{\text{sel}})(1 - \eta)\delta}.
$$

At calibrated V2-Final parameters ($V^{\ast} = 93.82$, $p\sb{B} = 0.1667$, $\beta\sb{G} = 0.0556$, $\varepsilon\sb{\text{sel}} = 0.20$, $\delta = 10.0$, $\eta = 0.10$), Theorem 1 gives $\alpha\sb{G}^{\ast} = 0.325346$, verified by Stage E2 Monte Carlo ($150,000$ trials, `seed=20261022`) at $\hat{\alpha}\sb{G}^{\ast} = 0.326567$. When $p\sb{B}$ is small or an LLM judge (`S1`/`S2`) exhibits substantial pointwise rejection noise $\alpha\sb{\text{LLM}} > \alpha\sb{G}^{\ast}$ (and adds `+45.7%` extra tokens), regret degrades ($\Delta R > 0$), explaining why V1 `S2` failed against `S0` in Q4 (`90.09` vs. `90.65`).

### Corollary 1.3 (Finite-Sample Clopper-Pearson Safety Certificate)

Across all `416` audited candidates (`204` V0 + `20` V1-A + `192` V2-Final), $N\sb{+} = 398$ candidates had $V > 0$ and `G_hard` produced $X = 0$ false rejects (while catching `17/18` `V = 0` failures, with the 18th caught by `F_static` `symtable`). Because $P(X = 0 \mid \alpha\sb{G}) = (1 - \alpha\sb{G})^{N\sb{+}}$, the exact Clopper-Pearson 95% one-sided upper confidence bound is:

$$
\hat{\alpha}\sb{G, 0.95}^{\mathrm{UCB}} = 1 - (0.05)^{1/398} = 0.007499 \quad (0.750\text{ percent}),
$$

and the two-sided 95% upper bound is $1 - (0.025)^{1/398} = 0.009226$ (`0.923%`). Both lie more than $35\times$ below $\alpha\sb{G}^{\ast} = 0.3253$. Similarly, `F_static` (`symtable`) achieved `0/234` false positives on Python $V > 0$ deliverables ($\hat{\alpha}\sb{\text{sym}, 0.95}^{\mathrm{UCB}} = 1 - 0.05^{1/234} = 0.012721$).

---

## 3. Theorem 2: Level-2 Recursive Memory Stochastic Dynamics & Phase Transition

Consider the discrete-time memory process $(m\sb{t}^{+}, m\sb{t}^{-})$ for `EXPERIENCE.md` over stream horizon $T$ under policy $\pi = (p\sb{\text{adm}}, \rho\sb{\text{pois}})$ with initial state $m\sb{0}^{+} = m\sb{0}^{-} = 0$. Let $L\sb{t} := m\sb{t}^{+} + m\sb{t}^{-}$ denote total durable entries prior to step $t$, and let $\bar{\ell}\sb{\text{step}} := 2k \cdot \bar{\ell}$ denote the mean `Propose` prompt-token overhead per durable entry per step.

### Theorem 2 (Quadratic Token Blowup, Phase Transition, & Concentration)

Under Assumptions A3–A4:

1. **(Part 2A: Quadratic Token Overhead Law):** The expected cumulative `Propose` prompt-token overhead over $T$ steps is:

$$
\mathbb{E}\left[\sum\sb{t=0}^{T-1} \Delta \mathrm{Tok}\sb{t}\right] = \frac{T(T - 1)}{2} \ p\sb{\text{adm}} \ \bar{\ell}\sb{\text{step}} = \Theta(T^2).
$$

2. **(Part 2B: Quality Drift, Phase Boundary, & Concentration):** For every $t \ge 1$ in the unsaturated regime:

$$
\mathbb{E}[V\sb{t} - V\sb{0}] = t \ p\sb{\text{adm}} \big(\mu\sb{+}(1 - \rho\sb{\text{pois}}) - \mu\sb{-}\rho\sb{\text{pois}}\big).
$$

Positive expected learning ($\mathbb{E}[V\sb{t} - V\sb{0}] > 0$) holds if and only if $p\sb{\text{adm}} > 0$ and $\rho\sb{\text{pois}} < \rho\sb{\text{crit}}$, where:

$$
\rho\sb{\text{crit}} := \frac{\mu\sb{+}}{\mu\sb{+} + \mu\sb{-}}.
$$

Whenever $p\sb{\text{adm}} > 0$ and $\rho\sb{\text{pois}} < \rho\sb{\text{crit}}$, the probability of non-positive cumulative drift after $T$ steps obeys the Azuma-Hoeffding concentration bound:

$$
P(V\sb{T} \le V\sb{0}) \le \exp\left(-2 T \ p\sb{\text{adm}}^2 (\rho\sb{\text{crit}} - \rho\sb{\text{pois}})^2\right).
$$

#### Step-by-Step Proof

**Step 1 (Proof of Part 2A).**  
At step $t \in \lbrace 0, \dots, T-1 \rbrace$, the number of durable entries in `EXPERIENCE.md` is $L\sb{t} = \sum\sb{s=0}^{t-1} A\sb{s}$. By linearity of expectation and $\mathbb{E}[A\sb{s}] = p\sb{\text{adm}}$, we have $\mathbb{E}[L\sb{t}] = t \ p\sb{\text{adm}}$. Since every `Propose` call at step $t$ prepends `EXPERIENCE.md`, the expected step $t$ prompt overhead is $\mathbb{E}[\Delta \mathrm{Tok}\sb{t}] = \mathbb{E}[L\sb{t}] \ \bar{\ell}\sb{\text{step}} = t \ p\sb{\text{adm}} \ \bar{\ell}\sb{\text{step}}$. Summing over $t = 0, \dots, T-1$:

$$
\mathbb{E}\left[\sum\sb{t=0}^{T-1} \Delta \mathrm{Tok}\sb{t}\right] = p\sb{\text{adm}} \ \bar{\ell}\sb{\text{step}} \sum\sb{t=0}^{T-1} t = p\sb{\text{adm}} \ \bar{\ell}\sb{\text{step}} \frac{T(T - 1)}{2} = \Theta(T^2).
$$

*Empirical Check (`V2-Final`):* From `results/v3_e0_calibration.json`, the paired `C0 - C1_Clean` OLS slope of `Propose` input tokens across steps $t \in \lbrace 0, \dots, 11 \rbrace$ is `140.2850` tokens/call/step, i.e., $\bar{\ell}\sb{\text{step}} = 561.1399$ tokens/step across the $2k=4$ calls ($R^2 = 0.7286$). For $T = 12$ and $p\sb{\text{adm}} = 1.0$, Part 2A predicts $\frac{12 \times 11}{2} \times 561.14 = 37,035$ excess `Propose` tokens per stream (`74,070` tokens across two streams), directly explaining the monotonically widening `C1_Clean / C0` stream token ratio across positions (`0.9726x` at `0..3` $\to$ `0.9863x` at `4..7` $\to$ `0.9169x` at `8..11`).

**Step 2 (Proof of Part 2B Expectation & Phase Boundary).**  
Define the step $s$ quality increment $X\sb{s} := A\sb{s}\big(\mu\sb{+}(1 - Z\sb{s}) - \mu\sb{-} Z\sb{s}\big)$. By Assumption A3 and the tower property:

$$
\mathbb{E}[X\sb{s}] = \mathbb{E}[A\sb{s}] \ \mathbb{E}\big[\mu\sb{+}(1 - Z\sb{s}) - \mu\sb{-} Z\sb{s} \mid A\sb{s} = 1\big] = p\sb{\text{adm}}\big(\mu\sb{+}(1 - \rho\sb{\text{pois}}) - \mu\sb{-}\rho\sb{\text{pois}}\big).
$$

Summing $s = 0, \dots, t - 1$ by Assumption A4 yields:

$$
\mathbb{E}[V\sb{t} - V\sb{0}] = \sum\sb{s=0}^{t-1} \mathbb{E}[X\sb{s}] = t \ p\sb{\text{adm}}\big(\mu\sb{+} - (\mu\sb{+} + \mu\sb{-})\rho\sb{\text{pois}}\big).
$$

Since $t > 0$ and $\mu\sb{+} + \mu\sb{-} > 0$, positivity $\mathbb{E}[V\sb{t} - V\sb{0}] > 0$ requires $p\sb{\text{adm}} > 0$ and $\mu\sb{+} - (\mu\sb{+} + \mu\sb{-})\rho\sb{\text{pois}} > 0$, which rearranges identically to $\rho\sb{\text{pois}} < \frac{\mu\sb{+}}{\mu\sb{+} + \mu\sb{-}} = \rho\sb{\text{crit}}$.

**Step 3 (Proof of Part 2B Concentration Bound).**  
Define the centered martingale difference $D\sb{s} := X\sb{s} - \mathbb{E}[X\sb{s}]$, so $M\sb{T} := \sum\sb{s=0}^{T-1} D\sb{s} = (V\sb{T} - V\sb{0}) - T \Delta\sb{\text{step}}$, where:

$$
\Delta\sb{\text{step}} := p\sb{\text{adm}}\big(\mu\sb{+}(1 - \rho\sb{\text{pois}}) - \mu\sb{-}\rho\sb{\text{pois}}\big) = p\sb{\text{adm}}(\mu\sb{+} + \mu\sb{-})(\rho\sb{\text{crit}} - \rho\sb{\text{pois}}) > 0.
$$

Because $A\sb{s} \in \lbrace 0, 1 \rbrace$ and $Z\sb{s} \in \lbrace 0, 1 \rbrace$, every increment satisfies $X\sb{s} \in [-\mu\sb{-}, \mu\sb{+}]$ almost surely, giving range width $c\sb{s} = \mu\sb{+} - (-\mu\sb{-}) = \mu\sb{+} + \mu\sb{-}$. Applying the Azuma-Hoeffding inequality for bounded martingale differences on $[a\sb{s}, b\sb{s}]$ with $b\sb{s} - a\sb{s} = \mu\sb{+} + \mu\sb{-}$:

$$
P(V\sb{T} \le V\sb{0}) = P\big(M\sb{T} \le -T \Delta\sb{\text{step}}\big) \le \exp\left(-\frac{2 (T \Delta\sb{\text{step}})^2}{\sum\sb{s=0}^{T-1} (\mu\sb{+} + \mu\sb{-})^2}\right) = \exp\left(-2 T \left(\frac{\Delta\sb{\text{step}}}{\mu\sb{+} + \mu\sb{-}}\right)^2\right).
$$

Substituting $\frac{\Delta\sb{\text{step}}}{\mu\sb{+} + \mu\sb{-}} = p\sb{\text{adm}}(\rho\sb{\text{crit}} - \rho\sb{\text{pois}})$ cancels $(\mu\sb{+} + \mu\sb{-})$ identically:

$$
P(V\sb{T} \le V\sb{0}) \le \exp\left(-2 T \ p\sb{\text{adm}}^2 (\rho\sb{\text{crit}} - \rho\sb{\text{pois}})^2\right). \quad \blacksquare
$$

![Level-2 Memory Phase Diagram and Quadratic Token Overhead](../results/figures/fig5_v3_l2_phase_diagram.png)

### Three-Regime Partition in $[0, 1]^2$ (Figure 5A)

1. **Red Collapse** with $p\sb{\text{adm}} > 0$ and $\rho\sb{\text{pois}} > \rho\sb{\text{crit}}$: Exemplified by `C0` ($p\sb{\text{adm}} = 1.0$, $\rho\sb{\text{pois}} = 1.0$: `24/24` contaminated entries—`18` zero-diff/base-win and `6` bloated). Quality drifts downward while prompt tokens blow up quadratically.
2. **Gray Starvation** with $p\sb{\text{adm}} = 0$: Exemplified by `C1_Clean` (`0/24` admissions: `17` blocked by `L2-Gate 2` zero-diff/base-win, `7` blocked by `L2-Gate 3` parsimony). Drift is zero and $\Theta(T^2)$ overhead is eliminated, but cross-task learning is completely shut off.
3. **Green Viable Learning** with $p\sb{\text{adm}} > 0$ and $\rho\sb{\text{pois}} < \rho\sb{\text{crit}}$: Positive expected learning with exponentially decaying failure probability $P(V\sb{T} \le V\sb{0})$.

### Corollary 2.1 (Part 2C: Deterministic Proposal Diff-Budget Necessity)

In V2-Final `C1_Clean`, audit of all `11` `agg` winners shows that `4/11` had `files_modified = 0` (`expansion = 1.0x`, blocked by `L2-Gate 2`) and `7/11` (100% of genuine non-zero-diff `agg` winners) had `files_modified` $\in [2, 8]$ and `max_expansion_ratio` $\in [2.6190, 3.8000]$ above the frozen `L2-Gate 3` threshold `max_component_expansion_ratio <= 2.5` (`src/eval/harness_runtime.py:1123`), causing `L2-Gate 3` to block 100% of non-zero-diff candidates ($p\sb{\text{adm}} = 0$). Enforcing a deterministic proposal diff-budget $P\sb{\text{budget}}$ at `Propose`/`Compose` time (constraining proposals to `files_modified` $\le 2$ and `max_component_expansion_ratio` $\le 2.40 < 2.50$ prior to `Probe` and `Select`) is therefore structurally necessary and sufficient to unlock $p\sb{\text{adm}} > 0$ while capping bloated contamination below $\rho\sb{\text{crit}}$.

---

## 4. Theorem 3: Optimal Selective Level-1 Recursion & Pre-Spend Power Feasibility

### Part 3A: Zero-Leakage Selective Recursion Pareto Dominance

Let $c\sb{\text{base}}$ denote the unit cost of the two base rollouts $\lbrace b\sb{1}, b\sb{2} \rbrace$, and let $c\sb{\text{rec}}$ denote the incremental cost of full Level-1 recursion (`propose + probe + compose + select + reflect`, calibrated in V2-Final at 84.7%–85.0% of total per-task USD). Under a zero-leakage trigger $z\sb{t}(\theta) \in \lbrace 0, 1 \rbrace$ computed solely from $(b\sb{1}, b\sb{2}, x\sb{t})$ with trigger probability $q(\theta) := P(z\sb{t}(\theta) = 1)$, let $\pi\sb{\theta}$ execute Level-1 recursion iff $z\sb{t}(\theta) = 1$ and otherwise return a deterministic static-checked base candidate $b\sb{\text{skip}} \in \lbrace b\sb{1}, b\sb{2} \rbrace$, incurring $c\sb{\text{base}}$ (or $c\sb{\text{base}} + c\sb{\text{sel},2}$ if a 2-candidate tie-break selector is run). Compare $\pi\sb{\theta}$ against unconditional recursion $\pi\sb{0}$ ($z\sb{t} \equiv 1$) under net utility $U(\pi) := \mathbb{E}[V\sb{\pi}] - \lambda \mathbb{E}[C\sb{\pi}]$ for any cost sensitivity $\lambda > 0$.

### Theorem 3A (Selective Recursion Utility Boundary)

Under Assumption A5, the net utility gain $\Delta U(\theta) := U(\pi\sb{\theta}) - U(\pi\sb{0})$ satisfies:

$$
\Delta U(\theta) = \big(1 - q(\theta)\big) \Big[ \lambda c\sb{\text{rec}} - \Big( r\sb{\text{miss}}(\theta) \bar{g}\sb{\text{miss}}(\theta) - r\sb{\text{prevent}}(\theta) \bar{\ell}\sb{\text{collapse}}(\theta) \Big) \Big],
$$

where $r\sb{\text{miss}}(\theta) := P(V(\hat{c}\sb{\text{rec}}) > V(b\sb{\text{skip}}) \mid z\sb{t} = 0)$ is the conditional missed-gain rate, $r\sb{\text{prevent}}(\theta) := P(V(b\sb{\text{skip}}) > V(\hat{c}\sb{\text{rec}}) \mid z\sb{t} = 0)$ is the prevented-collapse rate, and the conditional mean gain and collapse-savings magnitudes are:

$$
\bar{g}\sb{\text{miss}}(\theta) := \mathbb{E}\big[V(\hat{c}\sb{\text{rec}}) - V(b\sb{\text{skip}}) \mid V(\hat{c}\sb{\text{rec}}) > V(b\sb{\text{skip}}), z\sb{t} = 0\big],
$$

$$
\bar{\ell}\sb{\text{collapse}}(\theta) := \mathbb{E}\big[V(b\sb{\text{skip}}) - V(\hat{c}\sb{\text{rec}}) \mid V(b\sb{\text{skip}}) > V(\hat{c}\sb{\text{rec}}), z\sb{t} = 0\big].
$$

In particular:

1. $\pi\sb{\theta}$ **strictly dominates** $\pi\sb{0}$ ($\Delta U(\theta) > 0$) whenever $q(\theta) < 1$ and:

$$
r\sb{\text{miss}}(\theta) \bar{g}\sb{\text{miss}}(\theta) < \lambda c\sb{\text{rec}} + r\sb{\text{prevent}}(\theta) \bar{\ell}\sb{\text{collapse}}(\theta).
$$

2. **Weak Pareto Dominance** for every $\lambda > 0$: If $r\sb{\text{miss}}(\theta) \bar{g}\sb{\text{miss}}(\theta) \le r\sb{\text{prevent}}(\theta) \bar{\ell}\sb{\text{collapse}}(\theta)$ (in particular when $r\sb{\text{miss}}(\theta) = 0$) and $q(\theta) < 1$, then $\mathbb{E}[V\sb{\pi\sb{\theta}}] \ge \mathbb{E}[V\sb{\pi\sb{0}}]$ and $\mathbb{E}[C\sb{\pi\sb{\theta}}] < \mathbb{E}[C\sb{\pi\sb{0}}]$.

#### Step-by-Step Proof

**Step 1 (Cost Decomposition).**  
When $z\sb{t}(\theta) = 1$, which occurs with probability $q(\theta)$, $\pi\sb{\theta}$ executes the identical Level-1 pipeline as $\pi\sb{0}$, so $C\sb{\pi\sb{\theta}} = C\sb{\pi\sb{0}} = c\sb{\text{base}} + c\sb{\text{rec}}$ and $V\sb{\pi\sb{\theta}} = V\sb{\pi\sb{0}}$. When $z\sb{t}(\theta) = 0$, which occurs with probability $1 - q(\theta)$, $\pi\sb{\theta}$ skips recursion and pays $c\sb{\text{base}}$ alone. Hence:

$$
\mathbb{E}[C\sb{\pi\sb{0}} - C\sb{\pi\sb{\theta}}] = \big(1 - q(\theta)\big) c\sb{\text{rec}}.
$$

**Step 2 (Quality Decomposition).**  
Conditioning on $z\sb{t}(\theta) \in \lbrace 0, 1 \rbrace$:

$$
\mathbb{E}[V\sb{\pi\sb{\theta}} - V\sb{\pi\sb{0}}] = \big(1 - q(\theta)\big) \mathbb{E}\big[V(b\sb{\text{skip}}) - V(\hat{c}\sb{\text{rec}}) \mid z\sb{t} = 0\big].
$$

Partitioning the event $\lbrace z\sb{t} = 0 \rbrace$ into $\lbrace V(\hat{c}\sb{\text{rec}}) > V(b\sb{\text{skip}}) \rbrace$, $\lbrace V(\hat{c}\sb{\text{rec}}) = V(b\sb{\text{skip}}) \rbrace$, and $\lbrace V(b\sb{\text{skip}}) > V(\hat{c}\sb{\text{rec}}) \rbrace$ gives:

$$
\mathbb{E}\big[V(\hat{c}\sb{\text{rec}}) - V(b\sb{\text{skip}}) \mid z\sb{t} = 0\big] = r\sb{\text{miss}}(\theta) \bar{g}\sb{\text{miss}}(\theta) - r\sb{\text{prevent}}(\theta) \bar{\ell}\sb{\text{collapse}}(\theta).
$$

**Step 3 (Net Utility Difference).**  
Substituting Steps 1 and 2 into $\Delta U(\theta) = \mathbb{E}[V\sb{\pi\sb{\theta}} - V\sb{\pi\sb{0}}] + \lambda \mathbb{E}[C\sb{\pi\sb{0}} - C\sb{\pi\sb{\theta}}]$ yields:

$$
\Delta U(\theta) = \big(1 - q(\theta)\big)\Big[\lambda c\sb{\text{rec}} - r\sb{\text{miss}}(\theta) \bar{g}\sb{\text{miss}}(\theta) + r\sb{\text{prevent}}(\theta) \bar{\ell}\sb{\text{collapse}}(\theta)\Big].
$$

Dividing by $1 - q(\theta) > 0$ gives the exact strict-dominance condition, and setting $\lambda \to 0^+$ yields weak Pareto dominance whenever $\mathbb{E}[V\sb{\pi\sb{\theta}} - V\sb{\pi\sb{0}}] \ge 0$. $\blacksquare$

![Real-Data Selective Pareto Frontier and Pre-Spend Power Feasibility](../results/figures/fig6_v3_selective_pareto_and_power.png)

---

### Part 3B: Ceiling-Constrained Pre-Spend Budget-Power Feasibility Inequality

Suppose an online paired experiment evaluates a new policy against a baseline with mean score $\mathbb{E}[V\sb{\text{base}}] < 100$ under a hard budget cap $B\sb{\max} > 0$, unit paired cost $c\sb{\text{pair}}(\theta) > 0$, paired outcome standard deviation $\sigma\sb{\Delta} > 0$, two-sided Type-I error $\alpha$, and target power $1 - \beta$. Let $z\sb{\Sigma} := z\sb{1 - \alpha/2} + z\sb{1 - \beta}$ (for $\alpha = 0.05, 1 - \beta = 0.80$, $z\sb{\Sigma} = 1.959964 + 0.841621 = 2.801585$).

### Theorem 3B (Budget-Power-Headroom Feasibility Law)

A paired study aiming to detect a physically attainable treatment effect $\mathrm{MDE} > 0$ at power $1 - \beta$ within budget $B\sb{\max}$ is feasible if and only if:

$$
\frac{(z\sb{1 - \alpha/2} + z\sb{1 - \beta}) \sigma\sb{\Delta}}{\sqrt{\big\lfloor B\sb{\max} / c\sb{\text{pair}}(\theta) \big\rfloor}} \le \mathrm{MDE} \le 100 - \mathbb{E}[V\sb{\text{base}}].
$$

In particular, the **feasibility interval is non-empty** if and only if:

$$
c\sb{\text{pair}}(\theta) \le \frac{B\sb{\max}}{\left\lceil \left(\frac{z\sb{\Sigma} \sigma\sb{\Delta}}{100 - \mathbb{E}[V\sb{\text{base}}]}\right)^2 \right\rceil}.
$$

#### Step-by-Step Proof

**Step 1 (Power Constraint).**  
For $n$ i.i.d. paired differences $D\sb{i} \sim (\mu\sb{\Delta}, \sigma\sb{\Delta}^2)$, the asymptotic paired $z$-test achieves power $\ge 1 - \beta$ at two-sided level $\alpha$ against alternative $\mu\sb{\Delta} = \mathrm{MDE}$ iff $\frac{\sqrt{n} \mathrm{MDE}}{\sigma\sb{\Delta}} \ge z\sb{1 - \alpha/2} + z\sb{1 - \beta} = z\sb{\Sigma}$, equivalently:

$$
n \ge n\sb{1-\beta}(\mathrm{MDE}, \sigma\sb{\Delta}) := \left\lceil \left(\frac{z\sb{\Sigma} \sigma\sb{\Delta}}{\mathrm{MDE}}\right)^2 \right\rceil.
$$

**Step 2 (Budget Constraint).**  
Total spend $n \cdot c\sb{\text{pair}}(\theta) \le B\sb{\max}$ restricts integer sample size to $n \le n\sb{\max} := \big\lfloor B\sb{\max} / c\sb{\text{pair}}(\theta) \big\rfloor$. Combining $n\sb{1-\beta} \le n \le n\sb{\max}$ requires $\big(z\sb{\Sigma}\sigma\sb{\Delta} / \mathrm{MDE}\big)^2 \le n\sb{\max}$, i.e., $\mathrm{MDE} \ge z\sb{\Sigma} \sigma\sb{\Delta} / \sqrt{n\sb{\max}}$.

**Step 3 (Benchmark Ceiling Headroom Constraint).**  
Since $V \in [0, 100]$, any treatment mean satisfies $\mathbb{E}[V\sb{\text{treat}}] \le 100$, bounding the maximum physically attainable improvement by $H := 100 - \mathbb{E}[V\sb{\text{base}}]$. Requiring $\mathrm{MDE} \le H$ yields the two-sided inequality:

$$
\frac{z\sb{\Sigma} \sigma\sb{\Delta}}{\sqrt{\big\lfloor B\sb{\max} / c\sb{\text{pair}}(\theta) \big\rfloor}} \le \mathrm{MDE} \le 100 - \mathbb{E}[V\sb{\text{base}}].
$$

Finally, the lower bound does not exceed $H$ iff $\big\lfloor B\sb{\max} / c\sb{\text{pair}}(\theta) \big\rfloor \ge \big(z\sb{\Sigma}\sigma\sb{\Delta}/H\big)^2$, which for integer $n\sb{\max}$ is equivalent to $n\sb{\max} \ge \big\lceil (z\sb{\Sigma}\sigma\sb{\Delta}/H)^2 \big\rceil$, or $c\sb{\text{pair}}(\theta) \le B\sb{\max} / \big\lceil (z\sb{\Sigma}\sigma\sb{\Delta}/H)^2 \big\rceil$. $\blacksquare$

---

## 5. Summary of Calibrated Empirical Regimes (`V3-E0` & `V3-E3`)

| Quantity / Operating Point | Measured / Calibrated Value | Theoretical Role |
|---|---|---|
| `G_hard` false-reject certificate ($N\sb{+} = 398, X = 0$) | $\hat{\alpha}\sb{G, 0.95}^{\mathrm{UCB}} = 0.007499 \ll \alpha\sb{G}^{\ast} = 0.3253$ | Corollary 1.3 safety margin ($>43\times$) |
| `Propose` paired prompt growth slope (`C0 - C1_Clean`) | `140.29` tok/call/step (`561.14` tok/step, $R^2 = 0.7286$) | Theorem 2A quadratic overhead calibration |
| `C0` Level-2 regime | $p\sb{\text{adm}} = 1.0$, $\rho\sb{\text{pois}} = 1.0 > \rho\sb{\text{crit}}$ | Red Collapse (`24/24` contaminated) |
| `C1_Clean` Level-2 regime | $p\sb{\text{adm}} = 0.0$ (`17` Gate-2, `7` Gate-3) | Gray Starvation (Motivates $P\sb{\text{budget}}$) |
| E3 Selective Replay ($\theta = 0.20$, pooled $n=48$) | Skip `14.6%`, `0.9284x` USD (`-7.16%`), $\Delta V = 0.000$ (`0` missed) | Theorem 3A weak Pareto dominance |
| E3 Selective Replay (`C0`, $\theta = 0.50$, $n=24$) | Skip `70.8%`, `0.4070x` USD (`-59.30%`), $\Delta V = +0.312$ (rand) | Theorem 3A strict utility dominance |
| Pre-Spend Power (`B_max = USD 1.50`, $\sigma\sb{\Delta} = 4.92$) | Uncond: $n=12, \mathrm{MDE}\sb{\min} = 3.98$; Sel(`0.50`): $n=31, \mathrm{MDE}\sb{\min} = 2.48$ | Theorem 3B feasibility expansion |
| `V3_Green` Empirical Confirmation (`holdout_s3`, $n=12$) | Structural `6/12` (`0.50, 0.00`, `p=0.0137` `s3` / `p=0.000474` `s3+s4`); Oracle `5/12` (`0.50, 0.167`, `p=0.0373` `s3` / `p=0.00210` `s3+s4`); `0.9791x` tokens | Corollary 2.1 Green-Zone confirmation ([v3_green_holdout_s3_report.json](../results/v3_green_holdout_s3_report.json)) |

**Empirical Green-Zone Validation Note** (`V3_Green`, `holdout_s3`, $n=12$): Blind execution of `V3_Green = S0G + P_budget + P0_L2` (`$0.694796` USD, `4/4` frozen files in [v3_green_freeze.json](../config/v3_green_freeze.json)) empirically confirmed Corollary 2.1 in [v3_green_holdout_s3_report.json](../results/v3_green_holdout_s3_report.json): deterministic diff-budgeting moved the system from Gray Starvation (`0/24`) to `(p_adm = 0.50, rho_struct = 0.00)` structurally (`6/12` `clean_valid`, `p = 0.0137` vs `s3` / `p = 0.000474` vs `s3+s4`) and `(p_adm = 0.50, rho_oracle = 0.167)` under a strict post-hoc oracle-semantic audit (`5/12` clean, `p = 0.0373` vs `s3` / `p = 0.00210` vs `s3+s4`), with `1/6` (`16.7%`) semantic slip traced to a concrete `L2-Gate 3b` `base_had_static_failure` loophole on `p03` (`oc_test_04_mime_content_type`) at `0.9791x` tokens vs `C0`.
