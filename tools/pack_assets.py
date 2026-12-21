#!/usr/bin/env python3
"""Pack the assets that this fork adds to or changes from upstream's release.

Compares assets.json with upstream's copy at the 0.5.21 release commit, checks
the size and SHA-256 of each new or changed file, and writes a .tar.gz that
tools/fetch_assets.py accepts, with a SHA256SUMS beside it. The archive's name
comes from the last entry of "downloads" in assets.json.

    python tools/pack_assets.py --output DIR
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

REPO = Path(__file__).resolve().parents[1]
UPSTREAM = '8976eedffa3cf780cf2b8852054dc42567b3a7d2'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Pack the assets that differ from upstream's release.")
    parser.add_argument('--output', type=Path, required=True, help='folder for the archive and SHA256SUMS')
    parser.add_argument('--base', default=UPSTREAM, help='commit whose assets.json the upstream installer matches')
    args = parser.parse_args()
    manifest = json.loads((REPO / 'assets.json').read_text(encoding='utf-8'))
    base = json.loads(subprocess.run(['git', '-C', str(REPO), 'show', args.base + ':assets.json'],
                                     check=True, capture_output=True, text=True, encoding='utf-8').stdout)['files']
    chosen = {path: entry for path, entry in sorted(manifest['files'].items()) if base.get(path) != entry}
    if not chosen:
        sys.exit('No assets differ from upstream.')
    wrong = [path for path, entry in chosen.items() if not (REPO / path).is_file()
             or (REPO / path).stat().st_size != entry['bytes'] or digest(REPO / path) != entry['sha256']]
    if wrong:
        sys.exit(f'{len(wrong)} files are missing or differ from assets.json (first: {wrong[0]}).')
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / manifest['downloads'][-1].rsplit('/', 1)[1]
    if target.exists():
        sys.exit('Output exists: ' + str(target))
    temporary = target.with_name(target.name + '.part')
    with temporary.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=6) as compressed:
        with tarfile.open(fileobj=compressed, mode='w', format=tarfile.USTAR_FORMAT) as archive:
            for path, entry in chosen.items():
                info = tarfile.TarInfo(path)
                info.size, info.mode, info.mtime = entry['bytes'], 0o755 if entry.get('exec') else 0o644, 0
                info.uid = info.gid = 0
                with (REPO / path).open('rb') as stream:
                    archive.addfile(info, stream)
    temporary.replace(target)
    checksum = digest(target)
    (args.output / 'SHA256SUMS').write_text(f'{checksum}  {target.name}\n')
    print(f'{target}: {len(chosen)} files, {target.stat().st_size:,} bytes')
    print('sha256 ' + checksum)


if __name__ == '__main__':
    main()
