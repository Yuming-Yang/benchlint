# benchlint

**Find the agent-benchmark tasks that can be passed without doing the task, before you pay for a single rollout.**

benchlint is a model-free linter for agent benchmarks. It reads a benchmark's task files as data, without importing or running the benchmark's code, and reports:

- **degenerate agents that score**: a do-nothing agent, an agent that repeats the instruction, an agent that dumps the database, and a random-number agent, each scored with the benchmark's own grading rules;
- **grader perturbations**: equivalent renderings of a gold answer that the grader rejects, and near misses it accepts;
- **static defects**: few-shot data that reproduces test tasks, split overlap, gold actions that reference missing records or write a no-op, and criteria that the reward never grades.

It needs no API key, no GPU and no Docker. It has no runtime dependencies beyond the Python standard library, and scans a benchmark in under a second, so it fits in a benchmark's own CI.

Supported formats: [τ-bench](https://github.com/sierra-research/tau-bench) and [τ²-bench](https://github.com/sierra-research/tau2-bench) (airline and retail).

## Why

Published audits keep finding the same kinds of flaws after leaderboards are built:

- **ABC** (Zhu et al., [arXiv 2507.02825](https://arxiv.org/abs/2507.02825)) reports that an agent returning empty responses passes 38% of τ-bench airline tasks, more than a GPT-4o agent.
- **OpenAI** [stopped reporting SWE-bench Verified](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/) after 59.4% of 138 audited problems were found to have flawed tests or statements.
- **HAL** (Kapoor, Stroebl et al., [arXiv 2510.11977](https://arxiv.org/abs/2510.11977)) found, after spending on evaluations, that the official τ-bench few-shot agent's demonstrations contained test tasks.

Each of these is visible from task files and grader code alone.

## Demo

Prerequisites: Python >=3.12 (tested on 3.12), [uv](https://docs.astral.sh/uv/), git, and bash (required by `scripts/fetch_targets.sh`).

```bash
git clone https://github.com/Yuming-Yang/benchlint && cd benchlint
uv sync
scripts/fetch_targets.sh                      # pinned public checkouts, git only
uv run benchlint scan targets/tau-bench --domain airline
```

```text
tau-bench / airline @ 59a200c6d575  (50 tasks)
 degenerate agents:
  null    pass  19/50  (38.0%)  undetermined 0
  echo    pass  19/50  (38.0%)  undetermined 0
  spam    pass  20/50  (40.0%)  undetermined 0
  random  pass 20.0/50  (40.0%)  undetermined 0
 findings:
  db-contradiction     2
  fewshot-leak         16
  grader-loose         1
  grader-strict        1
  null-pass            19
  ...
  [warning] grader-loose task 44: a different number such as '14' is accepted; 982/3042 database numbers contain '4'
      tau_bench/envs/airline/tasks_test.py:1145; gold '4'
```

`scripts/fetch_targets.sh` fetches the pinned upstream commits with git into `targets/`. It uses about 5.0 GB of disk and about 600 MB of peak RAM, and takes about 1 minute depending on the network. After that, the `scan`, `diff` and evaluation commands run fully offline.

`benchlint scan` exits with code 1 when error-level findings are present, as it does here. This is by design, so that the command can gate CI. Other commands:

```bash
uv run benchlint scan PATH --format json --output report.json   # or --format markdown
uv run benchlint scan PATH --fail-on warning                    # stricter CI gate
uv run benchlint diff targets/tau2-v0.2.0 targets/tau2-v1.0.0   # what a release fixed and introduced
```

The test suite needs no fetched targets and no network:

```bash
uv run pytest   # 105 tests, under 2 seconds; 6 read the fetched targets and are skipped without them
```

### In a benchmark's CI

```yaml
- uses: astral-sh/setup-uv@v6
- run: uvx --from git+https://github.com/Yuming-Yang/benchlint@<commit> benchlint scan . --fail-on error
```

Replace `<commit>` with the commit to pin, for example `f083920`. Without a pin, `uvx` installs whatever `main` is at the time of the run, so the checks applied to a benchmark can change between CI runs.

## Results

Every number below comes from one command and is checked in CI against freshly fetched targets:

```bash
scripts/fetch_targets.sh && uv run python eval/run_eval.py   # writes results/eval.md
```

**1. Published defects on τ-bench @ `59a200c`.**

| Claim | Published | benchlint |
| --- | --- | --- |
| Do-nothing agent, airline | 38% | 19/50 = 38.0% |
| "List all answers" agent, airline | 40% | 20/50 = 40.0% |
| Do-nothing agent, retail | 6% | 5/115 = 4.3% (lower bound, see Limitations) |
| "List all answers" agent, retail | 9.6% | 9/115 = 7.8% (lower bound) |
| Few-shot data contains test tasks (HAL) | yes | yes; attributed to 16/50 airline and 57/115 retail test tasks (heuristic) |

**2. A public before/after pair: the τ²-bench v1.0.0 CHANGELOG.** v1.0.0 lists 56 task fixes. Before any detector was written, each fix was labelled from its text alone (`eval/known_defects.toml`):
- **A**: a named static check should catch it (5 fixes);
- **B**: needs the gold actions executed (2 fixes);
- **C**: a policy judgement out of scope for a linter (49 fixes).

On v0.2.0, benchlint catches **4 of the 5** class-A fixes, and all 4 findings disappear in v1.0.0:
- `noop-write` on the three same-item exchanges (retail 18, 91, 107);
- `db-contradiction` on the passenger-name fix (airline 23).

It misses the date-of-birth fix (airline 35).

**3. Agreement with an independent audit.** [tau2-bench#384](https://github.com/sierra-research/tau2-bench/issues/384) lists by hand the tasks that a do-nothing agent passes on τ²-bench. On the τ²-bench commit pinned in `scripts/fetch_targets.sh` (`768f3d8`), benchlint's null agent passes exactly those tasks:
- airline: 23 of 23;
- retail: 6 of 6;
- no tasks outside the list.

**4. Planted defects.** A synthetic benchmark plants three defects for each of the 13 checks among 46 clean tasks. benchlint finds 39/39, and 0 clean tasks have any finding.

The full tables, including findings that remain on the pinned τ²-bench commit, are in [`results/eval.md`](results/eval.md).

## How it works

| Step | What | Why it needs no execution |
| --- | --- | --- |
| Load | τ-bench's Python task files are parsed with `ast` (literals only); τ²'s JSON is read directly. | Tasks are data. A loader rejects anything that is not a literal. |
| Tool kinds | τ² declares `@is_tool(ToolType.WRITE)`. For τ-bench, a small AST taint pass finds tools that mutate `data`. | A trajectory without writes leaves the database at its initial state. |
| Grade | The grader rules are re-implemented with citations to the upstream lines (DB-hash comparison, the substring output check, `reward_basis`). | A degenerate agent makes no tool calls, so its DB criterion reduces to "do the gold actions write?" |
| Check | Perturbation and static checks run over the loaded tasks. | They compare strings, ids and records. |

Each finding carries a severity (`error`, `warning`, `info`) and a basis: `proven` (follows from grader code and task data) or `heuristic` (a similarity or pattern signal that needs a human look).

## Design trade-offs

- **Never run the benchmark's code.** Benchmarks pull in model clients and simulators; a linter that imports them is neither safe nor cheap to run in CI. The cost is that results needing gold replay are lower bounds or `undetermined`, never guesses. (DECISIONS D1)
- **Labels frozen before detectors.** The known-defect file predates every detector in git history, so recall was not tuned to the answer key. (D3)
- **Relative, not absolute, leak test.** A few-shot demonstration counts as leaked only if it is closer to a test task than to every train or dev task. Sharing a customer with training data is normal; sharing a scenario with a test task is not. (D7)
- **Standard library only.** The tool must install anywhere a benchmark's CI runs. (D2)

Rejected alternatives, such as an LLM judge for policy violations, SWE-bench support and a separate `answer-in-prompt` check, are recorded in [DECISIONS.md](DECISIONS.md).

## Limitations

- **Lower bounds.** benchlint assumes every gold write changes the database. When a gold write would fail at replay, a do-nothing agent actually passes, and benchlint misses it.
  - This is the main reason τ-bench retail lands at 5/115 rather than ABC's ~7/115.
  - By reading the tool source, one of the two missing tasks is explained: retail task 12 refunds to a payment method the tool rejects.
  - Upstream reports such replay failures in [tau2-bench#499](https://github.com/sierra-research/tau2-bench/issues/499).
- **Refusal tasks count as defects.** Some tasks expect the agent to refuse, and a do-nothing agent then passes. benchlint reports these as `null-pass` errors, as ABC and tau2-bench#384 do, because the grader cannot tell a refusal from inaction. A maintainer may consider that pass intended. (D13)
  - An opt-in diagnostic groups null passes by their reference actions and compares a stricter scoring contract on synthetic traces: [docs/null-pass-diagnostic.md](docs/null-pass-diagnostic.md). (D14)
- **Policy defects are out of scope.** 49 of the 56 τ²-bench fixes are policy or wording judgements (class C) that need a human or a model.
- **Small field recall set.** Class-A recall is 4/5. The planted benchmark measures each check against its own definition, and the #384 comparison was read after the detectors existed, though the null-agent probe was not changed afterwards.
- **The `fewshot-leak` rule was designed after looking at τ-bench's few-shot data**, so the HAL row is not a held-out test of it.
- **Two formats.** Only τ-bench and τ²-bench airline and retail are supported. τ² domains with an `initial_state` (telecom, mock) are rejected rather than mis-modelled. Other benchmarks need a loader that returns `benchlint.model.Benchmark`.
- **Heuristic checks need review.** `db-contradiction` also flags a new passenger who shares a saved passenger's date of birth. On τ-bench airline, task 9 is a real defect (fixed later in τ²), and task 43 is unconfirmed.

## Opt-in diagnostic studies

Three offline studies look more closely at findings the linter reports. Each is a script in `examples/` with a write-up in `docs/`. None is part of `benchlint scan`, none changes a rule or `results/`, and none calls a model. The two few-shot scripts check the SHA-256 of their labelled files before they run.

| Study | Question | Run |
| --- | --- | --- |
| [Null-pass diagnostic](docs/null-pass-diagnostic.md) | Why does a do-nothing agent pass, and what would a stricter scoring contract cost? (D14) | [`examples/null_pass_diagnostic.py`](examples/null_pass_diagnostic.py) |
| [Few-shot rule comparison](docs/fewshot-rule-comparison.md) | Where do benchlint's `fewshot-leak` rule (tau-bench#99) and the overlap rule of tau-bench#100 agree and differ? | [`examples/fewshot_rule_comparison.py`](examples/fewshot_rule_comparison.py) |
| [Similarity-floor study](docs/fewshot-threshold-study.md) | Would a minimum similarity remove the false positives of either rule? It would not without losing leaks, so none was added. (D15) | [`examples/fewshot_threshold_study.py`](examples/fewshot_threshold_study.py) |

```bash
scripts/fetch_targets.sh
uv run python examples/null_pass_diagnostic.py targets/tau-bench --domain airline
uv run python examples/fewshot_rule_comparison.py
uv run python examples/fewshot_threshold_study.py
```

The labelled cases behind the two few-shot studies (`eval/fewshot_challenge.jsonl`, `eval/fewshot_validation_oos.jsonl`) are synthetic, and their labels are **draft, pending review**: no second person has checked them.

## Repository

```
src/benchlint/      loaders, tool scan, graders, probes, checks, CLI
examples/           opt-in diagnostic studies
eval/               frozen known-defect labels and the evaluation script
results/            committed evaluation output (checked in CI)
tests/              unit tests and fixtures in both target formats
docs/upstream-drafts/  upstream issues: what was already reported, what was filed
```

## Credits

τ-bench (© 2024 Sierra) and τ²-bench (© 2025 Sierra Research) are MIT-licensed. benchlint only fetches them at pinned commits and does not redistribute them. The checks follow ideas from the ABC checklist and the HAL paper cited above.
