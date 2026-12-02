"""E01 learner dataset: hard instances labelled by the two-stage certified solver (resumable JSONL cache).

Split rule, fixed before any instance exists (docs/e01-scheduling.md, "Learner v0"):
compositional axis: sort the six two-extension families by name and hold out every third (indices 2 and 5);
every single atom still appears in training.

    python -m gffs.sched.dataset            # -> data/sched/dataset.jsonl
    python -m gffs.sched.dataset validate   # -> results/e01_dataset_validation.json
"""
from __future__ import annotations

import json
from pathlib import Path

from gffs.sched.atoms import BASE
from gffs.sched.generate import TEMPLATES, family_id, generate, instance_fingerprint
from gffs.sched.solve import solve
from gffs.sched.spec import compile_spec
from gffs.sched.trace import EXTENSIONS, compositions

OUT = Path("data/sched/dataset.jsonl")
SEEDS = 20
FIRST, SECOND = 30.0, 300.0


def held_out_families() -> set[str]:
    pairs = sorted(c for c in compositions() if len(c) == len(BASE) + 2)
    pairs = sorted(pairs, key=lambda c: "+".join(sorted(c[2:])))
    return {"fam:" + "+".join(list(BASE) + [m for m in ("release_dates", "deadlines", "resource_calendar", "min_time_lags")
                                           if m in c]) for i, c in enumerate(pairs) if i % 3 == 2}


MANIFEST = OUT.with_name("dataset_manifest.json")


def versions() -> dict:
    """What a cached label depends on: the generator, solver and graph-hash stack (Codex P2: bind resume to versions)."""
    import platform, networkx, numpy, scipy
    try:
        import highspy
        hv = getattr(highspy, "__version__", "bundled")
    except ImportError:
        hv = "scipy-bundled"
    return {"python": platform.python_version(), "numpy": numpy.__version__, "scipy": scipy.__version__,
            "networkx": networkx.__version__, "highs": hv, "first_stage_s": FIRST, "second_stage_s": SECOND, "seeds": SEEDS}


def expected():
    """Every (composition, template, seed) the dataset must hold, with its regenerated spec."""
    for comp in compositions():
        for tpl in TEMPLATES:
            for seed in range(SEEDS):
                yield comp, tpl, seed, generate(comp, tpl, seed, hard=True)


def validate(rows: list[dict] | None = None) -> dict:
    """Completeness and integrity before any learner score (Codex P2): every expected key present exactly once, spec and
    fingerprint equal to a fresh regeneration, every optimal label re-verified independently, unresolved labels by family."""
    from collections import Counter, defaultdict
    from gffs.sched.verify import verify
    rows = rows if rows is not None else [json.loads(l) for l in OUT.read_text().splitlines()]
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["family"], r["template"], r["seed"])].append(r)
    problems, status = [], defaultdict(Counter)
    n_expected = 0
    for comp, tpl, seed, spec in expected():
        n_expected += 1
        key = (family_id(spec), tpl, seed); got = by_key.pop(key, [])
        if len(got) != 1:
            problems.append(f"{key}: {len(got)} rows"); continue
        r = got[0]
        if json.dumps(r["spec"], sort_keys=True) != json.dumps(spec, sort_keys=True):
            problems.append(f"{key}: spec differs from regeneration")
        if r["fingerprint"] != instance_fingerprint(spec):
            problems.append(f"{key}: fingerprint differs")
        st = r["target"]["status"]; status[key[0]][st] += 1
        if st == "optimal":
            if not r["target"].get("certified_optimal"):
                problems.append(f"{key}: optimal without certificate")
            v = verify(compile_spec(r["spec"]), {k: int(x) for k, x in r["target"]["starts"].items()})
            if v:
                problems.append(f"{key}: stored schedule fails verification: {v[:2]}")
            elif max(r["target"]["starts"][t["id"]] + t["duration"] for t in r["spec"]["tasks"]) != r["target"]["makespan"]:
                problems.append(f"{key}: makespan does not match starts")
    problems += [f"{k}: unexpected row" for k in by_key]
    unresolved = {f: sum(n for s_, n in c.items() if s_ not in ("optimal", "infeasible")) for f, c in status.items()}
    return {"ok": not problems, "rows": len(rows), "expected": n_expected, "problems": problems[:50], "n_problems": len(problems),
            "status_by_family": {f: dict(c) for f, c in sorted(status.items())}, "unresolved_by_family": unresolved,
            "versions": versions()}


def build() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if MANIFEST.exists() and OUT.exists():
        old = json.loads(MANIFEST.read_text())
        if old != versions():
            raise RuntimeError(f"cached labels were made with {old}; now {versions()}: rebuild into a new file, never mix")
    else:
        MANIFEST.write_text(json.dumps(versions(), indent=1))
    if OUT.exists():
        done = {(r["family"], r["template"], r["seed"]): r["fingerprint"] for r in map(json.loads, OUT.read_text().splitlines())}
    with OUT.open("a") as fh:
        for comp in compositions():
            for tpl in TEMPLATES:
                for seed in range(SEEDS):
                    spec = generate(comp, tpl, seed, hard=True)
                    key = (family_id(spec), tpl, seed)
                    if key in done:
                        if done[key] != instance_fingerprint(spec):
                            raise RuntimeError(f"{key}: cached fingerprint {done[key]} != regenerated {instance_fingerprint(spec)}")
                        continue
                    inst = compile_spec(spec)
                    r = solve(inst, time_limit=FIRST)
                    if r["status"] not in ("optimal", "infeasible"):
                        r = {**solve(inst, time_limit=SECOND), "second_stage": True}
                    fh.write(json.dumps({"family": key[0], "template": tpl, "seed": seed, "fingerprint": instance_fingerprint(spec),
                                         "spec": spec, "target": {k: r.get(k) for k in ("status", "makespan", "starts", "certified_optimal")}}) + "\n")
                    fh.flush()


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["validate"]:
        rep = validate(); Path("results/e01_dataset_validation.json").write_text(json.dumps(rep, indent=1))
        print(json.dumps({k: rep[k] for k in ("ok", "rows", "expected", "n_problems", "unresolved_by_family")}, indent=1))
    else:
        print("held-out families:", sorted(held_out_families()))
        build()
