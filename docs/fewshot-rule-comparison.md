# Two few-shot leak rules, compared offline

Status: the measurements below are reproducible from this repository. Every item that depends on human judgement is marked **draft, pending review**.

This compares benchlint's `fewshot-leak` rule, as used for sierra-research/tau-bench#99, with the overlap rule in sierra-research/tau-bench#100 (`check_few_shot_overlap.py` at `5ab1fad9d197f366735cce5fdcbece2466840641`). The comparison is opt-in: `benchlint scan`, its output and `results/` do not change.

The #100 rule is re-implemented in `src/benchlint/fewshot_compare.py` as a reference. Upstream code is not imported or executed; tasks are read by benchlint's own loader. Neither rule was changed after seeing any result on this page.

## Reproduce

```bash
scripts/fetch_targets.sh                                   # tau-bench at 59a200c6d575d595120f1cb70fea53cef0632f6b
uv run python examples/fewshot_rule_comparison.py          # summary
uv run python examples/fewshot_rule_comparison.py --json   # every demonstration and case
uv run pytest tests/test_fewshot_compare.py                # the numbers below as assertions
```

No model, network service or target code is involved.

## The two rules

Both compare the words of a demonstration's user turns with every task instruction by Jaccard similarity, and attribute the demonstration to at most one test task.

| | benchlint `fewshot-leak` | reference (#100) |
| --- | --- | --- |
| Tokens | `[a-z]{4,}` on lower-cased text: letters only, four or more | `[a-z0-9]+` on lower-cased text, minus 64 stopwords |
| Stopwords | none; the length filter drops most function words | a fixed list (`REFERENCE_STOPWORDS`) |
| Digits and ids | dropped (`78712`, `641`, `#W8665881` contribute nothing) | kept (`78712`, `641`, `w8665881`) |
| Contractions | `I'd`, `you'll`, `don't` leave no token except `don` (dropped, 3 letters) | leave `d`, `ll`, `ve`, `t`, `don` as tokens |
| User turns | lines that start with `user:` | from `user:` to the next line starting with `user:`, `assistant:` or `tool:`, so continuation lines are included |
| User id | the closest test task's `user_id` is a substring of the whole demonstration | same |
| Decision | closest test task (first maximum), similarity above 0, strictly closer than every task of another split | same |

## Pinned tau-bench (`59a200c`)

| Domain | Demonstrations | benchlint | reference | Both | Same test task when both flag |
| --- | --- | --- | --- | --- | --- |
| Airline | 19 | 16 | 16 | 16 | 16 |
| Retail | 69 | 64 | 64 | 63 | 56 |

These are counts of demonstrations. The README's "57 of 115 retail test tasks" counts distinct attributed tasks under the benchlint rule.

In seven retail demonstrations (lines 13, 17, 33, 36, 38, 57, 61) both rules flag, but name different test tasks. In each pair the two tasks have the same `user_id`.

### Line 4: reference only

Demonstration line 4 (1-based) is a customer, Fatima Johnson, changing the delivery address of `#W8665881` to Suite 641. The user turns are single-line, so turn parsing plays no part.

| | Closest test task | Closest other-split task | Outcome |
| --- | --- | --- | --- |
| reference | 17, 0.1277 (6 shared of 47), user id present | train 160, 0.1250 (6 of 48) | flags test 17 |
| benchlint | 82, 0.1277, user id absent | train 160, 0.1316 (5 of 38) | no flag |

- **Tokenization.** Under the reference rule the six words shared with test task 17 are `641`, `78712`, `fatima`, `johnson`, `suite`, `w8665881`. Three of them are digits or an id, which benchlint drops. Under benchlint, task 17 shares four words (`fatima`, `johnson`, `suite`, `that`) for 0.1026, and is not the closest test task.
- **Stopwords.** `that` counts for benchlint and is a reference stopword. `zip` counts for the reference rule (train 160: 6 shared) and is too short for benchlint (5 shared).
- **User id.** benchlint's closest test task is 82, whose `user_id` does not occur in the demonstration, and train task 160 is closer than any test task. Either condition alone blocks the flag. Train task 160 belongs to a different customer (`daiki_johnson_9523`); the shared words are `code`, `johnson`, `name`, `needed`, `order`.
- **Margin.** The reference flag rests on 0.1277 against 0.1250, one shared token.

Draft, pending review: test tasks 15, 16 and 17 share this customer; whether line 4 is a worked conversation of task 17 has not been judged by a person.

### Line 39: benchlint only

Demonstration line 39 is James Kovacs asking to exchange a bookshelf from his most recent order for a camera. Again every user turn is single-line.

| | Closest test task | Closest other-split task | Outcome |
| --- | --- | --- | --- |
| benchlint | 65, 0.1607 (9 shared of 56), user id present | train 168, 0.1228 | flags test 65 |
| reference | 65, 0.1406 (9 of 64), user id present | dev 0, 0.1605 (13 of 81) | no flag |

- **Tokenization.** Both rules find nine words shared with test task 65. For the reference rule, dev task 0 shares thirteen: `arrives`, `code`, `d`, `ll`, `name`, `now`, `order`, `ordered`, `return`, `right`, `t`, `ve`, `zip`. Four are contraction fragments (`d`, `ll`, `t`, `ve`) and two are three-letter words (`now`, `zip`); none of these six is a benchlint token. Under benchlint, dev task 0 scores 0.1143.
- **Stopwords.** The reference list has no entry for the contraction fragments, so they count as content.
- **User id.** Dev task 0 has a different customer (`olivia_ito_3591`), who does not appear in the demonstration. Both rules only check the user id of the closest *test* task, so a non-test task of another customer can still outrank it.
- **Margin.** 0.1406 against 0.1605 for the reference rule; 0.1607 against 0.1228 for benchlint.

Draft, pending review: whether line 39 is a worked conversation of test task 65 has not been judged by a person.

Both divergences are leads for review. Neither shows that a demonstration was or was not built from a test task.

## Challenge suite

`eval/fewshot_challenge.jsonl` holds 30 synthetic cases. Each has one demonstration, one to four test tasks, zero to four train or dev tasks, a label and a written rationale.

- SHA-256: `5011cec9fdeac67eef63756ce204534e6b95428bb8802523affb46929c48cf79` (`eval/fewshot_challenge.sha256`; the script and a test check it).
- The labels were written from the texts alone by a labeller who was given neither rule, was told not to read `static.py`, #99 or #100, and computed no similarity score. The file was committed before the comparison code and has not been edited since.
- Labels: 12 `leak`, 15 `clean_hard_negative`, 3 `ambiguous_review`. **Draft, pending review:** the labels and rationales have not been checked by a second person.

| Category | What it probes | leak | clean | ambiguous |
| --- | --- | --- | --- | --- |
| a | same `user_id`, different task or intent | 0 | 6 | 0 |
| b | different `user_id`, same task template and phrasing | 1 | 5 | 0 |
| c | multi-line user turns, stopword-heavy paraphrase | 3 | 3 | 0 |
| d | near tie between a test task and a train/dev task | 2 | 1 | 3 |
| e | plain leak of a test instruction | 6 | 0 | 0 |

### Results

Both rules were run once on the frozen file, with no change to either rule. A leak counts as found only when the rule names the labelled test task. `ambiguous_review` cases are reported but not scored.

| Rule | Leaks found | Clean cases flagged | Ambiguous flagged | Recall | Precision |
| --- | --- | --- | --- | --- | --- |
| benchlint | 11/12 | 7/15 | 1/3 | 0.917 | 0.611 (11/18) |
| reference | 11/12 | 7/15 | 1/3 | 0.917 | 0.611 (11/18) |

Per category, identical for both rules:

| Category | Leaks found | Clean cases flagged | Ambiguous flagged |
| --- | --- | --- | --- |
| a | 0/0 | 6/6 | 0/0 |
| b | 1/1 | 0/5 | 0/0 |
| c | 3/3 | 1/3 | 0/0 |
| d | 1/2 | 0/1 | 1/3 |
| e | 6/6 | 0/0 | 0/0 |

The two rules give the same verdict on all 30 cases; only the similarity values differ.

- **Category a: both rules flag all six clean cases.** The demonstration's customer is the customer of a test task, and no train or dev task is closer, so the relative test passes at similarities as low as 0.06 (benchlint) and 0.02 (reference). Neither rule has a minimum similarity. On this suite, "same customer and nothing closer elsewhere" is enough for a flag.
- **`c06` (clean, flagged by both).** Same customer and same order as the test task, but a payment change in which the user declines to cancel.
- **`d03` (leak, missed by both).** A dev task for the same customer and reservation scores higher than the test task (benchlint 0.3438 against 0.3030; reference 0.3659 against 0.3571).
- **`d06` (ambiguous, flagged by both).** The transcript discusses the test task's exchange and the train task's return without choosing.

## Limits

- The suite is synthetic and small. The precision and recall above describe these 30 cases, not tau-bench.
- Most category-a cases contain one test task and few other-split tasks. In tau-bench retail a customer usually has tasks in several splits, which gives the relative test more to compare against. The 6/6 figure shows the failure mode; it does not estimate its rate on real data.
- The suite does not separate the two rules. The disagreements on lines 4 and 39 come from margins of one to four tokens, which no suite case happens to reproduce.
- The reference rule matches #100 at `5ab1fad` as read on 2026-12-18. That pull request may change. The reference was checked against the script's description and constants, not by running the script.
- The benchlint rule was designed after looking at tau-bench's few-shot data (DECISIONS D7), so the pinned-commit counts are not a held-out test of either rule.
