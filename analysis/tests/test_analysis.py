"""Small statistical checks and consistency checks on the published snapshot."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DERIVED = ROOT / 'data/derived'
sys.path.insert(0, str(ROOT / 'analysis'))
from geography import DISTANCE_EDGES, coherence, distances, motif_similarity, neighbours
from validate_distance import block_means


class GeographyTests(unittest.TestCase):
    def test_self_exclusion_with_tied_coordinates(self):
        d = distances([0, 0, 0], [0, 0, 180])
        self.assertAlmostEqual(d[0, 2], np.pi * 6371)
        self.assertTrue(20000 < d[0, 2] < DISTANCE_EDGES[-1])
        nearest = neighbours(d, 1)
        np.testing.assert_array_equal(nearest.ravel(), [1, 0, 0])
        same, chance = coherence([1, 1, 2], nearest)
        self.assertAlmostEqual(same, 2 / 3)
        self.assertAlmostEqual(chance, 1 / 3)

    def test_idf_includes_rare_motifs_and_ignores_empty_columns(self):
        x = np.array([[1, 1, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0]])
        sim = motif_similarity(x)
        self.assertAlmostEqual(sim[0, 1], 1 / np.sqrt(2))
        self.assertEqual(sim[1, 2], 0)
        self.assertTrue(np.isfinite(sim).all())

    def test_block_weights_match_repeated_pairs(self):
        sim = np.array([[0, .1, .2, .4], [.1, 0, .3, .7], [.2, .3, 0, .6], [.4, .7, .6, 0]])
        block = np.array([0, 0, 1, 2])
        mask = block[:, None] != block[None, :]
        draws = np.array([[1, 1, 1], [2, 1, 0], [0, 1, 2]])
        estimate, boot = block_means(sim, mask, block, draws)
        self.assertAlmostEqual(estimate, sim[mask].mean())
        for multiplicities, mean in zip(draws, boot):
            idx = np.repeat(np.arange(len(block)), multiplicities[block])
            ix = np.ix_(idx, idx)
            self.assertAlmostEqual(mean, sim[ix][mask[ix]].mean())


class PublishedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = pd.read_csv(DERIVED / 'traditions.csv')
        cls.html = (ROOT / 'index.html').read_text(encoding='utf-8')
        cls.payload = {name: re.search(fr'<script id="{name}" type="application/json">(.*?)</script>',
                                      cls.html, re.S).group(1) for name in ('data', 'geo')}
        cls.data = json.loads(cls.payload['data'])

    def test_membership_and_map_counts(self):
        groups = self.groups
        kept = groups.n_motifs >= 15
        self.assertEqual(self.data['kept'], np.flatnonzero(kept).tolist())
        self.assertEqual(self.data['g']['name'], groups.tradition.tolist())
        self.assertEqual(len(pd.read_csv(DERIVED / 'cluster_tree.csv')), kept.sum() - 1)
        components = pd.read_csv(DERIVED / 'nmf_components.csv')
        self.assertEqual(len(components), len(self.data['nmf']))
        for i, row in components.iterrows():
            w = groups.loc[kept, row.component]
            self.assertEqual(w.tolist(), self.data['nmf'][i]['w'])
            for threshold in (5, 15):
                self.assertEqual(int((w >= threshold).sum()), row[f'n_traditions_weight_ge_{threshold}'])

    def test_distance_bands_cover_all_eligible_pairs(self):
        decay = pd.read_csv(DERIVED / 'distance_decay.csv')
        self.assertEqual(decay.km_from.tolist(), DISTANCE_EDGES[:-1])
        self.assertEqual(decay.km_to.tolist(), DISTANCE_EDGES[1:])
        for name in ('all', 'cosmology', 'adventure'):
            field = 'n_motifs' if name == 'all' else 'n_motifs_' + name
            g = self.groups[self.groups[field] >= 10]
            d = distances(g.latitude.to_numpy(), g.longitude.to_numpy())
            counts, _ = np.histogram(d[np.triu_indices(len(g), 1)], bins=DISTANCE_EDGES)
            np.testing.assert_array_equal(counts, decay['n_pairs_' + name])
            self.assertEqual(counts.sum(), len(g) * (len(g) - 1) // 2)

    def test_page_rebuild_from_embedded_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for name, payload in self.payload.items():
                (out / (name + '.json')).write_text(payload, encoding='utf-8')
            site = ROOT / 'analysis/site'
            subprocess.run([sys.executable, site / 'build.py', site / 'src', out, out / 'data.json',
                            out / 'geo.json'], check=True, stdout=subprocess.PIPE)
            self.assertTrue((out / 'index.html').read_text(encoding='utf-8') == self.html)
