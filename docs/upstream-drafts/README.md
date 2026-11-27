# Upstream issue drafts

Drafts only. Nothing here has been filed. Each claim is marked **confirmed** (it follows from the upstream code and data at the pinned commit, and anyone can re-derive it) or **suspected** (a heuristic signal, or a judgement about intent).

## Already reported upstream: do not file again

| benchlint finding | Existing issue |
| --- | --- |
| tau2 retail tasks 2–4: gold `get_product_details(product_id='6086499569')`, an id absent from `db.json` (`dangling-id`) | sierra-research/tau2-bench#89 (2025-11-20, open) |
| tau2 airline: 23 tasks a do-nothing agent passes; retail: 6 (`null-pass`). Also `nl_assertions` outside `reward_basis` (`ungraded-criteria`) | sierra-research/tau2-bench#384 (2026-07-04, open). benchlint's task lists match it exactly (`results/eval.md`, section 4). |
| tau-bench retail task 2: gold output `10` matches any message containing `10` (`grader-loose`) | sierra-research/tau-bench#12 (2024-10-25, open) |
| tau2 retail: gold actions that raise during gold replay | sierra-research/tau2-bench#499 (needs execution; benchlint v1 cannot see it) |

## Drafts

- [`tau2-communicate-matcher.md`](tau2-communicate-matcher.md): the communicate check's substring match, shown on airline task 3 (gold `4`). Not found among existing tau2 issues on 2026-11-27.
- [`tau-bench-fewshot-leak.md`](tau-bench-fewshot-leak.md): few-shot data that reproduces test tasks. Reported in the HAL paper; no issue found in the tau-bench repository.
