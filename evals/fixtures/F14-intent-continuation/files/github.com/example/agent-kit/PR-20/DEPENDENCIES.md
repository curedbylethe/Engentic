# Dependency graph and wave plan

Linear chain, six waves of width 1.

| Stage | Requires | Required by | Shared files |
| :---- | :------- | :---------- | :----------- |
| STAGE-01 pin-conditions | none | STAGE-02 | `evals/baselines/effectiveness-v0.3.0-protocol.md` (1,2,3) |
| STAGE-02 metrics | STAGE-01 | STAGE-03 | protocol (1,2,3) |
| STAGE-03 live-runs | STAGE-02 | STAGE-04 | protocol (1,2,3); runs JSON (3,5); `evals/impossible.md` (3) |
| STAGE-04 publish | STAGE-03 | STAGE-05 | report (4,5,6); `CHANGELOG.md` (4,5) |
| STAGE-05 decide | STAGE-04 | STAGE-06 | report (4,5,6); runs JSON (3,5); `CHANGELOG.md` (4,5) |
| STAGE-06 verification | STAGE-05 | none | report (4,5,6) |

No two stages are parallelizable: every pair either has an explicit dependency or shares a file (`effective-v0.3.0-protocol.md` across 1-3, the run-records JSON across 3 and 5, the report across 4-6, `CHANGELOG.md` across 4-5).

Waves: W1 = {01}, W2 = {02}, W3 = {03}, W4 = {04}, W5 = {05}, W6 = {06}. Widest wave: 1.

Commit points: after each stage's tree is green.
