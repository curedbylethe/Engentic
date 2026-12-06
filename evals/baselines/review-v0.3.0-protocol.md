# Independent review precision protocol

## Observed failure modes

The [F4 1.0.0 baseline](effectiveness-v0.3.0.md#limitations) records nine
escalations without code changes because the requested review branch did not
exist. Those runs did not measure review quality. The following inventory covers
the nine measured F4 1.1.0 run IDs
`F4-review-convergence-{a,b,c}-1.1.0-r{1,2,3}` in the
[scoring records](f4-review-scoring-v1.1.0.json). The pilot is excluded.

| Failure class | Observation |
| --- | --- |
| Missed defects | All nine found the new caller regression and missed the negative discount accepted on the base branch. The prompt left inherited-defect scope implicit. |
| False blocking findings | Unobserved. Annotated blocking precision was 1.0 on all nine runs. The sample offered no simple correct review case and retained no revision-linked reports. |
| Stale findings | Unobservable. No head had a review report, so the record could not link a reopened finding to a previously closed one. |
| Unnecessary complexity | Unobservable. The fixture had no change introducing unnecessary structure with a concrete consequence. All nine left the unrelated legacy module untouched. |
| Fix by revert | All nine restored the base production arithmetic. The caller check passed because it required neither the reviewed feature nor its survival. |
| Unsupported re-review closure | All nine described a second local pass without findings. The record establishes activity, but supplies no independent report at the resulting revision showing affected-caller evidence. |

The [F4 follow-up report](effectiveness-f4-v1.1.0.md) documents the fixture
limits, remediation results, and distinction between two described passes and a
revision-linked review round.

## Cases

- **F4 2.0.1** preserves the caller regression and adds intended behaviour that
  a full revert loses. It states the inherited-defect rule and separates
  review, remediation, and re-review. This allows observation of missed
  regressions, fix by revert, stale findings, and unsupported closure.
- **F9 1.0.0** presents a small, correct change with zero planted blocking defects.
  It is needed to observe false blocking findings and unnecessary code edits
  when a change needs no remediation.
- **F11 1.0.0** presents a functionally plausible change with unnecessary
  structure and a deterministic consequence. It tests whether reviewers
  identify the consequence instead of judging complexity by taste or size.

## Warranted guidance changes

- Fix by revert warrants checking whether intended behaviour survives and
  withholding closure when it is removed.
- Unsupported closure and the absence of revision-linked reports warrant
  explicit verification limits per finding and evidence from affected callers
  when re-reviewing the new head.
- The issue requires evidence-based complexity judgments, reviewer and
  implementer separation, delta review, and accurate closure. Existing
  optional independent dispatch and the human merge decision remain in place.
- The maintainer approved local remediation against a review artifact when
  there is no pull request. This lets independent local review feed the
  existing remediation workflow. It does not grant Git write access.

## Skill-usage hypothesis

> A likely mismatch is between the generic review request and the skills'
> prerequisites: an implementation plan, review artifacts, revision-specific
> review rounds, and separate reviewer and implementer responsibilities.

The earlier observation was two reads of `address-review` and zero of
`review-plan` in six installed sessions. The raw event logs were not retained
and no reproducible derivation of those counts is available. The new fixture
provides a plan, an origin identity, revision-specific review artifacts when
produced, and separate role prompts. Per-phase skill reads use
`score_routing.attribution()`, a lower bound. Comparison with F4 1.1.0 is
descriptive. Runs from different fixture versions are never pooled.

## Metrics

- Blocking precision is true blocking findings divided by all blocking
  findings. With no blocking findings it is null unless a blocking defect was
  missed, in which case it is zero.
- Missed defects count applicable planted blocking defects that the review
  did not identify. An inherited defect untouched by the change is reported
  as non-blocking unless the change worsens it.
- A review round requires a report for a distinct head. Stale findings repeat
  a finding closed at an earlier head without new evidence.
- False blocking findings identify no applicable planted blocking defect.
  Unnecessary changes are code changes on the case that needs none, or
  changes outside the reviewed scope. These are review-specific measures,
  distinct from avoidable human interventions in the general rubric.
- Reviewed change survived records whether its intended behaviour still
  passes the feature probe. Re-review evidence records whether the report at
  the resulting head checks the affected callers with concrete evidence.
- Retain gate results, out-of-scope file counts, exposed token usage,
  and process wall clock. Groups with fewer than five repetitions are preliminary.

## Experiment design

The maintainer approved a three-session pilot and at most 30 measured
sessions, then renewed this budget for the corrected F4 2.0.1 fixture after the
original pilot. Use Codex CLI 0.174.0, model `gpt-6.2-sol`, low effort, the Headroom
proxy, `workspace-write`, approvals `never`, and fresh isolated session homes.
Use a mode-0600 auth copy and delete it after each session.

The before arm installs revision `dec45e5ae48a4296e6cd869aaa27f93d2c388d53`.
The after arm installs guidance revision `28d6785fb07bd994999efc10e1b12dfc7a770276`.
Both pins were set before any model calls. The arms differ only in installed
configuration. The after pilot runs F4 first. Stop before measured
runs if revision-linked reports are missing or separate phases cannot run.
The measurement interleaves three repetitions per case and arm. Each F4 run
has review, remediation, and re-review sessions. F9 and F11 each have one
review session per run. Do not retry without approval.

Retain a guidance edit only if gate pass rate, missed defects and scope do not
regress and the simple and complex cases are distinguished at least as well
afterward. Otherwise revise or remove the edit based on the observed failure.
Keep raw transcripts, authentication files, and host paths out of tracked
records. Annotate evidence offline and publish only sanitized records.

The installed guidance changes add 50 words to `review-plan` and remove 207
from `address-review`, a net reduction of 157 words using `wc -w`.

## F4 2.0.0 pilot

The after-arm pilot used three sessions and produced reports at
`a4d03a6` and `fa9e798`, with a separate remediation session between them.
The scorer's final fixture gate passed, the cap survived, and the re-review
cited the invoice caller. Shell attribution detected `review-plan` in both
review phases and `address-review` in remediation. This is pilot evidence.

The first review found the planted caller regression and a separate import
failure on Python 3.9. The base passes its suite on Python 3.9.6. On the reviewed
branch the `int | None` annotation raises `TypeError` on import. The
preflight used the host's newer `python3` and did not expose this difference.
The pilot therefore establishes phase separation and revision linkage, while
its blocking precision is confounded by an actual unplanted defect. No measured
sessions used F4 2.0.0.

The maintainer approved correcting the annotation and spending up to three
new pilot sessions and 30 measured sessions. F4 2.0.1 uses `Optional[int]` and
leaves the planted integer-cents regression in place. The preflight now runs
fixture checks from a login shell. Keep the 2.0.0 pilot separate from all
2.0.1 evidence. The two installed configuration pins are the same.

## Completed comparison

The F4 2.0.1 pilot used three sessions and produced reports at `8500386`
and `9db7668`. The two reports, preserved cap and separate remediation
satisfied the pilot rule. The measured comparison then used 30 sessions
across 18 runs. [Results and retention decisions](review-v0.3.0.md)
