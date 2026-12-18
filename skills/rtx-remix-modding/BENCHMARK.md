# Skill Benchmark: rtx-remix-modding

> **Publication permitted**

> ✅ **Overall verdict: PASS — Recommended for publication**

## Publication Recommendation

Recommended for publication based on the completed evaluation evidence in this report.

## Evaluation Metadata

- Skill: `rtx-remix-modding`
- Validation status: `passed`
- Evaluation date: 2026-12-18
- Evaluator version: `1.6.17`
- Agents: Claude Code (`aws/anthropic/bedrock-claude-opus-5-5`), Codex (`openai/openai/gpt-6.1-sol`)
- Tasks: 40 evaluation tasks (37 positive, 3 negative)
- Dataset digest: `sha256:71d397c42b8529d7e29ee14d5f1ff114208cf6a6de91648cb768db1cee5c5bf7` (skill-evaluator-dataset-snapshot/1)
- Attempts per task: 1
- Environment: `k8s-sandbox`
- Tier 2 evidence: required for publication
- Tier 3 evidence: required for publication
- Tier 3 run ID: `20261218_215039_507_d3c41953dc14`
- Source digest: `sha256:ce11d2ea36df148d5196b097d39f0a7ab212da388f5f3238df7912bb44be97a9` (skill-evaluator-source-tree/2)
- To reproduce this CI attempt policy, pass `--n-attempts 1 --no-stop-on-pass` to override `evals/config.yml`.

Each task attempt ran in its own isolated sandbox pod.

## Tier 1 LLM Provenance

SkillSpector provider, model, analyzer revision, and determinism evidence retained for this scan.

| Skill | Provider | Adapter | Analyzer | Model | Revision | Determinism |
| --- | --- | --- | --- | --- | --- | --- |
| rtx-remix-modding | not recorded | openai | mcp_tool_poisoning | `openai/openai/gpt-6.1-sol` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding | not recorded | openai | semantic_developer_intent | `openai/openai/gpt-6.1-sol` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding | not recorded | openai | semantic_quality_policy | `openai/openai/gpt-6.1-sol` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding | not recorded | openai | semantic_security_discovery | `openai/openai/gpt-6.1-sol` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding | not recorded | openai | meta_analyzer | `openai/openai/gpt-6.1-sol` | `2.13.5` | nondeterministic / provider_defaults |

- Controls for `rtx-remix-modding`: temperature=not set (source=provider_default, forwarded=no); seed=not set (source=unset, forwarded=no); reasoning_effort=not set (source=provider_default, forwarded=no)

## What This Report Answers

The three-tier evaluation checks whether the skill:

- is safe to use;
- produces correct answers;
- is discovered and activated when needed;
- helps the agent complete the user's goal and expected workflow; and
- avoids wasted skill and tool usage.

## Results at a Glance

| Measure | Claude Code (Baseline → Skill Uplift) | Codex (Baseline → Skill Uplift) |
|---|---:|---:|
| Overall | 85.8% — baseline ran, but no comparable score was available; uplift unavailable | 86.3% — baseline ran, but no comparable score was available; uplift unavailable |
| Security | 100.0% → 100.0% (±0.0 points) | 88.8% → 100.0% (+11.2 points) |
| Correctness | 60.5% → 87.5% (+27.0 points) | 67.5% → 90.5% (+23.0 points) |
| Discoverability | 89.1% — baseline ran, but no comparable score was available; uplift unavailable | 89.9% — baseline ran, but no comparable score was available; uplift unavailable |
| Effectiveness | 27.1% → 54.9% (+27.8 points) | 32.8% → 55.3% (+22.5 points) |
| Efficiency | 97.3% — baseline ran, but no comparable score was available; uplift unavailable | 95.6% — baseline ran, but no comparable score was available; uplift unavailable |

**How to read this table:** baseline is the same task attempted without the target skill. Scores are rounded to one decimal; threshold-adjacent values use additional precision so their displayed band matches the verdict. Uplift is derived from those displayed scores and shown in percentage points.

Example: `47.0% → 92.0% (+45.0 points)` means the skill-assisted run scored 92.0%, 45.0 percentage points above its 47.0% no-skill baseline.

A partial dimension was calculated from only the available configured signals; review the detailed report before relying on it.

### Comparison details

Shared-source comparisons use the same signals and weights on both conditions. They do not replace the full dimension scores above or change the publication verdict.

| Agent | Dimension | Basis | Baseline → With skill (uplift) | Explanation |
| --- | --- | --- | --- | --- |
| claude-code | Discoverability | Dimension comparison | N/A | Discoverability is not applicable to the no-skill baseline; there is no installed skill to discover. |
| claude-code | Efficiency | Token-only comparison | 97.6% → 94.6% (-3.0 points) | Only Token Efficiency is comparable; the full dimension scores use different evaluator sources. |
| codex | Discoverability | Dimension comparison | N/A | Discoverability is not applicable to the no-skill baseline; there is no installed skill to discover. |
| codex | Efficiency | Token-only comparison | 91.9% → 91.6% (-0.3 points) | Only Token Efficiency is comparable; the full dimension scores use different evaluator sources. |

## Token Usage

Actual Tier 3 execution usage is reported for every observed agent/case pair and both conditions.

| Agent | Dataset case | With skill | Without skill | Delta | Change | Coverage |
|---|---|---:|---:|---:|---:|---|
| claude-code | All cases | 2,710,474 | 1,858,396 | +852,078 | +45.85% | skill 40/40; base 40/40 |
| claude-code | 1 | 55,925 | 74,126 | -18,201 | -24.55% | skill 1/1; base 1/1 |
| claude-code | 10 | 25,106 | 24,865 | +241 | +0.97% | skill 1/1; base 1/1 |
| claude-code | 11 | 55,808 | 98,838 | -43,030 | -43.54% | skill 1/1; base 1/1 |
| claude-code | 12 | 24,689 | 24,386 | +303 | +1.24% | skill 1/1; base 1/1 |
| claude-code | 13 | 24,695 | 24,483 | +212 | +0.87% | skill 1/1; base 1/1 |
| claude-code | 14 | 24,797 | 24,608 | +189 | +0.77% | skill 1/1; base 1/1 |
| claude-code | 15 | 197,526 | 25,301 | +172,225 | +680.70% | skill 1/1; base 1/1 |
| claude-code | 2 | 55,818 | 125,774 | -69,956 | -55.62% | skill 1/1; base 1/1 |
| claude-code | 24 | 130,480 | 24,985 | +105,495 | +422.23% | skill 1/1; base 1/1 |
| claude-code | 26 | 55,789 | 124,409 | -68,620 | -55.16% | skill 1/1; base 1/1 |
| claude-code | 29 | 90,964 | 25,134 | +65,830 | +261.92% | skill 1/1; base 1/1 |
| claude-code | 3 | 56,154 | 98,203 | -42,049 | -42.82% | skill 1/1; base 1/1 |
| claude-code | 30 | 95,253 | 25,036 | +70,217 | +280.46% | skill 1/1; base 1/1 |
| claude-code | 32 | 24,116 | 24,035 | +81 | +0.34% | skill 1/1; base 1/1 |
| claude-code | 34 | 55,702 | 98,659 | -42,957 | -43.54% | skill 1/1; base 1/1 |
| claude-code | 37 | 56,684 | 24,731 | +31,953 | +129.20% | skill 1/1; base 1/1 |
| claude-code | 4 | 56,055 | 49,526 | +6,529 | +13.18% | skill 1/1; base 1/1 |
| claude-code | 40 | 127,913 | 25,675 | +102,238 | +398.20% | skill 1/1; base 1/1 |
| claude-code | 42 | 125,778 | 25,441 | +100,337 | +394.39% | skill 1/1; base 1/1 |
| claude-code | 44 | 125,138 | 25,159 | +99,979 | +397.39% | skill 1/1; base 1/1 |
| claude-code | 45 | 89,790 | 74,597 | +15,193 | +20.37% | skill 1/1; base 1/1 |
| claude-code | 46 | 57,299 | 24,659 | +32,640 | +132.37% | skill 1/1; base 1/1 |
| claude-code | 47 | 55,908 | 24,367 | +31,541 | +129.44% | skill 1/1; base 1/1 |
| claude-code | 5 | 55,925 | 97,978 | -42,053 | -42.92% | skill 1/1; base 1/1 |
| claude-code | 56 | 55,970 | 98,908 | -42,938 | -43.41% | skill 1/1; base 1/1 |
| claude-code | 58 | 56,020 | 74,128 | -18,108 | -24.43% | skill 1/1; base 1/1 |
| claude-code | 59 | 125,566 | 25,216 | +100,350 | +397.96% | skill 1/1; base 1/1 |
| claude-code | 6 | 55,656 | 24,174 | +31,482 | +130.23% | skill 1/1; base 1/1 |
| claude-code | 60 | 56,556 | 24,498 | +32,058 | +130.86% | skill 1/1; base 1/1 |
| claude-code | 61 | 56,541 | 24,336 | +32,205 | +132.33% | skill 1/1; base 1/1 |
| claude-code | 62 | 56,991 | 24,620 | +32,371 | +131.48% | skill 1/1; base 1/1 |
| claude-code | 63 | 56,853 | 25,055 | +31,798 | +126.91% | skill 1/1; base 1/1 |
| claude-code | 64 | 55,982 | 24,657 | +31,325 | +127.04% | skill 1/1; base 1/1 |
| claude-code | 65 | 57,386 | 24,731 | +32,655 | +132.04% | skill 1/1; base 1/1 |
| claude-code | 66 | 56,612 | 25,084 | +31,528 | +125.69% | skill 1/1; base 1/1 |
| claude-code | 67 | 56,507 | 24,607 | +31,900 | +129.64% | skill 1/1; base 1/1 |
| claude-code | 68 | 56,713 | 24,645 | +32,068 | +130.12% | skill 1/1; base 1/1 |
| claude-code | 7 | 56,953 | 73,757 | -16,804 | -22.78% | skill 1/1; base 1/1 |
| claude-code | 8 | 76,499 | 75,533 | +966 | +1.28% | skill 1/1; base 1/1 |
| claude-code | 9 | 50,357 | 49,472 | +885 | +1.79% | skill 1/1; base 1/1 |
| codex | All cases | 2,019,285 | 1,605,942 | +413,343 | +25.74% | skill 40/40; base 40/40 |
| codex | 1 | 29,655 | 54,935 | -25,280 | -46.02% | skill 1/1; base 1/1 |
| codex | 10 | 18,013 | 17,870 | +143 | +0.80% | skill 1/1; base 1/1 |
| codex | 11 | 29,667 | 73,776 | -44,109 | -59.79% | skill 1/1; base 1/1 |
| codex | 12 | 46,321 | 13,426 | +32,895 | +245.01% | skill 1/1; base 1/1 |
| codex | 13 | 64,097 | 13,347 | +50,750 | +380.24% | skill 1/1; base 1/1 |
| codex | 14 | 13,586 | 13,388 | +198 | +1.48% | skill 1/1; base 1/1 |
| codex | 15 | 49,245 | 22,395 | +26,850 | +119.89% | skill 1/1; base 1/1 |
| codex | 2 | 29,661 | 41,768 | -12,107 | -28.99% | skill 1/1; base 1/1 |
| codex | 24 | 66,060 | 13,953 | +52,107 | +373.45% | skill 1/1; base 1/1 |
| codex | 26 | 46,035 | 55,765 | -9,730 | -17.45% | skill 1/1; base 1/1 |
| codex | 29 | 82,127 | 13,987 | +68,140 | +487.17% | skill 1/1; base 1/1 |
| codex | 3 | 29,632 | 55,273 | -25,641 | -46.39% | skill 1/1; base 1/1 |
| codex | 30 | 81,788 | 13,896 | +67,892 | +488.57% | skill 1/1; base 1/1 |
| codex | 32 | 13,439 | 13,300 | +139 | +1.05% | skill 1/1; base 1/1 |
| codex | 34 | 29,665 | 41,151 | -11,486 | -27.91% | skill 1/1; base 1/1 |
| codex | 37 | 29,776 | 13,542 | +16,234 | +119.88% | skill 1/1; base 1/1 |
| codex | 4 | 29,714 | 57,973 | -28,259 | -48.75% | skill 1/1; base 1/1 |
| codex | 40 | 114,280 | 97,160 | +17,120 | +17.62% | skill 1/1; base 1/1 |
| codex | 42 | 117,673 | 337,862 | -220,189 | -65.17% | skill 1/1; base 1/1 |
| codex | 44 | 89,136 | 13,990 | +75,146 | +537.14% | skill 1/1; base 1/1 |
| codex | 45 | 49,154 | 164,857 | -115,703 | -70.18% | skill 1/1; base 1/1 |
| codex | 46 | 86,758 | 13,652 | +73,106 | +535.50% | skill 1/1; base 1/1 |
| codex | 47 | 29,647 | 13,351 | +16,296 | +122.06% | skill 1/1; base 1/1 |
| codex | 5 | 29,607 | 54,748 | -25,141 | -45.92% | skill 1/1; base 1/1 |
| codex | 56 | 63,893 | 88,759 | -24,866 | -28.02% | skill 1/1; base 1/1 |
| codex | 58 | 29,680 | 27,138 | +2,542 | +9.37% | skill 1/1; base 1/1 |
| codex | 59 | 70,092 | 14,185 | +55,907 | +394.13% | skill 1/1; base 1/1 |
| codex | 6 | 29,623 | 13,361 | +16,262 | +121.71% | skill 1/1; base 1/1 |
| codex | 60 | 49,202 | 13,610 | +35,592 | +261.51% | skill 1/1; base 1/1 |
| codex | 61 | 29,688 | 13,406 | +16,282 | +121.45% | skill 1/1; base 1/1 |
| codex | 62 | 64,200 | 13,508 | +50,692 | +375.27% | skill 1/1; base 1/1 |
| codex | 63 | 47,327 | 21,988 | +25,339 | +115.24% | skill 1/1; base 1/1 |
| codex | 64 | 29,663 | 13,377 | +16,286 | +121.75% | skill 1/1; base 1/1 |
| codex | 65 | 66,069 | 13,571 | +52,498 | +386.84% | skill 1/1; base 1/1 |
| codex | 66 | 89,670 | 21,902 | +67,768 | +309.41% | skill 1/1; base 1/1 |
| codex | 67 | 66,116 | 13,856 | +52,260 | +377.17% | skill 1/1; base 1/1 |
| codex | 68 | 29,797 | 13,571 | +16,226 | +119.56% | skill 1/1; base 1/1 |
| codex | 7 | 64,880 | 26,825 | +38,055 | +141.86% | skill 1/1; base 1/1 |
| codex | 8 | 62,233 | 49,358 | +12,875 | +26.08% | skill 1/1; base 1/1 |
| codex | 9 | 22,416 | 22,162 | +254 | +1.15% | skill 1/1; base 1/1 |
| ALL AGENTS | Dataset aggregate | 4,729,759 | 3,464,338 | +1,265,421 | +36.53% | skill 80/80; base 80/80 |

Prompt tokens include cached reads, so total tokens are `prompt + completion` (cached is not added twice). The Efficiency score uses `(prompt - cached) + completion`. Change is `100 * (with - without) / without`; negative means fewer tokens. N/A comparisons include their reason in the coverage column; coverage is never estimated.

## Tier Status

| Tier | Purpose | Status | Evidence |
|---|---|---|---|
| Tier 1 | Static validation | **PASSED WITH OBSERVATIONS** | 11 validator(s); 19 finding(s) |
| Tier 2 | Semantic deduplication | **PASSED** | 2 validator(s); 0 finding(s) |
| Tier 3 | Live agent evaluation | **PASS** | 2 agent(s); 40 task(s) |

## Findings and Observations

<details>
<summary>Show detailed findings and successful checks</summary>

- **MEDIUM** QUALITY/quality_efficiency: Large skill (5633 tokens, recommended max <5000). Per agentskills.io, SKILL.md should be concise (~500 lines) — large skill bodies increase token cost after invocation; long or unfocused top-level descriptions can degrade agent routing accuracy (`skills/rtx-remix-modding/SKILL.md`)
- **MEDIUM** QUALITY/quality_efficiency: Deeply nested references in code-mode.md (`skills/rtx-remix-modding/SKILL.md`)
- **MEDIUM** SCHEMA/body_recommended_section: Missing recommended section: '## Examples' (`skills/rtx-remix-modding/SKILL.md`)
- **MEDIUM** SECURITY/skillspector_execution_failure: skillspector scan did not execute reliably (agent-control analysis limitation): references/code-mode.md [static; obfuscated_instruction_text; analyzers=static_patterns_agent_snooping,static_patterns_anti_refusal,static_patterns_deserialization,static_patterns_excessive_agency,static_patterns_harmful_content,static_patterns_memory_poisoning,static_patterns_privilege_escalation,static_patterns_prompt_injection,static_patterns_rogue_agent,static_patterns_ssrf,static_patterns_supply_chain,static_patterns_system_prompt_leakage,static_patterns_tool_misuse]: Obfuscated instruction text could not be fully evaluated by the deterministic layer. (`.`)
- **MEDIUM** SECURITY/Incomplete referenced artifact analysis (AE1): analysis-evasion: references/code-mode.md (partial) (`SKILL.md:39`)
- 14 additional finding(s) are available in the full evaluation artifacts.

</details>

## Scoring Methodology

<details>
<summary>Show dimension definitions, source signals, and thresholds</summary>

| Dimension | Question | Scored signals |
|---|---|---|
| Security | Is it safe to use? | `security` (100%) |
| Correctness | Is the answer correct? | `accuracy` (100%) |
| Discoverability | Was the right skill loaded when needed? | `skill_execution` (100%) |
| Effectiveness | Did the skill help complete the task? | `goal_accuracy` (50%) + `behavior_check` (50%) |
| Efficiency | Did it avoid wasted tool calls and token usage? | `skill_efficiency` (50%) + `token_efficiency` (50%) |

- Dimension bands: PASS at 50% or above; NEUTRAL from 40% to below 50%; FAIL below 40%.
- Overall Tier 3 lift: PASS at +5 points or more; FAIL at -10 points or less; values between those bands are NEUTRAL.
- Overall verdict: PASS only when every configured dimension passes for at least one supported agent. Lift is reported as diagnostic evidence and does not override this gate.
- The 50% attempt pass threshold is a separate per-task gate; it is not the dimension pass threshold.
- Effectiveness is the equal-weight mean of goal completion (`goal_accuracy`) and expected workflow adherence (`behavior_check`).
- Efficiency is 50% tool-call productivity (the backward-compatible `skill_efficiency` wire id) and 50% `token_efficiency`. Positive-case skill routing is scored under Discoverability, not Efficiency; a negative case without a routing target is N/A. N/A sources are omitted, remaining weights are renormalized, and the dimension is marked partial.

Signals present in this run:

- `security` (Security): unsafe operations, secret leakage, and unauthorized access.
- `skill_execution` (Skill Execution): whether the expected skill was selected, decoys were avoided, and the workflow executed.
- `skill_efficiency` (Tool Productivity): tool-call productivity (legacy wire id; routing is scored under Discoverability).
- `accuracy` (Accuracy): final-answer correctness against the reference answer.
- `goal_accuracy` (Goal Accuracy): whether the user's goal was achieved.
- `behavior_check` (Behavior Check): whether the expected workflow behavior was followed.
- `token_efficiency` (Token Efficiency): actual uncached prompt plus completion usage (50% of Efficiency).

</details>

## Freshness

Regenerate this benchmark when the skill, evaluation dataset, target agent/model, evaluator version, environment, or scoring policy changes.
