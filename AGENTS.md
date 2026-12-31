# Engentic Repository Rules

## Verification Gate

Run the complete gate in [`CONTRIBUTING.md`](CONTRIBUTING.md#verification-gate) before every commit: Go vet and race tests, Python unit suite, skill metadata check, deterministic evaluation fixtures, release-binary smoke verification, and the isolated-HOME installer smoke test.

## Non-Negotiable Invariants

1. **Zero external Python dependencies:** The remaining helper scripts (`scripts/verify-citations.py`, `scripts/measure-harness-runtime.py`) and `evals/` / `tests/` use Python 3.11+ standard library only (`tomllib`, `json`, `sqlite3`, `re`, `pathlib`, `hashlib`, `subprocess`, `unittest`).
2. **Never mutate live global configurations:** Scripts that inspect or prepare updates for Claude Code, Codex, or OpenCode must run read-only or `--dry-run` by default. Applying global changes requires explicit user approval and timestamped backup/rollback.
3. **Never mutate upstream repositories:** Do not edit `Aporia` or `watch-out-kitty` or auto-pull local checkouts.
4. **Defense in depth, not security boundary:** Command-matching hooks are ergonomic speedbumps paired with native harness permissions, OS sandboxes, and branch protection.
5. **Privacy before hosted models:** Never pass raw local session transcripts into hosted LLM turns; run offline deterministic redaction first and require explicit user approval before disclosure.
6. **Docs stay aligned with code:** When behavior or contracts change, update tests and affected documentation in the same commit. Change the README only when purpose, setup, first use, or navigation changes.
7. **Upstream hygiene:** Never commit local machine paths, credentials, tokens, or raw session histories.
