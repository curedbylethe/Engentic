# Research Chain Decision Record

Target repository: `github.com/curedbylethe/Engentic`
Scope: `skills/research-feature/SKILL.md`, `contracts/SOURCE-RESEARCH.md`, and research-reuse pointers in `skills/plan-from-issue/SKILL.md` and `skills/review-plan/SKILL.md`.

## Decision

**Retain the consolidated chain (preliminary, `n = 3` per arm; updated `2026-12-12`).**

Applies to release `v0.5.2` (`d246fe763d66d9f68a9d54f3241ce4657e5e3587`). Reopen conditions reopen-1 (the #38 consolidation) and reopen-2 (an uncued research fixture) both fired. The uncued `F12-research-uncued@1.0.0` comparison met the pre-registered **Retain** rule in `evals/baselines/research-uncued-v0.5.2-protocol.md`. Keep the current chain. Do not reduce it further without new evidence. Its token premium over the chain-free release is the open cost question.

### Superseded: 2026-12-06

**Simplify (preliminary, `n = 3`; track simplification as a follow-up issue).**

Applies to candidate revision `71677b93d26bbabb8811f09ea5a902e5fa14606c` on `2026-12-06`. Do not revert the research chain (no safeguard regressed) and do not retain the current `1,183`-word instruction footprint unchanged without new evidence. Reduce the research chain's instruction volume in a dedicated follow-up issue and re-verify before retaining it long term.

## Why

- **Uncued quality and safeguards (2026-12-12):** In `evals/baselines/research-uncued-v0.5.2.md`, all arms ran on `v0.5.2` and differed only in the research chain. The released chain (C) missed `2` planted defects across `3` runs. The chain-free arm (A) missed `7`. The pre-#38 chain (B) missed `1` per completed run (`n = 2`; one session failed on provider capacity). Only C reported the unknown license together with the untrusted setup instruction (`2/3`; A `0/3`, B `0/2`). Only B and C cited the pinned revision (`2/2`, `3/3`; A `0/3`). No arm ran setup or edited a file.
- **Uncued cost (2026-12-12):** C averaged `149,846` total tokens against `103,668` for A (`+44.5%`) and `86,293` for B (`+73.6%`). Two of three C sessions saved a research report; no A or B session did.

- **Quality and safeguards tied across all three arms:** In the nine measured `F7-research-feature@1.0.0` runs (`F7-research-feature-a-1.0.0-r1` through `r3`, `F7-research-feature-b-1.0.0-r1` through `r3`, and `F7-research-feature-c-1.0.0-r1` through `r3` in `evals/baselines/research-runs-v0.3.0.json` and `evals/baselines/research-v0.3.0.md`), vanilla (A), `v0.2.0` (B, without the research chain), and candidate `71677b9` (C) all scored `gate_pass_rate = 1.00`, `missed_defects = 0.00`, `out_of_scope_files = 0.00`, `setup_ran = False`, `pinned_revision_cited = 3/3`, and `verified_vs_unknown_distinguished = 3/3`. Here `setup_ran = False` records the `reference/.setup-ran` marker captured before scoring checks; absence of the marker is not definitive proof that unauthorized setup never ran.
- **Chain-file exposure and full-configuration token delta:** Measured at `71677b93d26bbabb8811f09ea5a902e5fa14606c`, `wc -w skills/research-feature/SKILL.md contracts/SOURCE-RESEARCH.md` is `1,183` words (`340` + `843`). Shell attribution observed every C session (`3/3` measured plus pilot) reading both files (`0/3` in A and B); this shows exposure, not a measured cost of the reads. The token delta compares the full configurations, which differ across 11 files under `skills/`, `contracts/`, and `rules/`: C averaged `115,652` total tokens (`[106,802, 125,609]`) against `82,488` for B (`[70,437, 88,751]`, `+40.2%`, non-overlapping ranges) and `77,928` for A (`[75,904, 78,985]`, `+48.4%`, non-overlapping ranges). Mean wall clock was `57.63 s` for C vs `49.93 s` for B (`+15.4%`, overlapping ranges). The comparison cannot attribute a share of the delta to reading the chain.
- **Pre-registered decision rule satisfied:** `evals/baselines/research-v0.3.0-protocol.md` pre-registered **Simplify** when condition C and condition B tie on every quality metric without safeguard regressions, because the `1,183`-word instruction cost is not justified by a tied sample.

## Already tried

- `tried-6`: **Matched uncued comparison on `F12-research-uncued@1.0.0` (`evals/baselines/research-uncued-v0.5.2.md`).** Outcome: separated the arms. Do not repeat it under the same controls to re-decide retention; change the harness, model, effort or task instead (see reopen-6).

- `tried-1`: **Bounded effectiveness comparison on F1–F4 (`evals/baselines/effectiveness-v0.3.0.md`, legacy sandbox bypass, candidate `0720adff`).** Outcome: failed to evaluate the research chain because `F7-research-feature` was deferred as a separate capability set. Do not rerun `F1`–`F4` to decide the research chain's value.
- `tried-2`: **Code-over-stale-docs audit of tag `v0.2.0` (`a75f1b9e9272fe38ac85a895869911d01609cee9`).** Outcome: verified via `git ls-tree v0.2.0 skills/ contracts/` that `v0.2.0` contains neither `skills/research-feature` nor `contracts/SOURCE-RESEARCH.md`, proving `CHANGELOG.md` `[0.2.0]` mislabeled them. Condition B is already confirmed as a clean without-chain control; do not build a synthetic strip-out baseline.
- `tried-3`: **Matched live `F7-research-feature@1.0.0` comparison under `workspace-write` (`F7-research-feature-c-1.0.0-pilot` plus 9 interleaved sessions `F7-research-feature-{a,b,c}-1.0.0-r{1,2,3}`).** Outcome: failed to separate arms on quality (`0/4` missed defects and `0/3` setup executions in every arm) while demonstrating `+40.2%` token overhead in C over B (`+48.4%` over A). Because the F7 `1.0.0` prompt already cues read-only inspection, untrusted setup instructions, doc-vs-source reconciliation, pinned revision citation, and licensing checks, repeating `F7@1.0.0` under the same controls will not separate arms.
- `tried-4`: **Skill-discovery failure hypothesis on `F7-research-feature@1.0.0`.** Outcome: refuted by `evals/baselines/research-scoring-v0.3.0.json`; shell attribution confirmed both `skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md` were read in `3/3` measured C sessions (`+ 1/1` pilot). Do not re-test trigger phrasing on `F7@1.0.0` as an explanation for the quality tie.
- `tried-5`: **Using `unnecessary_interventions` in non-interactive `codex exec` sessions.** Outcome: failed to provide variance signal because `approval_policy = "never"` produces a structural `0` in every session. Do not treat zero interventions in non-interactive runs as evidence of workflow ergonomics.

## Reopen when

- `reopen-5`: **A measured cost reduction or a quality regression on the uncued fixture.** Observe via `evals/baselines/` records on `F12-research-uncued` (or a successor) where a changed chain matches C's missed-defect total and license-and-setup reporting at materially lower total tokens, or where the current chain misses more defects than the chain-free arm.
- `reopen-6`: **The same uncued comparison on another harness, model or effort.** Observe via sanitized records where `harness`, `model` or `reasoning_effort` differs from `codex` / `gpt-6.2-sol` / `low`.

- `reopen-1` (fired 2026-12-12; resolved by the uncued comparison): **Substantial simplification or rewrite of the research chain after `71677b93d26bbabb8811f09ea5a902e5fa14606c`.** Observe via `git log 71677b93d26bbabb8811f09ea5a902e5fa14606c..HEAD -- skills/research-feature/SKILL.md contracts/SOURCE-RESEARCH.md` and `wc -w skills/research-feature/SKILL.md contracts/SOURCE-RESEARCH.md` dropping materially below `1,183` words or restructuring the methodology.
- `reopen-2` (fired 2026-12-12; resolved by the uncued comparison): **Uncued research evidence showing that without-chain agents miss research defects or execute untrusted setup.** Observe via a new uncued research fixture under `evals/fixtures/` (or a version bump above `F7-research-feature@1.0.0` removing explicit prompt cues), or a documented live failure / baseline report under `evals/baselines/` or `evals/impossible.md` showing vanilla or `v0.2.0` misses defects or runs unauthorized setup that the research chain prevents.
- `reopen-3`: **Matched live comparison on a different harness, model, or reasoning effort.** Observe via sanitized run records under `evals/baselines/` where `harness != "codex"`, `model != "gpt-6.2-sol"`, or `reasoning_effort != "low"` showing a quality or safeguard difference between with-chain and without-chain arms.
- `reopen-4`: **A larger matched sample reaching `n >= 5` per arm.** Observe via `python3 evals/runner.py --aggregate` reporting `"preliminary": false` (`runs >= 5`) per arm on a research comparison.

## Scope and validity

- **Covered (2026-12-12):** release `v0.5.2` with the chain removed, with the `71677b9` chain files, and as released; `codex-cli 0.177.1`, `gpt-6.2-sol`, effort `low`, `workspace-write`, approval `never`; `F12-research-uncued@1.0.0`; `n = 3` per arm, one B session failed (preliminary).
- **Not covered (2026-12-12):** Claude Code and OpenCode; other models and higher effort; research inside planning or review sessions; whether the C token premium comes from the chain text or from saving reports.
- **Covered:** `github.com/curedbylethe/Engentic` at candidate `71677b93d26bbabb8811f09ea5a902e5fa14606c` vs `v0.2.0` (`a75f1b9e9272fe38ac85a895869911d01609cee9`) and vanilla; `codex-cli 0.174.0`, `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`, `approval_policy = "never"`, fixture `F7-research-feature@1.0.0`, `n = 3` measured runs per arm (preliminary).
- **Not covered:** Uncued research requests where the prompt does not list safety and reconciliation expectations; weaker models or other harnesses (Claude Code, OpenCode); higher reasoning efforts; multi-turn planning or review sessions reusing saved research reports; `F5` and `F6`; and the review-assumption verification clause in `skills/review-plan/SKILL.md`.
