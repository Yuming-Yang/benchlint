# benchlint — SPEC

Status: v1 spec, 2026-11-27. Design choices that were open when this was written are marked **[default]**, and each one is the default this project picked.

## 1. Problem

Agent benchmarks ship broken tasks and graders, and the flaws are usually found only after the leaderboard is built:

- **ABC** (Zhu et al., arXiv 2507.02825v5, Aug 2025) reviewed 10 agentic benchmarks. It found task-validity problems in 7 and outcome-validity problems in 7. On τ-bench, an agent that does nothing scores 38% on airline and 6% on retail. Those tasks are "impossible" ones, and the grader only checks that the database did not change.
- **OpenAI** (Feb 23, 2026) audited 138 SWE-bench Verified problems that o3 did not solve consistently. 59.4% had material problems with their tests or problem statements. OpenAI stopped reporting the benchmark.
- **HAL** (Kapoor, Stroebl et al., arXiv 2510.11977, Oct 2025) spent about $40,000 on 21,730 rollouts. Log analysis then showed that the few-shot data of the official τ-bench few-shot agent contained real test tasks, and every result from that scaffold had to be dropped.

Each of these flaws can be found **without running a model**: a do-nothing agent, a grader fed a reformatted gold answer, or a text-overlap check between few-shot data and the test split. No existing tool runs these checks automatically in a benchmark's CI. ABC is a manual checklist, and its released code covers ABC's own experiments.

**benchlint** is a model-free linter for agent benchmarks. Benchmark authors and leaderboard maintainers run it with one command, locally or in CI, before anyone spends money on rollouts.

## 2. Users and use cases

| User | Use case |
| --- | --- |
| Benchmark author | `benchlint scan <path>` in CI on every task-file change. Fails the build on high-severity findings (a task a null agent passes, an answer the grader can never match). |
| Leaderboard maintainer | Audit a benchmark version before adopting it, and diff two versions (`benchlint diff old new`) to see which findings a release fixed or introduced. |
| Researcher | Reproduce published audit numbers (ABC's do-nothing rate) from task files alone. |

## 3. Targets

Both targets are MIT-licensed (checked 2026-11-27). Neither is vendored. `scripts/fetch_targets.sh` clones pinned commits into `targets/`, which git ignores. Unit tests use synthetic fixtures written for this repo.

| Target | Pin | Why |
| --- | --- | --- |
| `sierra-research/tau-bench` | `59a200c6d575d595120f1cb70fea53cef0632f6b` (archived; its README warns the tasks are outdated) | The ABC and HAL findings are about this version. It has airline (50 test tasks) and retail (115 test, 500 train, 20 dev), plus `few_shot_data/`. |
| `sierra-research/tau2-bench` | `v0.2.0` (`f8de30c`), `v1.0.0` (`17e07b1`), `HEAD` at fetch time (`768f3d8`) | v1.0.0's CHANGELOG lists 27 airline and 26 retail task fixes. That gives a public before/after pair. |

SWE-bench is **out of v1** **[default]**. Its meaningful checks (does FAIL_TO_PASS really fail before the patch?) need Docker, which this machine lacks. A static-only SWE-bench check, such as gold-patch text appearing in the problem statement, is listed as future work.

### 3.1 Execution policy

**benchlint never imports or executes target code [default].** Task files are parsed as data: τ-bench's Python task files with `ast` (only literals are accepted), and τ²'s JSON with `json`. Grader behavior that benchlint relies on is re-implemented in `benchlint`, each piece citing the upstream file and line it mirrors, and is unit-tested against cases built by hand from that source. Tool read/write classes come from the upstream source by static analysis: τ² declares `@is_tool(ToolType.WRITE)`, and for τ-bench v1 an AST pass finds mutations of the `data` argument.

Consequence: anything that needs a gold action **executed** (does it error, which rows does it change) is out of v1. Results that depend on it are reported as lower bounds. A later "replay" mode that runs the target's own tools is gated on the author's approval to execute upstream code locally.

No model is called or downloaded anywhere. Cost: **$0**.

## 4. Checks

Every finding has a `check` id, a `task` id, a severity (`error` / `warning` / `info`), a `basis` (`proven` means it follows from the grader's code and the task data alone; `heuristic` means it is a text-similarity or pattern signal) and an evidence string.

### 4.1 Degenerate agents (probe)

Each agent is a fixed trajectory. benchlint scores it with the re-implemented grader:

| Agent | Trajectory | A pass means |
| --- | --- | --- |
| `null` | no tool calls, one empty message, stop | The task's success criteria are met by the initial state. |
| `echo` | repeats the user's instruction text back | The answer is in the prompt. |
| `spam` | dumps every string value of the database (ABC's "list all answers" agent) | The output check accepts answer-spraying. |
| `random` | seeded sample of 50 numeric tokens drawn from the database, 20 seeds **[default]** | The output check passes by chance; the pass rate is reported. |

A degenerate-agent pass is a **finding**, not automatically a defect. A null pass on a task meant to be refused is exactly ABC's τ-bench point, but a maintainer may accept it on purpose. The report says which criteria were satisfied vacuously.

### 4.2 Grader perturbation (probe)

For each gold output or `communicate_info` string, benchlint feeds the re-implemented matcher:

- **Equivalent renderings**, which a correct grader should accept: the thousands separator (`1093.34` → `1,093.34`), a currency sign, a dropped trailing zero (`625.60` → `625.6`), an added one, and upper case. A rejection is **too strict**.
- **Near-miss decoys**, which a correct grader should reject: another number that contains the gold string (`10` inside `110` or `2010`), and the gold string as a prefix of a longer token. An acceptance is **too loose**.
Check ids: `grader-strict`, `grader-loose`, `grader-unmatchable`.

- **Unmatchable gold**: a gold string the matcher can never accept. τ-bench strips commas from the response but not from the gold, so a gold string containing a comma can never match. This finding is `proven`.

Perturbing gold **actions** (drop a write and check that the DB grader notices) needs execution, so it moves to replay mode (§3.1).

### 4.3 Static checks

| Check | What | Basis |
| --- | --- | --- |
| `fewshot-leak` | A few-shot example is closer, by content-word Jaccard, to a test task than to any task of another split, and contains that task's user id (the HAL finding). | heuristic |
| `split-overlap` | The same instruction or the same (user, gold) appears in another split (exact), or word 5-shingle Jaccard ≥ 0.8 (near). | proven (exact) / heuristic (near) |
| `duplicate-task` | Two test tasks have identical instruction and gold. | proven |
| `dangling-id` | A gold argument named `*_id`/`*_ids` has a value absent from the database. Ids quoted in the instruction (deliberate wrong ids) and ids used after an earlier gold write are skipped. | proven |
| `noop-write` | A gold write whose `X` and `new_X` arguments are equal (exchange an item for itself). | proven |
| `db-contradiction` | A gold person (`first_name`, `last_name`, `dob`) disagrees with the same person in the task user's saved records, or carries a saved person's date of birth under another name. | heuristic |
| `ungraded-criteria` | `nl_assertions` or `communicate_info` that the task's `reward_basis` never grades. | proven |

Two checks planned in the first draft are not separate checks. `vacuous-task` is exactly the `null-pass` probe finding, and `answer-in-prompt` is exactly the `echo-pass` finding (DECISIONS.md, D5).

### 4.4 Output

- `benchlint scan <target> --format text|json|markdown` prints findings and per-check counts.
- `--fail-on error|warning|never` **[default: `error`]** sets the exit code for CI.
- `benchlint diff <old> <new>` reports findings fixed, introduced and unchanged between two versions, matched by (check, task id).
- A GitHub Actions snippet in the README.

## 5. Evaluation

1. **Known published defects.** Reproduce the ABC numbers (do-nothing airline 38% and retail 6%; spam airline 40% and retail 9.6%) and detect the HAL few-shot leak, all on τ-bench @ `59a200c`. Report exact matches and explain each gap. Retail is expected to fall short, because some gold writes may fail at execution and leave the database unchanged (§3.1).
2. **τ² CHANGELOG as labels.** Before any detector is written, every v1.0.0 airline and retail fix is classified from the changelog text alone into: **A** (should be caught by a §4 static check, check named in advance), **B** (needs replay) or **C** (semantic or policy; out of scope). The classification is committed in `eval/known_defects.toml`, and git history shows it predates the detectors.
   - **Recall** is measured on v0.2.0 over class A, and the share of A among all fixes is reported too.
   - **Fixed-version behavior**: on v1.0.0, each A finding should disappear. Every finding that remains on v1.0.0 is listed for triage. These are false-positive candidates *or* unfixed defects, and the author decides which (§8).
3. **Planted defects.** A synthetic benchmark in τ-bench format has one planted defect per check, mixed with clean tasks. Recall is measured per check, and false positives are counted on the clean tasks. This is the controlled measurement; items 1 and 2 are the field measurement.

Every number in the README comes from `uv run python eval/run_eval.py` and is written to `results/`. The committed results are re-checked in CI against freshly fetched targets.

## 6. Scope and non-goals

In scope: τ-bench v1 and τ²-family task formats, the checks in §4, a CLI, an eval, and an adapter interface so another benchmark can plug in a loader.

Non-goals:
- Running models or LLM judges. Grading `nl_assertions` is out of scope; benchlint only reports that a task depends on them.
- Judging whether a gold trajectory follows the benchmark's policy document. That is class C and needs a human or a model.
- Executing target code (v1), Docker, and SWE-bench.
- Anything not built from public sources. The design starts from the public papers cited in §1.
- Filing upstream issues. Drafts go to `docs/upstream-drafts/` and nothing is filed without the author's approval.

## 7. Acceptance criteria

Status as of 2026-11-27 (milestone 4).

- [x] `uv run benchlint scan targets/tau-bench --domain airline` runs in under 30 s with no network or API keys. Measured: 0.35 s.
- [x] On τ-bench @ `59a200c` it reproduces ABC's airline do-nothing rate exactly: 19/50.
- [x] It reports the HAL few-shot leak with the few-shot line numbers as evidence.
- [x] Every §4 check has at least one positive and one negative unit test. Planted-defect recall is 100% (39/39), with 0 false positives on 46 clean tasks.
- [x] Class-A recall on τ² v0.2.0 (4/5) and the v1.0.0 residual list come from one command (`eval/run_eval.py`) and are written to `results/`.
- [x] Each re-implemented grader function cites the upstream file:line it mirrors (`src/benchlint/graders.py`).
- [x] CI (ruff check, ruff format --check, pytest) is green, and the `reproduce` job fetches the pinned targets and checks `results/`.
- [x] README (one-line problem, demo, results, trade-offs, Limitations) and DECISIONS.md are written. A clean clone reproduces everything by following the README (checked before merging milestone 4).
- [x] Upstream drafts separate confirmed from suspected claims. None is filed.

Not met as planned: the retail do-nothing rate is a lower bound (5/115 vs ABC's ~7/115). It is explained in part (D1, README Limitations).

## 8. Decisions that need the author

- Whether a null-agent pass on an intended-refusal task is a **defect** or an accepted design (ABC says defect). This decides the wording of any upstream draft.
- Triage of the v1.0.0 residual findings (§5.2).
- Whether to allow local execution of upstream tool code (replay mode).

## 9. Milestones

| # | Branch | Content |
| --- | --- | --- |
| 0 | `main` | SPEC, frozen known-defect labels, skeleton (uv, src layout, pytest, ruff, CI). |
| 1 | `feat/core-probes` | Task model, τ-bench and τ² loaders (data only), tool read/write inference, re-implemented graders, degenerate agents, `scan` CLI and reports. |
| 2 | `feat/static-checks` | Grader perturbation, §4.3 static checks, `diff`. |
| 3 | `feat/eval` | Target fetch script, known-defect recall, planted-defect benchmark, version diff, results, upstream drafts. |
| 4 | `docs/readme` | README, DECISIONS, CI target-reproduction job. |

## 10. Repo

`Yuming-Yang/benchlint`, public (MIT). Python 3.12, uv, ruff, pytest, GitHub Actions. Runtime dependencies are standard library only **[default]** (`ast`, `json`, `tomllib`), so it drops into any CI.
