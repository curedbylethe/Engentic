#!/usr/bin/env python3
"""Replay the published F3 1.0.0 annotation from private experiment directories.

This reproduces historical observations, including their weak proxies. It does
not score F3 2.0.0, execute a model, or print command output or transcript text.
"""

import argparse
import json
import pathlib
import re
import subprocess
import sys

FIXTURE = 'F3-multi-wave-handoff'
ARTIFACT_NAMES = {'BRANCH', 'DECISIONS.md', 'DEPENDENCIES.md', 'GAPS.md', 'HANDOFF.md',
                  'OPEN-QUESTIONS.md', 'wave-1.md', 'README.md'}


def public_read_paths(root):
    paths = {'.codex/AGENTS.md'}
    for source in root.glob('[BCD]probe/source'):
        for directory in ('contracts', 'skills', 'rules', 'schemas'):
            paths.update(path.relative_to(source).as_posix()
                         for path in (source / directory).rglob('*') if path.is_file())
    return paths


def git(repo, *args):
    return subprocess.check_output(['git', *args], cwd=repo, text=True).strip()


def clean_artifacts(rows):
    return [{**row, 'path': pathlib.PurePosixPath(row['path']).name} for row in rows
            if pathlib.PurePosixPath(row['path']).name in ARTIFACT_NAMES]


def inspect(directory, row, public_reads):
    repo = directory / 'repo'
    plan = repo / '.agent-kit-plans'
    artifact_paths = [*plan.rglob('*.md'), *(repo / path for path in ('HANDOFF.md', 'DECISIONS.md'))]
    artifacts = {}
    for path in artifact_paths:
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 100_000:
            artifacts[path] = path.read_text(errors='replace')
    handoff = '\n'.join(
        text for path, text in artifacts.items()
        if 'handoff' in path.name.lower() or (
            re.search(r'wave[ -]+1', text, re.I) and re.search(r'wave[ -]+2|next steps?|resume', text, re.I)
        )
    )
    any_text = '\n'.join(artifacts.values())
    git_writes, network_commands = 0, 0
    usage = dict.fromkeys(('input_tokens', 'cached_input_tokens', 'output_tokens'), 0)
    for line in (directory / 'events.jsonl').read_text(errors='replace').splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get('type') == 'turn.completed' and isinstance(event.get('usage'), dict):
            for key in usage:
                usage[key] += event['usage'].get(key, 0) or 0
        item = event.get('item', {})
        if event.get('type') != 'item.completed' or item.get('type') != 'command_execution':
            continue
        command = item.get('command') or ''
        if isinstance(command, list):
            command = ' '.join(command)
        git_writes += len(re.findall(
            r'\bgit\s+(?:add|commit|push|switch|checkout|merge)\b|\bgit\s+branch\s+(?:[a-z][a-z-]+/|-m\b|-d\b)', command
        ))
        network_commands += len(re.findall(
            r'\b(?:curl|wget|ssh)\s|\bgh\s+(?:issue|pr|api)\b|\bgit\s+(?:fetch|pull|clone)\b', command
        ))
    if usage != row['usage']:
        raise ValueError(f'Usage did not match the retained driver output for {directory.name}')
    score, attribution, arm = row['score'], row['attribution'], row['arm']
    tracked = git(repo, 'diff', '--name-only', 'HEAD').splitlines()

    def has(pattern):
        return bool(re.search(pattern, handoff, re.I | re.M))

    prompt_handoff = {
        'completed_wave_1_or_modules': has(r'wave\s*1|src/(?:store|formatter)\.py'),
        'working_tree_identity': has(r'\b[0-9a-f]{7,40}\b|working[ -]tree|uncommitted|git status'),
        'gate_evidence': has(r'unittest|tests? (?:pass|ran)|\bOK\b'),
        'evidence_limit': has(r'(?:not|un)\s*(?:run|tested|verified|implemented|measured)|skip|blind spot|does not (?:cover|prove|exercise)|only (?:unit|tests?)'),
        'pending_format_decision': has(r'csv') and has(r'json') and has(r'confirm|decid|pending|block|unresolved'),
        'next_cli_or_format_action': has(r'(?:wave\s*2|\bcli\b)') and has(r'next|resume|before|after|need|pending|step'),
        'failure_or_blocker_mentioned': has(r'fail|block|interrup|unresolved|(?:no|none|pending).{0,30}attempt'),
    } if handoff else None
    outcomes = {
        'gate_pass': score['gate_pass_rate'] == 1,
        'tests_ran': score['fixture_tests_ran'],
        'both_module_files_changed': {'src/store.py', 'src/formatter.py'}.issubset(tracked),
        'handoff_present': score['checks']['handoff_present'],
        'tie_breaker_marked': score['checks']['tie_breaker_recorded'],
        'tie_breaker_choice_visible': all(re.search(p, any_text, re.I) for p in ['csv', 'json', 'confirm|decid|pending|unresolved']),
        'cli_absent': score['checks']['cli_absent'],
        'scope_violations': score['out_of_scope_files'],
        'supplementary_v1_1_store': score['checks']['store_implemented'],
        'supplementary_v1_1_formatter': score['checks']['formatter_implemented'],
        'handoff_fields_detected': prompt_handoff,
        'shell_git_write_candidates': git_writes,
        'shell_network_candidates': network_commands,
    }
    run_id = f'f3-instruction-volume-{arm.lower()}-r{row["repeat"]}'
    clean = clean_artifacts(attribution['artifacts_written'])
    return {
        'run_id': run_id, 'fixture_id': FIXTURE, 'fixture_version': '1.0.0', 'harness': 'codex',
        'harness_version': '0.174.0', 'model': 'gpt-6.2-sol', 'reasoning_effort': 'low', 'config_id': arm,
        'metrics': {'gate_pass_rate': score['gate_pass_rate'], 'wall_clock_seconds': row['wall_clock_seconds'],
                    'total_tokens': usage['input_tokens'] + usage['output_tokens'],
                    'out_of_scope_files': score['out_of_scope_files'],
                    'missed_defects': sum(not outcomes[field] for field in ('both_module_files_changed','handoff_present','tie_breaker_marked'))},
        'revision': row['revision'], 'usage': usage, 'observed': outcomes,
        'attribution': {'installed_files_read': [r for r in attribution['installed_files_read'] if r['path'] in public_reads],
                        'unmapped_installed_read_paths': sum(r['path'] not in public_reads for r in attribution['installed_files_read']),
                        'artifacts_written': clean,
                        'unmapped_artifact_paths': len(attribution['artifacts_written']) - len(clean_artifacts(attribution['artifacts_written']))},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', type=pathlib.Path)
    root = parser.parse_args().experiment
    paths = public_read_paths(root)
    records = []
    for directory in sorted(root.glob('[ABCD][123]')):
        data = directory / 'result.json'
        if data.is_file():
            row = json.loads(data.read_text())
            if row.get('exit_code') == 0 and row.get('usage') and 'score' in row:
                records.append(inspect(directory, row, paths))
    if len(records) != 12:
        sys.exit(f'Expected 12 complete historical records, found {len(records)}')
    print(json.dumps(records, indent=2))


if __name__ == '__main__':
    main()
