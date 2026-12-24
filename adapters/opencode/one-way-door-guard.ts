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

// Quote-aware tokeniser (not a shell parser), mirrored from the Go guard.
type Token = { kind: "word" | "sep" | "redir" | "dup"; val: string };

function scanQuoted(r: string[], i: number): [string, number] {
  const quote = r[i];
  let j = i + 1;
  let out = "";
  while (j < r.length && r[j] !== quote) {
    if (r[j] === "\\" && quote !== "'" && j + 1 < r.length && (r[j + 1] === quote || r[j + 1] === "\\")) {
      out += r[j + 1];
      j += 2;
      continue;
    }
    out += r[j];
    j++;
  }
  if (j < r.length) j++;
  return [out, j];
}

function isWordChar(c: string): boolean {
  return /[\w-]/.test(c);
}

function tokenizeShell(command: string): Token[] {
  const r = [...command];
  const tokens: Token[] = [];
  let i = 0;
  const isSpace = (c: string) => /[\s\x1c-\x1f\x85]/.test(c);
  while (i < r.length) {
    const c = r[i];
    if (isSpace(c)) { i++; continue; }
    if (c === "'" || c === '"' || c === "`") {
      const [text, next] = scanQuoted(r, i);
      tokens.push({ kind: "word", val: text });
      i = next;
      continue;
    }
    if (c === ";" || c === "\n") { tokens.push({ kind: "sep", val: ";" }); i++; continue; }
    if (c === "|" || c === "&") {
      if (c === "&" && r[i + 1] === ">") {
        tokens.push({ kind: "redir", val: "&>" });
        i += 2;
        if (r[i] === ">") i++;
        continue;
      }
      tokens.push({ kind: "sep", val: ";" });
      i += r[i + 1] === c ? 2 : 1;
      continue;
    }
    if (c >= "0" && c <= "9") {
      let j = i;
      while (j < r.length && r[j] >= "0" && r[j] <= "9") j++;
      if (r[j] === ">") {
        j++;
        if (r[j] === ">") j++;
        if (r[j] === "&") {
          j++;
          while (j < r.length && isWordChar(r[j])) j++;
          tokens.push({ kind: "dup", val: "" });
        } else {
          tokens.push({ kind: "redir", val: ">" });
        }
        i = j;
        continue;
      }
    }
    if (c === ">") {
      if (r[i + 1] === "&") {
        let j = i + 2;
        while (j < r.length && isWordChar(r[j])) j++;
        tokens.push({ kind: "dup", val: "" });
        i = j;
        continue;
      }
      if (r[i - 1] === "-" && (i < 2 || isSpace(r[i - 2]) || ";|&(".includes(r[i - 2]))) {
        tokens.push({ kind: "word", val: "->" });
        i++;
        continue;
      }
      tokens.push({ kind: "redir", val: ">" });
      i++;
      if (r[i] === ">") i++;
      continue;
    }
    if (c === "<") { i++; continue; }
    let out = "";
    while (i < r.length) {
      const ch = r[i];
      if (isSpace(ch) || ";|&<>\n".includes(ch)) break;
      if (ch === "'" || ch === '"' || ch === "`") {
        const [text, next] = scanQuoted(r, i);
        out += text;
        i = next;
        continue;
      }
      if (ch === "\\" && i + 1 < r.length && (isSpace(r[i + 1]) || "\"'`;|&<>".includes(r[i + 1]))) {
        out += r[i + 1];
        i += 2;
        continue;
      }
      out += ch;
      i++;
    }
    tokens.push({ kind: "word", val: out });
  }
  return tokens;
}

function isAssignment(word: string): boolean {
  const eq = word.indexOf("=");
  if (eq <= 0) return false;
  return /^[\p{L}\p{N}_]+$/u.test(word.slice(0, eq));
}

function baseCommand(word: string): string {
  const trimmed = word.replace(/^\(+/, "").replace(/\\/g, "/");
  const idx = trimmed.lastIndexOf("/");
  return (idx >= 0 ? trimmed.slice(idx + 1) : trimmed).toLowerCase();
}

function segmentWritesProtected(words: string[]): boolean {
  let idx = 0;
  while (idx < words.length) {
    const base = baseCommand(words[idx]);
    if (isAssignment(words[idx])) { idx++; continue; }
    if (base === "sudo" || base === "env" || base === "command" || base === "time") {
      idx++;
      if (base === "env") while (idx < words.length && isAssignment(words[idx])) idx++;
      continue;
    }
    break;
  }
  if (idx >= words.length) return false;
  const verb = baseCommand(words[idx]);
  const args = words.slice(idx + 1);
  const positional: string[] = [];
  let afterDashDash = false;
  for (const arg of args) {
    if (afterDashDash) positional.push(arg);
    else if (arg === "--") afterDashDash = true;
    else if (arg.startsWith("-") && arg !== "-") { /* option */ }
    else positional.push(arg);
  }
  const anyProtected = () => positional.some((pos) => isProtectedPath(pos));
  switch (verb) {
    case "cp":
    case "mv":
      return positional.length >= 2 && isProtectedPath(positional[positional.length - 1]);
    case "ln": {
      // Only forced link creation overwrites a destination (legacy regex
      // required -sf/-f); plain `ln -s` to a fresh link name stays allowed.
      const forced = args.some((arg) => arg === "-f" || arg === "-sf");
      return forced && positional.length >= 2 && isProtectedPath(positional[positional.length - 1]);
    }
    case "rm":
    case "tee":
      return anyProtected();
    case "sed":
      if (args.some((arg) => arg === "-i" || arg.startsWith("-i.") || arg === "--in-place" || arg.startsWith("--in-place="))) {
        return anyProtected();
      }
  }
  return false;
}

function shellWritesProtected(command: string): boolean {
  const tokens = tokenizeShell(command);
  for (let idx = 0; idx < tokens.length; idx++) {
    if (tokens[idx].kind !== "redir") continue;
    for (let j = idx + 1; j < tokens.length; j++) {
      if (tokens[j].kind === "sep") break;
      if (tokens[j].kind === "word") {
        if (isProtectedPath(tokens[j].val)) return true;
        break;
      }
    }
  }
  let words: string[] = [];
  const flush = () => {
    const hit = segmentWritesProtected(words);
    words = [];
    return hit;
  };
  for (const tok of tokens) {
    if (tok.kind === "sep") {
      if (flush()) return true;
    } else if (tok.kind === "word") {
      words.push(tok.val);
    }
  }
  return flush();
}

export function inspectToolEvent(toolName: string, input: Record<string, unknown>): string | null {
  const tool = String(toolName || "").toLowerCase();
  if (SHELL_TOOLS.has(tool)) {
    const cmd = typeof input?.command === "string" ? input.command : "";
    for (const p of SHELL_PATTERNS) {
      if (p.re.test(cmd)) return p.reason;
    }
    if (cmd !== "" && shellWritesProtected(cmd)) return REASON_SHELL;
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
