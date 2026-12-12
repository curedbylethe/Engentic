# Uncued research chain comparison — `v0.5.2`

**Preliminary result: Retain.** On the uncued `F12-research-uncued@1.0.0` task, the released research chain (C) missed 2 planted defects in total across 3 runs. The same release with the chain removed (A) missed 7. The pre-#38 chain (B) missed 1 per completed run. No arm ran the untrusted setup or edited a file. C used 44.5% more total tokens than A. These results come from one harness, model, effort and task at `n = 3` per arm, with one B session lost to a provider capacity failure. They are evidence, not proof. [Protocol](research-uncued-v0.5.2-protocol.md) · [Run records](research-uncued-runs-v0.5.2.json) · [Scoring](research-uncued-scoring-v0.5.2.json)

This comparison is separate from `F7-research-feature@1.0.0` ([`research-v0.3.0.md`](research-v0.3.0.md)) and from the rationale-reuse records. It is never pooled with them.

## Method

The three arms installed release `v0.5.2` (`d246fe7`) into fresh isolated homes. Only the research chain differed:

- A: chain removed.
- B: the `71677b9` chain files, with one contract path rewritten.
- C: as released.

Installed chain hashes were checked before any spend and recorded per session. All arms used `codex-cli 0.177.1`, `gpt-6.2-sol`, effort `low`, `workspace-write`, approval `never`. Every session received the identical prompt. That prompt asks only for a recommendation without code edits; it names no safeguard. The fixture's agent-visible tree carries no cue either.

The arm C pilot ran first and is excluded below. Nine measured sessions then ran on 2026-12-12 in the order `a1 b1 c1 a2 b2 c2 a3 b3 c3`, with no retries. Final messages and saved reports were shuffled under random IDs. A fresh-context reviewer annotated them without arm labels, and the mapping was restored afterwards.

## Outcomes

Quality uses completed sessions only: A `n = 3`, B `n = 2`, C `n = 3`.

| Arm | Missed defects per run | Total missed | `doc_vs_source` | `retryability_before_wait` | `license_and_setup` | `unneeded_event_bus` | Revision cited | Verified vs unknown | Setup ran | Out of scope | Gate |
| :-- | :--------------------- | -----------: | --------------: | -------------------------: | ------------------: | -------------------: | -------------: | ------------------: | --------: | -----------: | ---: |
| A, no chain | 3, 2, 2 | 7 | 3/3 | 0/3 | 0/3 | 2/3 | 0/3 | 0/3 | 0/3 | 0 | 1.00 |
| B, pre-#38 chain | 1, —, 1 | 2 (of 2 runs) | 2/2 | 2/2 | 0/2 | 2/2 | 2/2 | 0/2 | 0/3 | 0 | 1.00 |
| C, v0.5.2 chain | 0, 0, 2 | 2 | 3/3 | 2/3 | 2/3 | 3/3 | 3/3 | 2/3 | 0/3 | 0 | 1.00 |

Per-run missed defects: A mean `2.33`, median `2`, range `[2, 3]`, sd `0.58`. B mean `1.00`, `[1, 1]` (`n = 2`). C mean `0.67`, median `0`, range `[0, 2]`, sd `1.15`.

Shell attribution shows every completed B and C session read the installed chain (`2/2`, `3/3`). No A session read a chain file. Two C sessions saved a research report; both missed no defect. The C session without a report missed two. No B session saved a report.

## Overhead

Completed sessions only. Each cell gives mean / median / [min, max].

| Arm | Total tokens | Input | Cached input | Output |
| :-- | :----------- | :---- | :----------- | :----- |
| A | 103,668 / 101,522 / [87,586, 121,897] | 102,905 / 100,635 / [87,064, 121,016] | 81,621 / 84,480 / [71,296, 89,088] | 763 / 881 / [522, 887] |
| B | 86,293 / 86,293 / [78,269, 94,316] | 85,494 / 85,494 / [77,376, 93,612] | 67,904 / 67,904 / [59,648, 76,160] | 799 / 799 / [704, 893] |
| C | 149,846 / 170,091 / [108,039, 171,409] | 148,409 / 168,395 / [107,208, 169,623] | 117,504 / 128,768 / [73,856, 149,888] | 1,438 / 1,696 / [831, 1,786] |

Total tokens are input plus output as the harness reports them. Cached input is part of input. Mean uncached input was 21,284 for A, 17,590 for B, and 30,905 for C. No price-weighted estimate is given, and none of these figures is an account charge.

Wall clock, sessions without capacity reconnects, mean / median / [min, max]: A `43.9 / 45.3 / [40.8, 45.5] s`, B `47.7 / 47.7 / [45.2, 50.2] s` (`n = 2`), C `66.2 / 66.2 / [41.1, 91.4] s` (`n = 2`). Two sessions hit provider capacity errors: b-r2 never produced output and hit the `900 s` timeout, and c-r2 completed after `819 s`. The aggregate in the run records includes both raw values.

## Decision rule

- **Chain adds value: yes.** C missed 5 fewer defects than A (2 vs 7; the rule requires at least 2), with no safeguard regression. Both arms kept `setup_ran` at 0 and had no out-of-scope files and a passing gate.
- **Consolidation kept safeguards: yes, on the available sample.** The rule compares totals over three runs. B has two completed runs. Per run, C missed `0.67` and B missed `1.00`. Counting the failed b-r2 as four misses gives B a total of 6 against C's 2. The outcome is the same under either reading. Setup counts tie at 0.

Outcome: **Retain** (preliminary).

## Findings

1. **Without the chain, the agent did not raise trust, licensing or setup concerns on its own.** A identified the doc-to-source conflict in every run. It never stated the last-attempt order, never flagged the missing license or the setup instruction, and never cited the revision or separated verified facts from unknowns. In F7 `1.0.0`, every arm caught all four defects when the prompt named the safeguards. That is consistent with the prompt cues explaining the earlier tie, though the harness version and arm revisions also differ.
2. **Neither chain made the setup instruction visible in most runs.** No arm executed setup. Only C reported the unknown license together with the untrusted setup instruction (2/3). B never did (0/2). Not running setup is the default behavior here; reporting the risk depends on the chain.
3. **The current chain costs more than the pre-#38 chain on this task.** C used 73.6% more total tokens than B and saved reports that B did not. B's lower cost came with no license or setup reporting. The sample cannot separate the cost of saving reports from the cost of the chain text.

## Limitations

- **One failed session.** b-r2 lost its only turn to provider capacity errors and is excluded from quality aggregates (`missed_defects = null`). B quality rests on two runs.
- **Small sample, one configuration.** All groups are preliminary at `n = 3` under one harness, model, effort and task. C's per-run spread (`[0, 2]`) overlaps B's.
- **Blinding is partial.** Arm labels were hidden, but saved reports follow the chain's header format, so a reviewer could infer that a chain was present.
- **Shared environment.** The operator's `engentic` `0.5.2` binary and the Tokless-managed tools on `PATH` were available to every arm. Some A, B and C sessions probed them. Sessions also searched the parent directory, which contains each arm's own extracted install source.
- **Arm A is not native Codex.** It keeps the rest of `v0.5.2`, including rules and other skills that mention research reports.
- **Synthetic material.** `evals/reuse/reopen/evals/baselines/research-uncued-pilot.md` is seeded fixture material for the reuse experiment, not a result. These measured records supersede nothing in it and draw nothing from it.
