"""Offline checks for catalogue ingestion and the published historical comparison."""
import csv
import io
import runpy
import subprocess
import sys
import tempfile
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'analysis/catalogue/scripts'
DATA = ROOT / 'data'
sys.path.insert(0, str(SCRIPTS))
from common import old_motif_id


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pages = Path(tmp.name)
        self.index = self.pages / 'index-left.html'
        self.index.write_text("""<li> <a href='A1.html'>Sun</a><li><a href="a1.html">Sun</a>""")
        self.done = self.pages / 'DONE'
        self.done.touch()

    def fetch(self, status='200', rc=0, size=640):
        def curl(cmd, **kwargs):
            Path(cmd[cmd.index('-o') + 1]).write_bytes(b'x' * size)
            return subprocess.CompletedProcess(cmd, rc, status)
        with patch.object(sys, 'argv', ['fetch_all.py', str(self.pages), '1', '0']), \
                patch.object(sys, 'path', sys.path.copy()), patch('time.sleep'), \
                patch('subprocess.run', side_effect=curl) as run, redirect_stdout(io.StringIO()):
            runpy.run_path(str(SCRIPTS / 'fetch_all.py'), run_name='__main__')
            return run.call_count

    def test_duplicates_and_cached_pages(self):
        self.assertEqual(self.fetch(), 1)
        self.assertEqual(self.fetch(), 0)
        self.assertTrue(self.done.exists())

    def test_incomplete_download_never_marks_done(self):
        for status, rc, size in [('503', 0, 640), ('200', 18, 640), ('200', 0, 100)]:
            with self.subTest(status=status, rc=rc, size=size):
                self.done.touch()
                log = self.pages / 'fetch_log.tsv'
                log.write_text('')
                with self.assertRaisesRegex(SystemExit, 'a1'):
                    self.fetch(status, rc, size)
                self.assertEqual(len(log.read_text().splitlines()), 4)
                self.assertFalse(self.done.exists())
                self.assertFalse((self.pages / 'a1.html').exists())

    def test_empty_index_clears_stale_marker(self):
        self.index.write_text('no links')
        with self.assertRaisesRegex(ValueError, 'No motif links'):
            self.fetch()
        self.assertFalse(self.done.exists())

    def test_parser_rejects_missing_page(self):
        result = subprocess.run([sys.executable, '-I', SCRIPTS / 'parse_pages.py',
                                 self.pages, 'all', self.pages / 'out'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('1 missing', result.stderr)


class CatalogueTests(unittest.TestCase):
    def test_2021_flags_and_counts(self):
        catalogue = DATA / 'catalogue'
        names = {old: row['tradition'] for row in rows(catalogue / 'traditions.csv')
                 if row['status'] != 'new' for old in row['tradition'].split(' + ')}
        raw, merged = defaultdict(set), defaultdict(set)
        for row in rows(DATA / 'source_2021/groups_motifs.csv'):
            code = old_motif_id(row['motif_id'])
            raw[code].add(row['group'])
            merged[code].add(names[row['group']])
        shared = set()
        for row in rows(catalogue / 'motifs.csv'):
            code = row['motif_id']
            self.assertEqual(row['in_old_database'], str(int(code in raw)), code)
            self.assertEqual(int(row['n_traditions_old']), len(raw.get(code, ())), code)
            if code in raw:
                shared.add(code)
        self.assertEqual(len(shared), 2556)
        self.assertEqual(sum(len(merged[c]) for c in shared), 81826)
        counts = Counter()
        for row in rows(catalogue / 'pairs.csv'):
            code = row['motif_id']
            flag = str(int(row['tradition'] in merged[code])) if code in shared else ''
            self.assertEqual(row['motif_in_old_database'], str(int(code in shared)), code)
            self.assertEqual(row['in_old_pairs'], flag, (row['tradition'], code))
            counts[flag] += 1
        self.assertEqual(counts, {'1': 77194, '0': 14252, '': 20834})

    def test_invalid_inputs_stop_before_export(self):
        for pairs, motif, coords, reason in [
            ('A,a1,1\nA,a1,1', 'a1,1', 'A,10,20', 'unique'),
            ('A,a1,1', 'a2,1', 'A,10,20', 'motif'),
            ('A,a1,1', 'a1,1', 'A,10,91', 'invalid coordinates'),
            ('A,a1,1', 'a1,1', 'A,,20', 'without coordinates'),
        ]:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp)
                (src / 'pairs.csv').write_text('tradition,motif_id,motif_in_digital_db\n' + pairs)
                (src / 'motifs.csv').write_text('motif_id,in_digital_db\n' + motif)
                (src / 'traditions.csv').write_text('tradition,longitude,latitude\n' + coords)
                result = subprocess.run([sys.executable, '-I', SCRIPTS / 'make_source.py',
                                         src, '', src / 'out'], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertFalse(any((src / 'out').iterdir()))

    def test_published_source_can_be_rebuilt(self):
        with tempfile.TemporaryDirectory() as out:
            subprocess.run([sys.executable, '-I', SCRIPTS / 'make_source.py',
                            DATA / 'catalogue', '', out], check=True, stdout=subprocess.PIPE)
            for name in ('groups_motifs.csv', 'motifs.csv', 'coords_clean.json'):
                self.assertTrue((Path(out) / name).read_bytes() == (DATA / 'source' / name).read_bytes(), name)
