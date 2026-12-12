"""Explore sensitivity of the long-distance contrast to sample and spatial grid.

Usage: python3 validate_distance.py <work_dir> <output.csv>
The unit resampled is an occupied geographic cell. IDF weights are held fixed
within each sample. The matched comparison uses the same draws for both genres.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from geography import distances, motif_similarity


def block_means(similarity, mask, block, draws):
    """Mean over distinct pairs and bootstrap means, grouped for efficiency."""
    i, j = np.nonzero(np.triu(mask, 1))
    n = draws.shape[1]
    key = block[i] * n + block[j]
    counts = np.bincount(key, minlength=n*n).reshape(n, n)
    totals = np.bincount(key, weights=similarity[i, j], minlength=n*n).reshape(n, n)

    def weighted(table):
        # A pair occurs once per combination of copies of its two cells.
        return ((draws @ table) * draws).sum(axis=1)

    denominator = weighted(counts)
    if not len(i) or (denominator == 0).any():
        raise ValueError('Empty distance band in sample or bootstrap draw')
    return totals.sum() / len(i), weighted(totals) / denominator


def evaluate(work, repetitions=2000):
    x = np.load(work / 'X.npy')
    groups = pd.read_csv(work / 'groups.csv')
    motifs = pd.read_csv(work / 'motifs.csv', keep_default_na=False)
    a = motifs.letter.isin(list('abcdefghi')).to_numpy()
    genres = {'cosmology': x[:, a], 'adventure': x[:, ~a]}
    eligible = {name: m.sum(axis=1) >= 10 for name, m in genres.items()}
    samples = [('genre', eligible[name], [name]) for name in genres]
    samples.append(('both', eligible['cosmology'] & eligible['adventure'], list(genres)))
    rng = np.random.default_rng(2025)
    for sample, keep, names in samples:
        lat = groups.latitude.to_numpy()[keep]
        lon = groups.longitude.to_numpy()[keep]
        distance = distances(lat, lon)
        middle = (distance >= 10000) & (distance < 14000)
        far = distance >= 16000
        similarities = {name: motif_similarity(genres[name][keep].astype(float)) for name in names}
        for width in (10, 20):
            for shift in (0, width // 2):
                cells = np.column_stack(((lat + 90 + shift) // width, ((lon + 180 + shift) % 360) // width))
                _, block = np.unique(cells, axis=0, return_inverse=True)
                block = block.ravel()
                n = int(block.max()) + 1
                draws = rng.multinomial(n, np.full(n, 1 / n), size=repetitions).astype(float)
                estimates, boot = {}, {}
                for name, sim in similarities.items():
                    m, bm = block_means(sim, middle, block, draws)
                    f, bf = block_means(sim, far, block, draws)
                    estimates[name], boot[name] = f - m, bf - bm
                if sample == 'both':
                    estimates['cosmology_minus_adventure'] = estimates['cosmology'] - estimates['adventure']
                    boot['cosmology_minus_adventure'] = boot['cosmology'] - boot['adventure']
                for name, estimate in estimates.items():
                    low, high = np.quantile(boot[name], [.025, .975])
                    yield dict(sample=sample, contrast=name, n_traditions=len(lat), grid_deg=width,
                               shift_deg=shift, n_cells=n, n_resamples=repetitions,
                               far_minus_mid=estimate, lower_95=low, upper_95=high)


if __name__ == '__main__':
    pd.DataFrame(evaluate(Path(sys.argv[1]))).to_csv(sys.argv[2], index=False, float_format='%.6f')
