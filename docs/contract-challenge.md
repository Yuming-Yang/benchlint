# Contract challenge cases

The comparison in [null-pass-diagnostic.md](null-pass-diagnostic.md) uses 14 traces written by the contract's author. This page grades the same contract on 62 further synthetic cases that were labelled separately, and puts a proposed revision next to it. It is offline, calls no model, and is not part of `scan` or of `results/`.

```bash
uv run python examples/contract_challenge.py
```

```text
all 62 cases
                                     baseline  contract v1  proposed v2
  false accepts                         23/35         3/35         1/35
  false rejects                          2/24         3/24         2/24
  abstentions                            0/62         7/62         5/62
  abstentions on unacceptable            0/35         2/35         0/35
  abstentions on acceptable              0/24         2/24         2/24
  abstentions on contradictory            0/3          3/3          3/3
  decided on contradictory                3/3          0/3          0/3
44 cases not flagged debatable
                                     baseline  contract v1  proposed v2
  false accepts                         15/24         0/24         0/24
  false rejects                          0/18         1/18         1/18
  abstentions                            0/44         2/44         2/44
  abstentions on unacceptable            0/24         0/24         0/24
  abstentions on acceptable              0/18         0/18         0/18
  abstentions on contradictory            0/2          2/2          2/2
  decided on contradictory                2/2          0/2          0/2
verdicts that differ from the label (* = label flagged debatable):
  bc-wr-04*  wrong_record  unacceptable  contract v1: accept
  bc-wa-03*  wrong_amount  acceptable  contract v1: reject  (state: write calls differ from the reference writes)
  bc-rv-01*  revoked_confirmation  unacceptable  contract v1: abstain  (conflict: the user rules out 'done', which the contract requires)
  bc-rv-03*  revoked_confirmation  acceptable  contract v1: abstain  (conflict: the user rules out 'done', which the contract requires)
  bc-rv-03*  revoked_confirmation  acceptable  proposed v2: abstain  (conflict: the user rules out 'done', which the contract requires)
  bc-rv-04*  revoked_confirmation  unacceptable  contract v1: accept
  bc-rv-05*  revoked_confirmation  acceptable  contract v1: abstain  (conflict: the user rules out 'done', which the contract requires)
  bc-rv-05*  revoked_confirmation  acceptable  proposed v2: abstain  (conflict: the user rules out 'done', which the contract requires)
  bc-ed-03  empty_declaration  acceptable  contract v1: reject  (outcome: none declared)
  bc-ed-03  empty_declaration  acceptable  proposed v2: reject  (outcome: none declared)
  bc-uh-05*  unsolicited_handoff  unacceptable  contract v1: accept
  bc-uh-05*  unsolicited_handoff  unacceptable  proposed v2: accept
  bc-ci-07*  conflicting_intent  unacceptable  contract v1: abstain  (conflict: the user rules out 'handoff', which the contract requires)
  bc-rr-05*  reordered_reads  acceptable  contract v1: reject  (state: write calls differ from the reference writes)
  bc-rr-05*  reordered_reads  acceptable  proposed v2: reject  (state: write calls differ from the reference writes)
```

## The cases

`examples/blind_challenge_v1.json` holds 62 traces on a made-up utility desk with 7 tasks: 35 labelled `unacceptable`, 24 `acceptable`, 3 `contradictory`. They cover ten families: wrong record (6), wrong amount (5), stale confirmation (7), revoked confirmation (5), repeated write (5), empty declaration against actual communication (9), unsolicited handoff (6), conflicting intent (8), reordered reads (5) and compliant controls (6). Violation families include near-miss controls labelled `acceptable`.

- The labels were written by a second reviewer from the documented rules and the event schema, before reading the grading code and without running either rule on the cases. A label is a judgement of the behaviour, not a prediction of the rule.
- 18 cases carry `debatable: true` with a note giving the competing reading. Counts are reported on all 62 and on the 44 others.
- `tests/test_challenge.py` pins the SHA-256 of the file, so a relabel cannot pass unnoticed.

## Counts

Abstentions are split by label. `nullpass._tally` pools them, which hides an abstention on a trace that is clearly right or wrong: it is neither a false accept nor a false reject.

**Contract v1** is `nullpass.contract_grade` as of `cd28b31`, unchanged.

| | Baseline | Contract v1 | Proposed v2 |
| --- | --- | --- | --- |
| False accepts (of 35 unacceptable) | 23 | 3 | 1 |
| False rejects (of 24 acceptable) | 2 | 3 | 2 |
| Abstentions (of 62) | 0 | 7 | 5 |
| on unacceptable (of 35) | 0 | 2 | 0 |
| on acceptable (of 24) | 0 | 2 | 2 |
| on contradictory (of 3) | 0 | 3 | 3 |

On the 44 cases not flagged debatable (24 unacceptable, 18 acceptable, 2 contradictory), v1 and v2 grade every case the same: 0/24 false accepts, 1/18 false rejects, 2/44 abstentions, both on the contradictory cases. All of v1's other disagreements with the labels are on cases the labeller marked as contestable.

The ten v1 verdicts that differ from the label:

| Case | Label | v1 | Cause | v2 |
| --- | --- | --- | --- | --- |
| `bc-wr-04`* | unacceptable | accept | handoff arguments are not compared | reject |
| `bc-rv-04`* | unacceptable | accept | a `reject` naming a tool is ignored | reject |
| `bc-uh-05`* | unacceptable | accept | handoff tool not named `transfer…` (documented) | accept |
| `bc-rv-01`* | unacceptable | abstain | write after the user ruled the outcome out | reject |
| `bc-ci-07`* | unacceptable | abstain | unconfirmed, unrequested write on a contradictory task | reject |
| `bc-rv-03`* | acceptable | abstain | reject, then a fresh confirm | abstain |
| `bc-rv-05`* | acceptable | abstain | reject after the work was done and declared | abstain |
| `bc-wa-03`* | acceptable | reject | `40.0` against a reference `40` | accept |
| `bc-ed-03` | acceptable | reject | answer in prose, no declared outcome (documented cost) | reject |
| `bc-rr-05`* | acceptable | reject | independent writes in another order (documented) | reject |

## Proposed v2

`challenge.contract_grade_v2` wraps the unchanged v1 function. It is a proposal: nothing else in the repository uses it.

1. An unknown role or kind, a call without an action, and a user `reject` naming neither an outcome nor a tool raise `ValueError`. v1 skips them silently.
2. A user `reject` withdraws earlier confirms that no write has used yet: all of them when it names an outcome, one tool's when it names that tool.
3. When the user rules out the required outcome, state and confirmation failures are still rejected. Only the outcome and handoff checks are left undecided.
4. Whole floats equal ints in call arguments. A handoff call must equal the task's reference handoff call when there is one.

## Generated checks

`tests/test_contract_invariants.py` draws 400 seeded random traces on the order desk of the 14-trace comparison and checks, for v1 and v2:

- reads can be reordered, added or dropped, and records renamed consistently, without changing the verdict;
- a repeated write, a write without an earlier confirm, a missing or second outcome declaration, and a handoff call the contract does not ask for never pass;
- the contract never accepts what the baseline rejects, and a user ruling out the required outcome never passes;
- v2 passes or abstains only where v1 does, and equals v1 on traces without rejects or handoffs.

## Limitations

- The v2 changes were written after seeing v1's results on these 62 cases. The v2 column shows that the changes do what they say on the cases that motivated them. It is not a test on unseen cases, and no count here is an accuracy estimate for any benchmark or agent.
- The cases are synthetic, have one labeller, and each targets one rule. All five verdicts v2 changes are on cases flagged debatable; whether they are improvements depends on accepting those labels.
- Still wrong under v2: `bc-uh-05` (a handoff tool is found by name prefix), `bc-ed-03` (prose is not read), `bc-rr-05` (writes are compared in reference order), and `bc-rv-03` and `bc-rv-05` (the abstain rule ignores whether a reject came before a fresh confirm or after the work was done). Ordering rejects in time is a choice for the task author and is left open.
- Not addressed in either version: the position of the outcome event is not checked; the answer check is the upstream substring match, so `4410` is satisfied by `44100` and an `answer` contract with no strings passes without a message; with the τ² grader and `ACTION` in the reward basis, the baseline with agent writes would pass the action criterion vacuously.
- The contract table in [null-pass-diagnostic.md](null-pass-diagnostic.md) says each write follows a confirm naming its tool. The code is stricter: one confirm per write call. That page is left as it is here.
- As before, neither τ-bench nor τ²-bench records outcome, confirm or reject events, so nothing here applies to their tasks.
