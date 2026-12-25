import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from PIL import Image
from photojourney import scan, export_report, ScanCancelled, _dist, _BKNode, Fingerprint
from examples.generate_demo import generate

ROOT = Path(__file__).resolve().parents[1]

def hashes(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob('*') if p.is_file() and not p.is_symlink()}

class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / 'фото with spaces'
        generate(self.folder)
    def tearDown(self):
        self.tmp.cleanup()
    def test_synthetic_family(self):
        report = scan(self.folder)
        self.assertEqual(report['scanned'], 5)
        self.assertEqual(len(report['groups']), 1)
        group = report['groups'][0]
        self.assertEqual(len(group['photos']), 4)
        self.assertEqual({e['kind'] for e in group['links']}, {'byte-identical', 'visually-similar', 'center-crop-like'})
        self.assertEqual(group['photos'][0]['width'], 960)
        self.assertNotIn('unrelated.png', [p['path'] for p in group['photos']])
    def test_read_only(self):
        before = hashes(self.folder)
        scan(self.folder)
        self.assertEqual(before, hashes(self.folder))
    def test_report_no_overwrite(self):
        target = Path(self.tmp.name) / 'report.json'
        data = scan(self.folder)
        export_report(target, data)
        self.assertEqual(json.loads(target.read_text()), data)
        with self.assertRaises(FileExistsError):
            export_report(target, {})
        self.assertEqual(json.loads(target.read_text()), data)
        self.assertNotIn(str(self.folder), target.read_text())
    def test_bad_image_does_not_abort(self):
        (self.folder/'broken.jpg').write_bytes(b'Not a JPEG')
        report = scan(self.folder)
        self.assertEqual(report['scanned'], 5)
        self.assertEqual(report['skipped'][0]['path'], 'broken.jpg')
    def test_animated_skipped(self):
        a, b = Image.new('RGB',(16,16),'red'), Image.new('RGB',(16,16),'green')
        a.save(self.folder/'animation.gif',save_all=True,append_images=[b],duration=200)
        report = scan(self.folder)
        self.assertTrue(any(x['path']=='animation.gif' for x in report['skipped']))
    def test_flat_distinct_images_not_grouped(self):
        Image.new('RGB',(30,30),(240,0,0)).save(self.folder/'flat-red.png')
        Image.new('RGB',(30,30),(245,1,1)).save(self.folder/'flat-red-2.png')
        report=scan(self.folder)
        self.assertFalse(any(p['path'].startswith('flat') for g in report['groups'] for p in g['photos']))
    def test_symlink_skipped(self):
        outside = Path(self.tmp.name) / 'outside'
        outside.mkdir()
        Image.new('RGB',(30,30),'red').save(outside/'outside.png')
        try:
            (self.folder/'linked').symlink_to(outside, target_is_directory=True)
            (self.folder/'linked.png').symlink_to(outside/'outside.png')
        except OSError:
            self.skipTest('symlinks unavailable')
        self.assertEqual(scan(self.folder)['scanned'],5)
    def test_cancel_before_scan(self):
        with self.assertRaises(ScanCancelled):
            scan(self.folder, cancel=lambda: True)
    def test_cancel_mid_scan(self):
        count = []
        with self.assertRaises(ScanCancelled):
            scan(self.folder, progress=count.append, cancel=lambda: len(count) >= 2)
        self.assertEqual(count, [1,2])
    def test_cli_entrypoint(self):
        proc = subprocess.run([sys.executable, str(ROOT/'photojourney.py'), str(self.folder)], capture_output=True, text=True, check=True)
        self.assertIn('Scanned: 5', proc.stdout)
        self.assertIn('groups: 1', proc.stdout)
    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):
            scan(self.folder, -1)
    def test_bk_results_match_bruteforce(self):
        import random
        rng = random.Random(42)
        fprints = [Fingerprint(rng.getrandbits(64), 0, ()) for _ in range(40)]
        fprints += [Fingerprint(fprints[0].dh^i,0,()) for i in range(4)]
        tree = _BKNode(fprints[0].dh,0,fprints[0])
        for i, fp in enumerate(fprints[1:],1):
            tree.add(i,fp)
        for target in fprints[:10]:
            for radius in (0,2,6):
                expected = {i for i,fp in enumerate(fprints) if _dist(fp.dh,target.dh)<=radius}
                actual = {i for i,_ in tree.find(target.dh,radius)}
                self.assertEqual(actual,expected)

if __name__ == '__main__':
    unittest.main()
