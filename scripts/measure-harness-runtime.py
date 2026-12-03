#!/usr/bin/env python3
"""Per-harness runtime cache and token-telemetry probe (Python 3 stdlib, read-only).

Measures actual runtime cache metrics independently for Claude Code, Codex, and OpenCode
from structured local usage exports or log files without assuming parity across harnesses.
Reports 'unmeasured' explicitly whenever telemetry fields are absent.
"""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any


def _first_int(record: dict[str, Any], *keys: str) -> int:
    for k in keys:
        val = record.get(k)
        if val is not None:
            return int(val)
    return 0


def summarize_claude_usage(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize Anthropic usage records (input_tokens, cache_creation_input_tokens, cache_read_input_tokens)."""
    inp = sum(_first_int(r, "input_tokens") for r in records)
    cr = sum(_first_int(r, "cache_creation_input_tokens") for r in records)
    rd = sum(_first_int(r, "cache_read_input_tokens") for r in records)
    total = inp + cr + rd
    return {
        "harness": "claude-code",
        "turns": len(records),
        "input_tokens": inp,
        "cache_creation_input_tokens": cr,
        "cache_read_input_tokens": rd,
        "cache_read_ratio": round(rd / total, 4) if total > 0 else None,
        "status": "measured" if total > 0 else "unmeasured",
    }


def summarize_codex_usage(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize OpenAI Responses API usage records (input_tokens, cached_tokens)."""
    inp = sum(_first_int(r, "input_tokens") for r in records)
    cached = 0
    for r in records:
        if r.get("cached_tokens") is not None:
            cached += int(r["cached_tokens"])
        else:
            details = r.get("input_tokens_details") or {}
            if isinstance(details, dict) and details.get("cached_tokens") is not None:
                cached += int(details["cached_tokens"])
    return {
        "harness": "codex",
        "turns": len(records),
        "input_tokens": inp,
        "cached_tokens": cached,
        "cache_read_ratio": round(cached / inp, 4) if inp > 0 else None,
        "status": "measured" if inp > 0 else "unmeasured",
    }


def summarize_opencode_usage(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize OpenCode provider usage records (prompt_tokens, cached_tokens / cache_read)."""
    inp = sum(_first_int(r, "prompt_tokens", "input_tokens") for r in records)
    cached = sum(_first_int(r, "cached_tokens", "cache_read", "cache_read_input_tokens") for r in records)
    return {
        "harness": "opencode",
        "turns": len(records),
        "input_tokens": inp,
        "cached_tokens": cached,
        "cache_read_ratio": round(cached / inp, 4) if inp > 0 else None,
        "status": "measured" if inp > 0 else "unmeasured",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize per-harness runtime KV-cache telemetry.")
    parser.add_argument("--harness", choices=["claude-code", "codex", "opencode"], required=True)
    parser.add_argument("--usage-json", type=pathlib.Path, required=True, help="JSON list of turn usage dicts")
    args = parser.parse_args(argv)

    records = json.loads(args.usage_json.read_text(encoding="utf-8"))
    if args.harness == "claude-code":
        out = summarize_claude_usage(records)
    elif args.harness == "codex":
        out = summarize_codex_usage(records)
    else:
        out = summarize_opencode_usage(records)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
