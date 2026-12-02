"""Determinism under different PYTHONHASHSEED values (lesson from the Biomed code audit: tied orderings leaked from
hash order). Prints one digest per component; run twice with different seeds and compare. Pre-cutoff data only."""
import hashlib, json, sys
from datetime import date, timedelta
import numpy as np, pandas as pd

def h(obj) -> str:
    if isinstance(obj, pd.DataFrame):
        b = pd.util.hash_pandas_object(obj, index=True).values.tobytes() + "|".join(map(str, obj.columns)).encode()
    elif isinstance(obj, np.ndarray):
        b = obj.tobytes()
    else:
        b = json.dumps(obj, sort_keys=True, default=str).encode()
    return hashlib.sha256(b).hexdigest()[:16]

out = {}
if "tornado" in sys.argv:
    from gffs import tornado_study as ts
    from gffs.tornado_study_data import HISTORY_START
    from gffs.tornado_study_data import task_dates
    t = task_dates(date(2022, 4, 8))["train"][0]          # a registered pre-cutoff training date
    ch = ts.compact_history(ts.load_history(HISTORY_START, t + timedelta(weeks=ts.WEEKS)))
    tk = ts.build_task(t, ch, ts.load_registry())
    out["eligible"] = h(sorted(tk["eligible"])); out["positives"] = h(sorted(tk["positives"].items()))
    out["features"] = h(tk["features"].sort_index())
    p = ts.train_part(tk)
    out["train_part"] = {k: h(v) for k, v in p.items() if isinstance(v, (pd.DataFrame, np.ndarray))}
    X, y = ts.merge_training([p]); out["merged_X_row_order"] = h(X); out["merged_y"] = h(np.asarray(y))
if "sched" in sys.argv:
    from gffs.sched.generate import generate, family_id, instance_fingerprint, TEMPLATES
    from gffs.sched.atoms import ATOMS
    atoms = sorted(ATOMS)
    rows = []
    for comp in [tuple(atoms[:2]), tuple(atoms[2:4]), tuple(atoms[-2:])]:
        for tpl in TEMPLATES:
            for seed in range(2):
                g = generate(comp, tpl, seed)
                rows.append([family_id(g), instance_fingerprint(g), json.dumps(g, sort_keys=True, default=str)])
    out["sched_specs"] = h(rows)
print(json.dumps(out, sort_keys=True))
