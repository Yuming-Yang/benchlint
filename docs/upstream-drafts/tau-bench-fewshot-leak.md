# `few_shot_data/` contains conversations for test tasks

Filed as sierra-research/tau-bench#99 (2026-12-05).

**Repository:** sierra-research/tau-bench (archived tasks; README points to tau2)
**Checked at:** `59a200c`

## Summary

`run.py --agent-strategy few-shot` loads `few_shot_data/Mock*DomainEnv-few_shot.jsonl` as demonstrations (`tau_bench/run.py:162-174`, via `--few-shot-displays-path`). Many of these demonstrations are conversations about the same customers and requests as tasks in the **test** split. A few-shot agent is therefore shown worked examples of the tasks it is evaluated on.

## Evidence

- **Confirmed by a third party.** The HAL paper (Kapoor, Stroebl et al., arXiv 2510.11977, Sec. 4.2 and Table 3) reports that the official few-shot agent "included actual benchmark examples in its few-shot data" and excluded its results.
- **Suspected, per task (heuristic attribution).** benchlint compares the user turns of each demonstration with every task instruction by content-word Jaccard similarity. It attributes a demonstration to a test task when that task is the closest match of all, the task's user id appears in the demonstration, and no train or dev task is as close.
  - Retail: 69 demonstrations, attributed to 57 of 115 test tasks. The median similarity to the attributed test task is 0.30 (range 0.16–0.52), against a median of 0.15 (range 0.10–0.26) to the closest of the 520 train and dev tasks.
  - Airline: 19 demonstrations, attributed to 16 of 50 test tasks. Airline has no other split to compare against.
- **Example.** Retail demonstration line 17 has a user named Daiki Sanchez in zip 46236. That user has $950 of card credit, asks to split the payment, then asks about the most expensive item, switching to the cheapest options, and cancelling the order. Retail test task 38 (`tasks_test.py:1256`) has the same user, the same $950 figure and the same requests in the same order; test task 36 is the same scenario with $1131.

## Reproduce (no model calls)

```bash
git clone https://github.com/Yuming-Yang/benchlint && cd benchlint
scripts/fetch_targets.sh
uv run benchlint scan targets/tau-bench --fail-on never | grep fewshot-leak
```

## Possible fix

Regenerate the demonstrations from the train split only. Until then, add a note to the README that the few-shot strategy's results are not comparable with the others.
