from gffs.sched.kreter_trace import EVIDENCE, build, evidence_covers


def test_coverage_requires_all_extension_atoms_in_one_work():
    assert evidence_covers(["precedence", "renewable_capacity", "resource_calendar", "min_time_lags"], EVIDENCE)["covered"]
    assert not evidence_covers(["precedence", "renewable_capacity", "deadlines", "release_dates"], EVIDENCE)["covered"]
    half = [{"openalex": "Wx", "atoms_studied": ["resource_calendar"]}, {"openalex": "Wy", "atoms_studied": ["min_time_lags"]}]
    assert not evidence_covers(["resource_calendar", "min_time_lags"], half)["covered"]     # split evidence is not joint


def test_trace_binds_a_verified_certificate():
    rec = build()
    assert rec["certificate"]["independent_verifier"] == "ok"
    assert rec["certificate"]["makespan"] == rec["certificate"]["recomputed_makespan"]
    assert rec["availability_control"]["pass"] and rec["trace_id"].startswith("trc_")
    assert all(a["mapping_status"] == "unverified" for a in rec["atoms"])       # only a human review may change this
