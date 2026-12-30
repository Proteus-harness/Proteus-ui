#!/usr/bin/env python3
"""One-way, offline import of the entire Rust module. Never parse client code."""
import argparse
import hashlib
import re
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
STAMP = 'SOURCE.sha256'


def inventory(folder):
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise SystemExit(f'Invalid folder: {folder}')
    files = {}
    for path in sorted(folder.rglob('*')):
        if path.is_symlink():
            raise SystemExit(f'Unexpected symlink: {path}')
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = path.read_bytes()
    return files


def digest(files):
    h = hashlib.sha256()
    for name, data in sorted(files.items()):
        h.update(name.encode() + b'\0' + hashlib.sha256(data).digest())
    return (h.hexdigest() + '\n').encode()


def publish(folder, files):
    folder.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder.parent, prefix='.ui-') as temp:
        stage = Path(temp) / 'kit'
        old = Path(temp) / 'previous'
        for name, data in files.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        if folder.exists():
            folder.rename(old)
        try:
            stage.rename(folder)
        except OSError:
            if old.exists():
                old.rename(folder)
            raise


def sync(clients, write):
    source = inventory(ROOT / 'kit')
    if STAMP in source or not {'mod.rs', 'gpui/mod.rs', 'icons.rs', 'LICENSE-LUCIDE'} <= source.keys():
        raise SystemExit('Invalid source kit')
    icons = {k for k in source if k.startswith('icons/')}
    # The one literal list in icons.rs generates the Rust paths and bytes.
    catalog = source['icons.rs'].partition(b'catalog!(')[2].partition(b');')[0]
    entries = re.findall(rb'^\s*"([a-z0-9-]+)",?\s*$', catalog, re.MULTILINE)
    paths = ['icons/' + name.decode() + '.svg' for name in entries]
    if not icons or sorted(icons) != paths:
        raise SystemExit('Keep kit/icons.rs in sync with kit/icons/ (sorted by SVG filename)')
    for name in source.keys() - icons - {'LICENSE-LUCIDE'}:
        if not name.endswith('.rs'):
            raise SystemExit(f'Unexpected kit file: {name}')
    source[STAMP] = digest(source)
    pending = []
    for root in clients:
        target = root / 'vendor' / 'proteus-ui'
        if not root.is_dir() or target.parent.is_symlink() or target.is_symlink():
            raise SystemExit(f'Invalid client path: {root}')
        current = inventory(target)
        previous = current.pop(STAMP, None)
        if target.exists() and previous != digest(current):
            raise SystemExit(f'Local changes in {target}; resolve before importing')
        if digest(current) != source[STAMP]:
            pending.append(target)
    if pending and not write:
        raise SystemExit('Outdated UI; run sync.py --write: ' + ', '.join(map(str, pending)))
    for target in pending:
        publish(target, source)
        if inventory(target) != source:
            raise SystemExit(f'Incomplete import: {target}')
    print(f'{len(clients)} clients verified, {len(pending)} updated, {len(icons)} icons')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='replace clean snapshots, otherwise only check')
    parser.add_argument('client', nargs='?', choices=('desktop', 'android'), help='default: both')
    args = parser.parse_args()
    names = [args.client] if args.client else ['desktop', 'android']
    sync([ROOT.parent / ('Proteus-' + name) for name in names], args.write)
