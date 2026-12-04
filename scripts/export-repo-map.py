#!/usr/bin/env python3
"""On-demand, untracked HTML repository architecture map exporter from .codegraph/codegraph.db.

Uses Python 3 stdlib only (sqlite3, json, subprocess, html). Generates a self-contained,
offline HTML visualization for human inspection without requiring continuously tracked
docs/codemap/ artifacts in target repositories.

Concept inspired by Copybook clickable repo map (@Voxyz_ai, CC BY 4.0:
https://copybook.page/t/have-codex-build-a-clickable-map-of-your-repo), re-architected
to read existing Codegraph SQLite data on demand.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import defaultdict
from typing import Any


def _module_of(file_path: str) -> str:
    parts = pathlib.PurePosixPath(file_path).parts
    if len(parts) <= 1:
        return "(root)"
    if parts[0] in {"src", "crates", "packages", "apps"} and len(parts) >= 2:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def load_codegraph_summary(repo_dir: pathlib.Path, runner=subprocess.run) -> dict[str, Any]:
    db_path = repo_dir / ".codegraph" / "codegraph.db"
    if not db_path.is_file():
        raise FileNotFoundError(f"Missing Codegraph index: {db_path}. Run `codegraph init` first.")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        files = cur.execute("SELECT path, language, node_count FROM files ORDER BY path").fetchall()
        node_to_file = {
            nid: fpath
            for nid, fpath in cur.execute("SELECT id, file_path FROM nodes").fetchall()
        }
        raw_edges = cur.execute("SELECT source, target, kind, line FROM edges").fetchall()
    finally:
        conn.close()

    mod_files: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fpath, lang, ncount in files:
        mod_files[_module_of(fpath)].append({"path": fpath, "language": lang, "nodes": int(ncount or 0)})

    edge_counts: dict[tuple[str, str, str], dict[str, Any]] = {}
    for src, tgt, kind, line in raw_edges:
        sf = node_to_file.get(src)
        tf = node_to_file.get(tgt)
        if not sf or not tf:
            continue
        sm, tm = _module_of(sf), _module_of(tf)
        if sm == tm:
            continue
        key = (sm, tm, kind)
        rec = edge_counts.setdefault(key, {"from": sm, "to": tm, "kind": kind, "count": 0, "evidence": []})
        rec["count"] += 1
        if len(rec["evidence"]) < 5:
            ev = f"{sf}:{line}" if line else sf
            if ev not in rec["evidence"]:
                rec["evidence"].append(ev)

    cycles: list[str] = []
    try:
        cyc = runner(["codegraph", "cycles", str(repo_dir)], capture_output=True, text=True)
        if cyc.returncode != 0 and cyc.stdout.strip():
            cycles = [line.strip() for line in cyc.stdout.splitlines() if line.strip()]
    except FileNotFoundError:
        pass

    head_sha = "uncommitted"
    try:
        g = runner(["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
        if g.returncode == 0 and g.stdout.strip():
            head_sha = g.stdout.strip()
    except FileNotFoundError:
        pass

    nodes = [
        {
            "id": mod,
            "file_count": len(flist),
            "node_count": sum(x["nodes"] for x in flist),
            "languages": sorted({x["language"] for x in flist if x["language"]}),
            "files": [x["path"] for x in flist[:30]],
        }
        for mod, flist in sorted(mod_files.items())
    ]

    return {
        "repo": repo_dir.name,
        "head_sha": head_sha,
        "nodes": nodes,
        "edges": sorted(edge_counts.values(), key=lambda e: (-e["count"], e["from"], e["to"])),
        "cycles": cycles,
    }


def _repo_opts_into_aporia(repo_dir: pathlib.Path) -> bool:
    overlay = repo_dir / ".agents" / "workflow.md"
    if not overlay.is_file():
        return False
    return "design: aporia" in overlay.read_text(encoding="utf-8").lower()


def render_html(summary: dict[str, Any], theme: str = "neutral") -> str:
    payload = json.dumps(summary).replace("</", "<\\/").replace("<!--", "<\\!--")
    title = html_lib.escape(f"{summary['repo']} Architecture Map ({summary['head_sha']})")
    if theme == "aporia":
        css_vars = (
            ":root{--bg:#EDE4D3;--surface:#E0D8C8;--fg:#0D0D0D;--muted:#524F48;--border:#3A3A36;--accent:#B01E28;--rad:0px;"
            "--font-disp:'Russo One','Arial Black',system-ui,sans-serif;--font-body:'Golos Text',system-ui,sans-serif;--font-mono:'JetBrains Mono',monospace}"
        )
    else:
        css_vars = (
            ":root{--bg:#F7F7F5;--surface:#ECECE8;--fg:#161614;--muted:#575752;--border:#444440;--accent:#9E2A2B;--rad:0px;"
            "--font-disp:system-ui,sans-serif;--font-body:system-ui,sans-serif;--font-mono:ui-monospace,Menlo,monospace}"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
{css_vars}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:400 14.5px/1.5 var(--font-body)}}
header{{padding:16px 24px;border-bottom:1px solid var(--fg);display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}}
h1{{margin:0;font-family:var(--font-disp);font-size:18px;text-transform:uppercase;letter-spacing:-0.01em}}
.meta{{font-family:var(--font-mono);font-size:11px;text-transform:uppercase;letter-spacing:0.08em;color:var(--muted)}}
main{{max-width:1240px;margin:0 auto;padding:24px;display:grid;grid-template-columns:1.2fr 1fr;gap:20px}}
.box{{background:var(--surface);border:1px solid var(--border);padding:16px;border-radius:var(--rad)}}
input[type=search]{{width:100%;height:34px;padding:0 10px;border:1px solid var(--border);background:var(--bg);color:var(--fg);border-radius:2px;margin-bottom:12px}}
.item{{width:100%;text-align:left;padding:8px 10px;border:0;border-bottom:1px solid var(--border);background:none;color:var(--fg);cursor:pointer;display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:12px}}
.item[aria-selected=true]{{background:var(--bg);border-left:3px solid var(--accent);font-weight:700}}
.warn{{color:var(--accent);font-weight:600}}
ul{{margin:6px 0 0;padding-left:18px;font-family:var(--font-mono);font-size:12px}}
@media(max-width:860px){{main{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<header>
  <h1>{title}</h1>
  <span class="meta">On-demand Codegraph export · theme={html_lib.escape(theme)} · untracked artifact</span>
</header>
<main>
  <section class="box">
    <input id="q" type="search" placeholder="Filter modules or files" aria-label="Filter modules">
    <div id="mods" role="listbox"></div>
  </section>
  <aside id="detail" class="box" aria-live="polite"></aside>
</main>
<script>
const DATA = {payload};
let selected = DATA.nodes.length ? DATA.nodes[0].id : null;
const modsEl = document.getElementById("mods");
const detailEl = document.getElementById("detail");
const qEl = document.getElementById("q");

function esc(s) {{
  return String(s).replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}})[c]);
}}

function renderList() {{
  const q = qEl.value.trim().toLowerCase();
  const list = DATA.nodes.filter(n => !q || n.id.toLowerCase().includes(q) || n.files.some(f => f.toLowerCase().includes(q)));
  modsEl.innerHTML = list.map(n => `<button class="item" role="option" aria-selected="${{n.id===selected}}" data-id="${{esc(n.id)}}"><span>${{esc(n.id)}}</span><span>${{n.file_count}}f / ${{n.node_count}}n</span></button>`).join("") || "<p>No matching modules.</p>";
  modsEl.querySelectorAll(".item").forEach(b => b.addEventListener("click", () => {{ selected = b.dataset.id; renderList(); renderDetail(); }}));
}}

function renderDetail() {{
  const n = DATA.nodes.find(x => x.id === selected);
  if (!n) {{ detailEl.innerHTML = "<p>Select a module.</p>"; return; }}
  const outgoing = DATA.edges.filter(e => e.from === n.id);
  const incoming = DATA.edges.filter(e => e.to === n.id);
  detailEl.innerHTML = `
    <div class="meta">Module Inspector</div>
    <h2 style="margin:6px 0;font-family:var(--font-mono)">${{esc(n.id)}}</h2>
    <p class="meta">Files: ${{n.file_count}} · Symbols: ${{n.node_count}} · Languages: ${{esc(n.languages.join(", ") || "unknown")}}</p>
    ${{DATA.cycles.length ? `<p class="warn">Detected import cycles (${{DATA.cycles.length}}): ${{DATA.cycles.map(esc).join(" | ")}}</p>` : ""}}
    <div class="meta" style="margin-top:12px">Upstream Callers (${{incoming.length}})</div>
    <ul>${{incoming.map(e => `<li>${{esc(e.from)}} --[${{esc(e.kind)}} x${{e.count}}]--> ${{esc(e.to)}} (${{e.evidence.map(esc).join(", ")}})</li>`).join("") || "<li>none</li>"}}</ul>
    <div class="meta" style="margin-top:12px">Downstream Dependencies (${{outgoing.length}})</div>
    <ul>${{outgoing.map(e => `<li>${{esc(e.from)}} --[${{esc(e.kind)}} x${{e.count}}]--> ${{esc(e.to)}} (${{e.evidence.map(esc).join(", ")}})</li>`).join("") || "<li>none</li>"}}</ul>
    <div class="meta" style="margin-top:12px">Files (up to 30)</div>
    <ul>${{n.files.map(f => `<li>${{esc(f)}}</li>`).join("")}}</ul>`;
}}
qEl.addEventListener("input", renderList);
renderList();
renderDetail();
</script>
</body>
</html>
"""


def _safe_prefix(repo_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", repo_name).strip(".-")
    return cleaned or "repo"


def write_html_output(
    html_text: str,
    repo_name: str,
    output: pathlib.Path | None = None,
    force: bool = False,
) -> pathlib.Path:
    """Write HTML output safely with restrictive permissions (0600) and symlink/clobber protection."""
    data = html_text.encode("utf-8")
    if output is None:
        fd, tmp_name = tempfile.mkstemp(prefix=f"{_safe_prefix(repo_name)}-arch-map-", suffix=".html")
        out_path = pathlib.Path(tmp_name)
        try:
            try:
                os.fchmod(fd, 0o600)
            except (AttributeError, OSError):
                pass
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            try:
                os.chmod(out_path, 0o600)
            except OSError:
                pass
            return out_path
        except BaseException:
            if out_path.exists() or out_path.is_symlink():
                try:
                    out_path.unlink()
                except OSError:
                    pass
            raise

    out_path = output
    if out_path.is_symlink():
        raise OSError(f"Refusing to write to symlink output path: {out_path}")
    if out_path.is_dir():
        raise IsADirectoryError(f"Output path is a directory: {out_path}")
    if out_path.exists() and not force:
        raise FileExistsError(
            f"Refusing to overwrite existing output file: {out_path} (pass --force to overwrite)"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=out_path.parent, prefix=f".{out_path.name}.", suffix=".tmp")
    tmp_path = pathlib.Path(tmp_name)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if out_path.is_symlink():
            raise OSError(f"Refusing to write to symlink output path: {out_path}")
        if not force:
            try:
                os.link(tmp_path, out_path)
            except FileExistsError:
                raise FileExistsError(
                    f"Refusing to overwrite existing output file: {out_path} (pass --force to overwrite)"
                ) from None
            tmp_path.unlink()
        else:
            os.replace(tmp_path, out_path)
        try:
            os.chmod(out_path, 0o600)
        except OSError:
            pass
        return out_path
    except BaseException:
        if tmp_path.exists() or tmp_path.is_symlink():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export on-demand untracked HTML architecture map from Codegraph SQLite.")
    parser.add_argument("repo", nargs="?", type=pathlib.Path, default=pathlib.Path.cwd(), help="Target repository directory")
    parser.add_argument("-o", "--output", type=pathlib.Path, help="Output HTML path (default: unique private temp file)")
    parser.add_argument("--force", action="store_true", help="Allow overwriting an existing explicit --output file")
    parser.add_argument("--theme", choices=["auto", "aporia", "neutral"], default="auto", help="Styling theme")
    args = parser.parse_args(argv)

    repo_dir = args.repo.resolve()
    try:
        summary = load_codegraph_summary(repo_dir)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    theme = args.theme
    if theme == "auto":
        theme = "aporia" if _repo_opts_into_aporia(repo_dir) else "neutral"

    try:
        out_path = write_html_output(
            render_html(summary, theme=theme),
            repo_dir.name,
            output=args.output,
            force=args.force,
        )
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Exported on-demand map -> {out_path} ({len(summary['nodes'])} modules, {len(summary['edges'])} edges, theme={theme})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
