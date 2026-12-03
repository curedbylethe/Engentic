# IMPOSSIBLE.md

Sanitized ledger of tasks where an agent failed or exhausted reassessment checkpoints. Rerun entries on newer models or revised skills using isolated worktrees.

## Entry Rules

- Never store secrets, API keys, bearer tokens, customer data, local usernames, or private repository URLs. Replace sensitive values with placeholders (`<SECRET>`, `<HOME>`, `<PRIVATE_REPO>`).
- Keep only the failed check's decisive output.
- Never delete historical entries when rerunning; append the model, date, and pass/fail result to `Reruns:`.
- If any entry accidentally contains sensitive data, delete the entire entry immediately and report the deletion.

## Template

```markdown
## <task in one line>

- Task: <one-line description>
- Prompt: <verbatim prompt with placeholders for sensitive values>
- Start: <full commit SHA>, uncommitted=<yes|no>, tools=<versions>
- Context: <files, skills, and setup used; hypotheses tried>
- Failed check: <command and decisive output>
- Model: <harness / model ID / effort>
- Date: <YYYY-MM-DD>
- Reruns: <model, date, pass|fail, notes>
```

## Recorded Entries

*(None recorded yet at `v0.0.0-baseline`.)*
