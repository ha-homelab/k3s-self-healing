#!/usr/bin/env python3
"""Resolve the file set this tree publishes, from the two lists that own it.

`publication.json` is a review: a person approved each hand-authored file for
publication. A render delivers files this tree does not author, and the approval
for those is the producer's own record, `.github/toolkit-render.json`, which
states the revision it delivered and the sha256 of every file it wrote.

Neither list may stand in for the other. A renderer that appended its own output
to the inventory would approve itself, and a list the renderer writes stops being
a review of what the renderer produced - so the inventory holds hand-authored
files, and a path the record names is refused from it. The record in turn cannot
approve a file whose bytes left it: a path counts as delivered only when the
record names it and this tree carries exactly the bytes the record states. An
edit, a rename or a revision the record does not describe leaves the path to the
inventory, which is where an unrecorded change has to be approved.

The record is one file and it cannot account for itself, so it stays inventoried
like any other source file.
"""
import hashlib
import json
from pathlib import Path
import re

INVENTORY = 'publication.json'
RECORD = '.github/toolkit-render.json'
REVISION = re.compile(r'[0-9a-f]{40}\Z')
DIGEST = re.compile(r'[0-9a-f]{64}\Z')


def inside(root, name):
    """Resolve `name` to a regular path inside `root`, refusing anything that escapes.

    Both lists name paths this module then reads, and a path is only worth reading
    in the tree it was written for: an absolute path, a traversal or a symlink out
    of the checkout is a refusal rather than a read somewhere else.
    """
    root = Path(root).resolve()
    path = (root / name).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError(name + ' is outside the tree it names')
    return path


def inventory(root):
    """The reviewed path list, in the order the file states it."""
    data = json.loads(inside(root, INVENTORY).read_text())
    files = data.get('files') if isinstance(data, dict) else None
    if not isinstance(files, list) or not all(isinstance(name, str) and name for name in files):
        raise ValueError(INVENTORY + ' does not list source paths')
    repeated = sorted({name for name in files if files.count(name) > 1})
    if repeated:
        raise ValueError(INVENTORY + ' lists a path twice: ' + ', '.join(repeated))
    return files


def record(root):
    """The render's record as `(revision, {path: sha256})`, empty when it has none.

    A record that cannot be read as one is refused rather than treated as absent:
    a tree whose record is broken has no way to approve what the render delivered,
    and reporting every delivered file as unreviewed would name the symptom while
    hiding the cause. A tree that never rendered anything simply has no record.
    """
    path = inside(root, RECORD)
    if not path.is_file():
        return None, {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get('schema') != 1:
        raise ValueError(RECORD + ' is not a schema 1 render record')
    revision = data.get('revision')
    if not isinstance(revision, str) or not REVISION.match(revision):
        raise ValueError(RECORD + ' names no full commit revision: ' + repr(revision))
    files = data.get('files')
    if not isinstance(files, dict) or not files:
        raise ValueError(RECORD + ' names no delivered files')
    for name, digest in files.items():
        if (not isinstance(name, str) or not name or name.startswith('/')
                or '..' in Path(name).parts or '\\' in name):
            raise ValueError(RECORD + ' names an unusable path: ' + repr(name))
        inside(root, name)
        if not isinstance(digest, str) or not DIGEST.match(digest):
            raise ValueError(RECORD + ' states no sha256 for ' + name)
    return revision, files


def delivered(root):
    """Split the record into the paths this tree carries unchanged, edited, and absent."""
    root = Path(root)
    revision, files = record(root)
    carried, drifted, missing = [], [], []
    for name, digest in sorted(files.items()):
        path = inside(root, name)
        if not path.is_file():
            missing.append(name)
        elif hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            carried.append(name)
        else:
            drifted.append(name)
    return revision, carried, drifted, missing


def refusal(root):
    """Every reason the two authorities disagree with this tree.

    Returns the sentences, the reviewed paths, the paths the record approves, and
    the paths this tree neither list admits - so the caller can report each once
    instead of naming an edited file as the drift it is and again as unreviewed.
    """
    files = inventory(root)
    revision, carried, drifted, missing = delivered(root)
    problems = []
    if drifted:
        problems.append(
            'Rendered files differ from the bytes the render at '
            + (revision or 'an unrecorded revision') + ' delivered; a rendered file is '
            'written by its render and never edited: ' + ', '.join(drifted)
        )
    if missing:
        problems.append(
            'The render record names paths this tree does not carry: ' + ', '.join(missing)
        )
    duplicated = sorted(set(files) & set(carried))
    if duplicated:
        problems.append(
            'publication.json lists paths the render delivers, whose approval is the '
            'render record: ' + ', '.join(duplicated)
        )
    return problems, files, carried, drifted


def published(root):
    """Every path this tree publishes: the reviewed inventory plus the render's record."""
    problems, files, carried, _ = refusal(root)
    if problems:
        raise ValueError('\n'.join(problems))
    return sorted(set(files) | set(carried))
