"""Categorise single-item failures on tuning seeds."""
import sys
from collections import Counter
from multiprocessing import Pool
from experiments.pipeline import run_day
from core.slotcore import STATUS_NAMES, OK, RECONCILED

def one(seed):
    o = run_day(seed)
    s = o['slots'][0]; sl = s['slot']; mu = s['product']['mu_g']
    truth = [e for e in sl.truth if e.kind not in ('press','bump') and abs(e.mass) >= 0.3*mu]
    dets = [e for e in s['res']['events'] if e[6] != RECONCILED]
    out = []
    for te in truth:
        if not (te.foreign_product is None and abs(te.k) == 1 and te.n_items == 1):
            continue
        m = [d for d in dets if te.t0-1 <= d[1] and te.t_settle+1 >= d[0]]
        if not m:
            out.append(('missed', seed, te.t0)); continue
        d = m[0]
        others = [t2 for t2 in truth if t2 is not te and t2.t0-1 <= d[1] and t2.t_settle+1 >= d[0]]
        if others:
            out.append(('merged', seed, te.t0)); continue
        if d[6] != OK or d[4] != te.k:
            z = abs(d[5])
            out.append((f'{STATUS_NAMES[d[6]]} k={d[4]} fl={d[8]}', seed, te.t0, round(d[3],2), round(d[5],2), round(s['cal']['sigma_hat'],3)))
    return out

if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    with Pool() as p:
        res = sum(p.map(one, range(n)), [])
    print(Counter(r[0].split(' ')[0] for r in res))
    for r in res[:40]: print(r)
