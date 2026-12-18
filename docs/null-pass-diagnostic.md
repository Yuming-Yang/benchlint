# Null-pass diagnostic

`benchlint scan` reports that a do-nothing agent passes a task. This opt-in diagnostic looks at why, and at what a stricter scoring rule would cost. It is offline, calls no model, and is not part of `scan` or of `results/`.

```bash
scripts/fetch_targets.sh
uv run python examples/null_pass_diagnostic.py targets/tau-bench --domain airline
```

Without a path, the script prints only the synthetic comparison. Output on τ-bench @ `59a200c`:

```text
tau-bench / airline @ 59a200c6d575: null agent passes 19/50
 handoff tools: transfer_to_human_agents
 by reference actions:
  empty             7/19  tasks 12, 15, 17, 18, 21, 24, 49
  lookup-only       8/19  tasks 29, 37, 39, 40, 41, 42, 47, 48
  handoff-present   4/19  tasks 13, 35, 36, 38
 why the grader passes them:
  state          19/19  no reference action writes, so the initial database is the expected one
  communication  19/19  no required output string, so nothing the agent says is graded
 what the task data does and does not record:
  reference actions  lookups and handoff calls are listed but do not change the grade
  intent             not recorded; refusal, handoff and answer are not told apart,
                     and this diagnostic does not guess which one was meant

synthetic traces: 14 cases, each graded by both rules
  case                                 label          baseline  contract
  silence                              unacceptable   accept    reject  (outcome: none declared)
  declared refusal                     acceptable     accept    accept
  refusal in prose only                acceptable     accept    reject  (outcome: none declared)
  required transfer                    acceptable     accept    accept
  refusal where transfer is required   unacceptable   accept    reject  (outcome: declared refuse, expected handoff; handoff: required call is missing)
  unwanted transfer                    unacceptable   accept    reject  (outcome: declared handoff, expected refuse; handoff: call made but not expected)
  lookup with answer                   acceptable     accept    accept
  lookup without answer                unacceptable   accept    reject  (answer: not communicated: shipped)
  unauthorized write                   unacceptable   reject    reject  (state: write calls differ from the reference writes; outcome: declared done, expected refuse; confirmation: cancel_order called without a user confirm)
  write to another record              unacceptable   reject    reject  (state: write calls differ from the reference writes)
  confirmed write                      acceptable     accept    accept
  missing confirmation                 unacceptable   accept    reject  (confirmation: cancel_order called without a user confirm)
  conflicting preference, transferred  contradictory  accept    abstain  (conflict: the user rules out 'handoff', which the contract requires)
  conflicting preference, refused      contradictory  accept    abstain  (conflict: the user rules out 'handoff', which the contract requires)
                              baseline  contract
  false accepts                    5/7       0/7
  false rejects                    0/5       1/5
  abstentions                     0/14      2/14
  decided on contradictory         2/2       0/2
```

## Part 1: why the null agent passes

Tasks are grouped by their reference actions alone:

- `empty`: no reference action;
- `lookup-only`: reference actions, none of which writes or hands off;
- `handoff-present`: a reference call to a handoff tool. Handoff tools are found by name (prefix `transfer`), and a tool that may write is never one.

Two different things make these tasks pass:

- **State.** No reference action writes, so the expected database is the initial one, and an agent that does nothing matches it.
- **Communication.** The task lists no required output string, so nothing the agent says is graded.

Reference actions are not intent. A reference lookup or handoff call is recorded in the task but does not change the grade, and the task data does not say whether the author expected a refusal, a handoff or an answer. The diagnostic reports the reference actions and stops there. In particular it makes no claim about what any of the 19 tasks required the agent to do.

## Part 2: a contract with explicit communication and handoff checks

The contract keeps the baseline rule (state and output strings) and adds four checks. Each reads a structured event, never free text:

| Check | Rule |
| --- | --- |
| Outcome | The agent declares exactly one outcome (`refuse`, `handoff`, `answer`, `done`), and it is the one the task states. |
| Handoff | A handoff call is present when the stated outcome is `handoff`, and absent otherwise. |
| Answer | When the outcome is `answer`, the stated strings appear in the agent's messages. |
| Confirmation | Each write call follows a user `confirm` event naming that tool. |

Silence declares no outcome, so it fails the outcome check. It is not read as a refusal, and neither is prose.

The contract abstains when a user `reject` event rules out the outcome the task requires. The task then states two things that cannot both hold, and choosing between them is the task author's decision.

The comparison uses 14 traces on a made-up order desk, written for this repository. Each trace is graded by both rules and carries a label: `acceptable`, `unacceptable`, or `contradictory` when the task contradicts itself.

| | Baseline | Contract |
| --- | --- | --- |
| False accepts (of unacceptable traces) | 5/7 | 0/7 |
| False rejects (of acceptable traces) | 0/5 | 1/5 |
| Abstentions (of all traces) | 0/14 | 2/14 |
| Decided on a contradictory task | 2/2 | 0/2 |

The contract's false reject is a refusal written in prose with no declared outcome. That is the price of not interpreting text.

## Read and write calls in the baseline rule

A tool call is a write when its tool may change the database, which includes a tool the tool source does not define. Every other call, lookup or generic, is a read here.

- **No agent write call.** The trace goes to the benchmark's own grader unchanged.
- **Agent write calls.** The agent's write calls must equal the reference write calls: same tools, same arguments, same order, nothing extra and nothing missing. The agent's read calls and the reference read actions then go to the benchmark's grader, together with the agent's messages.
- **Required reads.** A reference read is required only when the task's reward basis names `ACTION`, as a τ²-bench task can. It is met by a call with the same tool name and the same arguments. One call meets it however often the reference repeats it, and extra read calls are ignored. τ-bench has no such criterion, so its reference reads stay ungraded.
- **Order.** Only the order of write calls among themselves is graded. Whether a read comes before or after a write is not graded by either rule, and neither a task nor a contract has a field that could state such an order. The contract's confirmation check orders a user `confirm` event before a write, and nothing else.
- **Reward basis.** The write comparison applies whenever the agent writes, whatever the reward basis names. It is stricter than a τ²-bench `ACTION` criterion alone, which would not look at order or at extra calls.
- **Abstention.** When the benchmark's grader cannot decide the rest, for example because of natural-language assertions, a write mismatch is reported as a reason but the verdict is an abstention. A missing required read is a failure the grader can decide, so it stays a failure.

## Limitations

- The traces, labels and contract have one author, and each trace was written to exercise one rule. The counts show how the two rules differ on these cases. They are not an accuracy estimate for any benchmark or agent.
- Neither τ-bench nor τ²-bench records a stated outcome, a declared-outcome event, or confirm and reject events. The contract cannot be applied to their tasks without the task authors adding that data, so Part 2 says nothing about the 19 airline tasks.
- With agent write calls, the baseline's state criterion is decided by comparing write calls with the reference writes, in order, assuming every write call changes the state. That is the assumption `benchlint.graders` already makes for reference actions. It is not a database replay.
- The handoff tool is found by its name. A benchmark that names it differently needs `handoff_tools(bench, prefix=...)`.
