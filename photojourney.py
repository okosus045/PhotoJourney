#!/usr/bin/env python3
"""PhotoJourney: local, read-only photo family discovery."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Iterable

from PIL import Image, ImageOps

VERSION = '0.1.0'
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.gif', '.tiff', '.tif', '.avif'}
MAX_BYTES = 512 * 1024 * 1024
MAX_PIXELS = 50_000_000
RESAMPLE = Image.Resampling.LANCZOS


@dataclass(frozen=True)
class Fingerprint:
    dh: int
    ah: int
    color: tuple[float, ...]
    crop: int = 0
    contrast: float = 0.0


@dataclass
class Photo:
    path: str
    size: int
    sha256: str
    width: int
    height: int
    format: str
    camera: bool
    capture_date: bool
    fingerprints: tuple[Fingerprint, ...] = field(repr=False)

    @property
    def pixels(self) -> int:
        return self.width * self.height

    def rank(self) -> tuple:
        # Highest pixel count first; camera metadata breaks close ties. Bytes
        # are not comparable across image formats. No chronological inference.
        return (self.pixels,
                self.camera, self.capture_date, self.format in {'PNG', 'TIFF'}, self.size)

    def as_dict(self) -> dict:
        return {k: v for k, v in vars(self).items() if k != 'fingerprints'}


def _bits(values: Iterable[bool]) -> int:
    result = 0
    for flag in values:
        result = (result << 1) | bool(flag)
    return result


def _image_data(im: Image.Image):
    # Pillow 12.1+ avoids deprecated getdata; older supported versions still work.
    return im.get_flattened_data() if hasattr(im, 'get_flattened_data') else im.getdata()


def _fingerprint(im: Image.Image, crop: int = 0) -> Fingerprint:
    if crop:
        w, h = im.size
        dx, dy = round(w * crop / 100), round(h * crop / 100)
        im = im.crop((dx, dy, max(dx + 1, w - dx), max(dy + 1, h - dy)))
    rgb = im.convert('RGB')
    pix = list(_image_data(rgb.resize((9, 8), RESAMPLE).convert('L')))
    dhash = _bits(pix[y * 9 + x] > pix[y * 9 + x + 1] for y in range(8) for x in range(8))
    gray = list(_image_data(rgb.resize((8, 8), RESAMPLE).convert('L')))
    avg = mean(gray)
    ahash = _bits(v > avg for v in gray)
    # 2x2 color layout prevents a uniform hash from merging unrelated palettes.
    color = tuple(float(c) for px in _image_data(rgb.resize((2, 2), RESAMPLE)) for c in px)
    return Fingerprint(dhash, ahash, color, crop, max(gray) - min(gray))


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as f:
        while data := f.read(1024 * 1024):
            digest.update(data)
    return digest.hexdigest()


def _is_link(path: Path) -> bool:
    # Skip symlinks and Windows junctions. Older Python does not expose the
    # latter, so check the Windows reparse-point attribute as well.
    st = path.lstat()
    return path.is_symlink() or bool(getattr(st, 'st_file_attributes', 0) & 0x400)


def _walk(root: Path):
    """No symlink/junction traversal, deterministic ordering, no mutations."""
    for directory, dirs, names in os.walk(root, followlinks=False):
        base = Path(directory)
        good_dirs = []
        for name in sorted(dirs):
            try:
                if not _is_link(base / name):
                    good_dirs.append(name)
            except OSError:
                continue
        dirs[:] = good_dirs
        for name in sorted(names):
            p = base / name
            if p.suffix.lower() not in EXTENSIONS:
                continue
            try:
                if not _is_link(p) and p.is_file():
                    yield p
            except OSError:
                continue


def load_photo(path: Path, root: Path) -> Photo:
    before = path.stat()
    if before.st_size > MAX_BYTES:
        raise ValueError('file exceeds 512 MiB safety limit')
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(path) as src:
            if src.width * src.height > MAX_PIXELS:
                raise ValueError('image exceeds 50 megapixel safety limit')
            if getattr(src, 'n_frames', 1) > 1:
                raise ValueError('animated/multipage image is not supported')
            exif = src.getexif()
            camera = bool(exif.get(271) or exif.get(272))
            date = bool(exif.get(36867) or exif.get(306))
            fmt = src.format or 'Unknown'
            im = ImageOps.exif_transpose(src)
            w, h = im.size
            # Bound memory/time for multiple crops; enough for tiny hashes.
            im.thumbnail((768, 768), RESAMPLE)
            fingerprints = tuple(_fingerprint(im, crop) for crop in (0, 10, 20)
                                 if crop == 0 or min(im.size) >= 16)
    sha = _hash(path)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError('file changed during scan; retry')
    return Photo(str(path.relative_to(root)), before.st_size, sha, w, h, fmt, camera, date, fingerprints)


def _dist(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def compatible(a: Fingerprint, b: Fingerprint, threshold: int):
    if (a.crop and b.crop) or min(a.contrast, b.contrast) < 12:
        return None
    # Conservative dual-hash agreement plus coarse spatial palette.
    dh = _dist(a.dh, b.dh)
    ah = _dist(a.ah, b.ah)
    color = mean(abs(x - y) for x, y in zip(a.color, b.color))
    if dh <= threshold and ah <= threshold + 2 and color <= 25:
        return {'kind': 'center-crop-like' if a.crop or b.crop else 'visually-similar',
                'dhash_distance': dh, 'ahash_distance': ah,
                'color_distance': round(color, 2), 'crop_a': a.crop, 'crop_b': b.crop}
    return None


class _BKNode:
    def __init__(self, value: int, index: int, fp: Fingerprint):
        self.value = value
        self.items = [(index, fp)]
        self.children = {}

    def add(self, index: int, fp: Fingerprint) -> None:
        current = self
        while True:
            d = _dist(current.value, fp.dh)
            if d == 0:
                current.items.append((index, fp))
                return
            if d not in current.children:
                current.children[d] = _BKNode(fp.dh, index, fp)
                return
            current = current.children[d]

    def find(self, value: int, radius: int):
        pending = [self]
        while pending:
            node = pending.pop()
            distance = _dist(node.value, value)
            if distance <= radius:
                yield from node.items
            pending.extend(child for d, child in node.children.items() if abs(d - distance) <= radius)


class ScanCancelled(Exception):
    pass


def _check_cancel(cancel):
    if cancel is not None and cancel():
        raise ScanCancelled()


def group_photos(photos: list[Photo], threshold: int = 6, cancel=None) -> list[dict]:
    if not 0 <= threshold <= 12:
        raise ValueError('threshold must be between 0 and 12')
    parents = list(range(len(photos)))
    ranks = [0] * len(photos)
    edges = []
    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    def union(a, b):
        a, b = root(a), root(b)
        if a == b:
            return
        if ranks[a] < ranks[b]:
            a, b = b, a
        parents[b] = a
        if ranks[a] == ranks[b]:
            ranks[a] += 1
    by_hash = {}
    tree = None
    for i, photo in enumerate(photos):
        _check_cancel(cancel)
        if photo.sha256 in by_hash:
            j = by_hash[photo.sha256]
            union(i, j)
            edges.append({'a': photos[j].path, 'b': photo.path, 'kind': 'byte-identical'})
            continue
        by_hash[photo.sha256] = i
        candidates = {}
        for fp in photo.fingerprints:
            if tree is None:
                break
            for j, other in tree.find(fp.dh, threshold):
                _check_cancel(cancel)
                match = compatible(other, fp, threshold)
                if match is None:
                    continue
                score = (match['kind'] != 'visually-similar', match['dhash_distance'] + match['ahash_distance'], match['color_distance'])
                if j not in candidates or score < candidates[j][0]:
                    candidates[j] = (score, match)
        # Keep a spanning set of explanations instead of quadratic JSON output.
        for j, (_, match) in sorted(candidates.items()):
            if root(i) != root(j):
                union(i, j)
                edges.append({'a': photos[j].path, 'b': photo.path, **match})
        for fp in photo.fingerprints:
            if tree is None:
                tree = _BKNode(fp.dh, i, fp)
            else:
                tree.add(i, fp)
    groups = defaultdict(list)
    for i, photo in enumerate(photos):
        groups[root(i)].append(photo)
    by_path = {p.path: i for i, p in enumerate(photos)}
    edge_groups = defaultdict(list)
    for edge in edges:
        edge_groups[root(by_path[edge['a']])].append(edge)
    result = []
    for key, members in groups.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=lambda p: p.rank(), reverse=True)
        result.append({'suggested_keep': ordered[0].path,
                       'note': 'Suggested keep is a quality heuristic, not verified ancestry; transitive links can differ.',
                       'photos': [p.as_dict() for p in ordered], 'links': edge_groups[key]})
    return sorted(result, key=lambda g: (-len(g['photos']), g['suggested_keep']))


def scan(folder: Path, threshold: int = 6, progress=None, cancel=None) -> dict:
    folder = folder.expanduser().absolute()
    if not folder.is_dir() or _is_link(folder):
        raise ValueError('Select an existing real directory, not a symlink/junction')
    photos, errors = [], []
    _check_cancel(cancel)
    for i, path in enumerate(_walk(folder)):
        _check_cancel(cancel)
        if progress:
            progress(i + 1)
        try:
            photos.append(load_photo(path, folder))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
            errors.append({'path': str(path.relative_to(folder)), 'reason': str(exc).replace(str(folder), '.')})
    return {'version': VERSION, 'threshold': threshold, 'scanned': len(photos), 'skipped': errors,
            'groups': group_photos(photos, threshold, cancel)}


def export_report(path: Path, report: dict) -> None:
    # Never overwrite an existing file or image. Explicit output only.
    with path.open('x', encoding='utf-8') as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write('\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?', help='folder to scan locally')
    parser.add_argument('--threshold', type=int, default=6, choices=range(13), metavar='0..12')
    parser.add_argument('--json', type=Path, help='write NEW JSON report (never overwrite)')
    parser.add_argument('--gui', action='store_true', help='native desktop preview')
    parser.add_argument('--version', action='version', version=VERSION)
    args = parser.parse_args(argv)
    if args.gui or args.folder is None:
        try:
            from photojourney_gui import launch
            return launch(args.folder)
        except (ImportError, RuntimeError) as e:
            parser.error(f'GUI unavailable: {e}; use CLI with a folder')
    try:
        report = scan(args.folder, args.threshold)
        if args.json:
            export_report(args.json, report)
    except (OSError, ValueError) as e:
        parser.error(str(e))
    print(f"Scanned: {report['scanned']}; skipped: {len(report['skipped'])}; groups: {len(report['groups'])}")
    for idx, group in enumerate(report['groups'], 1):
        print(f"{idx}. Suggested keep: {group['suggested_keep']}")
        for photo in group['photos']:
            print(f"   {photo['path']} ({photo['width']}x{photo['height']}, {photo['format']})")
        print('   ' + ', '.join(sorted({link['kind'] for link in group['links']})))
    if report['groups']:
        print('Review visually; grouping and suggested keep are not proof of ancestry.')
    for error in report['skipped']:
        print(f"Skipped {error['path']}: {error['reason']}", file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
