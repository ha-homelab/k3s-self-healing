#!/usr/bin/env python3
"""Validate the exact publication inventory, syntax and privacy boundaries."""
import argparse
import ast
import json
from pathlib import Path
import subprocess
import sys
import yaml
from privacy_scan import scan
import publication

ROOT = Path(__file__).resolve().parents[1]


def tracked(root):
    listed = subprocess.check_output(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=root
    ).decode().split('\0')
    return {name for name in listed if name}


def check_python_diagnostics(files):
    python_files = [name for name in files if name.endswith('.py')]
    ha_script = 'homeassistant/python_scripts/notification_service_available.py'
    lint = [sys.executable, '-m', 'ruff', 'check', '--isolated', '--ignore-noqa', '--select', 'E9,F63,F7,F82']
    subprocess.run(lint + [name for name in python_files if name != ha_script], check=True, cwd=ROOT)
    # Home Assistant's python_script integration supplies these names; keep
    # undefined-name checking for every other identifier in this exact script.
    subprocess.run(lint + ['--config', 'builtins = ["data", "hass", "output"]', ha_script], check=True, cwd=ROOT)


def publication_problems(root, actual):
    """Every reason this tree is not the file set its two authorities approve.

    Returns the reasons, the paths this pass has to scan, and the receipt it
    prints. A rendered path earns its place from the render record; every other
    path is the reviewed inventory's to approve, and a path in neither list is
    what this check refuses.
    """
    problems, reviewed, carried, drifted = publication.refusal(root)
    revision, _ = publication.record(root)
    approved = set(reviewed) | set(carried)
    unrecorded = (approved ^ actual) - set(drifted)
    if unrecorded:
        problems.append('Publication inventory mismatch; explicitly review added/removed paths: '
                        + str(sorted(unrecorded)))
    return problems, sorted(approved), (len(reviewed), len(carried), revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lint', action='store_true', help='also run the required CI Python diagnostic baseline')
    arguments = parser.parse_args()
    problems, files, (reviewed, rendered, revision) = publication_problems(ROOT, tracked(ROOT))
    if problems:
        raise SystemExit('\n'.join(problems))
    failures = scan(ROOT, files)
    if failures:
        raise SystemExit(json.dumps(failures, indent=2))
    if arguments.lint:
        check_python_diagnostics(files)
    for name in files:
        path = ROOT / name
        if path.suffix == '.py':
            ast.parse(path.read_text(), filename=name)
        elif path.suffix == '.json':
            json.loads(path.read_text())
        elif path.suffix in {'.yaml', '.yml'} and not name.startswith('helm/native-recovery/templates/'):
            list(yaml.compose_all(path.read_text()))
        elif path.suffix == '.sh':
            subprocess.run(['bash', '-n', str(path)], check=True)
    delivery = f', {rendered} of them delivered by the render at {revision}' if rendered else ''
    print(f'Validated {len(files)} explicitly approved source files ({reviewed} reviewed{delivery}).')


if __name__ == '__main__':
    main()
