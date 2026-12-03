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


OUT_V1 = OUT.with_name("dataset_v1.jsonl")   # 2 Dec 2026: seeds doubled (20 -> 40) at the owner's request; v0 kept as is
SEEDS_V1 = 40


def manifest_path(out: Path) -> Path:
    return out.with_name(out.stem + "_manifest.json")


def versions(seeds: int = SEEDS) -> dict:
    """What a cached label depends on: the generator, solver and graph-hash stack (Codex P2: bind resume to versions)."""
    import platform, networkx, numpy, scipy
    try:
        import highspy
        hv = getattr(highspy, "__version__", "bundled")
    except ImportError:
        hv = "scipy-bundled"
    return {"python": platform.python_version(), "numpy": numpy.__version__, "scipy": scipy.__version__,
            "networkx": networkx.__version__, "highs": hv, "first_stage_s": FIRST, "second_stage_s": SECOND, "seeds": seeds}


def expected(seeds: int = SEEDS):
    """Every (composition, template, seed) the dataset must hold, with its regenerated spec."""
    for comp in compositions():
        for tpl in TEMPLATES:
            for seed in range(seeds):
                yield comp, tpl, seed, generate(comp, tpl, seed, hard=True)


def validate(rows: list[dict] | None = None, out: Path = OUT, seeds: int = SEEDS) -> dict:
    """Completeness and integrity before any learner score (Codex P2): every expected key present exactly once, spec and
    fingerprint equal to a fresh regeneration, every optimal label re-verified independently, unresolved labels by family."""
    from collections import Counter, defaultdict
    from gffs.sched.verify import verify
    rows = rows if rows is not None else [json.loads(l) for l in out.read_text().splitlines()]
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["family"], r["template"], r["seed"])].append(r)
    problems, status = [], defaultdict(Counter)
    n_expected = 0
    for comp, tpl, seed, spec in expected(seeds):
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
            "versions": versions(seeds)}


def build(out: Path = OUT, seeds: int = SEEDS) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    done, man = {}, manifest_path(out)
    if man.exists() and out.exists():
        old = json.loads(man.read_text())
        if old != versions(seeds):
            raise RuntimeError(f"cached labels were made with {old}; now {versions(seeds)}: rebuild into a new file, never mix")
    else:
        man.write_text(json.dumps(versions(seeds), indent=1))
    if out.exists():
        done = {(r["family"], r["template"], r["seed"]): r["fingerprint"] for r in map(json.loads, out.read_text().splitlines())}
    with out.open("a") as fh:
        for comp in compositions():
            for tpl in TEMPLATES:
                for seed in range(seeds):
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
    elif sys.argv[1:] == ["build-v1"]:
        if not OUT_V1.exists():                     # seeds 0-19 regenerate identically (validated), so v0 labels carry over
            assert validate()["ok"], "v0 must validate before its labels are reused"
            OUT_V1.write_text(OUT.read_text())
        build(OUT_V1, SEEDS_V1)
    elif sys.argv[1:] == ["validate-v1"]:
        rep = validate(out=OUT_V1, seeds=SEEDS_V1); Path("results/e01_dataset_v1_validation.json").write_text(json.dumps(rep, indent=1))
        print(json.dumps({k: rep[k] for k in ("ok", "rows", "expected", "n_problems", "unresolved_by_family")}, indent=1))
    else:
        print("held-out families:", sorted(held_out_families()))
        build()
