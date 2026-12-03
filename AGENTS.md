# agent-kit Repository Rules

## Verification Gate

Run before every commit:

```sh
python3 -m unittest discover -s tests -v
```

When `scripts/validate-workflow.py` is present, also run:

```sh
python3 scripts/validate-workflow.py check-skills skills/
```

## Non-Negotiable Invariants

1. **Zero external Python dependencies:** All scripts under `scripts/` and `evals/` use Python 3.11+ standard library only (`tomllib`, `json`, `sqlite3`, `re`, `pathlib`, `hashlib`, `subprocess`, `unittest`).
2. **Never mutate live global configurations:** Scripts that inspect or prepare updates for Claude Code, Codex, or OpenCode must run read-only or `--dry-run` by default. Applying global changes requires explicit user approval and timestamped backup/rollback.
3. **Never mutate upstream repositories:** Do not edit `Aporia` or `watch-out-kitty` or auto-pull local checkouts.
4. **Defense in depth, not security boundary:** Command-matching hooks are ergonomic speedbumps paired with native harness permissions, OS sandboxes, and branch protection.
5. **Privacy before hosted models:** Never pass raw local session transcripts into hosted LLM turns; run offline deterministic redaction first and require explicit user approval before disclosure.
6. **Docs stay aligned with code:** Update `README.md`, `docs/`, and tests in the same commit when behavior or contracts change.
7. **Upstream hygiene:** Never commit local machine paths, credentials, tokens, or raw session histories.
