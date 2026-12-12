"""Exploratory: which pairs of macro-regions fall into the 10-14 and 16-20 thousand km distance bins and how similar they are;
share of cosmological motifs in ancient written traditions. Usage: python3 check2.py <work_dir>   (run after export.py)
"""
import sys, json, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from geography import DISTANCE_EDGES, distances, motif_similarity

out = sys.argv[1]
X = np.load(f'{out}/X.npy').astype(float); G = pd.read_csv(f'{out}/groups.csv'); M = pd.read_csv(f'{out}/motifs.csv', keep_default_na=False)
D = json.load(open(f'{out}/data.json'))
isA = np.isin(M.letter.values, list('abcdefghi'))
fam = np.full(len(G), -1)
fam[D['kept']] = D['labels']['8']
names = {i: D['nodes'][i]['short_en'] for i in D['labels']['8']}
names[-1] = 'Outside clustering'
DD = distances(G.latitude.values, G.longitude.values)
for name, ms in [('A', isA), ('B', ~isA)]:
    el = X[:, ms].sum(1) >= 10
    S = motif_similarity(X[el][:, ms])
    Dk = DD[el][:, el]; f = fam[el]
    for lo, hi in [(10000, 14000), (16000, DISTANCE_EDGES[-1])]:
        iu = np.triu_indices(el.sum(), 1); m = (Dk[iu] >= lo) & (Dk[iu] < hi)
        fa, fb = f[iu[0]][m], f[iu[1]][m]; sv = S[iu][m]
        pairs = pd.DataFrame({'a': np.minimum(fa, fb), 'b': np.maximum(fa, fb), 's': sv})
        t = pairs.groupby(['a', 'b']).s.agg(['size', 'mean']).sort_values('size', ascending=False)
        t['pair'] = [names[a] + ' / ' + names[b] for a, b in t.index]
        t['share'] = t['size'] / t['size'].sum()
        print(f'{name} {lo}-{hi}: overall {sv.mean():.4f}'); print(t.head(9)[['pair', 'share', 'mean']].round(3).to_string(index=False))
G['shareA'] = X[:, isA].sum(1)/X.sum(1)
anc = ['Ancient Greece', 'Ancient Italy', 'Ancient Egypt', 'Ugarit, Phoenicia', 'Old Testament', 'Hittite, Hurrit', 'Akkad,Assyria,Babylon', 'Sumer', 'Avesta; Pekhlevi texts', 'Ancient China', 'India, literary sources']
print(G[G.group.isin(anc)][['group', 'n_motifs', 'shareA']].round(2).to_string(index=False))
print('Median share of cosmological motifs by cluster')
print(G.shareA.groupby(pd.Series(fam).map(names)).median().round(2))
