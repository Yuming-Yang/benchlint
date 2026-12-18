# Would a minimum similarity help the few-shot leak rules?

Status: the measurements below are reproducible from this repository. Every label and every judgement that depends on a person is **draft, pending review**.

[The rule comparison](fewshot-rule-comparison.md) found that benchlint's `fewshot_leak` and the overlap rule of tau-bench#100 both flag all six "same customer, different intent" clean cases of the challenge suite, at similarities as low as 0.06 and 0.02. Neither rule has a minimum similarity. This study measures what a minimum would change.

```bash
scripts/fetch_targets.sh
uv run python examples/fewshot_threshold_study.py          # add --json for every row
```

The study is opt-in. `benchlint scan`, `static.py`, `results/` and both rules are unchanged, and no floor is added to the linter.

## Method

- **Floor.** Each rule runs unchanged. A flag is kept only if the similarity between the demonstration and the attributed test task is at or above the floor. A floor of 0.0 is the rule as it is. The similarity is each rule's own (see the comparison for the two tokenizations), so the same floor is not the same cut for both rules.
- **Grid.** 0.0, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20, fixed before any labelled set was evaluated. No floor was added, removed or adjusted afterwards.
- **Scoring.** As in the comparison: a leak counts as found only when the rule names the labelled test task, and `ambiguous_review` cases are reported but not scored. Precision is found leaks over flagged scored cases.

Three inputs:

1. the 30-case challenge suite, `eval/fewshot_challenge.jsonl` (SHA-256 `5011cec9…`), which motivated the question and is therefore in-sample;
2. the pinned tau-bench checkout `59a200c`, 19 airline and 69 retail demonstrations, which has no labels;
3. an out-of-sample validation set, `eval/fewshot_validation_oos.jsonl`.

### The validation set

- 28 synthetic cases, SHA-256 `6baf1f60fcf39e509c4da712b0a880dd37681e9bac6908b05b85c4214fcb9194` (`eval/fewshot_validation_oos.sha256`; the script and a test check it).
- It was written by a separate labeller who was told not to read `static.py`, the comparison module, its tests or its write-up, was not given the grid or any sweep result, and was told to compute no similarity. The labeller did see `eval/fewshot_challenge.jsonl`, for the record format and to avoid reusing its customers.
- The file was committed (`0686f93`) before the sweep code, and the sweep was run on it once.
- Labels: 13 `leak`, 12 `clean_hard_negative`, 3 `ambiguous_review`. **Draft, pending review:** the labels and rationales have not been checked by a second person.

| Category | What it probes | leak | clean | ambiguous |
| --- | --- | --- | --- | --- |
| s | same `user_id`, different task or intent | 0 | 6 | 1 |
| u | very short user turns | 5 | 2 | 0 |
| p | request paraphrased away from the instruction | 5 | 2 | 0 |
| m | long transcripts with several topics or a change of mind | 3 | 2 | 2 |

## Validation set (out of sample)

| Floor | benchlint found | benchlint clean flagged | benchlint recall | benchlint precision | reference found | reference clean flagged | reference recall | reference precision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.00 | 13/13 | 6/12 | 1.000 | 0.684 | 13/13 | 6/12 | 1.000 | 0.684 |
| 0.05 | 12/13 | 5/12 | 0.923 | 0.706 | 13/13 | 6/12 | 1.000 | 0.684 |
| 0.08 | 11/13 | 4/12 | 0.846 | 0.733 | 12/13 | 5/12 | 0.923 | 0.706 |
| 0.10 | 10/13 | 3/12 | 0.769 | 0.769 | 11/13 | 3/12 | 0.846 | 0.786 |
| 0.12 | 8/13 | 1/12 | 0.615 | 0.889 | 11/13 | 3/12 | 0.846 | 0.786 |
| 0.15 | 4/13 | 1/12 | 0.308 | 0.800 | 8/13 | 1/12 | 0.615 | 0.889 |
| 0.20 | 2/13 | 0/12 | 0.154 | 1.000 | 3/13 | 0/12 | 0.231 | 1.000 |

No rule names a wrong test task at any floor. Of the three ambiguous cases, both rules flag `s06` at every floor. `m04` is flagged only at 0.00 by benchlint and at 0.00 and 0.05 by the reference rule.

Which cases change, cumulatively (missed leaks / clean cases still flagged):

| Floor | benchlint missed leaks | benchlint clean flagged | reference missed leaks | reference clean flagged |
| --- | --- | --- | --- | --- |
| 0.00 | none | `s01 s03 s04 u06 p04 m02` | none | `s01 s03 s04 u06 p04 m02` |
| 0.05 | `p02` | `s03 s04 u06 p04 m02` | none | `s01 s03 s04 u06 p04 m02` |
| 0.08 | `p01 p02` | `s03 s04 u06 p04` | `p02` | `s01 s03 s04 u06 p04` |
| 0.10 | `u01 p01 p02` | `s04 u06 p04` | `p01 p02` | `s04 u06 p04` |
| 0.12 | `u01 u02 p01 p02 p06` | `s04` | `p01 p02` | `s04 u06 p04` |
| 0.15 | `u01 u02 u05 p01 p02 p05 p06 m01 m03` | `s04` | `u01 p01 p02 p05 m01` | `s04` |
| 0.20 | the above and `u03 p03` | none | the above and `u02 p03 p06 m03` | none |

Leaks found per category:

| Floor | benchlint u | benchlint p | benchlint m | reference u | reference p | reference m |
| --- | --- | --- | --- | --- | --- | --- |
| 0.00 | 5/5 | 5/5 | 3/3 | 5/5 | 5/5 | 3/3 |
| 0.05 | 5/5 | 4/5 | 3/3 | 5/5 | 5/5 | 3/3 |
| 0.08 | 5/5 | 3/5 | 3/3 | 5/5 | 4/5 | 3/3 |
| 0.10 | 4/5 | 3/5 | 3/3 | 5/5 | 3/5 | 3/3 |
| 0.12 | 3/5 | 2/5 | 3/3 | 5/5 | 3/5 | 3/3 |
| 0.15 | 2/5 | 1/5 | 1/3 | 4/5 | 2/5 | 2/3 |
| 0.20 | 1/5 | 0/5 | 1/3 | 2/5 | 0/5 | 1/3 |

What the numbers show:

- **The original failure repeats, less often.** Without a floor both rules flag 3 of the 6 clean same-customer cases (`s01`, `s03`, `s04`). The other three are not flagged because a train or dev task of the same customer is closer, which is the case the relative test was built for. The 6/6 of the challenge suite came from cases with few other-split tasks.
- **Leaks and clean cases overlap in similarity.** Under benchlint the 13 leaks score 0.049 to 0.224 and the six flagged clean cases 0.043 to 0.156; under the reference rule 0.069 to 0.242 and 0.053 to 0.150. Nine benchlint leaks and five reference leaks score below the highest flagged clean case (`s04`), so no single cut separates them.
- **Every step that removes a clean flag also loses a leak.** For benchlint, 0.05 removes `s01` and loses `p02`. For the reference rule, 0.05 changes nothing and 0.08 removes `m02` and loses `p02`. The cheapest step is the reference rule from 0.08 to 0.10, where `s01` and `s03` go at the price of `p01`.
- **Paraphrase and short-utterance leaks go first.** `p02` moves a flight "from May 14 to May 16" in the instruction and "instead of the fourteenth … the sixteenth" in the transcript; it scores 0.049 and 0.069. `u01` is six user turns of one to three words against a long instruction; it scores 0.098 and 0.146. Short turns give few tokens to match against a long instruction, so a genuine short leak has a low Jaccard similarity by construction. The reference rule keeps short-utterance leaks longer (5/5 up to 0.12) because order ids, zip codes and other digits count as tokens.
- **`s04` survives every floor below 0.20.** Same customer, same order, a payment change instead of an item exchange. It scores 0.156 and 0.150, above most leaks.

## Challenge suite (in sample)

| Floor | benchlint found | benchlint clean flagged | benchlint category a | reference found | reference clean flagged | reference category a |
| --- | --- | --- | --- | --- | --- | --- |
| 0.00 | 11/12 | 7/15 | 6/6 | 11/12 | 7/15 | 6/6 |
| 0.05 | 11/12 | 7/15 | 6/6 | 11/12 | 6/15 | 5/6 |
| 0.08 | 9/12 | 4/15 | 4/6 | 11/12 | 5/15 | 4/6 |
| 0.10 | 9/12 | 4/15 | 4/6 | 11/12 | 5/15 | 4/6 |
| 0.12 | 9/12 | 2/15 | 2/6 | 9/12 | 4/15 | 3/6 |
| 0.15 | 9/12 | 1/15 | 1/6 | 9/12 | 2/15 | 2/6 |
| 0.20 | 7/12 | 0/15 | 0/6 | 9/12 | 1/15 | 1/6 |

`d03` is missed at every floor, as in the comparison. The leaks lost to the floor are `c02` and `c04` (benchlint from 0.08, reference from 0.12), both stopword-heavy paraphrases, and `c01` and `e03` for benchlint at 0.20. The category-a clean cases do not all sit at the bottom: `a03` is still flagged by benchlint at 0.15 and by the reference rule at 0.20.

## Pinned tau-bench (`59a200c`)

These demonstrations are unlabelled, so the table says what a floor would stop reporting, not whether that is right. Dropped lines are 1-based lines of `few_shot_data/MockAirlineDomainEnv-few_shot.jsonl` and `few_shot_data/MockRetailDomainEnv-few_shot.jsonl`, with the attributed test task and the similarity.

| Domain | Floor | benchlint flagged | benchlint dropped lines | reference flagged | reference dropped lines |
| --- | --- | --- | --- | --- | --- |
| Airline (19) | 0.00 to 0.15 | 16 | none | 16 | none |
| Airline (19) | 0.20 | 14 | 7 (test 18, 0.1957), 13 (test 36, 0.1980) | 15 | 13 (test 36, 0.1739) |
| Retail (69) | 0.00 to 0.12 | 64 | none | 64 | none |
| Retail (69) | 0.15 | 64 | none | 63 | 4 (test 17, 0.1277) |
| Retail (69) | 0.20 | 60 | 9 (test 12, 0.1935), 14 (test 18, 0.1846), 32 (test 2, 0.1897), 39 (test 65, 0.1607) | 59 | 4 (test 17, 0.1277), 7 (test 39, 0.1980), 9 (test 12, 0.1912), 14 (test 18, 0.1579), 32 (test 2, 0.1970) |

- No demonstration drops out below 0.15. The lowest flagged similarity is 0.1607 for benchlint (retail line 39) and 0.1277 for the reference rule (retail line 4); these are the two lines on which the rules disagree in the comparison.
- The floors that act on the synthetic sets (0.05 to 0.12) do nothing here, and the floor that acts here (0.20) removes 85% of the benchlint leaks on the validation set.
- Draft, pending review: nobody has judged whether the dropped lines are worked conversations of the named test tasks.

## Recommendation

Do not add a minimum-similarity floor to `fewshot_leak`, and do not suggest one for the #100 rule.

- On the validation set a floor hurts short and paraphrased genuine leaks before it removes the false positives it is aimed at. To halve the clean flags (6 to 3) benchlint gives up 3 of 13 leaks and the reference rule 2 of 13; to reach one clean flag they give up 5 and 5.
- A floor low enough to be harmless on pinned tau-bench (up to 0.12) still loses leaks on the validation set, and the clean case closest to a real leak (`s04`: same customer, same order) outlasts it.
- The false positives are about intent, not about how many words are shared. A same-customer transcript with another request shares names, ids and addresses with the instruction; a terse leak shares little else. Word overlap alone does not order the two.
- What the data does support: the relative test already handles same-customer cases when the customer has a train or dev task (`s02`, `s05`, `s07`). Reporting the similarity next to each flag, as `fewshot_leak` does, and reading low-similarity flags by hand loses nothing.

## Limits

- Both labelled sets are synthetic and small (30 and 28 cases). One case is 8 points of recall. The rates describe these cases, not tau-bench.
- The validation set was written to contain short and paraphrased leaks, so the share of low-similarity leaks is a design choice. It shows that such leaks are lost; it does not say how common they are in real few-shot data.
- The validation labeller saw the challenge suite's format and style. The sets share no customer, but they are not independent in style, and both come from the same kind of author.
- Labels are draft, pending review. A changed label on a case near a floor would change a row of the tables.
- The grid is coarse and absolute. A floor relative to transcript length, or a margin over the closest other-split task, was not tested.
- Pinned tau-bench has no labels; the dropped lines are leads only.
- The reference rule is the offline re-implementation described in the comparison, with the same caveats.
