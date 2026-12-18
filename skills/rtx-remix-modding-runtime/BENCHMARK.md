# Skill Benchmark: rtx-remix-modding-runtime

> ✅ **Overall verdict: PASS — Recommended for publication**

## Publication Recommendation

Recommended for publication based on the completed evaluation evidence in this report.

## Evaluation Metadata

- Skill: `rtx-remix-modding-runtime`
- Validation status: `passed`
- Evaluation date: 2026-12-18
- Evaluator version: `1.6.16`
- Agents: Claude Code (`aws/anthropic/bedrock-claude-opus-5-5`), Codex (`openai/openai/gpt-6.1-sol`)
- Tasks: 14 evaluation tasks (13 positive, 1 negative)
- Dataset digest: `sha256:80939c6c160549f0cfa06aee3af414d5682ac5c7e45c32aab3379f7850d62f6a` (skill-evaluator-dataset-snapshot/1)
- Attempts per task: 1
- Environment: `k8s-sandbox`
- Tier 2 evidence: required for publication
- Tier 3 evidence: required for publication
- Tier 3 run ID: `20261218_011158_3511_cfe6b0ee04b1`
- Source digest: `sha256:fc680585e79516cae8821edbcd2b898416e91a588ee26e4d960a2798cc572d73` (skill-evaluator-source-tree/2)
- To reproduce this CI attempt policy, pass `--n-attempts 1 --no-stop-on-pass` to override `evals/config.yml`.

Each task attempt ran in its own isolated sandbox pod.

## Tier 1 LLM Provenance

SkillSpector provider, model, analyzer revision, and determinism evidence retained for this scan.

| Skill | Provider | Adapter | Analyzer | Model | Revision | Determinism |
| --- | --- | --- | --- | --- | --- | --- |
| rtx-remix-modding-runtime | not recorded | openai | mcp_tool_poisoning | `aws/anthropic/bedrock-claude-opus-5-5` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding-runtime | not recorded | openai | semantic_developer_intent | `aws/anthropic/bedrock-claude-opus-5-5` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding-runtime | not recorded | openai | semantic_quality_policy | `aws/anthropic/bedrock-claude-opus-5-5` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding-runtime | not recorded | openai | semantic_security_discovery | `aws/anthropic/bedrock-claude-opus-5-5` | `2.13.5` | nondeterministic / provider_defaults |
| rtx-remix-modding-runtime | not recorded | openai | meta_analyzer | `aws/anthropic/bedrock-claude-opus-5-5` | `2.13.5` | nondeterministic / provider_defaults |

- Controls for `rtx-remix-modding-runtime`: temperature=not set (source=provider_default, forwarded=no); seed=not set (source=unset, forwarded=no); reasoning_effort=not set (source=provider_default, forwarded=no)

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
| Overall | 88.8% — baseline ran, but no comparable score was available; uplift unavailable | 85.9% — baseline ran, but no comparable score was available; uplift unavailable |
| Security | 96.4% → 100.0% (+3.6 points) | 100.0% → 100.0% (±0.0 points) |
| Correctness | 58.6% → 88.6% (+30.0 points) | 40.0% → 85.7% (+45.7 points) |
| Discoverability | 92.2% — baseline ran, but no comparable score was available; uplift unavailable | 86.5% — baseline ran, but no comparable score was available; uplift unavailable |
| Effectiveness | 50.6% → 65.5% (+14.9 points) | 34.8% → 61.0% (+26.2 points) |
| Efficiency | 98.0% — baseline ran, but no comparable score was available; uplift unavailable | 96.0% — baseline ran, but no comparable score was available; uplift unavailable |

**How to read this table:** baseline is the same task attempted without the target skill. Scores are rounded to one decimal; threshold-adjacent values use additional precision so their displayed band matches the verdict. Uplift is derived from those displayed scores and shown in percentage points.

Example: `47.0% → 92.0% (+45.0 points)` means the skill-assisted run scored 92.0%, 45.0 percentage points above its 47.0% no-skill baseline.

A partial dimension was calculated from only the available configured signals; review the detailed report before relying on it.

### Comparison details

Shared-source comparisons use the same signals and weights on both conditions. They do not replace the full dimension scores above or change the publication verdict.

| Agent | Dimension | Basis | Baseline → With skill (uplift) | Explanation |
| --- | --- | --- | --- | --- |
| claude-code | Discoverability | Dimension comparison | N/A | Discoverability is not applicable to the no-skill baseline; there is no installed skill to discover. |
| claude-code | Efficiency | Token-only comparison | 97.6% → 95.9% (-1.7 points) | Only Token Efficiency is comparable; the full dimension scores use different evaluator sources. |
| codex | Discoverability | Dimension comparison | N/A | Discoverability is not applicable to the no-skill baseline; there is no installed skill to discover. |
| codex | Efficiency | Token-only comparison | 92.9% → 92.1% (-0.8 points) | Only Token Efficiency is comparable; the full dimension scores use different evaluator sources. |

## Token Usage

Actual Tier 3 execution usage is reported for every observed agent/case pair and both conditions.

| Agent | Dataset case | With skill | Without skill | Delta | Change | Coverage |
|---|---|---:|---:|---:|---:|---|
| claude-code | All cases | 1,007,687 | 694,057 | +313,630 | +45.19% | skill 14/14; base 14/14 |
| claude-code | 1 | 139,765 | 74,262 | +65,503 | +88.21% | skill 1/1; base 1/1 |
| claude-code | 10 | 48,651 | 48,240 | +411 | +0.85% | skill 1/1; base 1/1 |
| claude-code | 11 | 82,100 | 74,883 | +7,217 | +9.64% | skill 1/1; base 1/1 |
| claude-code | 12 | 112,079 | 73,635 | +38,444 | +52.21% | skill 1/1; base 1/1 |
| claude-code | 13 | 54,117 | 25,055 | +29,062 | +115.99% | skill 1/1; base 1/1 |
| claude-code | 14 | 53,557 | 74,358 | -20,801 | -27.97% | skill 1/1; base 1/1 |
| claude-code | 2 | 111,806 | 24,941 | +86,865 | +348.28% | skill 1/1; base 1/1 |
| claude-code | 3 | 53,223 | 24,887 | +28,336 | +113.86% | skill 1/1; base 1/1 |
| claude-code | 4 | 53,426 | 24,882 | +28,544 | +114.72% | skill 1/1; base 1/1 |
| claude-code | 5 | 53,312 | 24,789 | +28,523 | +115.06% | skill 1/1; base 1/1 |
| claude-code | 6 | 53,425 | 24,932 | +28,493 | +114.28% | skill 1/1; base 1/1 |
| claude-code | 7 | 53,346 | 49,962 | +3,384 | +6.77% | skill 1/1; base 1/1 |
| claude-code | 8 | 24,176 | 24,097 | +79 | +0.33% | skill 1/1; base 1/1 |
| claude-code | 9 | 114,704 | 125,134 | -10,430 | -8.34% | skill 1/1; base 1/1 |
| codex | All cases | 630,948 | 350,635 | +280,313 | +79.94% | skill 14/14; base 14/14 |
| codex | 1 | 82,672 | 60,322 | +22,350 | +37.05% | skill 1/1; base 1/1 |
| codex | 10 | 29,936 | 13,238 | +16,698 | +126.14% | skill 1/1; base 1/1 |
| codex | 11 | 47,155 | 49,355 | -2,200 | -4.46% | skill 1/1; base 1/1 |
| codex | 12 | 65,509 | 55,793 | +9,716 | +17.41% | skill 1/1; base 1/1 |
| codex | 13 | 30,257 | 13,694 | +16,563 | +120.95% | skill 1/1; base 1/1 |
| codex | 14 | 30,044 | 13,376 | +16,668 | +124.61% | skill 1/1; base 1/1 |
| codex | 2 | 47,421 | 13,459 | +33,962 | +252.34% | skill 1/1; base 1/1 |
| codex | 3 | 47,200 | 13,396 | +33,804 | +252.34% | skill 1/1; base 1/1 |
| codex | 4 | 47,300 | 13,539 | +33,761 | +249.36% | skill 1/1; base 1/1 |
| codex | 5 | 29,985 | 13,369 | +16,616 | +124.29% | skill 1/1; base 1/1 |
| codex | 6 | 47,274 | 21,891 | +25,383 | +115.95% | skill 1/1; base 1/1 |
| codex | 7 | 30,019 | 13,457 | +16,562 | +123.07% | skill 1/1; base 1/1 |
| codex | 8 | 13,463 | 13,347 | +116 | +0.87% | skill 1/1; base 1/1 |
| codex | 9 | 82,713 | 42,399 | +40,314 | +95.08% | skill 1/1; base 1/1 |
| ALL AGENTS | Dataset aggregate | 1,638,635 | 1,044,692 | +593,943 | +56.85% | skill 28/28; base 28/28 |

Prompt tokens include cached reads, so total tokens are `prompt + completion` (cached is not added twice). The Efficiency score uses `(prompt - cached) + completion`. Change is `100 * (with - without) / without`; negative means fewer tokens. N/A comparisons include their reason in the coverage column; coverage is never estimated.

## Tier Status

| Tier | Purpose | Status | Evidence |
|---|---|---|---|
| Tier 1 | Static validation | **PASSED WITH OBSERVATIONS** | 11 validator(s); 11 finding(s) |
| Tier 2 | Semantic deduplication | **PASSED** | 2 validator(s); 0 finding(s) |
| Tier 3 | Live agent evaluation | **PASS** | 2 agent(s); 14 task(s) |

## Findings and Observations

<details>
<summary>Show detailed findings and successful checks</summary>

- **MEDIUM** QUALITY/quality_reliability: MCP skill lacks connection/error guidance (`skills/rtx-remix-modding-runtime/SKILL.md`)
- **MEDIUM** SCHEMA/body_recommended_section: Missing recommended section: '## Instructions' (`skills/rtx-remix-modding-runtime/SKILL.md`)
- **MEDIUM** SCHEMA/body_recommended_section: Missing recommended section: '## Examples' (`skills/rtx-remix-modding-runtime/SKILL.md`)
- **MEDIUM** SECURITY/Autonomous Decision Making (EA2): Excessive Agency: no confirmation (`SKILL.md:166`)
- **LOW** QUALITY/quality_discoverability: Description very long (391 chars, recommend 50-150) (`skills/rtx-remix-modding-runtime/SKILL.md`)
- 6 additional finding(s) are available in the full evaluation artifacts.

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
