---
name: engentic-research
description: >
  Read-only evidence-first research into how software implements a feature,
  technical mechanisms, or build-versus-reuse fit. Use for /engentic-research.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - WebFetch
---

# Engentic Research

Follow `engentic/contracts/SOURCE-RESEARCH.md`. Run its reuse scan first (list `Question:` and `Status:` headers of `RESEARCH/` reports separately) and save a report by default for recommendation or issue-candidate findings.

## Prerequisites

- Research question; optional source, target repository, or issue. Authorization before non-public source inspection or experiments.

## Responsibilities

- Follow `SOURCE-RESEARCH.md`: reuse scan, docs before source, pinned revisions, license check, evidence status.
- Run independent streams concurrently (`inherit`, `WORKFLOW.md` §8) or sequentially. Reuse optional tools (CodeGraph, Context Mode, Project Memory, Ponytail, Aporia) with ordinary fallbacks.
- Offer issue candidates for `engentic-issue` (slug and target) and route implementation to `engentic-plan` or `engentic-patch`.

## Outputs

- Chat findings for short Q&A, else `RESEARCH/<kebab-slug>.md` (or `issue-<N>/RESEARCH.md`).

## Completion criteria

- Header scan ran first; claims cite evidence status and pinned references; target fit, alternatives, licensing, and open questions recorded.

## Do not

- Edit repo files/global configs, branch, commit, push, file issues, or open PRs.
- Run untrusted scripts or experiments without explicit authorization in scratch space.
