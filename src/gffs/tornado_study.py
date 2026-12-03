"""Stage 2 runner (docs/tornado-design.md with Amendments A1, A2). Pre-cutoff parts and the gated post-cutoff part.

    python -m gffs.tornado_study dry-run      # training + calibration tasks only, every evaluated cutoff (no study scores)
    python -m gffs.tornado_study run          # the single frozen run; refuses post-cutoff labels without approval

Gate: no label or history dated on or after 2022-08-08 is read unless docs/tornado-approval.md exists, written after
the owner approves the frozen design (STATUS.md, rules in force).
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from gffs.tornado_pilot import CUTOFF
from gffs.tornado_study_data import STUDY

APPROVAL = Path("docs/tornado-approval.md")
WEEKS = 8


class ApprovalRequired(RuntimeError):
    pass


class MissingInput(RuntimeError):
    """An expected input is absent or inconsistent; nothing is scored (Codex V5)."""


def _write_json(path: Path, obj) -> None:
    """Atomic write: a receipt either exists complete or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part"); tmp.write_text(json.dumps(obj, indent=1, default=str)); tmp.rename(path)


def require_approval(last_day: date, approval_file: Path = APPROVAL) -> None:
    if last_day >= CUTOFF and not approval_file.exists():
        raise ApprovalRequired(f"reading data dated {last_day} needs the owner's approval ({approval_file} missing)")


def load_history(start: date, end: date) -> list[dict]:
    """History day records with start <= day < end. Every day must exist and carry its own date (Codex V5)."""
    require_approval(end - timedelta(days=1))
    out, missing, misdated, d = [], [], [], start
    while d < end:
        p = STUDY / "history" / f"{d}.json"
        if not p.exists():
            missing.append(str(d))
        else:
            rec = json.loads(p.read_text())
            if rec.get("day") != d.isoformat():
                misdated.append(str(d))
            out.append(rec)
        d += timedelta(days=1)
    if missing or misdated:
        raise MissingInput(f"history [{start}, {end}): {len(missing)} missing {missing[:3]}, {len(misdated)} misdated {misdated[:3]}")
    return out


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def participation(history: list[dict], t: date) -> tuple[set, set, set]:
    """(prior participants, relayers, relayed-withdrawal senders), all from days before t (design s3, A1 item 6)."""
    prior, rel, senders = set(), set(), set()
    for h in history:
        if _d(h["day"]) >= t:
            continue
        prior.update(x["sender"] for x in h.get("tornado_txs", []))
        prior.update(x["depositor"] for x in h.get("deposits", []) if x.get("depositor"))
        for w in h.get("withdrawals", []):
            prior.update(p for p in w.get("payees", []) if p)
            if w.get("recipient"):
                prior.add(w["recipient"])
            if w.get("fee_payee"):
                rel.add(w["fee_payee"])
            if w.get("tx_sender") and w.get("tx_sender") != w.get("recipient"):
                senders.add(w["tx_sender"])
    return prior, rel, senders


def infrastructure(t: date, ofac_created: dict[str, str], relayers: set, relayed_senders: set) -> set:
    return {a for a, c in ofac_created.items() if c and _d(c) < t} | relayers | relayed_senders


def labels_for_task(history: list[dict], eligible: set, t: date, weeks: int = WEEKS) -> dict[str, int]:
    """Eligible addresses whose first ETH-pool deposit (as top-level sender) falls in [t, t + weeks) -> week index."""
    end = t + timedelta(weeks=weeks)
    first: dict[str, date] = {}
    for h in history:
        d = _d(h["day"])
        for x in h.get("deposits", []):
            a = x.get("depositor")
            if a and (a not in first or d < first[a]):
                first[a] = d
    return {a: (d - t).days // 7 for a, d in first.items() if a in eligible and t <= d < end}


def compact_history(history: list[dict]) -> dict:
    """First date per address for each role, so participation and labels are date comparisons (memory: OOM fix)."""
    first = {"participation": {}, "deposit": {}, "relayer": {}, "relayed_sender": {}}

    def put(kind, a, d):
        if a and (a not in first[kind] or d < first[kind][a]):
            first[kind][a] = d
    for h in history:
        d = _d(h["day"])
        for x in h.get("tornado_txs", []):
            put("participation", x["sender"], d)
        for x in h.get("deposits", []):
            put("participation", x.get("depositor"), d); put("deposit", x.get("depositor"), d)
        for w in h.get("withdrawals", []):
            for p_ in w.get("payees", []):
                put("participation", p_, d)
            put("participation", w.get("recipient"), d)
            put("relayer", w.get("fee_payee"), d)
            if w.get("tx_sender") and w.get("tx_sender") != w.get("recipient"):
                put("relayed_sender", w["tx_sender"], d)
    return first


def participation_compact(ch: dict, t: date) -> tuple[set, set, set]:
    before = lambda kind: {a for a, d in ch[kind].items() if d < t}
    return before("participation"), before("relayer"), before("relayed_sender")


def labels_compact(ch: dict, eligible: set, t: date, weeks: int = WEEKS) -> dict:
    end = t + timedelta(weeks=weeks)
    return {a: (d - t).days // 7 for a, d in ch["deposit"].items() if t <= d < end and a in eligible}


def sample_keys(addresses, task: str, seed: int = 0) -> np.ndarray:
    """A seeded uniform key per (task, address): the smallest keys form a uniform sample over pooled pairs."""
    import hashlib
    return np.array([int(hashlib.sha1(f"{seed}|{task}|{a}".encode()).hexdigest()[:15], 16) for a in addresses], dtype=np.int64)


def smallest_keys(addresses, keys: np.ndarray, k: int) -> list:
    if len(addresses) <= k:
        return list(addresses)
    idx = np.argpartition(keys, k)[:k]
    return [addresses[i] for i in idx]


POWER_FLOOR = 100


def power_decision(n8: int, n26: int | None = None, floor: int = POWER_FLOOR) -> dict:
    """Design s7 / A2: decided from counts only, before any score."""
    if n8 >= floor:
        return {"outcome": "scored", "horizon_weeks": 8, "positives_8w": n8}
    if n26 is None:
        return {"outcome": "needs_26w", "positives_8w": n8}
    if n26 >= floor:
        return {"outcome": "scored", "horizon_weeks": 26, "positives_8w": n8, "positives_26w": n26,
                "estimand": "26-week horizon: a different estimand from the 8-week primary"}
    return {"outcome": "underpowered", "positives_8w": n8, "positives_26w": n26}


def cutoff_rng(c: date, seed: int = 0) -> np.random.Generator:
    """One reproducible, independent bootstrap stream per evaluated cutoff (Codex V2: D needs independent draws)."""
    return np.random.default_rng(np.random.SeedSequence([seed, c.toordinal()]))


def draw_instance_positions(scen_of_instance: np.ndarray, rng) -> np.ndarray:
    """Resample whole instances WITHIN each scenario (A1 item 2), keeping each scenario's instance count fixed."""
    out = []
    for sc in np.unique(scen_of_instance):
        pos = np.flatnonzero(scen_of_instance == sc)
        out.append(pos[rng.integers(0, len(pos), len(pos))])
    return np.concatenate(out)


def aggregate(cutoffs: list[str], files: dict) -> dict:
    """Per-cutoff outcomes -> one receipt. 'complete' only when every cutoff has an explicit outcome; the primary
    shift contrast D only when all three are scored on the comparable 8-week horizon (Codex V6)."""
    res, status = {}, "complete"
    for c in cutoffs:
        f = files.get(c)
        if f is None or not Path(f).exists():
            res[c] = {"outcome": "missing"}; status = "incomplete"; continue
        r = json.loads(Path(f).read_text()).get(c, {"outcome": "malformed"})
        res[c] = r
        if r.get("outcome") not in ("scored", "underpowered", "below_floor"):
            status = "incomplete"
    comparable = all(res[c].get("outcome") == "scored" and res[c].get("horizon_weeks") == 8 for c in cutoffs)
    if comparable:
        ev_, p1, p2 = (res[c] for c in cutoffs)
        D = shift_contrast(np.array(ev_["syn_minus_s0_block_draws"]), np.array(p1["syn_minus_s0_block_draws"]),
                           np.array(p2["syn_minus_s0_block_draws"]))
        D["D"] = ev_["contrasts"]["SYN-S0"]["e4_diff"] - (p1["contrasts"]["SYN-S0"]["e4_diff"] + p2["contrasts"]["SYN-S0"]["e4_diff"]) / 2
        D["available"] = True
    else:
        D = {"available": False, "reason": "needs all three cutoffs scored on the 8-week horizon",
             "outcomes": {c: (res[c].get("outcome"), res[c].get("horizon_weeks")) for c in cutoffs}}
    return {"status": status, "cutoffs": res, "shift_contrast_D": D}


def block_recall_draws(flags: np.ndarray, weeks: np.ndarray, n_weeks: int, draws: int, rng) -> np.ndarray:
    """Bootstrap recall per detector, resampling whole weeks of real positives (A2 primary)."""
    by_week = [np.flatnonzero(weeks == w) for w in range(n_weeks)]
    out = np.empty((draws, flags.shape[1]))
    for b in range(draws):
        idx = np.concatenate([by_week[w] for w in rng.integers(0, n_weeks, n_weeks)])
        out[b] = flags[idx].mean(0) if len(idx) else np.nan
    return out


# ---------------------------------------------------------------- task assembly (needs the pre-cutoff data build)

import pandas as pd  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from gffs.tornado_features import FEATURES, account_features  # noqa: E402
from gffs.tornado_study_data import ofac_addresses, reference_month, task_dates  # noqa: E402,F401

REGISTRY = STUDY / "contracts_registry.parquet"
TRAIN_UNLABELLED, CAL_SAMPLE, ALERT_RATE, ROUND = 50_000, 200_000, 0.01, 10


EOA_EXCEPTIONS = {"0x8589427373d6d84e98730d7795d8f6f8731fda16"}   # listed, no creation record (deviation 2026-11-26)


def week_edges(t: date) -> pd.DataFrame:
    """All transactions of the feature week, including failures and contract creations (null destination)."""
    days = [t - timedelta(days=k) for k in range(7, 0, -1)]
    require_approval(days[-1])
    missing = [str(d) for d in days if not (STUDY / "edges" / f"{d}.parquet").exists()]
    if missing:
        raise MissingInput(f"feature week before {t}: missing {missing}")
    e = pd.concat([pq.read_table(STUDY / "edges" / f"{d}.parquet").to_pandas() for d in days], ignore_index=True)
    e["category"] = e["category"].astype(str)
    return e


def frame_senders(week: pd.DataFrame) -> set:
    """Senders of successful transactions, before any graph filtering (contract creators included; design s3, V5)."""
    return set(week.loc[week["category"] != "failed", "src"].unique())


def graph_edges(week: pd.DataFrame) -> pd.DataFrame:
    """Edges for the account graph: successful transactions with a destination."""
    return week[(week["category"] != "failed") & week["dst"].notna()]


def frame_for(t: date, week: pd.DataFrame) -> set:
    a, _ = reference_month(t)
    p = STUDY / "frames" / f"{a:%Y-%m}.parquet"
    if not p.exists():
        raise MissingInput(f"reference-month frame {p.name} missing")
    return set(pq.read_table(p)["address"].to_pylist()) | frame_senders(week)


def ofac_created_dates(registry: dict) -> dict:
    """Creation dates of the listed addresses. Only the documented EOA may lack a record; any other gap is an error."""
    out = {}
    for a in ofac_addresses():
        if registry.get(a):
            out[a] = registry[a]
        elif a in EOA_EXCEPTIONS:
            out[a] = "1970-01-01"
        else:
            raise MissingInput(f"listed address {a} has no creation record and is not a documented EOA")
    return out


def load_registry() -> dict:
    t = pq.read_table(REGISTRY).to_pydict()
    return dict(zip(t["address"], t["created"]))


def build_task(t: date, ch: dict, registry: dict, with_labels: bool = True, keep_edges: bool = False) -> dict:
    """Eligible set, positives (address -> deposit week) and features for task date t (design s3-s4, A1 item 6)."""
    week = week_edges(t)
    frame = frame_for(t, week)
    prior, rel, senders = participation_compact(ch, t)
    infra = infrastructure(t, ofac_created_dates(registry), rel, senders)
    frame_size, prior_excluded = len(frame), len(frame & prior)
    eligible = frame - prior - infra
    g = graph_edges(week)
    clean = g[~g["src"].isin(infra) & ~g["dst"].isin(infra)]
    del week, g
    senders = set(clean["src"].unique())
    nodes = pd.unique(pd.concat([clean["src"], clean["dst"]]))
    classes = {n: ("contract" if registry.get(n) and _d(registry[n]) < t else "eoa" if (n in frame or n in senders) else "unknown")
               for n in nodes}
    del frame, senders
    positives = labels_compact(ch, eligible, t) if with_labels else {}
    active = set(nodes) & eligible
    feats = account_features(clean, classes, targets=pd.Index(sorted(active)))
    out = {"t": t, "eligible": eligible, "positives": positives, "features": feats,
           "infra_size": len(infra), "frame_size": frame_size, "prior_excluded": prior_excluded}
    if keep_edges:                       # only the evaluation task needs them (synthetic injection); saves memory
        out.update(clean_edges=clean, classes=classes)
    return out


def X_for(task: dict, addresses) -> pd.DataFrame:
    """Feature rows for addresses; eligible addresses with no edge in the week get the all-zero vector."""
    return task["features"].reindex(pd.Index(list(addresses)), fill_value=0.0)[FEATURES].astype(float)


def detectors() -> dict:
    """The 10 Elliptic graph-only detector types, single-threaded (A1 clarification: deterministic scores)."""
    from gffs.e3e4 import GRAPH_DETECTORS
    out = {}
    for name, make in GRAPH_DETECTORS.items():
        def f(make=make):
            m = make()
            target = m.steps[-1][1] if hasattr(m, "steps") else m
            if hasattr(target, "n_jobs"):
                target.set_params(n_jobs=1)
            return m
        out[name] = f
    return out


def scores(model, X: pd.DataFrame) -> np.ndarray:
    return np.round(model.predict_proba(X)[:, 1], ROUND)


def strict_tau(s: np.ndarray, alpha: float = ALERT_RATE) -> tuple[float, float]:
    from gffs.e3e4_reanalysis import strict_threshold
    return strict_threshold(s, alpha)


def train_part(tk: dict) -> dict:
    """What training needs from one task: all positives, and its smallest-key unlabelled candidates (streaming)."""
    pos = sorted(tk["positives"])
    neg = sorted(a for a in tk["eligible"] if a not in tk["positives"])    # sorted: no set/hash order leaks (Biomed audit)
    keys = sample_keys(neg, str(tk["t"]))
    idx = np.lexsort((np.arange(len(neg)), keys))[:TRAIN_UNLABELLED]          # by key, ties by address order
    chosen = [neg[i] for i in idx]
    return {"Xp": X_for(tk, pos), "Xn": X_for(tk, chosen), "kn": keys[idx],
            "sizes": {"frame": tk["frame_size"], "eligible": len(tk["eligible"]), "positives": len(pos),
                      "active_eligible": len(tk["features"]), "prior_excluded": tk["prior_excluded"],
                      "infrastructure": tk["infra_size"]}}


def merge_training(parts: list[dict]) -> tuple[pd.DataFrame, np.ndarray]:
    """All positives plus the 50,000 smallest keys over the pooled (task, address) unlabelled pairs (seed 0)."""
    Xn = pd.concat([p["Xn"] for p in parts], ignore_index=True); kn = np.concatenate([p["kn"] for p in parts])
    keep = np.argsort(kn, kind="stable")[:TRAIN_UNLABELLED]
    Xp = pd.concat([p["Xp"] for p in parts], ignore_index=True)
    X = pd.concat([Xp, Xn.iloc[keep]], ignore_index=True)
    return X, np.r_[np.ones(len(Xp)), np.zeros(len(keep))]


def cal_part(tk: dict) -> dict:
    """What calibration needs: positives with their deposit weeks (S0) and a 200,000-address uniform sample (tau)."""
    el = sorted(tk["eligible"]); keys = sample_keys(el, str(tk["t"]))
    sample = smallest_keys(el, keys, CAL_SAMPLE)
    pos = sorted(tk["positives"])
    return {"Xc": X_for(tk, sample), "Xp": X_for(tk, pos), "weeks": np.array([tk["positives"][a] for a in pos]),
            "active": np.array([a in tk["features"].index for a in pos], dtype=bool),
            "sizes": {"frame": tk["frame_size"], "eligible": len(el), "positives": len(pos),
                      "active_eligible": len(tk["features"]), "prior_excluded": tk["prior_excluded"],
                      "infrastructure": tk["infra_size"]}}


def _per_cutoff(step: str, cutoffs) -> list[Path]:
    """Run `step` for each cutoff in its own process (memory is fully released between cutoffs)."""
    import subprocess, sys
    outs = []
    for c in cutoffs:
        subprocess.run([sys.executable, "-W", "ignore", "-m", "gffs.tornado_study", step, str(c)], check=True)
        outs.append(Path(f"results/tornado_{step.replace('-one', '')}_{c}.json"))
    return outs


def dry_run_all() -> dict:
    from gffs.tornado_study_data import EVAL_CUTOFFS
    out = {}
    for f in _per_cutoff("dry-run-one", EVAL_CUTOFFS):
        out.update(json.loads(f.read_text()))
    Path("results/tornado_dry_run.json").write_text(json.dumps(out, indent=1, default=str))
    return out


def dry_run(cutoffs=None) -> dict:
    """Training and calibration tasks only. Reports task sizes, feature coverage and realised calibration alert rates.
    No S0, synthetic or holdout recall is computed (those are study results)."""
    import gc
    from gffs.tornado_study_data import EVAL_CUTOFFS, HISTORY_START
    cutoffs = cutoffs or EVAL_CUTOFFS
    registry = load_registry()
    out = {}
    for c in cutoffs:
        td = task_dates(c)
        ch = compact_history(load_history(HISTORY_START, td["calibration"] + timedelta(weeks=WEEKS)))   # never past the cutoff
        parts = []
        for t in td["train"]:
            tk = build_task(t, ch, registry); parts.append(train_part(tk)); del tk; gc.collect()
        tk = build_task(td["calibration"], ch, registry); cal = cal_part(tk); del tk; gc.collect()
        X, y = merge_training(parts)
        rep = {"tasks": {**{str(t): p["sizes"] for t, p in zip(td["train"], parts)}, str(td["calibration"]): cal["sizes"]},
               "training_rows": int(len(y)), "training_positives": int(y.sum()), "detectors": {}}
        for name, make in detectors().items():
            m = make().fit(X, y.astype(int))
            tau, rate = strict_tau(scores(m, cal["Xc"]))
            n_c = len(cal["Xc"])
            rep["detectors"][name] = {"tau": tau, "realised_calibration_alert_rate": rate, "alerts": int(round(rate * n_c)),
                                      "calibration_n": n_c, "degenerate": bool(rate == 0.0)}
        out[str(c)] = rep
        print(c, json.dumps({k: rep[k] for k in ("training_rows", "training_positives")}), flush=True)
        Path("results").mkdir(exist_ok=True)
        Path(f"results/tornado_dry-run_{c}.json").write_text(json.dumps({str(c): rep}, indent=1, default=str))
    return out


def build_post_cutoff_history(end: date, approval_file: Path = APPROVAL) -> None:
    """Deposit/withdrawal history for [2022-08-08, end): the only post-cutoff data the run reads (labels).
    Refuses without the owner's approval file. Feature weeks are all pre-cutoff and already built."""
    require_approval(end - timedelta(days=1), approval_file=approval_file)
    from gffs import ethereum as eth
    from gffs.tornado_study_data import ofac_addresses, study_day
    fs, ofac = eth.filesystem(), ofac_addresses()
    d = CUTOFF
    while d < end:
        out = STUDY / "history" / f"{d}.json"
        if not out.exists():
            rec, _ = study_day(fs, d, ofac, write_edges=False, allow_post_cutoff=True)
            tmp = out.with_suffix(".part"); tmp.write_text(json.dumps(rec)); tmp.rename(out)
            print("post-cutoff history", d, rec["stats"]["deposits"], flush=True)
        d += timedelta(days=1)


def build_registry() -> None:
    """As-of contract evidence for every address in the study's feature weeks, plus the 38 OFAC addresses."""
    from gffs.tornado_aux import run_contracts
    addrs = set(ofac_addresses())
    for f in sorted((STUDY / "edges").glob("*.parquet")):
        t = pq.read_table(f, columns=["src", "dst"])
        addrs |= set(pd.unique(t["src"].to_pandas())) | set(pd.unique(t["dst"].to_pandas().dropna()))
    print("addresses", len(addrs), flush=True)
    pq.write_table(run_contracts(addrs), REGISTRY)


def _stress_sets() -> dict:
    from gffs.e3e4 import ALL_PAIRS
    from gffs.motifs import MOTIFS
    lit = json.loads(Path("results/literature_graph_v2.json").read_text())
    s4 = json.loads(Path("results/s4_alien.json").read_text())["s4"]["S4"]
    return {"S1": [tuple(x["pair"]) for x in lit["scenarios"]][:10],
            "S2": [ALL_PAIRS[i] for i in np.random.default_rng(0).choice(len(ALL_PAIRS), 10, replace=False)],
            "S3": [(m,) for m in MOTIFS], "S4": [tuple(x) for x in s4]}


def run_manifest(kind: str, out: Path | None = None) -> dict:
    """Pin a run to its code, inputs, versions and frozen constants (Codex architecture note, Biomed reproduction list).
    Inputs are content-hashed per directory; the run refuses to report if the tree is dirty."""
    import hashlib, platform, subprocess
    import sklearn, scipy
    from gffs.tornado_study_data import STUDY, EVAL_CUTOFFS, HISTORY_START
    def tree(d: Path) -> dict:
        h, n = hashlib.sha256(), 0
        for f in sorted(x for x in d.rglob("*") if x.is_file()):
            h.update(str(f.relative_to(d)).encode())
            with f.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            n += 1
        return {"files": n, "sha256": h.hexdigest()}
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
    m = {"kind": kind, "commit": git("rev-parse", "HEAD"), "dirty_tracked_files": git("status", "--porcelain", "-uno").splitlines(),
         "inputs": {d.name: tree(d) for d in sorted(STUDY.iterdir()) if d.is_dir()},
         "registry_sha256": hashlib.sha256((STUDY / "contracts_registry.parquet").read_bytes()).hexdigest(),
         "versions": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
                      "sklearn": sklearn.__version__, "scipy": scipy.__version__},
         "frozen": {"cutoffs": [str(c) for c in EVAL_CUTOFFS], "history_start": str(HISTORY_START), "weeks": WEEKS,
                    "power_floor": POWER_FLOOR, "max_discard_rate": MAX_DISCARD_RATE, "cutoff_streams": "SeedSequence([0, ordinal])",
                    "boots": 1000, "detectors": sorted(detectors())}}
    _write_json(out or Path(f"results/tornado_{kind}_manifest.json"), m)
    return m


def run() -> dict:
    """The single frozen run (design + A1-A3): post-cutoff labels (gated), one process per cutoff, then aggregate()."""
    from gffs.tornado_study_data import EVAL_CUTOFFS
    man = run_manifest("run")
    if man["dirty_tracked_files"]:
        raise MissingInput(f"tracked files modified; the run must be pinned to a clean commit: {man['dirty_tracked_files']}")
    build_post_cutoff_history(CUTOFF + timedelta(weeks=WEEKS))          # 8-week labels; the 26-week branch builds more
    files = {str(c): Path(f"results/tornado_run_{c}.json") for c in EVAL_CUTOFFS}
    _per_cutoff("run-one", EVAL_CUTOFFS)
    out = aggregate([str(c) for c in EVAL_CUTOFFS], files)
    _write_json(Path("results/tornado_stage2.json"), out)
    return out


def _receipt(c, rec: dict) -> None:
    """Every cutoff ends with exactly one explicit outcome file (Codex V6), written atomically."""
    _write_json(Path(f"results/tornado_run_{c}.json"), {str(c): rec})


def run_one(cutoffs, rehearsal: bool = False) -> dict:
    """One evaluated cutoff of the frozen run. Post-cutoff labels only behind the approval gate.
    Order per cutoff: counts -> power receipt (written before any score) -> fit -> score -> evaluate -> receipt.
    rehearsal=True: the calibration week stands in for the evaluation week (all pre-cutoff, no new labels), the full code
    path runs, and ONLY shapes and finiteness are written: no metric value is printed or saved."""
    import gc
    from gffs.scenarios import size_sampler_from
    from gffs.tornado_study_data import HISTORY_START
    registry, sets, results = load_registry(), _stress_sets(), {}
    for c in cutoffs:
        td = task_dates(c); weeks = WEEKS
        ev_date = td["calibration"] if rehearsal else c
        ch = compact_history(load_history(HISTORY_START, ev_date + timedelta(weeks=WEEKS)))
        ev = build_task(ev_date, ch, registry, keep_edges=True)
        n8 = len(ev["positives"])
        if c == CUTOFF and not rehearsal:                             # power rule (s7): counts only, before any score
            rule = power_decision(n8)
            if rule["outcome"] == "needs_26w":
                build_post_cutoff_history(c + timedelta(weeks=26))
                ch = compact_history(load_history(HISTORY_START, c + timedelta(weeks=26)))
                ev["positives"] = labels_compact(ch, ev["eligible"], c, weeks=26)
                rule = power_decision(n8, len(ev["positives"]))
        else:                                                         # placebo cutoffs: 8-week only, same floor
            rule = power_decision(n8)
            if rule["outcome"] != "scored":
                rule = {"outcome": "below_floor", "positives_8w": n8}
        weeks = rule.get("horizon_weeks", WEEKS)
        tk = build_task(td["calibration"], ch, registry); cal = cal_part(tk); del tk; gc.collect()
        n_s0 = len(cal["Xp"])
        if rule["outcome"] == "scored" and n_s0 < POWER_FLOOR:
            rule = {"outcome": "below_floor", "positives_8w": n8, "s0_positives": n_s0, "reason": "calibration-week positives"}
        rule["s0_positives"] = n_s0
        if not rehearsal:
            _write_json(Path(f"results/tornado_power_{c}.json"), rule)
        if rule["outcome"] != "scored":
            if not rehearsal:
                _receipt(c, rule)
            results[str(c)] = rule
            continue
        parts = []
        for t in td["train"]:
            tk = build_task(t, ch, registry); parts.append(train_part(tk)); del tk; gc.collect()
        X, y = merge_training(parts)
        act = pd.concat([p["Xp"] for p in parts], ignore_index=True)
        sampler = size_sampler_from(act.rename(columns={"in_W": "in_deg", "out_W": "out_deg", "peel_run_W": "peel_run"}),
                                    pd.Series(1, index=act.index))
        syn_X = synthetic_accounts(ev, sets, sampler)
        names = sorted(detectors())
        posh = sorted(ev["positives"])
        X0, Xh, Xc = cal["Xp"], X_for(ev, posh), cal["Xc"]
        sc = {"cal": [], "S0": [], "H": [], **{k: [] for k in syn_X}}                # raw scores, one column per detector
        model_ids, taus = {}, {}
        for j, name in enumerate(names):
            m = detectors()[name]().fit(X, y.astype(int))           # fitted ONCE; scores every arm and the holdout (A1)
            sc["cal"].append(scores(m, Xc)); sc["S0"].append(scores(m, X0)); sc["H"].append(scores(m, Xh))
            for k in syn_X:
                sc[k].append(scores(m, syn_X[k][0]))
            tau, rate = strict_tau(sc["cal"][-1])
            taus[name] = {"tau": tau, "calibration_alert_rate": rate, "alerts": int(round(rate * len(Xc))), "calibration_n": len(Xc)}
            model_ids[name] = __import__("hashlib").sha256(__import__("pickle").dumps(m)).hexdigest()[:16]
        sc = {k: np.column_stack(v) for k, v in sc.items()}
        keep = [j for j, nme in enumerate(names) if taus[nme]["calibration_alert_rate"] > 0]      # Amendment A3
        kept_names = [names[j] for j in keep]
        h_weeks = np.array([ev["positives"][a] for a in posh])

        def flags(alpha):
            t = np.array([strict_tau(sc["cal"][:, j], alpha)[0] for j in keep])
            f = lambda M: (M[:, keep] > t).astype(float)
            return f(sc["S0"]), f(sc["H"]), {k: (f(sc[k]),) + tuple(v[1:]) for k, v in syn_X.items()}
        S0, H, syn = flags(ALERT_RATE)
        r = evaluate(kept_names, S0, cal["weeks"], syn, H, h_weeks, h_n_weeks=weeks, seed=cutoff_rng(c))
        # ---- design s8 "also reported": descriptive, never criteria; A1 equal-instance sensitivity with its interval
        desc = {"equal_instance_weighting": evaluate(kept_names, S0, cal["weeks"], syn, H, h_weeks, h_n_weeks=weeks,
                                                      seed=cutoff_rng(c, seed=1), equal_instances=True)}
        for alpha in (0.005, 0.02):
            S0a, Ha, syna = flags(alpha)
            desc[f"alert_rate_{alpha}"] = evaluate(kept_names, S0a, cal["weeks"], syna, Ha, h_weeks, boots=0, h_n_weeks=weeks)
        act_h = np.array([a in ev["features"].index for a in posh], dtype=bool)
        desc["active_only"] = {**evaluate(kept_names, S0[cal["active"]], cal["weeks"][cal["active"]], syn, H[act_h], h_weeks[act_h],
                                          boots=0, h_n_weeks=weeks),
                               "n_holdout_active": int(act_h.sum()), "n_s0_active": int(cal["active"].sum())}
        desc["per_scenario_recall"] = {k: {int(sid): dict(zip(kept_names, v[0][v[2] == sid].mean(0).tolist()))
                                           for sid in np.unique(v[2])} for k, v in syn.items()}
        desc["deferred"] = {"day_block_interval": "deferred, dated note 2026-12-03", "refit_workflow": "deferred, dated note 2026-12-03",
                            "recipients": "deferred, dated note 2026-12-03"}
        for k_ in ("syn_minus_s0_block_draws",):
            for d_ in desc.values():
                if isinstance(d_, dict):
                    d_.pop(k_, None)
        r["descriptive_s8"] = desc
        r["degenerate_detectors_excluded"] = [nme for j, nme in enumerate(names) if j not in keep]
        r.update({"outcome": "scored", "horizon_weeks": weeks, "power": rule, "thresholds": taus, "model_hash": model_ids,
                  "sizes": {"eligible": len(ev["eligible"]), "holdout_positives": len(posh), "s0_positives": len(X0)}})
        if "estimand" in rule:
            r["estimand_note"] = rule["estimand"]
        if rehearsal:
            fin = lambda iv: iv is not None and bool(np.isfinite(iv).all())
            shape = {"detectors_kept": len(r["recall_holdout"]), "excluded": r["degenerate_detectors_excluded"],
                     "alerts": {k: (v["alerts"], v["calibration_n"]) for k, v in taus.items()},
                     "arms": sorted(r["metrics"]), "contrasts": sorted(r["contrasts"]), "n_holdout": r["n_holdout"], "n_s0": r["n_s0"],
                     "synthetic_rows": {k: int(len(v[1])) for k, v in syn.items()},
                     "e4_finite_all_arms": bool(all(np.isfinite(m["e4"]) for m in r["metrics"].values())),
                     "block_status": r["block_diagnostics"]["status"],
                     "block_ci_finite_where_available": bool(all(fin(c_["ci_block"]) for c_ in r["contrasts"].values()))
                                                         if r["block_diagnostics"]["status"] == "available" else None,
                     "iid_ci_finite": bool(all(fin(c_["ci_iid"]) for c_ in r["contrasts"].values())),
                     "rho_undefined_only_for_constant_baselines": bool(all(np.isfinite(m["rho"]) for a, m in r["metrics"].items()
                                                                          if a not in ("B_const", "B_zero"))),
                     "block_draws": len(r["syn_minus_s0_block_draws"]), "redraw_rate": r["block_diagnostics"]["redraw_rate"]}
            _write_json(Path(f"results/tornado_rehearsal_{c}.json"), shape)
            print("rehearsal", c, json.dumps(shape), flush=True)
            continue
        results[str(c)] = r
        _receipt(c, r)
    return results


# ---------------------------------------------------------------- synthetic accounts and metrics (design s6, s8; A1, A2)

def synthetic_accounts(task: dict, sets: dict[str, list[tuple]], sampler, per: int = 200, seed: int = 0):
    """Each instance = Elliptic's motif shapes with accounts as nodes and S (payment) edges, attached by one S edge from
    a distinct active eligible account of the evaluation week (contexts never shared, so instances never interact).
    Returns {set: (features of its synthetic accounts, instance id per row, scenario id per row)}."""
    from gffs.scenarios import scenario
    rng = np.random.default_rng(seed)
    active = np.array(sorted(task["features"].index))
    total = sum(len(p) for p in sets.values()) * per
    ctx = rng.choice(active, total, replace=False)
    rows, owner, k = [], {}, 0
    for sname, pairs in sets.items():
        for pi, pair in enumerate(pairs):
            for _ in range(per):
                kk, L = sampler(rng)
                nodes, es, entry = scenario(tuple(pair), kk, L, prefix=f"syn:{sname}:{k}")
                rows += [(a, b, "simple_transfer") for a, b in es] + [(ctx[k], entry, "simple_transfer")]
                for n in nodes:
                    owner[n] = (sname, k, pi)
                k += 1
    syn = pd.DataFrame(rows, columns=["src", "dst", "category"])
    combined = pd.concat([task["clean_edges"][["src", "dst", "category"]], syn], ignore_index=True)
    senders = set(syn["src"])
    classes = {**task["classes"], **{n: ("eoa" if n in senders else "unknown") for n in owner}}
    feats = account_features(combined, classes, targets=pd.Index(sorted(owner)))
    out = {}
    for sname in sets:
        idx = [n for n in feats.index if owner[n][0] == sname]
        out[sname] = (feats.loc[idx, FEATURES].astype(float), np.array([owner[n][1] for n in idx]),
                      np.array([owner[n][2] for n in idx]))
    return out


def _prep_syn(syn: dict) -> dict:
    """Per set: per-instance hits and sizes, and each instance's scenario (2-tuples mean a single scenario)."""
    out = {}
    for s_, v in syn.items():
        F, inst = v[0], v[1]
        scen = v[2] if len(v) > 2 else np.zeros(len(inst), int)
        ids, first, inv = np.unique(inst, return_index=True, return_inverse=True)
        hits = np.zeros((len(ids), F.shape[1])); np.add.at(hits, inv, F)
        out[s_] = {"hits": hits, "size": np.bincount(inv, minlength=len(ids)).astype(float), "scen": np.asarray(scen)[first]}
    return out


def _arm_recalls(names, S0, pre, idx0=None, draw=None, equal_instances=False):
    rec = {"S0": (S0 if idx0 is None else S0[idx0]).mean(0)}
    for s_, p in pre.items():
        d = np.arange(len(p["size"])) if draw is None else draw[s_]
        rec[s_] = (p["hits"][d] / p["size"][d][:, None]).mean(0) if equal_instances else p["hits"][d].sum(0) / p["size"][d].sum()
    rec["SYN"] = np.mean([rec[k] for k in ("S1", "S2", "S3") if k in rec], axis=0)
    m = rec["S0"].mean()
    rec["B_const"] = np.full(len(names), m); rec["B_shrink"] = 0.5 * rec["S0"] + 0.5 * m; rec["B_zero"] = np.zeros(len(names))
    return rec


def _rho(a, b):
    from scipy.stats import spearmanr
    return float("nan") if np.std(a) == 0 or np.std(b) == 0 else float(spearmanr(a, b)[0])


CONTRASTS = [("SYN", "S0"), ("S1", "S0"), ("S2", "S0"), ("S3", "S0"), ("S1", "S2"), ("SYN", "B_shrink"), ("SYN", "B_const"),
             ("S4", "S0"), ("S4", "S1"), ("S4", "S2")]
MAX_DISCARD_RATE = 0.20      # sparse-week rule, proposed 2026-12-01 before any evaluation (AGENT_DISCUSSION.md)


def evaluate(names, S0, s0_weeks, syn, H, h_weeks, boots: int = 1000, seed=0, h_n_weeks: int = WEEKS,
             s0_n_weeks: int = WEEKS, equal_instances: bool = False) -> dict:
    """Arms' recalls vs holdout recall across detectors. S0/H: positives x detectors flags with block index (week);
    syn: {set: (flags, instance id per node, scenario id per node)}. Primary interval (A2): real positives resampled by
    block, synthetic instances resampled whole within each scenario; secondary: positives i.i.d. Every arm and detector
    shares each draw. Sparse-week rule: the block interval is reported as unavailable (never NaN) when fewer than half
    of the blocks hold a positive, or when more than 20% of block draws had to be redrawn for containing no positive."""
    rng = seed if isinstance(seed, np.random.Generator) else np.random.default_rng(seed)
    pre = _prep_syn(syn)
    hold = H.mean(0)
    rec = _arm_recalls(names, S0, pre, equal_instances=equal_instances)
    metrics = {a: {"e4": float(np.abs(r - hold).mean()), "signed": float((r - hold).mean()), "rho": _rho(r, hold)}
               for a, r in rec.items()}
    pairs = [(a, b) for a, b in CONTRASTS if a in rec and b in rec]
    wk_h = [np.flatnonzero(h_weeks == w) for w in range(h_n_weeks)]; wk_0 = [np.flatnonzero(s0_weeks == w) for w in range(s0_n_weeks)]
    occ_h, occ_0 = sum(len(x) > 0 for x in wk_h), sum(len(x) > 0 for x in wk_0)
    need_h, need_0 = -(-h_n_weeks // 2), -(-s0_n_weeks // 2)
    draws = {k: {p: [] for p in pairs} for k in ("block", "iid", "rho_block")}
    discards = 0
    for _ in range(boots):
        inst = {s_: draw_instance_positions(p["scen"], rng) for s_, p in pre.items()}
        for _try in range(100):
            ih = np.concatenate([wk_h[w] for w in rng.integers(0, h_n_weeks, h_n_weeks)])
            i0 = np.concatenate([wk_0[w] for w in rng.integers(0, s0_n_weeks, s0_n_weeks)])
            if len(ih) and len(i0):
                break
            discards += 1
        jh, j0 = rng.integers(0, len(H), len(H)), rng.integers(0, len(S0), len(S0))
        for kind, (a_idx, h_idx) in (("block", (i0, ih)), ("iid", (j0, jh))):
            if not len(h_idx) or not len(a_idx):
                continue
            r = _arm_recalls(names, S0, pre, a_idx, inst, equal_instances); h = H[h_idx].mean(0)
            for a, b in pairs:
                draws[kind][(a, b)].append(np.abs(r[a] - h).mean() - np.abs(r[b] - h).mean())
                if kind == "block":
                    d = _rho(r[a], h) - _rho(r[b], h)
                    if np.isfinite(d):
                        draws["rho_block"][(a, b)].append(d)
    rate = discards / max(1, boots + discards)
    block_ok = occ_h >= need_h and occ_0 >= need_0 and rate <= MAX_DISCARD_RATE
    status = "available" if block_ok else (f"unavailable: holdout weeks {occ_h}/{h_n_weeks} (need {need_h}), "
                                             f"S0 weeks {occ_0}/{s0_n_weeks} (need {need_0}), redraw rate {rate:.2f}")
    pct = lambda x: [float(v) for v in np.percentile(x, [2.5, 97.5])] if len(x) else None
    contrasts = {f"{a}-{b}": {"e4_diff": metrics[a]["e4"] - metrics[b]["e4"],
                              "ci_block": pct(draws["block"][(a, b)]) if block_ok else None, "block_status": status,
                              "ci_iid": pct(draws["iid"][(a, b)]),
                              "rho_diff": metrics[a]["rho"] - metrics[b]["rho"],
                              "rho_ci_block": pct(draws["rho_block"][(a, b)]) if block_ok else None,
                              "rho_valid_draws": len(draws["rho_block"][(a, b)])}
                 for a, b in pairs}
    return {"recall_holdout": dict(zip(names, hold.tolist())), "recall_arms": {a: dict(zip(names, r.tolist())) for a, r in rec.items()},
            "metrics": metrics, "contrasts": contrasts,
            "syn_minus_s0_block_draws": draws["block"][("SYN", "S0")] if block_ok else [],
            "block_diagnostics": {"occupied_weeks_holdout": occ_h, "occupied_weeks_s0": occ_0, "redraws": discards,
                                  "redraw_rate": rate, "status": status},
            "n_holdout": int(len(H)), "n_s0": int(len(S0)), "equal_instances": equal_instances}


def shift_contrast(d_event: np.ndarray, d_p1: np.ndarray, d_p2: np.ndarray) -> dict:
    """A1 item 4: D = Delta_C - (Delta_P1 + Delta_P2)/2 from independent per-cutoff bootstrap draws (index-paired)."""
    n = min(len(d_event), len(d_p1), len(d_p2))
    d = np.asarray(d_event[:n]) - (np.asarray(d_p1[:n]) + np.asarray(d_p2[:n])) / 2
    return {"D": float(np.mean(d_event) - (np.mean(d_p1) + np.mean(d_p2)) / 2), "ci": [float(v) for v in np.percentile(d, [2.5, 97.5])]}


if __name__ == "__main__":
    import sys
    step = sys.argv[1] if len(sys.argv) > 1 else "dry-run"
    arg = [date.fromisoformat(sys.argv[2])] if len(sys.argv) > 2 else None
    {"dry-run": lambda: dry_run_all(), "dry-run-one": lambda: dry_run(arg), "registry": build_registry,
     "run": run, "run-one": lambda: run_one(arg), "rehearse": lambda: run_one(arg, rehearsal=True),
     "manifest": lambda: print(json.dumps(run_manifest("pre_cutoff"), indent=1)[:2000])}[step]()
