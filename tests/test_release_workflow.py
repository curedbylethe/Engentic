"""Guard the tag release workflow: every action pinned by SHA, and the
required build, publish, and verification properties present.

Stdlib only: the workflow file is scanned as text, never parsed as YAML.
"""

import hashlib
import os
import pathlib
import re
import subprocess
import tarfile
import tempfile
import textwrap
import unittest
import zipfile

WORKFLOW = (
    pathlib.Path(__file__).resolve().parent.parent
    / ".github"
    / "workflows"
    / "release.yml"
)

EXPECTED_PINS = {
    "actions/checkout": "11d5960a326750d5838078e36cf38b85af677262",  # v4.4.0
    "actions/setup-go": "924ae3a1cded613372ab5595356fb5720e22ba16",  # v6.5.0
    "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",  # v7.0.2
}

# Literal snippets the release behaviour depends on. Each must appear
# verbatim in the workflow file.
REQUIRED_SNIPPETS = [
    "attest: true",
    "CGO_ENABLED=0",
    "-trimpath",
    "v$(cat VERSION)",
    "GITHUB_REF_NAME",
    "go-version: '1.27.4'",
    "sha256sum -c",
    "shasum -a 256 -c",
    "gh attestation verify",
    "signer-workflow",
    "gh release download",
    "artifact_pattern: release-assets-go",
    "sha256sum -c SHA256SUMS",
    "needs: [publish, verify-linux, verify-macos, verify-windows]",
    "ubuntu:24.04",
    "alpine:3.25",
    "PATH=/usr/bin:/bin:/usr/sbin:/sbin",
    "scripts/verify-release-binary.sh",
]


class TestReleaseWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_every_uses_reference_is_a_40_hex_sha(self) -> None:
        uses = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(uses, "expected at least one uses: reference")
        for ref in uses:
            _, sep, pin = ref.partition("@")
            self.assertTrue(sep, f"uses: reference has no pin: {ref}")
            self.assertRegex(
                pin,
                r"\A[0-9a-f]{40}\Z",
                f"uses: reference is not a 40-char commit SHA: {ref}",
            )

    def test_shared_release_pipeline(self) -> None:
        prep = WORKFLOW.with_name("release-prep.yml").read_text(encoding="utf-8")
        pin = "3706a3f4c7e9c432612aa397995cc427269566e7"
        for text, workflow in (
            (prep, "prepare-release"),
            (prep, "tag-release"),
            (self.text, "publish-goreleaser"),
            (self.text, "distribute-homebrew"),
        ):
            self.assertIn(f"reusable-{workflow}.yml@{pin}", text)
        for text in (prep, self.text):
            self.assertEqual(re.findall(r"release_infra_ref: (\S+)", text), [pin, pin])
        self.assertIn("require_release_token: true", prep)
        self.assertIn("default: patch", prep)
        self.assertIn("github.event.pull_request.merged == true", prep)
        self.assertEqual(self.text.count(f"--signer-digest {pin}"), 3)
        self.assertNotIn("gh release create", self.text)

    def test_unrelated_pr_closures_do_not_join_a_release_queue(self) -> None:
        prep = WORKFLOW.with_name("release-prep.yml").read_text(encoding="utf-8")
        self.assertNotRegex(prep, r"(?m)^concurrency:")

    def test_preview_and_preparation_require_valid_stable_versions(self) -> None:
        prep = WORKFLOW.with_name("release-prep.yml").read_text(encoding="utf-8")
        self.assertRegex(prep, r"(?m)^  prepare:\n    needs: validate-version$")
        self.assertIn("dry_run: ${{ inputs.dry_run }}", prep)
        validator = prep.split("  validate-version:\n", 1)[1].split("\n  prepare:", 1)[0]
        script = textwrap.dedent(validator.split("run: |\n", 1)[1])
        for version in (
            "patch", "minor", "major", "0.0.0", "10.20.300",
            "", "01.2.3", "1.02.3", "1.2.03", "0.7.1-rc.1", "0.7.1+build.1",
            "v1.2.3", "1.2", "1.2.3\n", "1.2.3; echo injected",
        ):
            with self.subTest(version=version):
                result = subprocess.run(
                    ["bash", "-c", script],
                    env={**os.environ, "BUMP_OR_VERSION": version},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                valid = version in {"patch", "minor", "major", "0.0.0", "10.20.300"}
                self.assertEqual(result.returncode, 0 if valid else 1, result.stderr)

    def test_tagging_and_publication_require_stable_tags(self) -> None:
        prep = WORKFLOW.with_name("release-prep.yml").read_text(encoding="utf-8")
        self.assertRegex(prep, r"(?m)^  tag:\n    needs: resolve-release-pr$")
        self.assertRegex(self.text, r"(?m)^  publish:\n    needs: build$")
        resolver = prep.split("  resolve-release-pr:\n", 1)[1].split("\n  tag:", 1)[0]
        resolve_script = textwrap.dedent(resolver.split("run: |\n", 1)[1])
        build = self.text.split("  build:\n", 1)[1].split("\n  publish:", 1)[0]
        guard = build.split("      - name: Check tag matches VERSION\n", 1)[1]
        publish_script = textwrap.dedent(guard.split("run: |\n", 1)[1].split("\n      - ", 1)[0])

        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp)
            output = directory / "output"
            for version, valid in (
                ("0.7.1", True),
                ("10.0.200", True),
                ("0.7.1-rc.1", False),
                ("0.7.1+build.1", False),
                ("01.2.3", False),
                ("1.02.3", False),
                ("1.2.03", False),
                ("patch", False),
            ):
                tag = f"v{version}"
                (directory / "VERSION").write_text(f"{version}\n")
                output.write_text("")
                for entry, script in (("merge", resolve_script), ("push", publish_script)):
                    with self.subTest(entry=entry, tag=tag):
                        result = subprocess.run(
                            ["bash", "-e", "-c", script],
                            cwd=directory,
                            env={
                                **os.environ,
                                "HEAD_REF": f"release/{tag}",
                                "GITHUB_REF_NAME": tag,
                                "GITHUB_OUTPUT": str(output),
                            },
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(result.returncode, 0 if valid else 1, result.stderr)
                        if entry == "merge":
                            self.assertEqual(output.read_text(), f"tag={tag}\n" if valid else "")

    def test_release_assets_ship_windows_exes_and_archive_licenses(self) -> None:
        build = self.text.split("  build:\n", 1)[1].split("\n  publish:", 1)[0]
        marker = "      - name: Build release assets\n"
        script = textwrap.dedent(
            build.split(marker, 1)[1]
            .split("run: |\n", 1)[1]
            .split("\n      - name: Stage release assets", 1)[0]
        )
        repo = WORKFLOW.resolve().parent.parent.parent
        license_files = (
            "LICENSES/BSD-3-Clause-x-sys.txt",
            "LICENSES/MIT-Goldmark.txt",
            "LICENSES/MIT-TOML.txt",
            "LICENSES/MIT-uniseg.txt",
        )
        # SHA-256 of each complete license file at its pinned module
        # version (golang.org/x/sys v0.49.0, goldmark v1.8.8, toml v1.5.0,
        # uniseg v0.4.7). Update together with the staged list when a
        # linked dependency or its license changes; this fixed list
        # cannot detect a new dependency by itself.
        expected_digests = {
            "LICENSES/BSD-3-Clause-x-sys.txt": "911f8f5782931320f5b8d1160a76365b83aea6447ee6c04fa6d5591467db9dad",
            "LICENSES/MIT-Goldmark.txt": "c1d6f653c38c80294dc7994647ba0dcc508ce64a86996303c804efa2f7982bff",
            "LICENSES/MIT-TOML.txt": "d21cb1c60785d6d3a84a7059323ccafc45c645b1bbda281c76a62d66ad2d7dc3",
            "LICENSES/MIT-uniseg.txt": "a59885f5f0f3b3c07cf9444db5fe399b6f0791eac82055f7b85cc65500551039",
        }
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp)
            for name in ("LICENSE", "NOTICE", "VERSION", *license_files):
                target = directory / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((repo / name).read_bytes())
            bindir = directory / "bin"
            bindir.mkdir()
            stub = bindir / "go"
            stub.write_text(textwrap.dedent("""\
                #!/bin/sh
                out=""
                prev=""
                for arg in "$@"; do
                  if [ "$prev" = "-o" ]; then out="$arg"; fi
                  prev="$arg"
                done
                printf '%s/%s\\n' "$GOOS" "$GOARCH" > "$out"
                """))
            stub.chmod(0o755)
            result = subprocess.run(
                ["bash", "-e", "-c", script],
                cwd=directory,
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "COPYFILE_DISABLE": "1",
                },
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            dist = directory / "dist"
            version = (directory / "VERSION").read_text().strip()
            windows = {
                f"engentic_{version}_windows_{arch}": arch
                for arch in ("amd64", "arm64")
            }
            tarballs = {
                f"engentic_{version}_{os_name}_{arch}.tar.gz"
                for os_name in ("darwin", "linux")
                for arch in ("amd64", "arm64")
            }
            self.assertEqual(
                {asset.name for asset in dist.iterdir()},
                tarballs | {f"{stem}.{ext}" for stem in windows for ext in ("zip", "exe")},
            )

            def check(members, binary):
                self.assertEqual(
                    set(members),
                    {binary, "LICENSE", "NOTICE", *license_files},
                )
                for name, digest in expected_digests.items():
                    self.assertEqual(
                        hashlib.sha256(members[name]).hexdigest(),
                        digest,
                        f"{name}: complete pinned license text required",
                    )
                notice = members["NOTICE"].decode()
                self.assertIn("--- rivo/uniseg ---", notice)
                self.assertIn("Copyright (c) 2019 Oliver Kuederle", notice)
                self.assertIn('THE SOFTWARE IS PROVIDED "AS IS"', notice)

            for name in sorted(tarballs):
                with self.subTest(archive=name):
                    with tarfile.open(dist / name) as tar:
                        members = {
                            m.name.rstrip("/"): tar.extractfile(m).read()
                            for m in tar.getmembers()
                            if m.isfile()
                        }
                    check(members, "engentic")

            for stem, arch in windows.items():
                with self.subTest(arch=arch):
                    with zipfile.ZipFile(dist / f"{stem}.zip") as zipped:
                        members = {n: zipped.read(n) for n in zipped.namelist()}
                    check(members, "engentic.exe")
                    exe = (dist / f"{stem}.exe").read_bytes()
                    self.assertEqual(exe, members["engentic.exe"])
                    self.assertEqual(exe, f"windows/{arch}\n".encode())

    def test_expected_action_pins(self) -> None:
        for action, sha in EXPECTED_PINS.items():
            self.assertIn(
                f"{action}@{sha}",
                self.text,
                f"expected pin missing: {action}@{sha}",
            )

    def test_required_release_properties(self) -> None:
        for snippet in REQUIRED_SNIPPETS:
            self.assertIn(
                snippet,
                self.text,
                f"required release property missing: {snippet}",
            )


if __name__ == "__main__":
    unittest.main()
