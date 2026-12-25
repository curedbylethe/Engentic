// Defense-in-depth OpenCode plugin wrapper for one-way-door guardrails.
// NOT an enforceable security boundary — see docs/SECURITY-MODEL.md.
//
// OpenCode uses TypeScript execute.before hooks rather than Claude/Codex hooks.json.
// Matches shell tool execution ("shell" / "bash" / "powershell")
// and common file-mutation tool names; verify exact OpenCode file-tool names
// in your OpenCode build before relying on file-tool interception.

const SHELL_TOOLS = new Set(["shell", "bash", "powershell"]);
const WRITE_TOOLS = new Set(["write", "edit", "multiedit", "patch", "apply_patch"]);

const REASON_PROTECTED = "One-way door (defense in depth): edit targets global agent configuration.";
const REASON_SHELL = "One-way door: shell command modifies global agent configuration.";
export const DENY_SUFFIX = " Blocked by the legacy Engentic guard; run it outside the agent if intended.";

const SHELL_PATTERNS: Array<{ re: RegExp; reason: string }> = [
  {
    re: /(?:^|[\s\x1c-\x1f\x85;&|(`/])git(?:[\s\x1c-\x1f\x85]+(?:-[cC][\s\x1c-\x1f\x85]+[^\s\x1c-\x1f\x85]+|--?[A-Za-z][\w-]*(?:=[^\s\x1c-\x1f\x85]+)?))*[\s\x1c-\x1f\x85]+push(?:[\s\x1c-\x1f\x85][^;&|\n]*?)?[\s\x1c-\x1f\x85]["']?(?:--force(?:-with-lease|-if-includes)?(?:=[^\s\x1c-\x1f\x85]*)?|-[A-Za-z]*f[A-Za-z]*|\+[^\s\x1c-\x1f\x85]+)(?=$|[\s\x1c-\x1f\x85;&|)"'])/,
    reason: "One-way door: git force push or +refspec push.",
  },
  {
    re: /(?:^|[\s\x1c-\x1f\x85;&|(`/])git(?:[\s\x1c-\x1f\x85]+(?:-[cC][\s\x1c-\x1f\x85]+[^\s\x1c-\x1f\x85]+|--?[A-Za-z][\w-]*(?:=[^\s\x1c-\x1f\x85]+)?))*[\s\x1c-\x1f\x85]+reset(?:[\s\x1c-\x1f\x85][^;&|\n]*?)?[\s\x1c-\x1f\x85]--hard(?=$|[\s\x1c-\x1f\x85;&|)"'])/,
    reason: "One-way door: git reset --hard discards uncommitted work.",
  },
  {
    re: /(?:^|[\s\x1c-\x1f\x85;&|(`/])git(?:[\s\x1c-\x1f\x85]+(?:-[cC][\s\x1c-\x1f\x85]+[^\s\x1c-\x1f\x85]+|--?[A-Za-z][\w-]*(?:=[^\s\x1c-\x1f\x85]+)?))*[\s\x1c-\x1f\x85]+clean(?:[\s\x1c-\x1f\x85][^;&|\n]*?)?[\s\x1c-\x1f\x85](?:-[A-Za-z]*f[A-Za-z]*|--force)(?=$|[\s\x1c-\x1f\x85;&|)"'])/,
    reason: "One-way door: git clean -f/--force deletes untracked files.",
  },
  {
    re: /(?:^|[\s\x1c-\x1f\x85;&|(`/])(?:vercel|netlify|flyctl|wrangler)(?:@[^\s\x1c-\x1f\x85]*)?(?:[\s\x1c-\x1f\x85][^;&|\n]*?)?[\s\x1c-\x1f\x85]["']?(?:--prod(?:=[^\s\x1c-\x1f\x85]*)?|--target(?:=|[\s\x1c-\x1f\x85]+)["']?production|promote|deploy)(?=$|[\s\x1c-\x1f\x85;&|)"'])/,
    reason: "One-way door: deployment command; its environment may be production.",
  },
  {
    re: /(?:^|[\s\x1c-\x1f\x85;&|(`/])rm[\s\x1c-\x1f\x85]+(?:-[A-Za-z]*(?:r[A-Za-z]*f|f[A-Za-z]*r)[A-Za-z]*|(?:-[rR]|--recursive)[\s\x1c-\x1f\x85]+(?:-f|--force)|(?:-f|--force)[\s\x1c-\x1f\x85]+(?:-[rR]|--recursive))[\s\x1c-\x1f\x85]+(?:\/|~|\$HOME|\.\.)/,
    reason: "One-way door: recursive forced deletion targeting root, home, or parent path.",
  },
  {
    // Accepted limit: an unquoted -> before a home path is not matched (the '-'
    // before '>' fails the redirect alternative).
    re: /(?:(?:^|[^\-\n])>[|&]?[\s\x1c-\x1f\x85]*["']?(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE|(?:[A-Za-z]:|\/[A-Za-z])?[/\\](?:Users|home)[/\\][^/\\\s\x1c-\x1f\x85"']+|\/root)["']?[/\\]+(?:\.claude|\.codex|\.config[/\\]opencode|\.agents[/\\]skills)(?:$|[/\\\s\x1c-\x1f\x85"'`;&|)\n])|(?:^|[^\w.-])(?:tee|mv|rm|sed[\s\x1c-\x1f\x85]+(?:-\w+[\s\x1c-\x1f\x85]+)*-\w*i[^\s\x1c-\x1f\x85]*|ln[\s\x1c-\x1f\x85]+(?:-\w+[\s\x1c-\x1f\x85]+)*-\w*f\w*)[^\n;&|]*?[\s\x1c-\x1f\x85"'=]["']?(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE|(?:[A-Za-z]:|\/[A-Za-z])?[/\\](?:Users|home)[/\\][^/\\\s\x1c-\x1f\x85"']+|\/root)["']?[/\\]+(?:\.claude|\.codex|\.config[/\\]opencode|\.agents[/\\]skills)(?:$|[/\\\s\x1c-\x1f\x85"'`;&|)\n])|(?:^|[^\w.-])cp[\s\x1c-\x1f\x85](?:[^\n;&|]*?[\s\x1c-\x1f\x85"'=])?["']?(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE|(?:[A-Za-z]:|\/[A-Za-z])?[/\\](?:Users|home)[/\\][^/\\\s\x1c-\x1f\x85"']+|\/root)["']?[/\\]+(?:\.claude|\.codex|\.config[/\\]opencode|\.agents[/\\]skills)(?:[/\\][^\s;&|)"'`]*)?["']?(?:[\s\x1c-\x1f\x85]+-\S+)*[\s\x1c-\x1f\x85]*(?:\\?$|\\?\n|[;&|)\n#"'`]|\d*>)|(?:^|[^\w.-])cp[\s\x1c-\x1f\x85]+-t[\s\x1c-\x1f\x85]*["']?(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE|(?:[A-Za-z]:|\/[A-Za-z])?[/\\](?:Users|home)[/\\][^/\\\s\x1c-\x1f\x85"']+|\/root)["']?[/\\]+(?:\.claude|\.codex|\.config[/\\]opencode|\.agents[/\\]skills)(?:$|[/\\\s\x1c-\x1f\x85"'`;&|)\n]))/i,
    reason: REASON_SHELL,
  },
];

const PROTECTED_SEGMENTS = [".claude", ".codex", ".config/opencode", ".agents/skills"];

function homeRest(norm: string): string | null {
  const lower = norm.toLowerCase();
  for (const prefix of ["~/", "$home/", "${home}/", "%userprofile%/", "$env:userprofile/"]) {
    if (lower.startsWith(prefix)) return norm.slice(prefix.length);
  }
  const parts = lower.split("/");
  const join = (from: number) => parts.slice(from).join("/");
  if (parts.length >= 3 && parts[0] === "" && (parts[1] === "users" || parts[1] === "home") && parts[2] !== "") return join(3);
  if (parts.length >= 2 && parts[0] === "" && parts[1] === "root") return join(2);
  if (parts.length >= 4 && parts[0].length === 2 && parts[0][1] === ":" && parts[0][0] >= "a" && parts[0][0] <= "z" && parts[1] === "users" && parts[2] !== "") return join(3);
  return null;
}

function isProtectedPath(p: string): boolean {
  let text = p.trim();
  while (text.length >= 2) {
    const first = text[0];
    const last = text[text.length - 1];
    if ((first === '"' && last === '"') || (first === "'" && last === "'") || (first === "`" && last === "`")) {
      text = text.slice(1, -1).trim();
      continue;
    }
    break;
  }
  const rest = homeRest(text.replace(/\\/g, "/"));
  if (rest === null) return false;
  const lower = rest.toLowerCase();
  return PROTECTED_SEGMENTS.some((segment) => lower === segment || lower.startsWith(segment + "/"));
}

const PATCH_HEADER = /^\*\*\* (?:Add File|Update File|Delete File|Move to):[ \t]*(.+)$/gm;

function isProtectedPatch(text: string): boolean {
  for (const match of text.matchAll(PATCH_HEADER)) {
    if (isProtectedPath(match[1])) return true;
  }
  return false;
}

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
    let selectedKey = "";
    let selected: unknown = "";
    for (const key of ["file_path", "path", "filePath", "patch"]) {
      const value = input?.[key];
      if (value) { selected = value; selectedKey = key; break; }
    }
    if (typeof selected !== "string") return null;
    const blocked = selectedKey === "patch" ? isProtectedPatch(selected) : isProtectedPath(selected);
    if (blocked) return REASON_PROTECTED;
  }
  return null;
}

export default {
  id: "engentic-one-way-door-guard",
  async setup(ctx: any) {
    ctx.tool.hook("execute.before", async (event: any) => {
      const reason = inspectToolEvent(event?.tool ?? "", event?.input ?? {});
      if (reason) {
        throw new Error(`${reason}${DENY_SUFFIX}`);
      }
    });
  },
};
