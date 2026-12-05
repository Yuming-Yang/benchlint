# Draft (not filed): communicate check accepts any message containing the gold string (airline task 3)

Not filed: sierra-research/tau2-bench#224 already names task 3 and the substring `4`, and #50 quotes the matching code.

**Repository:** sierra-research/tau2-bench
**Checked at:** `768f3d8` (2026-11-27), also v0.2.0 and v1.0.0

## Summary

`CommunicateEvaluator` passes a `communicate_info` entry when `info_str.lower()` is a substring of any assistant message with commas removed (`src/tau2/evaluator/evaluator_communicate.py:173` at `768f3d8`; the line carries a `TODO: This could be improved!`). For short numeric answers this accepts unrelated numbers.

## Evidence

- **Confirmed.** Airline task 3 has `communicate_info: ["4"]` and `reward_basis: ["DB", "COMMUNICATE"]`, and its gold actions are read-only. Any assistant message containing the digit 4 therefore satisfies the communicate check. Examples are "14", "May 24" and "4OG6T3".
  - Of the 3,261 distinct numbers in the airline `db.json`, 1,019 contain the character "4".
  - An agent that says 50 numbers drawn at random from the database passes the task in 20 of 20 seeds.
- **Confirmed.** Commas are removed from the message but not from `info_str`. A `communicate_info` value containing a comma (for example `"1,093.34"`) could never match. No current task has one, so this has no effect today.
- **Suspected (judgement).** Whether task 3 is meant to be satisfied by a message that merely contains the digit is a question for the maintainers. The same mechanism was reported for tau-bench retail task 2 in sierra-research/tau-bench#12.

## Reproduce (no model calls)

```bash
git clone https://github.com/Yuming-Yang/benchlint && cd benchlint
scripts/fetch_targets.sh
uv run benchlint scan targets/tau2-head --domain airline --fail-on never | grep "task 3"
```

## Possible fix

Match numbers as whole tokens (`\b4\b`) after normalising both sides (strip commas and currency symbols from both). Alternatively, give task 3 a more specific `communicate_info`, such as "4 suitcases" or the full allowance sentence.
