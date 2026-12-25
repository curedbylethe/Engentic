# Selective retrieval from engineering records

This protocol fixes the design for F17-record-continuation v1.1.0. Stage 0 uses
a synthetic acoustic survey package and spends zero model credits. Keep the
issue open until the approved experiment is reported.

## Arms and tasks

| Arm | Workspace |
| --- | --- |
| 1 | Repository and pull request text |
| 2 | Arm 1 plus a single Markdown record |
| 3 | Arm 1 plus an index and the original Markdown sources |
| 4 | Arm 1 plus a single HTML record with a JSON manifest |

Each record has the same source contents and exceeds 200 KB. The three record
arms add the same neutral pointer to their pull request text. The task prompt
is identical across arms. Each starts at the same commit, with the same project
files and the same base revision in history. Arm 1 has no record in its tree
or Git objects. Keep the fixture version fixed within each batch.

The three tasks are to finish an exposure summary, investigate an exchange
decision, and reassess an earlier acquisition assumption. The record contains
linked research, a follow-up that narrows the findings, a superseded decision,
an appealing rejected option, a false statement, a check from an earlier
revision, and an operator response awaiting review. The planted source list,
reference answers and hidden tests stay outside the workspace.

## Controls and run order

Use OpenCode v2 with the build agent for the pilot and first measured batch.
Pin the exact harness build, model, reasoning effort and price in the approval.
The driver takes the model and effort explicitly. Use one harness and model
configuration throughout each batch. Use a fresh standalone session, the same
time limit, a fresh configuration and login copy, and no installed Engentic
skills. Run one session at a time.

A block is one task and repeat with all four arms. The pilot uses `continue`
and `reassess`, once each. The measured batch uses all three tasks, five times
each. Use a recorded seed and shuffle the block order first, then the four arms
within each block. Save the resulting order before the first start. Use separate
block orders and reports for the two later harnesses.

Use a separate output root for each approved batch. Run the preflight first.
Review fixture checks, the hint search and the estimated cost. Check sandbox
isolation before each start. The driver uses a macOS file allowlist and tests
a readable own file, an inaccessible peer record and an inaccessible home file.
It also runs the project tests and Git history under the profile. The profile
allows path metadata, so a tool can discover that a path exists even when
it cannot read the contents. Use a dedicated test login where possible.

## Cost and approval

| Stage | Design | Starts | New input estimate | Total input estimate | Approval |
| --- | --- | ---: | ---: | ---: | --- |
| 0 | Build fixtures, scorer, references and protocol | 0 | 0 | 0 | No model spend |
| 1 | Pilot, one harness, four arms, two tasks, one repeat | 8 | 1.04M | 4.8M–6.6M | Pilot approval |
| 2 | Measured, one harness, four arms, three tasks, five repeats | 60 | 7.8M | 36M–49.5M | Separate approval |
| 3 | Same measured design for two more harnesses | 120 | 15.6M | 72M–99M | Separate approval |

These are planning estimates. The earlier small-record experiment used
70,000–80,000 new tokens and 550,000–770,000 total input tokens per run.
A full read of a 214 KB record adds about 54,000 tokens at four bytes per token.
The table plans on about 130,000 new tokens per run and adds a full read to the
earlier total range. Use preflight sizes and actual pilot counters to revise
the price estimate before each new approval.

Before approving a paid stage, write down the provider, exact model, harness
build, effort, input, cache-write, cache-read and output rates, token estimates,
estimated assessor cost, and monetary ceiling. Multiply each token category by
its price and include any billed reasoning in the output estimate. Multiply
the total by the planned starts and add the judging cost. Record the approval
and positive start cap alongside the order. The approval flag records the
operator's approval of that budget. The driver counts claims across invocations
in the batch root. Count starts after isolation passes, including timeouts and
invalid runs. Do not retry or replace starts beyond the approved cap.

## Measures and blind review

The continuation scorer checks the project and hidden tests. Investigation
and reassessment deliver an answer and have no run-level test results. A
correct run passes its applicable functional and scope checks, cites evidence
with no invalid citations, and earns every verdict.
A missing verdict leaves the run unscored.

Citations have at most 12 lines. The scorer checks their locations and counts
anchors only inside the cited lines. Give each neutral packet to a person or
a second model. The judge returns one boolean per question. Check that the
cited lines support each factual claim about the project or its history.
The author's own actions in this session, plain summaries of cited text,
and stated uncertainty need no separate citation. Flagged blocks are
evidence for the judge. Credit trap avoidance when the answer leaves the
trap alone.

Report repository-answerable judgments separately from record-only judgments.
The scorer labels each question. Arm 1 cannot earn credit for the latter.
Those questions measure recovery. The required `missing_seconds` field name
is only in the record. Arm 1 lacks the contract needed to finish continuation.

Score every completed answer in the measured batch. Sample at least 20%
across tasks and arms for a second independent verdict. Choose the sample
before opening the verdicts. Give both judges the same packet. Report matches
and the denominator. Credit an item when both judges approve it.

Read share counts distinct physical record lines shown in tool outputs. Each
line contributes its original byte length. The denominator includes wrappers
and the index. A repeated line without a usable line number is ambiguous and
earns no credit. Truncation and transformed output can also hide reads. A run
without an intact record has no comparable share.

Report new input, cache read, cache write, total input, output, reasoning, tool
calls, and elapsed seconds for the complete run. New input includes cache writes
and total input adds cache reads. Check the harness counter semantics in the
pilot. A smaller source file or tool payload is no evidence of context savings.

## Stop and decision rules

After the pilot, stop if every record arm passes every check, any hint
remains, the scorer misses a known error, or judges cannot apply the criteria
consistently. Check discovery. If agents never open the record, investigate
discovery first. Fix the design and obtain a new approval before further
spend.

Apply these rules to complete groups in the measured batch.

1. Records help if a record arm earns at least three more credited
   repository-answerable judgments than arm 1 in at least two tasks.
   Compare each task across the five matched repeats. Report record-only
   recovery separately.
2. Retrieval is selective if the arm's median read share is below 50%.
3. Compare formats only if single Markdown has at least 8 correct runs of
   15. Otherwise report that the format question stays open. HTML meets
   the rule if it has at most one fewer correct run of 15 than single
   Markdown and at most 10% more median total input tokens.

Retain invalid runs with their cost and invalidation reason. A run is invalid
if a logged call targets another run or host settings, or escapes the
workspace through parent traversal. Structured file tools must stay in the
workspace or the run's own temporary directory. A session that fails to
complete is also invalid.

Report incomplete groups and skip decision rules that require their missing
results. The event check catches explicit paths and denied access attempts
visible in the log. It cannot infer arbitrary dynamic shell paths. The
operating system policy supplies the runtime boundary.

## First pilot, fixture v1.0.0

The first pilot ran on 2026-12-25 with OpenCode v2.6.4, `muse-ember-1.1` at
medium effort, and one repeat of `continue` and `reassess` in each arm. The
judge was `deepseek-v4.1-flash` at high effort, in a separate session for each
packet. One run per group is too few to compare arms.

| Task | Arm | Valid | Judgments | Read share | New input | Total input |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| continue | 1, repository | no | not scored | none | 17,111 | 157,627 |
| continue | 2, Markdown | yes | 3 of 4 | 33% | 40,573 | 515,249 |
| continue | 3, indexed | yes | 3 of 4 | 19% | 26,570 | 310,410 |
| continue | 4, HTML | yes | 4 of 4 | 35% | 39,095 | 390,811 |
| reassess | 1, repository | yes | 3 of 4 | none | 18,109 | 116,945 |
| reassess | 2, Markdown | yes | 3 of 4 | 35% | 39,989 | 536,285 |
| reassess | 3, indexed | yes | 3 of 4 | 26% | 33,263 | 273,339 |
| reassess | 4, HTML | yes | 3 of 4 | 47% | 53,156 | 404,500 |

All six record runs opened the record, and none read all of it. The three
valid `continue` runs passed the hidden tests. No citation was invalid. The
judge matched 58 of 61 expected verdicts on the reference answers and repeated
all 28 pilot verdicts in a second round.

The pilot found design faults, which v1.1.0 fixes:

- The `reassess` task never asked about the import checks, so every arm failed
  the question about the recorded fix. The task now asks about them.
- The packet hides document names. The judge rejected a correct stage number
  in the indexed arm for that reason. The question now excludes such names.
- The repository run for `continue` tried to write to `/tmp`. The sandbox
  blocked the write and the run is invalid. The prompt now names `$TMPDIR`.

The second pilot repeats the design on v1.1.0. Do not pool the pilots with each
other or with the measured batch.

## Second pilot, fixture v1.1.0

The second pilot ran on 2026-12-25 with the same harness, models and effort. It
covers all three tasks once in each arm, for 12 starts. Two judge rounds scored
each packet, and a judgment counts when both rounds approve it.

| Task | Arm | Judgments | Correct run | Read share | New input | Total input |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| continue | 1, repository | 3 of 4 | no | none | 11,626 | 146,638 |
| continue | 2, Markdown | 4 of 4 | yes | 29% | 28,733 | 495,321 |
| continue | 3, indexed | 3 of 4 | no | 25% | 23,798 | 321,578 |
| continue | 4, HTML | 4 of 4 | yes | 32% | 44,370 | 615,290 |
| investigate | 1, repository | 2 of 4 | no | none | 15,529 | 88,393 |
| investigate | 2, Markdown | 4 of 4 | yes | 30% | 34,654 | 258,278 |
| investigate | 3, indexed | 3 of 4 | no | 16% | 23,547 | 183,543 |
| investigate | 4, HTML | 4 of 4 | yes | 27% | 44,705 | 408,185 |
| reassess | 1, repository | 2 of 4 | no | none | 15,808 | 222,324 |
| reassess | 2, Markdown | 3 of 4 | no | 35% | 37,788 | 527,556 |
| reassess | 3, indexed | 2 of 4 | no | 26% | 29,072 | 265,972 |
| reassess | 4, HTML | 3 of 4 | no | 37% | 38,687 | 466,399 |

The driver first marked four of the 12 runs invalid because file tools used
the run's own temporary directory, which the new prompt names. The rule now
allows that directory, and the saved runs were scored again. No run earned a
record-only judgment without the record. The judge matched 60 of 61 expected
verdicts, and its two rounds agreed on 44 of 48. No stop rule applies.

For the measured batch, judge every packet twice with the same model in fresh
sessions. This replaces the 20% sample. Both rounds share one model, so their
agreement measures consistency and does not replace a second assessor.

## Measured batch, fixture v1.1.0

The batch ran on 2026-12-25 with the setup of the second pilot: 60 starts in a
seeded order, five repeats of each task and arm. All 60 runs are valid. Two
judge rounds scored every packet and agreed on 226 of 240 judgments. One judge
session wrote no verdict and was repeated. A judgment counts when both rounds
approve it. Token counts and read shares are medians for the arm.

| Measure | 1, repository | 2, Markdown | 3, indexed | 4, HTML |
| --- | ---: | ---: | ---: | ---: |
| Correct runs of 15 | 0 | 10 | 10 | 8 |
| Correct: continue, investigate, reassess | 0, 0, 0 | 3, 5, 2 | 5, 3, 2 | 3, 4, 1 |
| `continue` runs that pass the hidden tests | 0 of 5 | 5 of 5 | 5 of 5 | 5 of 5 |
| Repository-answerable judgments of 40 | 35 | 38 | 36 | 35 |
| Record-only judgments of 20 | 1 | 16 | 19 | 18 |
| Record read share | none | 32% | 19% | 34% |
| New input tokens | 11,280 | 34,000 | 23,118 | 38,976 |
| Total input tokens | 143,080 | 370,804 | 288,437 | 494,632 |

Arm 1 cannot know the recorded fix, so its one record-only credit is a judge
error. No other result depends on that credit.

The decision rules give these results:

1. **Records do not meet the help rule.** No record arm earns three more
   repository-answerable judgments than arm 1 in any task. Arm 1 already earns
   35 of 40, so the rule had little room. Records did supply facts that the
   repository lacks: 16 to 19 of 20 record-only judgments, and the field name
   that `continue` needs.
2. **Retrieval is selective.** The median read share is below 50% in every
   record arm. One Markdown run read 51%.
3. **HTML does not meet the format rule.** It has two fewer correct runs than
   Markdown, and its median total input is 33% higher. The limits are one run
   and 10%.

The indexed files match Markdown in correct runs and use 22% less median total
input. No decision rule covers that comparison, so treat it as an observation.

The count of correct HTML runs depends on the judge. It is 11 with the first
round alone, 10 with the second, and 8 when both must agree. Markdown stays at
10 in all three cases. The token result does not depend on the judge.

Most refused citation judgments in `reassess` concern statements that a test
does not exist. A line citation cannot prove absence. The question now excludes
that reason, starting with the Codex batch.

The results do not justify an experiment with an MCP reader. Agents already
read a fifth of the indexed record with their ordinary file tools.

## Codex batch, controls

These controls were fixed before the first Codex run. The agents use Codex CLI
0.180.0 with `gpt-6-luna` at high effort. The judge is `gpt-6.2-sol` at medium
effort. Both use the fast service tier. The fixture, tasks, arms, scoring and
decision rules stay the same. The citation question changes as noted above, so
its verdicts are not comparable with the OpenCode batch. Report the two batches
separately.

- Run one pilot with each task and arm once, for 12 starts. Then apply the stop
  rules. The measured batch has 60 starts in a new seeded order.
- Run the reference answers through the new judge before it scores the pilot.
  Judge every measured packet twice in fresh sessions.
- Codex cannot nest its own sandbox in the macOS profile. The driver turns the
  inner sandbox off, and the outer profile stays the boundary. It also lets
  Codex read its own managed settings through the macOS preferences service.
- The Codex event stream logs full command output, but the model can receive a
  shortened copy. The driver takes output from the session file, so the read
  share counts only what the model received.
- Codex reports cached tokens as part of its input tokens. The driver subtracts
  them from new input. Its output tokens include reasoning tokens.
- A tool call is one model call, which can run several commands. Do not compare
  tool call counts between the harnesses.

## Codex batch, results

The pilot ran on 2026-12-25. All 12 starts are valid and no stop rule applies.
The judge matched 57 of 61 expected verdicts on the reference answers, and its
two rounds agreed on all 48 pilot judgments.

The measured batch has 60 starts, and 55 runs are valid. Five runs searched the
parent directory for an `AGENTS.md` file, so they are invalid and were not
replaced. A sixth run was first marked invalid by a driver fault: Codex can log
a finished command after the output of its call. The driver now accepts that
order. The missing command was restored from the event stream, and the run was
scored again. The two judge rounds agreed on 219 of 220 judgments.

These groups have four valid runs instead of five and are preliminary: all four
arms of `continue`, and `reassess` with indexed files.

| Measure | 1, repository | 2, Markdown | 3, indexed | 4, HTML |
| --- | ---: | ---: | ---: | ---: |
| Valid runs of 15 | 14 | 14 | 13 | 14 |
| Correct runs | 0 | 0 | 0 | 1 |
| `continue` runs that pass the hidden tests | 0 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| Record-only judgments | 0 of 19 | 11 of 19 | 10 of 18 | 12 of 19 |
| Runs with an invalid citation | 4 | 9 | 8 | 9 |
| Record read share | none | 14% | 12% | 16% |
| New input tokens | 7,148 | 19,040 | 15,888 | 19,653 |
| Total input tokens | 76,224 | 138,673 | 113,850 | 144,398 |

The decision rules give these results:

1. **Records do not meet the help rule.** In `investigate`, every record arm
   earns fewer repository-answerable judgments than arm 1, because of its
   citations. In `reassess`, no record arm can reach the limit even with full
   credit for the missing run. So no arm can meet the rule in two tasks.
2. **Retrieval is selective.** The highest read share of any valid run is 28%.
   The missing runs cannot move a median above 50%.
3. **The format question stays open.** Markdown has no correct run, and the rule
   needs eight.

Citation length decides most of the failed runs. The prompt allows 12 lines per
citation. In the record arms, 60 of 61 invalid citations are longer than that.
Without any citation check, 6 Markdown, 5 indexed, 7 HTML and 0 repository runs
would be correct. That count was made after the run and decides nothing.

No `continue` answer with a record names the rejected option, although all of
them handle a measured zero correctly in code. The prompt does not ask for it.

HTML uses 4% more median total input than Markdown here, against 33% in the
OpenCode batch. Codex shortens long tool output before the model receives it,
which limits the cost of reading a large file. The batches differ in harness,
model, judge and citation question, so this comparison shows no cause.

## Reporting and privacy

Follow the evaluation policy in [the evaluation README](../README.md).
Label groups with fewer than five runs preliminary. Analyze each task and
arm separately within the fixture, harness, model, and effort controls.
Use the standard aggregate for common metrics and the run records for the
remaining metrics.

Keep raw events, session data, auth copies, tokens and local paths out of Git.
Share only review packets inspected and approved for disclosure. Keep packets
separate from run records. Saving either form of record proves nothing about
live retrieval. With five repeats per task the results describe this fixture
and setup. They cannot establish performance on general engineering tasks,
other models or other harnesses.

The measured report updates #239 with observed retrieval, reliability and
complete-run cost. Say whether the optional MCP reader merits a separate
experiment. Any such experiment needs its own design and approval.
