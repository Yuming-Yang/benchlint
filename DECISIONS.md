# Decisions

Key design decisions and the alternatives that were rejected, in the order they were made.

## D1. Read benchmarks as data; never run their code

**Decision.** Loaders parse task files (`ast` for τ-bench's Python, `json` for τ²) and tool sources. The grader rules benchlint needs are re-implemented in `benchlint.graders`, each citing the upstream lines it mirrors.

**Why.** A linter meant for CI should not import a benchmark's model clients, simulators or tool code. Most degenerate-agent questions also do not need execution: a trajectory without tool calls leaves the database at its initial state.

**Cost.** Anything that depends on executing gold actions is reported as a lower bound or as `undetermined`. Examples: does a gold write error, and does a DB hash treat `250` and `250.0` differently?

**Rejected: a replay mode.** It would run the target's own tools and `calculate_reward()` with a non-LLM user. It would turn the lower bounds into exact values and was approved in principle, but it could not be run in the development environment, so it is not part of v1.

## D2. Standard library only

The tool must install wherever a benchmark's CI runs, next to whatever versions of pydantic or litellm the benchmark pins. Development dependencies (pytest, ruff) are separate.

## D3. Freeze the known-defect labels before writing detectors

`eval/known_defects.toml` was committed before any detector. Each τ² v1.0.0 CHANGELOG fix was classed A, B or C from its text alone, with the expected check named for class A.

**Why.** Recall measured against labels chosen after seeing the tool's output measures nothing.

**Later additions.** These are marked as such in the file. The #384 lists (D11) were added after the detectors existed.

## D4. SWE-bench is out of v1

The checks that matter for SWE-bench (does FAIL_TO_PASS fail before the gold patch, do the tests reject valid alternatives) need the repository environments, which means Docker. A text-only check, such as gold-patch identifiers appearing in the problem statement, is possible future work.

## D5. No separate `vacuous-task` or `answer-in-prompt` checks

Both appeared in the first SPEC draft. In practice they are exactly the `null-pass` and `echo-pass` probe findings, so they would duplicate findings with different names.

**Rejected.** Keeping both names for discoverability, which would double the finding counts.

## D6. Tool write inference errs toward "write"

For τ-bench v1 an AST taint pass marks a tool as writing if anything reachable from `data` is assigned, deleted or mutated. A copy of tainted data stays tainted. Misclassifying a reader as a writer can only lower degenerate-agent pass counts, so benchlint's counts stay lower bounds.

**Validation.** On every tool the two versions share, the inferred kinds agree with τ²'s hand-written `@is_tool` decorators. The only exceptions are tools that ignore `data` (generic vs read), which do not change any result.

**Bug found while doing so.** The first version treated a dict comprehension over flight data as an alias and misclassified `search_onestop_flight` as a writer.

## D7. Few-shot leakage is a relative test

**Decision.** A demonstration is attributed to a test task when:
- its user turns are closer, by content-word Jaccard, to that task's instruction than to any other task;
- the task's user id appears in it;
- no train or dev task is as close.

**Rejected: shared entity ids alone.** τ-bench retail demonstrations often contain a tool output listing every product, and the same customers appear in train and test, so id overlap flagged almost every task.

**Caveat.** This rule was designed after looking at τ-bench's few-shot data, so the HAL row in the results is development evidence, not a held-out test.

## D8. `dangling-id` exclusions

Two kinds of ids are skipped:
- ids quoted in the instruction. τ² retail 46–47 deliberately have the user give a wrong order id first.
- ids used after an earlier gold write, which may have created them.

A dangling id in a read action is a warning: the gold trajectory contains a failed lookup but the grade is unaffected. In a write action it is an error.

## D9. `ungraded-criteria` severity

An unmatched `communicate_info` is downgraded to `info` only when the task also has non-empty `nl_assertions` in its basis, so that an LLM judge could cover it.

**History.** The first version downgraded whenever `NL_ASSERTION` was in the basis. But τ² scores an empty assertion list as 1.0, so in that case nothing checks the deliverable. This was fixed after reading tau2-bench#384, and the fix does not affect the null-agent probe compared with that issue.

## D10. Reject τ² domains with `initial_state`

Telecom and mock tasks start from a modified database. Treating them as starting from `db.json` produced false `duplicate-task` and `dangling-id` findings on the first run, so those domains are rejected rather than mis-modelled.

## D11. Use an independent audit as an external check

tau2-bench#384 lists, by hand, the tasks a do-nothing agent passes. benchlint's null-agent sets on τ² HEAD match it exactly (23/23 airline, 6/6 retail). The lists were read after the detectors were written. The comparison is recorded as external evidence, not as part of the frozen labels.

## D12. Do not duplicate upstream issues

Before drafting, the upstream trackers were searched. Findings already reported (tau2-bench#89, #384, #499, tau-bench#12) are listed, not re-drafted. Drafts mark each claim confirmed or suspected, and none is filed without the author's decision.

## D13. Degenerate-agent design

- The random agent draws numbers from the benchmark's own database rather than uniformly at random. Agents quote numbers they have seen, so database numbers are the realistic source of accidental matches.
- Echo, spam and random findings are suppressed on tasks the null agent already passes, since the null pass already explains them.
- Severities: null and echo passes are errors, spam passes are warnings, random passes are warnings when at least half the seeds pass and info otherwise.
- A null pass on an intended-refusal task is reported as a grader defect (decided 2026-12-05), in line with ABC and #384: if doing nothing earns the reward, the grader does not check that the agent refused for the right reason. A maintainer may have meant refusal by inaction to pass; the README says so.

## D14. Null-pass diagnostic is opt-in and does not infer intent

`benchlint.nullpass` and `examples/null_pass_diagnostic.py` group null-agent passes by their reference actions and compare the baseline grading rule with a contract that adds explicit outcome, handoff, answer and confirmation checks on synthetic traces. See [docs/null-pass-diagnostic.md](docs/null-pass-diagnostic.md).

**Why opt-in.** `scan`, D13 and `results/` are unchanged. The diagnostic explains findings; it does not add or reclassify any.

**Why no intent.** A task's reference actions show what the reference trajectory did, not what the author required. The diagnostic does not label a null-pass task as a refusal, handoff or answer task.

**Why structured events only.** The contract treats silence and prose as "no outcome declared". The cost is a false reject on a refusal written only in prose.

**Rejected: classifying agent text with keywords or a model.** Keywords guess, and a model breaks D1 and D2.

## D15. No minimum-similarity floor in `fewshot-leak`

**Decision.** `static.fewshot_leak` keeps the relative test of D7 and gets no absolute minimum similarity. See [docs/fewshot-threshold-study.md](docs/fewshot-threshold-study.md), reproduced by `examples/fewshot_threshold_study.py`.

**Why it was considered.** The rule flags clean demonstrations that share a customer with a test task but ask for something else: 6 of 12 clean cases on the out-of-sample validation set, three of them same-customer cases.

**Why not.** On that set, every floor of the pre-specified grid that removes a clean flag also loses a leak. The first step, 0.05, removes one clean flag and loses one of 13 leaks; halving the clean flags (0.10) loses 3; reaching one clean flag (0.12) loses 5. The leaks lost first are short or paraphrased user turns, which share few words with a long instruction. One same-customer clean case stays flagged at every floor below 0.20, where 2 of 13 leaks remain.

**Cost.** The same-customer false positives stay. The finding reports its similarity, so low-similarity flags can be read by hand.

**Limits.** The validation set is synthetic and has 28 cases, and its labels are draft, pending review. A floor relative to transcript length, or a margin over the closest other-split task, was not tested.
