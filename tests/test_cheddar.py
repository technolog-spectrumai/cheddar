"""Cheddar: the form, the decision (forbid beats permit, the default, an unreadable forbid refuses), the margins,
the settings, the flat rules converted, a document fixed for the shift."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "python"))
from cheddar import CheddarError, Rules, entity, from_flat, problems  # noqa: E402


def ctx(attr):
    return {".": {"left": {"Var": "context"}, "attr": attr}}


def prop(var, attr):
    return {".": {"left": {"Var": var}, "attr": attr}}


def cmp(op, left, right):
    return {op: {"left": left, "right": {"Value": right} if not isinstance(right, dict) else right}}


def act(name):
    return {"op": "==", "entity": {"type": "Action", "id": name}}


SITE = {
    "format": "cheddar/1", "version": "factory_site/2", "default": "deny",
    "policies": [
        {"id": "cap-carry", "why": "ground units carry pallets", "effect": "permit", "action": act("carry_pallet"),
         "conditions": [{"kind": "when", "body": {"in": {"left": {"Var": "principal"},
                                                         "right": {"Value": [{"__entity": {"type": "Kind", "id": "agv"}},
                                                                             {"__entity": {"type": "Kind", "id": "forklift"}}]}}}}]},
        {"id": "move-any", "effect": "permit", "action": act("move")},
        {"id": "mow-any", "effect": "permit", "action": act("mow")},
        {"id": "z-c-evening", "why": "no mowing in zone C after 18:00", "effect": "forbid", "action": act("mow"),
         "resource": {"op": "in", "entity": {"type": "Zone", "id": "C"}},
         "conditions": [{"kind": "when", "body": {"||": {"left": cmp(">=", ctx("hour"), 18), "right": cmp("<", ctx("hour"), 6)}}}]},
        {"id": "people-2m", "why": "slow near people", "effect": "forbid", "action": act("move"),
         "conditions": [{"kind": "when", "body": {"&&": {"left": cmp("<", ctx("person_m"), 2.0),
                                                         "right": cmp(">", ctx("speed"), 0.5)}}}]},
    ],
    "settings": [
        {"id": "stop-hold", "set": {"lost_link": "hold"}, "action": act("stop")},
        {"id": "everything", "set": {"lost_link": "continue", "evidence": {"kind": "reported"}}},
    ],
}

ENTS = [entity("Unit", "a7", {"kind": "agv"}, [("Kind", "agv"), ("Group", "crew1")]),
        entity("Unit", "d1", {"kind": "drone"}, [("Kind", "drone")]),
        entity("Zone", "C1", {}, [("Zone", "C")])]
A7, D1 = ("Unit", "a7"), ("Unit", "d1")
SITE_R = ("Site", "site")


class DecideTest(unittest.TestCase):
    def setUp(self):
        self.r = Rules(SITE)

    def test_a_permit_allows_and_the_default_denies(self):
        self.assertTrue(self.r.decide(A7, ("Action", "carry_pallet"), SITE_R, {}, ENTS)["allowed"])
        out = self.r.decide(D1, ("Action", "carry_pallet"), SITE_R, {}, ENTS)
        self.assertFalse(out["allowed"])
        self.assertEqual(out["by"], [])
        self.assertIn("default deny", out["why"][0])

    def test_a_forbid_beats_a_permit_and_names_itself(self):
        out = self.r.decide(A7, ("Action", "mow"), ("Zone", "C1"), {"hour": 19}, ENTS)
        self.assertFalse(out["allowed"])
        self.assertEqual(out["by"], ["z-c-evening"])
        self.assertEqual(out["why"], ["no mowing in zone C after 18:00"])
        self.assertTrue(self.r.decide(A7, ("Action", "mow"), ("Zone", "C1"), {"hour": 12}, ENTS)["allowed"])
        self.assertTrue(self.r.decide(A7, ("Action", "mow"), ("Zone", "B"), {"hour": 19}, ENTS)["allowed"])

    def test_margins_say_by_how_much(self):
        out = self.r.decide(A7, ("Action", "move"), SITE_R, {"person_m": 1.4, "speed": 0.9}, ENTS)
        self.assertFalse(out["allowed"])
        self.assertAlmostEqual(out["margins"]["people-2m"], -0.4)                 # 0.6 m too close, 0.4 m/s too fast
        out = self.r.decide(A7, ("Action", "move"), SITE_R, {"person_m": 1.4, "speed": 0.3}, ENTS)
        self.assertTrue(out["allowed"])
        self.assertAlmostEqual(out["margins"]["people-2m"], 0.2)                  # clear by slowing: 0.2 m/s
        out = self.r.decide(A7, ("Action", "move"), SITE_R, {"person_m": 5.0, "speed": 2.0}, ENTS)
        self.assertAlmostEqual(out["margins"]["people-2m"], 3.0)

    def test_a_forbid_that_cannot_be_read_refuses(self):
        out = self.r.decide(A7, ("Action", "move"), SITE_R, {"speed": 0.9}, ENTS)   # no person_m reading
        self.assertFalse(out["allowed"])
        self.assertEqual(out["by"], ["people-2m"])
        self.assertIn("person_m", out["errors"][0]["error"])

    def test_unless(self):
        doc = dict(SITE, default="allow", policies=[
            {"id": "f", "effect": "forbid", "conditions": [{"kind": "unless", "body": cmp("==", ctx("crew"), "day")}]}])
        r = Rules(doc)
        self.assertTrue(r.decide(A7, ("Action", "x"), SITE_R, {"crew": "day"}, ENTS)["allowed"])
        self.assertFalse(r.decide(A7, ("Action", "x"), SITE_R, {"crew": "night"}, ENTS)["allowed"])


class SettingsTest(unittest.TestCase):
    def test_the_first_setting_gives_each_key(self):
        r = Rules(SITE)
        s = r.settings(A7, ("Action", "stop"), SITE_R)
        self.assertEqual(s["set"], {"lost_link": "hold", "evidence": {"kind": "reported"}})
        self.assertEqual(s["from"], {"lost_link": "stop-hold", "evidence": "everything"})
        self.assertEqual(r.settings(A7, ("Action", "mow"), SITE_R)["set"]["lost_link"], "continue")


class FlatTest(unittest.TestCase):
    FLAT = {"version": "site_work/1",
            "tasks": [{"kinds": ["stop"], "lost_link": "hold"}, {"kinds": ["carry"], "evidence": {"kind": "delivery"}},
                      {"lost_link": "continue"}],
            "quorum": [{"id": "q-sweep", "kinds": ["sweep"], "args": {"mode": "area"}, "k": 3},
                       {"id": "q-group", "share": 0.5}],
            "mana": {"accounts": {"pekari": {"start": 1.5}}}}

    def test_the_flat_rules_give_what_they_gave(self):
        r = Rules(from_flat(self.FLAT))
        self.assertEqual(r.version, "site_work/1")
        self.assertEqual(r.default, "allow")
        st = lambda verb, args=None: r.settings(A7, ("Action", verb), SITE_R, {"args": args or {}})["set"]  # noqa
        self.assertEqual(st("stop")["lost_link"], "hold")
        self.assertEqual(st("mow")["lost_link"], "continue")
        self.assertIsNone(st("carry")["lost_link"])                    # the first match gave all three
        self.assertEqual(st("carry")["evidence"], {"kind": "delivery"})
        self.assertEqual(st("sweep", {"mode": "area"})["quorum_k"], 3)
        self.assertEqual(st("sweep", {"mode": "spot"})["quorum_share"], 0.5)
        self.assertEqual(st("sweep", {})["quorum_share"], 0.5)
        self.assertEqual(st("x")["mana"], self.FLAT["mana"])
        self.assertTrue(r.decide(A7, ("Action", "anything"), SITE_R)["allowed"])

    def test_no_rules(self):
        self.assertTrue(Rules(from_flat(None)).decide(A7, ("Action", "x"), SITE_R)["allowed"])


class FormTest(unittest.TestCase):
    def test_problems_are_named(self):
        self.assertEqual(problems(SITE), [])
        bad = dict(SITE, default=None, policies=[{"id": "x", "effect": "maybe",
                                                  "conditions": [{"kind": "when", "body": {"eval": "1"}}]},
                                                 {"id": "x", "effect": "permit", "action": {"op": "near"}}])
        msgs = "\n".join(problems(bad))
        for want in ("default:", "effect is permit or forbid", "unknown operator", "used twice", "op is All"):
            self.assertIn(want, msgs)
        with self.assertRaises(CheddarError):
            Rules(bad)

    def test_deep_trees_are_refused(self):
        body = {"Value": True}
        for _ in range(100):
            body = {"!": {"arg": body}}
        self.assertTrue(problems(dict(SITE, policies=[{"id": "d", "effect": "permit",
                                                       "conditions": [{"kind": "when", "body": body}]}])))

    def test_fixed_for_the_shift(self):
        r = Rules(SITE)
        with self.assertRaises(AttributeError):
            r.version = "other"
        d = r.doc()
        d["default"] = "allow"
        self.assertEqual(r.default, "deny")


if __name__ == "__main__":
    unittest.main()
