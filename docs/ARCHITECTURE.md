# Architecture

See the [engineering lifecycle](GETTING-STARTED.md#engineering-lifecycle) and
[skills reference](SKILLS.md) for how the skills fit together.

| Layer | Repository Location | Role | Enforcement Model |
| :--- | :--- | :--- | :--- |
| **Agent instructions** | `contracts/`, `skills/`, `rules/` | Shared lifecycle contracts (`WORKFLOW.md`, `PLAN-FORMAT.md`) and role-separated skills. | Soft guidance read by the model; contracts live in one place rather than duplicated per skill. |
| **Deterministic CLI & validators** | `cmd/engentic/`, `internal/`, `schemas/` | Standalone Go binary (`validate`, `init`, `audit`, `repo-map`, `session`, `hook`, `review dispatch`) plus contributor Python stdlib tools (`scripts/verify-citations.py`, `evals/`). | Hard, reproducible local checks run by humans, agents, and CI with no Python runtime dependency. |
| **Harness adapters & installer** | `cmd/engentic/`, `internal/install/`, `adapters/`, `install.sh` | Dry-run-by-default installer managing delimited rule blocks, skill links (symlinks, NTFS junctions on Windows) through `~/.agents/engentic/current`, ownership tracking, private SHA-256 backups, and reverse-chronological rollback. | Core install manages its own files. The opt-in [Tokless toolchain](CLI.md#optional-toolchain) can change harness settings. |
| **Defense-in-depth guardrails** | `hooks/`, `adapters/*/`, [Security model](SECURITY-MODEL.md) | Optional `PreToolUse` / plugin hooks interrupting accidental irreversible commands. See the [execution safety contract](SECURITY-MODEL.md#execution-safety-contract) and [migration from the legacy safety hook](SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook). | **Ergonomic speedbump only.** Real enforcement lives in native harness deny rules, OS sandboxes, and GitHub branch protection. |

## Historical hardening example

Before `v0.1.0`, the hardening PR then numbered **#14** exercised this lifecycle
end to end. It was titled “fix: harden config ownership, privacy gates, plan
validation, evals, installer, and CI.” The current GitHub PR #14 is a different
change. The commit links below identify the historical work.

1. **Scoped hardening commits (historical, rewritten `main`):**
   - Delimited rule-block ownership and backup tracking ([`de096f8`](https://github.com/curedbylethe/Engentic/commit/de096f8))
   - Separate SHA-256-bound approval manifest and structural-stats default for session digests ([`e35487b`](https://github.com/curedbylethe/Engentic/commit/e35487b))
   - Canonical repository-identity plan namespacing and graph-drift rejection ([`020156d`](https://github.com/curedbylethe/Engentic/commit/020156d), [`2f1c56f`](https://github.com/curedbylethe/Engentic/commit/2f1c56f))
   - Reversible daily-driver installer, `doctor`, and GitHub Actions verification gate ([`b31cf6d`](https://github.com/curedbylethe/Engentic/commit/b31cf6d), [`bb33182`](https://github.com/curedbylethe/Engentic/commit/bb33182))
2. **Independent review and remediation commits (historical, rewritten `main`):**
   - Review findings uncovered partial-uninstall ownership edge cases, detached worktree review resolution, and out-of-order rollback risks, which were fixed in follow-up commits ([`3918a95`](https://github.com/curedbylethe/Engentic/commit/3918a95), [`7877d4b`](https://github.com/curedbylethe/Engentic/commit/7877d4b), [`bace521`](https://github.com/curedbylethe/Engentic/commit/bace521), [`bf8640f`](https://github.com/curedbylethe/Engentic/commit/bf8640f)) before human merge.

See [Contributing](../CONTRIBUTING.md#verification-gate) for the current verification gate.
