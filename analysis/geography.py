"""Common definitions for geographic diagnostics and the published tables."""
import numpy as np
from sklearn.preprocessing import normalize

DISTANCE_EDGES = [0, 250, 500, 1000, 1500, 2000, 3000, 4000, 5000,
                  6000, 8000, 10000, 12000, 14000, 16000, 20100]


def distances(latitude, longitude):
    """Great-circle distances in km from coordinates in degrees."""
    lat, lon = np.radians(latitude), np.radians(longitude)
    s = np.outer(np.sin(lat), np.sin(lat))
    s += np.outer(np.cos(lat), np.cos(lat)) * np.cos(lon[:, None] - lon[None, :])
    return 6371 * np.arccos(np.clip(s, -1, 1))


def neighbours(distance, count=10):
    """Exclude self explicitly, even when several traditions share coordinates."""
    d = np.array(distance, dtype=float, copy=True)
    np.fill_diagonal(d, np.inf)
    return np.argsort(d, axis=1, kind='stable')[:, :min(count, len(d) - 1)]


def coherence(labels, nearest):
    """Observed share and expectation for two distinct traditions drawn at random."""
    labels = np.asarray(labels)
    sizes = np.bincount(labels)
    n = len(labels)
    same = (labels[nearest] == labels[:, None]).mean()
    return float(same), float((sizes * (sizes - 1)).sum() / (n * (n - 1)))


def motif_similarity(x):
    """Cosine similarity with IDF fitted to all present motifs in this sample."""
    df = x.sum(axis=0)
    keep = df > 0
    weighted = normalize(x[:, keep] * np.log(len(x) / df[keep]))
    return weighted @ weighted.T
