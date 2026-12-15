#!/usr/bin/env python3
"""Public synthetic smoke tests, using temporary outputs only."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / 'samples' / 'newnotice-robo'
WB = SAMPLE / '计划表-机器人挑战赛.xlsx'
MAN = SAMPLE / 'planner-manifest.json'
VIDEO = ROOT / 'samples' / 'video-check'

class PublicSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='zst-public-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def invoke(self, out, manifest=MAN, materials=SAMPLE / 'materials', isolation='simulation', extra=()):
        cmd = [sys.executable, str(ROOT / 'scripts' / 'run_pipeline.py'), '--workbook', str(WB),
               '--project-id', 'public-smoke', '--isolation', isolation, '--out', str(out), '--today', '2026-12-08']
        if manifest is not None:
            cmd += ['--planner-manifest', str(manifest)]
        if materials is not None:
            cmd += ['--materials-dir', str(materials)]
        cmd += list(extra)
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=120)
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            self.fail(f'non-JSON output: {proc.stdout}\n{proc.stderr}')
        return proc.returncode, data

    def successful(self, out, **kwargs):
        rc, data = self.invoke(out, **kwargs)
        self.assertEqual(rc, 0, data)
        self.assertTrue(data['ok'])
        for f in ('summary.json', 'pipeline-output.md', 'mc-report.md', 'mc-result.json'):
            self.assertTrue((out / f).is_file(), f)
        return json.loads((out / 'summary.json').read_text(encoding='utf-8'))

    def test_synthetic_pipeline(self):
        summary = self.successful(self.root / 'first')
        self.assertEqual(summary['mode'], 'simulation')
        self.assertIs(summary['simulated'], True)
        self.assertEqual(summary['tm']['tasks'], 7)
        self.assertIn('M-03', summary['mc']['missing'])
        self.assertTrue(all(n['official'] == 'unknown' for n in summary['official_nodes']))

    def test_recheck(self):
        first = self.successful(self.root / 'first')
        materials = self.root / 'supplemented'
        shutil.copytree(SAMPLE / 'materials', materials)
        (materials / '原创参赛承诺书.pdf').write_bytes(b'%PDF-1.4\nSynthetic matching-only placeholder\n%%EOF\n')
        second = self.successful(self.root / 'second', materials=materials)
        self.assertIn('M-03', first['mc']['missing'])
        self.assertNotIn('M-03', second['mc']['missing'])
        self.assertIn('M-03', second['mc']['submitted'])

    def test_output_protection(self):
        out = self.root / 'existing'
        out.mkdir()
        sentinel = out / 'keep.txt'
        sentinel.write_text('untouched', encoding='utf-8')
        rc, data = self.invoke(out)
        self.assertEqual((rc, data['fatal']), (4, 'OUT_EXISTS'))
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'untouched')
        self.assertEqual(list(out.iterdir()), [sentinel])

    def test_formal_manifest_required(self):
        out = self.root / 'missing-manifest'
        rc, data = self.invoke(out, manifest=None, isolation='real')
        self.assertEqual((rc, data['fatal']), (6, 'PLANNER_MANIFEST_REQUIRED'))
        self.assertFalse(out.exists())

    def test_invalid_isolation(self):
        out = self.root / 'invalid-isolation'
        rc, data = self.invoke(out, isolation='bogus')
        self.assertEqual((rc, data['fatal']), (2, 'ISOLATION_INVALID'))
        self.assertFalse(out.exists())

    def test_missing_materials_dir(self):
        out = self.root / 'missing-dir'
        rc, data = self.invoke(out, materials=self.root / 'missing-input')
        self.assertEqual((rc, data['fatal']), (5, 'MATERIALS_DIR_NOT_FOUND'))
        self.assertFalse(out.exists())

    @unittest.skipUnless(shutil.which('ffprobe'), 'ffprobe not installed')
    def test_video_measurement(self):
        manifest = self.root / 'video-manifest.json'
        data = json.loads(MAN.read_text(encoding='utf-8'))
        data['materials'] = [{'material_id': 'M-02', 'is_file_material': 'yes', 'allowed_formats': ['mp4'],
                             'video_requirements': {'container': ['mp4'], 'max_duration_sec': 180,
                                                    'max_size_mb': 200, 'min_width': 1280, 'min_height': 720}}]
        manifest.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        for resolution, expected in [('360p', 'failed'), ('720p', 'passed')]:
            materials = self.root / resolution
            materials.mkdir()
            shutil.copyfile(VIDEO / resolution / '作品演示视频.mp4', materials / '机器人演示视频.mp4')
            out = self.root / ('out-' + resolution)
            self.successful(out, manifest=manifest, materials=materials, extra=('--ffprobe', shutil.which('ffprobe')))
            result = json.loads((out / 'mc-result.json').read_text(encoding='utf-8'))
            row = next(m for m in result['materials'] if m['material_id'] == 'M-02')
            self.assertEqual(row['video_check']['status'], expected, row)

if __name__ == '__main__':
    unittest.main(verbosity=2)
