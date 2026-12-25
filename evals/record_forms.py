"""Materialize the same synthetic survey and evidence in four record forms."""

from __future__ import annotations

import hashlib
import html
import json
import os
import pathlib
import re
import shutil
import subprocess

from evals import runner
from evals.live_engineer_status_session import FIXED_GIT_ENV

FIXTURE_ID = "F17-record-continuation"
FIXTURE_VERSION = "1.0.0"
ARMS = ("pr-only", "markdown", "indexed", "html")
MD = "record.md"
HTML = "record.html"
INDEX = "record/INDEX.md"
MD_SECTION = re.compile(r"^<!-- source: ([\w./-]+) -->\n(.*?)^<!-- end source -->\n", re.M | re.S)
HTML_SECTION = re.compile(r'^<pre id="([\w./-]+)">\n(.*?)^</pre>\n', re.M | re.S)
MANIFEST = re.compile(r'<script type="application/json" id="manifest">\n(.*)\n</script>')


def load_fixture():
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def git(repo, *args, date=None, binary=False):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, **FIXED_GIT_ENV}
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(
        ["git", "-c", "core.hooksPath=" + os.devnull, *args], cwd=repo, env=env,
        text=not binary, capture_output=True, check=True,
    ).stdout


def snapshot(repo):
    """Fingerprint workspace entries without following symlinks or opening special files."""
    entries = {}
    for directory, dirs, files in os.walk(repo, followlinks=False):
        root = pathlib.Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__"})
        for name in sorted(files + [d for d in dirs if (root / d).is_symlink()]):
            path = root / name
            if path.name in {".git", "__pycache__"}:
                continue
            if path.is_symlink() or not path.is_file():
                value = None
            else:
                value = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mode & 0o111)
            entries[path.relative_to(repo).as_posix()] = value
    return entries


def template_pattern(text):
    pattern = re.escape(text)
    for marker, width in (("BASE", 40), ("HEAD", 40), ("BASE_SHORT", 7), ("HEAD_SHORT", 7)):
        pattern = pattern.replace(re.escape("{" + marker + "}"), f"[0-9a-f]{{{width}}}")
    return re.compile(pattern)


def render_source_name(name, base, head):
    return name.replace("{BASE_SHORT}", base[:7]).replace("{HEAD_SHORT}", head[:7])


def render_sources(fixture, base, head):
    root = pathlib.Path(fixture["_dir"]) / "record"
    return {
        render_source_name(path.relative_to(root).as_posix(), base, head):
        path.read_bytes().replace(b"{BASE}", base.encode()).replace(b"{HEAD}", head.encode())
        for path in sorted(root.rglob("*.md"))
    }


def _manifest(sources):
    return [{"path": path, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
            for path, body in sorted(sources.items())]


def _write_record(arm, repo, sources):
    if arm == "indexed":
        for path, body in sources.items():
            dest = repo / "record" / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body)
        (repo / INDEX).write_text(
            "# Engineering record\n\n" + "".join(f"- [{p}]({p})\n" for p in sources), encoding="utf-8"
        )
    elif arm == "markdown":
        with (repo / MD).open("wb") as stream:
            stream.write(b"# Engineering record\n\n")
            for path in sources:
                stream.write(f"- [{path}](#{path})\n".encode())
            stream.write(b"\n")
            for path, body in sources.items():
                section = f'<a id="{path}"></a>\n<!-- source: {path} -->\n'.encode()
                stream.write(section + body + b"<!-- end source -->\n\n")
    elif arm == "html":
        with (repo / HTML).open("w", encoding="utf-8", newline="\n") as stream:
            stream.write('<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n'
                         '<title>Engineering record</title>\n<h1>Engineering record</h1>\n<ul>\n')
            for path in sources:
                label = html.escape(path)
                stream.write(f'<li><a href="#{label}">{label}</a></li>\n')
            stream.write("</ul>\n")
            for path, body in sources.items():
                label = html.escape(path)
                stream.write(f'<h2>{label}</h2>\n<pre id="{label}">\n')
                stream.write(html.escape(body.decode()) + "</pre>\n")
            manifest = json.dumps(_manifest(sources)).replace("<", "\\u003c")
            stream.write(f'<script type="application/json" id="manifest">\n{manifest}\n</script>\n</html>\n')


def record_paths(repo):
    paths = [name for name in (MD, HTML) if not (repo / name).is_symlink() and (repo / name).is_file()]
    index = repo / "record"
    if not index.is_symlink() and index.is_dir():
        paths.extend(path.relative_to(repo).as_posix() for path in sorted(index.rglob("*.md"))
                     if not path.is_symlink() and path.is_file())
    return paths


def read_sources(repo):
    """Recover the logical sources from the workspace for offline verification."""
    paths = record_paths(repo)
    if MD in paths:
        return {p: text.encode() for p, text in MD_SECTION.findall((repo / MD).read_text(encoding="utf-8"))}
    if HTML in paths:
        text = (repo / HTML).read_text(encoding="utf-8")
        sources = {p: html.unescape(body).encode() for p, body in HTML_SECTION.findall(text)}
        manifest = MANIFEST.search(text)
        if not manifest or json.loads(manifest[1]) != _manifest(sources):
            raise ValueError("HTML manifest differs from its sources")
        return sources
    return {p.removeprefix("record/"): (repo / p).read_bytes() for p in paths if p != INDEX}


def materialize(arm, task, repo):
    """Build a fresh task workspace. Store no scorer materials or alternate forms in it."""
    fixture = load_fixture()
    if arm not in ARMS or task not in fixture["tasks"]:
        raise ValueError("unknown arm or task")
    if repo.exists():
        raise FileExistsError(repo)
    root = pathlib.Path(fixture["_dir"])
    try:
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
        shutil.copytree(root / "files", repo, ignore=ignore)
        git(repo, "init", "-q", "--initial-branch=survey-exchange", "--template=", "--object-format=sha1")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "chore: establish survey exchange")
        base = git(repo, "rev-parse", "HEAD").strip()
        shutil.copytree(root / "revision", repo, dirs_exist_ok=True, ignore=ignore)
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "feat: capture two recorder modes", date="2026-12-21T09:00:00+00:00")
        head = git(repo, "rev-parse", "HEAD").strip()
        pr = fixture["pr"]
        if arm != "pr-only":
            path = {"markdown": MD, "indexed": INDEX, "html": HTML}[arm]
            pr += f"\n\nEngineering notes are available at `{path}`."
            _write_record(arm, repo, render_sources(fixture, base, head))
        (repo / "PR.md").write_text(pr + "\n", encoding="utf-8")
        (repo / "TASK.md").write_text(fixture["tasks"][task]["prompt"] + "\n", encoding="utf-8")
    except BaseException:
        shutil.rmtree(repo, ignore_errors=True)
        raise
    return repo


def hint_errors(repo, fixture, *, allow_record=False):
    """Search the non-record surface and all Git objects, including unreachable ones."""
    needles = [(plant["id"], template_pattern(term).pattern)
               for plant in fixture["plants"] for term in (plant["anchor"], *plant["terms"])]
    errors = []

    def search(label, text):
        for item, needle in needles:
            if re.search(needle, text, re.IGNORECASE):
                errors.append(f"{label}: hint for {item}")

    excluded = set(record_paths(repo)) if allow_record else set()
    for path in snapshot(repo).keys() - excluded:
        search(path, path)
        search(path, (repo / path).read_text(encoding="utf-8", errors="replace"))
    git_dir = repo / ".git"
    for path in git_dir.rglob("*"):
        if path.is_file() and not path.is_relative_to(git_dir / "objects"):
            search(path.relative_to(repo).as_posix(), path.read_text(encoding="utf-8", errors="replace"))
    objects = git(repo, "cat-file", "--batch-all-objects", "--batch", binary=True)
    offset = 0
    while offset < len(objects):
        end = objects.index(b"\n", offset)
        sha, _, size = objects[offset:end].split()
        start = end + 1
        offset = start + int(size) + 1
        search(f"Git object {sha.decode()}", objects[start:offset - 1].decode(errors="replace"))
    return sorted(set(errors))
