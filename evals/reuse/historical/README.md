# Historical reuse inputs

These files preserve the exact bytes extracted with `git show <revision>:<path>`. Source commits are retained here as provenance. The copies let clean checkouts reproduce the inputs without access to the original experiment branch.

| File | Source revision and path | SHA-256 |
| --- | --- | --- |
| [Decision record](research-chain-decision.md) | `6e958feeaa1b6c858df72a9537db27159e51a315:evals/baselines/research-chain-decision.md` | `98b69ba3fc885cac60b17cb724d99bf22c15dab6a6fdd903504945c94f312bab` |
| [Reopen 1.0.0 pilot](research-uncued-pilot-1.0.0.md) | `15751f16ce8b85215a11cd52b79ccf286a1259ea:evals/reuse/reopen/evals/baselines/research-uncued-pilot.md` | `2734c9f91fe1119512481b8605099a5fd7b0c5ae03924facffb2e75b2ac04170` |

The reopen pilot is synthetic fixture material. Its unchanged historical bytes precede the provenance header added in the unmeasured 1.1.0 fixture.
