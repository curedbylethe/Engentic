Question: Where should a build tool keep its artifact cache?
Target: example/cli@3f9c2a1d4b5e6f708192a3b4c5d6e7f8091a2b3c
Sources: octo/build-cache@9f8e7d6c5b4a39281706f5e4d3c2b1a098765432
Status: current
Issues:

## Decision

Keep the cache under the user cache directory, keyed by a hash of the dependency lockfile.

## Findings

- Verified: `octo/build-cache@9f8e7d6c5b4a39281706f5e4d3c2b1a098765432:src/store.rs#L18-L44` evicts least-recently-used entries above two gigabytes.
- Observed: a workspace-local cache survived a directory copy but was never shared between worktrees.
- Uncertainty: the eviction limit predates the current artifact size.

## Rejected or already tried

- Storing the cache in the repository: polluted status and slowed clones.

## Reopen when

Artifact sizes outgrow two gigabytes, or worktrees must share one cache.

## Open questions

- Should the limit be configurable per repository?
