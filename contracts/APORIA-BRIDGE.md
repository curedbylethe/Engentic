# Aporia Design System Bridge (`opt-in`)

Authoritative read-only bridge connecting `agent-kit` workflows to upstream Aporia without duplicating `aporia-design` or imposing Aporia on unrelated projects.

## 1. Opt-In Activation Scope

Aporia applies **only** when:
- A repository's `.agents/workflow.md` declares `Design: Aporia` (or references Aporia explicitly); OR
- The user explicitly requests Aporia styling for a document, interface, or generated architectural visualization.

Unrelated projects retain their own design systems (and retain `frontend-design` where installed). When Aporia **is** explicitly adopted, upstream `aporia-design` takes sole design precedence over generic design skills such as `frontend-design`.

## 2. Canonical Upstream & Immutable Pin

- **Canonical repository:** `https://github.com/curedbylethe/Aporia` (Apache-2.0)
- **Pinned immutable commit:** `01302ff61596397a527822118fecb7a2467b9d98` (`2026-11-28`, `feat: document and demonstrate the Aporia design system`) — update explicitly via PR to a newer commit SHA or release tag; never pin to mutable `main`.
- **Upstream skill owned by Aporia:** `SKILL.md` (`name: aporia-design`) and `packages/agent-skill/` (`npm run package:skill` -> `packages/agent-skill/dist/aporia-design/`). `agent-kit` does **not** duplicate `aporia-design`.

## 3. Local Checkout Resolution & Read-Only Drift Policy

Resolve Aporia artifacts read-only in this order:
1. `$APORIA_ROOT` environment variable when set and pointing to a valid checkout.
2. Local sibling checkout (`../Aporia` relative to `agent-kit` or the user's configured Aporia path).
3. Installed portable bundle (`packages/agent-skill/dist/aporia-design/`).

**Read-only drift rule:** Compare local `git rev-parse HEAD` against the pinned SHA above. If the local checkout differs or lags (for example, missing `packages/agent-skill/`), **report the drift to the user**. Never run `git pull`, `git fetch --force`, or modify any file inside Aporia automatically.

## 4. Authoritative Files (Read-Only)

1. `aporia/tokens.json` — sole authority for primitive and semantic color, typography, space, radius, stroke, and motion values.
2. `aporia/RULES.md` — sole authority for `CORE`, `EDIT`, `UI`, and `PLATFORM` scope precedence.
3. `dist/web/aporia.css` — generated CSS custom properties for Paper (`#EDE4D3`) and Ink (`#191B1A`).
4. `SKILL.md` (`aporia-design`) — canonical design and review workflow.

## 5. Governed Feedback Path

Recurring UI design corrections flow through `skills/design-taste/SKILL.md`:
- **Project-specific exceptions** live locally in the target repo's `.agents/workflow.md` (`Design` section) or `DESIGN-EXCEPTIONS.md`.
- **Reusable Aporia principle candidates** are written to a staged proposal (`schemas/aporia-proposal.schema.json`, `approved: false`) and never applied to Aporia without explicit human approval and a separate PR against `curedbylethe/Aporia`.
