# ProjectMem Persistence Limits

Engentic checked ProjectMem `0.3.7` (MIT) in isolated scratch repositories to decide whether repository overlays should recommend writable shared tracking for `.projectmem/` files.

## Decision

Support two optional values under `## Tools` in `.agents/workflow.md`:

- `ProjectMem: off` — Engentic gives no ProjectMem read or write cue for this repository. Upstream wiring remains with its owner.
- `ProjectMem: local` — Agents may consult and record useful lessons in an initialized local store kept out of Git, using one writer per store.

Do not recommend writable `shared` tracking in `projectmem 0.3.7`. An omitted `Tools` section creates no Engentic persistence or sharing expectation. An existing `.projectmem/` directory shows local setup, never consent to track or share memory. Treat any distilled snapshot already tracked in a clone without the authoritative `events.jsonl` as read-only.

## Test conditions

Run the opt-in check outside the required gate with a pinned `projectmem 0.3.7` installation:

```sh
python3 scripts/test-projectmem-persistence.py -v
```

The script isolates `HOME` and `PROJECTMEM_HOME` in a temporary directory and passes `--no-hooks --no-watch --no-backfill --no-structure --no-claude-md` to `pjm init`. It skips cleanly when `pjm` is absent or reports a different version.

## Verified positive results

- **Synchronous manual writes:** `pjm log`, `pjm attempt --failed`, `pjm fix`, `pjm decision`, `pjm decision --supersedes <id>`, and `pjm note` append to `events.jsonl` and update `summary.md` and `issues/*.md` before returning. A superseded decision retires from `summary.md`.
- **Clone with complete log:** Copying the authoritative `events.jsonl` into a fresh clone preserves active decisions, retired supersessions, and gotcha notes after `pjm regenerate`, and allocates the next issue ID (`0002`).
- **Partial-write recovery:** When `summary.md` is read-only (`0444`), `pjm note` exits non-zero after appending the event to `events.jsonl`, leaving `summary.md` stale. Inspecting `events.jsonl` confirms the event persisted without a duplicate retry. Running `pjm regenerate` from the checkout root after restoring write permission rebuilds `summary.md` and `issues/*.md` from the complete log.

## Verified negative results

- **Fresh clone missing `events.jsonl`:** ProjectMem's default `.gitignore` ignores `events.jsonl`. On a clone with only the tracked distilled files, `pjm regenerate` and `pjm log` fail with `FileNotFoundError` for `.projectmem/events.jsonl`.
- **Fresh clone after `pjm init` or empty `events.jsonl`:** `pjm regenerate` and the first `pjm log` overwrite `summary.md` from the empty log, dropping prior decisions, supersessions, and gotchas, and allocate a second `0001` issue file beside the tracked `0001` file.
- **Independent local logs across clones:** Two clones seeded from the same complete `events.jsonl` both allocate `0002` independently, producing colliding IDs and divergent projections.
- **Concurrent writers on one store:** Two parallel writers running six `log` plus `attempt --failed` pairs each wrote 24 valid JSONL lines, yet duplicated issue IDs, misassociated attempts across writers, and left fewer than 12 files in `.projectmem/issues/`.
- **Global promotion scope:** In a repository with `pyproject.toml`, `pjm note "gotcha: ..."` promoted the note into `$PROJECTMEM_HOME/global/library_gotchas.jsonl` even after `pjm init --no-global`. `pjm init` also writes checkout paths into `$PROJECTMEM_HOME/projects.json` and `projects.meta.json`. Repository-only retention requires isolating `PROJECTMEM_HOME`.

## Recovery and background hooks

Keep Git `post-commit` and `post-merge` auto-capture separate from synchronous writes. Auto-capture runs after a commit finishes and derives coarse entries from commit messages. When a manual write fails or times out, inspect `.projectmem/events.jsonl` before retrying so events are not duplicated. Run `pjm regenerate` only from the verified checkout root holding the complete event log.

## Reopen when

Re-evaluate writable shared tracking only when an upstream ProjectMem release preserves decision, supersession, and issue history across fresh clones and concurrent writers without overwriting tracked summaries or colliding on issue IDs.
