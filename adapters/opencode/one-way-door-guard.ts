// Defense-in-depth OpenCode plugin wrapper for one-way-door guardrails.
// NOT an enforceable security boundary — see docs/SECURITY-MODEL.md.
//
// OpenCode uses TypeScript execute.before hooks rather than Claude/Codex hooks.json.
// Matches shell tool execution ("shell" / "bash")
// and common file-mutation tool names; verify exact OpenCode file-tool names
// in your OpenCode build before relying on file-tool interception.

const SHELL_TOOLS = new Set(["shell", "bash"]);
const WRITE_TOOLS = new Set(["write", "edit", "patch", "apply_patch"]);

const SHELL_PATTERNS: Array<{ re: RegExp; reason: string }> = [
  {
    re: /(?:^|[\s;&|(`/])git(?:\s+(?:-[cC]\s+\S+|--?[A-Za-z][\w-]*(?:=\S+)?))*\s+push(?:\s[^;&|\n]*?)?\s["']?(?:--force(?:-with-lease|-if-includes)?(?:=\S*)?|-[A-Za-z]*f[A-Za-z]*|\+\S+)(?=$|[\s;&|)"'])/,
    reason: "One-way door: git force push or +refspec push.",
  },
  {
    re: /(?:^|[\s;&|(`/])git(?:\s+(?:-[cC]\s+\S+|--?[A-Za-z][\w-]*(?:=\S+)?))*\s+reset(?:\s[^;&|\n]*?)?\s--hard(?=$|[\s;&|)"'])/,
    reason: "One-way door: git reset --hard discards uncommitted changes.",
  },
  {
    re: /(?:^|[\s;&|(`/])git(?:\s+(?:-[cC]\s+\S+|--?[A-Za-z][\w-]*(?:=\S+)?))*\s+clean(?:\s[^;&|\n]*?)?\s(?:-[A-Za-z]*f[A-Za-z]*|--force)(?=$|[\s;&|)"'])/,
    reason: "One-way door: git clean -f/--force deletes untracked files.",
  },
  {
    re: /(?:^|[\s;&|(`/])(?:vercel|netlify|flyctl|wrangler)(?:@\S*)?(?:\s[^;&|\n]*?)?\s["']?(?:--prod(?:=\S*)?|--target(?:=|\s+)["']?production|promote|deploy)(?=$|[\s;&|)"'])/,
    reason: "One-way door: production deployment command.",
  },
  {
    re: /(?:^|[\s;&|(`/])rm\s+(?:-[A-Za-z]*(?:r[A-Za-z]*f|f[A-Za-z]*r)[A-Za-z]*|(?:-[rR]|--recursive)\s+(?:-f|--force)|(?:-f|--force)\s+(?:-[rR]|--recursive))\s+(?:\/|~|\$HOME|\.\.)/,
    reason: "One-way door: recursive forced deletion targeting root, home, or parent path.",
  },
  {
    re: /(?:>|>>|\btee\b|\bsed\s+-i\b|\bcp\b|\bmv\b|\brm\b|\bln\s+-s?f\b)[^\n]*(?:^|[/\s"'=])(?:\.claude|\.codex|\.config\/opencode|\.agents\/skills|Aporia)(?:\/|$|\s|["'])/,
    reason: "One-way door: shell write targeting Aporia or global agent config.",
  },
];

const PROTECTED_PATH = /(?:^|[/\s"'=])(?:\.claude|\.codex|\.config\/opencode|\.agents\/skills|Aporia)(?:\/|$|\s|["'])/;

export function inspectToolEvent(toolName: string, input: Record<string, unknown>): string | null {
  const tool = String(toolName || "").toLowerCase();
  if (SHELL_TOOLS.has(tool)) {
    const cmd = typeof input?.command === "string" ? input.command : "";
    for (const p of SHELL_PATTERNS) {
      if (p.re.test(cmd)) return p.reason;
    }
    return null;
  }
  if (WRITE_TOOLS.has(tool)) {
    const target = String(input?.file_path ?? input?.path ?? input?.filePath ?? input?.patch ?? "");
    if (PROTECTED_PATH.test(target)) {
      return "One-way door: write targets Aporia or global agent config.";
    }
  }
  return null;
}

export default {
  id: "agent-kit-one-way-door-guard",
  async setup(ctx: any) {
    ctx.tool.hook("execute.before", async (event: any) => {
      const reason = inspectToolEvent(event?.tool ?? "", event?.input ?? {});
      if (reason) {
        throw new Error(`${reason} Blocked by defense-in-depth guard; run explicitly with user approval.`);
      }
    });
  },
};
