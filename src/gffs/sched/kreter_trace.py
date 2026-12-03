"""E01 positive-control trace (Codex, 27 Nov): Atom -> Combination -> Scenario -> solver certificate, with literature
evidence bound to the exact certified scenario. Known-availability control: Kreter and co-authors study resource
calendars together with general temporal constraints (minimum and maximum time lags) before 2020.
Negative control (Biomed reverse tracing): the same evidence attached to a mismatched combination must fail coverage.

    python -m gffs.sched.kreter_trace      # -> results/e01_kreter_trace.json
"""
from __future__ import annotations

import json
from pathlib import Path

from gffs.sched.atoms import ATOMS, BASE
from gffs.sched.dataset import OUT, versions
from gffs.sched.records import Combination, content_id
from gffs.sched.spec import compile_spec
from gffs.sched.verify import verify

EXTENSION = ("resource_calendar", "min_time_lags")

# What each work is claimed to show, where that claim can be checked, and what our local model does differently.
# "checked_by" is what has actually been read; anything stronger needs full text (listed per work).
EVIDENCE = [
    {"openalex": "W2178475976", "doi": "10.1016/j.ejor.2015.11.021",
     "work": "Kreter, Rieck, Zimmermann. Models and solution procedures for the resource-constrained project scheduling "
             "problem with general temporal constraints and calendars. EJOR 251(2)",
     "reported_years": {"openalex": 2015, "undermind_and_issue": 2016},
     "atoms_studied": ["precedence", "renewable_capacity", "resource_calendar", "min_time_lags", "max_time_lags"],
     "relation": "joint model: renewable resources with calendars + general temporal constraints (min and max lags)",
     "checked_by": "title and OpenAlex metadata (this session); institutional abstract (Codex, 27 Nov)",
     "needs_full_text": ["whether calendars apply to resources, activities or both",
                         "interruption semantics (which activities may be interrupted at calendar breaks)",
                         "whether every test instance combines calendars with lags, or only some"]},
    {"openalex": "W1440160528", "doi": "10.1007/978-3-319-23219-5_19",
     "work": "Kreter, Schutt, Stuckey. Modeling and Solving Project Scheduling with Calendars. CP 2015, LNCS",
     "reported_years": {"openalex": 2015},
     "atoms_studied": ["precedence", "renewable_capacity", "resource_calendar", "min_time_lags", "max_time_lags"],
     "relation": "constraint-programming models for RCPSP/max-cal (calendars + general temporal constraints)",
     "checked_by": "title and OpenAlex metadata (this session); abstract and section 1 of the author PDF (Codex, 27 Nov)",
     "needs_full_text": ["the exact calendar model (break periods per resource vs per activity)",
                         "which activities are interruptible"]},
    {"openalex": "W2574295746", "doi": "10.1007/s10601-016-9266-6",
     "work": "Kreter, Schutt, Stuckey. Using constraint programming for solving RCPSP/max-cal. Constraints (2017)",
     "reported_years": {"openalex": 2017},
     "atoms_studied": ["precedence", "renewable_capacity", "resource_calendar", "min_time_lags", "max_time_lags"],
     "relation": "journal version of the CP models (RCPSP/max-cal)",
     "checked_by": "title and OpenAlex metadata only (this session)",
     "needs_full_text": ["everything beyond the problem name in the title"]},
]

SCOPE_DIFFERENCES = [
    "Our tasks are non-preemptive; the Kreter models allow some activities to be interrupted at calendar breaks.",
    "Our resource calendar lowers one renewable resource's capacity in given intervals; theirs defines availability "
    "per resource and per activity (to confirm from full text).",
    "This family uses minimum lags only; the papers also use maximum lags. `max_time_lags` exists as a generator "
    "mechanism but is not in the E01 atom catalogue, so the trace covers a strict subset of the studied relation.",
]


def evidence_covers(atoms: list[str], evidence: list[dict]) -> dict:
    """A combination is covered when every extension atom (beyond the RCPSP core) is studied jointly in one work."""
    ext = sorted(set(atoms) - set(BASE))
    hits = [e["openalex"] for e in evidence if set(ext) <= set(e["atoms_studied"])]
    return {"extension_atoms": ext, "covered": bool(hits), "covering_works": hits}


def build(dataset: Path = OUT) -> dict:
    comb = Combination(atoms=list(BASE + EXTENSION))
    family = "fam:" + "+".join(list(BASE) + [m for m in ("release_dates", "deadlines", "resource_calendar", "min_time_lags")
                                             if m in EXTENSION])
    rows = [json.loads(l) for l in dataset.read_text().splitlines()]
    row = min((r for r in rows if r["family"] == family and r["target"]["status"] == "optimal"),
              key=lambda r: (r["template"], r["seed"]))
    inst = compile_spec(row["spec"])
    starts = {k: int(v) for k, v in row["target"]["starts"].items()}
    problems = verify(inst, starts)
    makespan = max(starts[t.id] + t.duration for t in inst.tasks)
    scenario_id = content_id("scn_", row["spec"])
    certificate = {"status": row["target"]["status"], "certified_optimal": row["target"]["certified_optimal"],
                   "makespan": row["target"]["makespan"], "recomputed_makespan": makespan,
                   "independent_verifier": "ok" if not problems else problems, "solver_stack": versions()}
    cover = evidence_covers(comb.atoms, EVIDENCE)
    mismatched = evidence_covers(list(BASE) + ["deadlines", "release_dates"], EVIDENCE)     # negative control
    binding = {"scenario_id": scenario_id, "certificate": {k: certificate[k] for k in ("status", "makespan")},
               "evidence": sorted(e["openalex"] for e in EVIDENCE)}
    return {
        "trace_id": content_id("trc_", binding),
        "atoms": [{"id": a, "definition": ATOMS[a]["definition"], "mapping_status": ATOMS[a]["mapping_status"]}
                  for a in comb.atoms],
        "combination": {"id": comb.id, "atoms": comb.atoms, "relation": comb.relation, "family": family},
        "scenario": {"id": scenario_id, "dataset_key": [row["family"], row["template"], row["seed"]],
                     "fingerprint": row["fingerprint"], "tasks": len(inst.tasks), "horizon": inst.horizon},
        "certificate": certificate,
        "evidence": EVIDENCE, "scope_differences": SCOPE_DIFFERENCES,
        "availability_control": {"positive": cover, "negative_mismatched_pair": mismatched,
                                 "pass": cover["covered"] and not mismatched["covered"]},
        "status": "evidence bound to the certified scenario; atom mapping awaits human review",
        "limits": ["atoms_studied was entered by hand from titles and abstracts, so the negative control tests the "
                   "binding logic, not the literature; a corpus-side negative control is Cross Engine's query",
                   "availability before the cutoff is established from metadata (dates, titles) only"],
        "binding": binding,
    }


if __name__ == "__main__":
    rec = build()
    Path("results/e01_kreter_trace.json").write_text(json.dumps(rec, indent=1, default=str))
    print(json.dumps({k: rec[k] for k in ("trace_id", "combination", "scenario", "availability_control")}, indent=1)[:1800])
    print("certificate:", {k: rec["certificate"][k] for k in ("status", "makespan", "recomputed_makespan", "independent_verifier")})
