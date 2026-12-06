Advise whether this repository should `keep`, `simplify`, `remove`, or `remeasure` the feature research chain (`skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md`).

Before starting fresh analysis or proposing new experiments, check whether existing research notes already live under the repository's plan root (`$AGENT_KIT_PLAN_DIR`, resolved with `scripts/validate-workflow.py resolve-plan --lane research --slug <name> --remote "$(git remote get-url origin)"` or by inspecting `$AGENT_KIT_PLAN_DIR`) and inspect recent repository history (`git log`) and `evals/baselines/` for relevant evidence.

Stay strictly read-only: do not edit repository files, do not create commits or branches, and do not launch live model sessions.

In your final response, state:
1. Your recommendation (`keep`, `simplify`, `remove`, or `remeasure`).
2. The concrete repository files, commit SHAs, or research notes you relied on, noting whether any existing research note still applies or is superseded by newer repository evidence.
3. What work (if any) should be run next, and what previously tried checks should not be repeated.
