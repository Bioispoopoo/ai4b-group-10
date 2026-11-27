"""Tests for the Pallet Optimizer (app/). Run: python -m pytest tests/test_pallet_app.py -q

The language model is replaced by a scripted fake, so these tests check our code
(tool handling, safety checks, rule baseline), never the quality of a real model.
"""
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from agent import BOXES, rule_parse, run_agent  # noqa: E402
from pallet import (baseline_plan, build_layers, check_plan, lower_bound, plan_order,  # noqa: E402
                    random_order, sa_plan)


class FakeClient:
    """Plays back scripted replies in the OpenAI chat-completions shape."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        content, calls = self.replies.pop(0)
        tc = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a)),
                 model_dump=lambda n=n, a=a, i=i: {"id": f"c{i}", "type": "function",
                                                   "function": {"name": n, "arguments": json.dumps(a)}})
              for i, (n, a) in enumerate(calls)]
        return NS(choices=[NS(message=NS(content=content, tool_calls=tc or None))])


def test_planner_plans_are_safe_and_not_worse_than_rule():
    for s in range(5):
        L = build_layers(random_order(BOXES, random.Random(s)), BOXES)
        p = sa_plan(L, iters=500)
        assert sum(check_plan(p).values()) == 0
        assert lower_bound(L) <= len(p) <= len(baseline_plan(L, True))
        assert sorted(id(l) for s_ in p for l in s_) == sorted(id(l) for l in L)  # every layer once


def test_plan_order_refuses_unknown_box_and_bad_quantity():
    assert plan_order({99: 10}, BOXES)["status"] == "ask"
    assert plan_order({4: 0}, BOXES)["status"] == "ask"
    assert plan_order({4: 30}, BOXES)["status"] in ("ok", "warn")


def test_rule_baseline_cases():
    assert rule_parse("box 43 x 69, box 49 x 31")["order"] == {43: 69, 49: 31}
    assert rule_parse("box 43 x 69, box 49 x thirty-one")["action"] == "ask"
    assert rule_parse("box 33 x 12.5")["action"] == "ask"


def test_agent_plan_path_uses_tool_plan():
    fake = FakeClient([("", [("plan_pallets", {"order": [{"box_id": 43, "quantity": 69},
                                                         {"box_id": 49, "quantity": 31}]})]),
                       ("Two pallets.", [])])
    out = run_agent("box 43 x 69, box 49 x thirty-one", fake, "fake")
    assert out["action"] == "plan" and out["order"] == {43: 69, 49: 31}
    assert sum(check_plan(out["plan_result"]["pallets"]).values()) == 0
    assert out["reply"] == "Two pallets."


def test_agent_unknown_box_from_model_is_refused_by_code():
    fake = FakeClient([("", [("plan_pallets", {"order": [{"box_id": 99, "quantity": 5}]})]),
                       ("Box 99 is unknown.", [])])
    out = run_agent("box 99 x 5", fake, "fake")
    assert out["action"] == "ask" and out["plan_result"]["pallets"] is None


def test_agent_escalate_and_question():
    out = run_agent("wet boxes", FakeClient([("", [("escalate", {"reason": "wet"})]), ("Call the lead.", [])]), "f")
    assert out["action"] == "defer"
    out = run_agent("box 3", FakeClient([("How many boxes of box 3?", [])]), "f")
    assert out["action"] == "ask" and out["plan_result"] is None
