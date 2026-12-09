import json
from pathlib import Path

import numpy as np
import pytest

from gffs.sched.heuristic import serial_sgs
from gffs.sched.learn_v1 import ALL, dispatch_sgs, expert_choice, step_examples, train_v1
from gffs.sched.spec import compile_spec

DATA = Path("data/sched/dataset.jsonl")
pytestmark = pytest.mark.skipif(not DATA.exists(), reason="local scheduling dataset not present")


def _rows(n=12):
    rows = [json.loads(l) for l in DATA.read_text().splitlines()]
    return [r for r in rows if r["target"]["status"] == "optimal"][::37][:n]   # spread over templates (chains have 1 ready task)


def test_dispatch_matches_serial_sgs_under_the_same_priority():
    # the step-wise scheme must be the same greedy scheme: same rule -> identical schedules
    for r in _rows():
        inst = compile_spec(r["spec"])
        rule = lambda k, t=inst.by_id(): (t[k].deadline if t[k].deadline is not None else inst.horizon, -t[k].duration)
        a = serial_sgs(inst)
        b = dispatch_sgs(inst, lambda s: min(s[0], key=lambda k: (rule(k), k)))
        assert a == b


def test_expert_examples_label_the_expert_and_have_all_features():
    r = _rows(1)[0]; inst = compile_spec(r["spec"]); exp = expert_choice(r["target"]["starts"])
    states = []
    dispatch_sgs(inst, exp, record=states.append)
    assert len(states) == len(inst.tasks)
    for s in states:
        ex = step_examples(s, exp(s))
        assert len(ex) == max(0, len(s[0]) - 1) and all(len(x) == len(ALL) for x in ex)


def test_training_is_deterministic_and_dagger_grows_the_dataset():
    rows = _rows(8)
    w1, s1 = train_v1(rows, rounds=1); w2, s2 = train_v1(rows, rounds=1)
    assert np.array_equal(w1, w2) and s1 == s2 and s1[1] > s1[0]
