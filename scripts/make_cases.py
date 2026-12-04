"""Write tests/cases.json: documents, requests and the Python's answers. The Rust must give the same answers
(crates/cheddar/tests/cases.rs); the Python checks it still does (tests/test_cases.py). Run after changing the
Python on purpose, and review the diff."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from cheddar import Rules, from_flat, problems  # noqa: E402
from test_cheddar import ENTS, SITE, FlatTest, cmp, ctx  # noqa: E402


def ent(t, i):
    return {"type": t, "id": i}


MORE = {
    "format": "cheddar/1", "default": "allow",
    "policies": [
        {"id": "kinds", "effect": "forbid", "principal": {"op": "is", "entity_type": "Unit", "in": ent("Kind", "drone")},
         "action": {"op": "in", "entities": [ent("Action", "carry"), ent("Action", "lift")]}},
        {"id": "like", "effect": "forbid", "conditions": [{"kind": "when", "body": {"like": {"left": ctx("tag"), "pattern": "hot*-z?"}}}]},
        {"id": "sets", "effect": "forbid", "conditions": [{"kind": "when", "body": {"containsAny": {"left": ctx("flags"), "right": {"Set": [{"Value": "fire"}, {"Value": "flood"}]}}}}]},
        {"id": "arith", "effect": "forbid", "conditions": [{"kind": "when", "body": cmp(">", {"*": {"left": ctx("speed"), "right": ctx("mass")}}, 40)}]},
        {"id": "ite", "effect": "forbid", "conditions": [{"kind": "when", "body": {"if-then-else": {
            "if": {"has": {"left": {"Var": "context"}, "attr": "night"}}, "then": ctx("night"), "else": {"Value": False}}}}]},
        {"id": "eq", "effect": "forbid", "conditions": [{"kind": "unless", "body": {"!=": {"left": ctx("crew"), "right": {"Value": 3}}}}]},
        {"id": "attr", "effect": "forbid", "conditions": [{"kind": "when", "body": cmp("==", {".": {"left": {"Var": "principal"}, "attr": "kind"}}, "drone")},
                                                         {"kind": "when", "body": {"!": {"arg": cmp("<", {"neg": {"arg": ctx("alt")}}, -10)}}}]},
    ],
    "settings": [{"id": "s1", "set": {"speed_max": 1.5}, "principal": {"op": "in", "entity": ent("Group", "crew1")}}],
}

REQUESTS = [
    (SITE, ("Unit", "a7"), ("Action", "carry_pallet"), ("Site", "site"), {}),
    (SITE, ("Unit", "d1"), ("Action", "carry_pallet"), ("Site", "site"), {}),
    (SITE, ("Unit", "a7"), ("Action", "mow"), ("Zone", "C1"), {"hour": 19}),
    (SITE, ("Unit", "a7"), ("Action", "mow"), ("Zone", "C1"), {"hour": 12}),
    (SITE, ("Unit", "a7"), ("Action", "move"), ("Site", "site"), {"person_m": 1.4, "speed": 0.9}),
    (SITE, ("Unit", "a7"), ("Action", "move"), ("Site", "site"), {"person_m": 1.4, "speed": 0.3}),
    (SITE, ("Unit", "a7"), ("Action", "move"), ("Site", "site"), {"speed": 0.9}),
    (SITE, ("Unit", "a7"), ("Action", "stop"), ("Site", "site"), {}),
    (MORE, ("Unit", "d1"), ("Action", "lift"), ("Site", "site"), {}),
    (MORE, ("Unit", "a7"), ("Action", "lift"), ("Site", "site"), {"tag": "hot-zA", "flags": [], "speed": 2, "mass": 10, "crew": 3, "alt": 3}),
    (MORE, ("Unit", "a7"), ("Action", "lift"), ("Site", "site"), {"tag": "hotter-zB", "flags": ["dust"], "speed": 2.5, "mass": 20, "night": True, "crew": 2}),
    (MORE, ("Unit", "d1"), ("Action", "scan"), ("Site", "site"), {"tag": "x", "flags": ["flood"], "speed": 1, "mass": 1, "crew": 3, "alt": 12}),
    (MORE, ("Unit", "d1"), ("Action", "scan"), ("Site", "site"), {"tag": "x", "flags": [], "speed": 1, "mass": 1, "crew": 3, "alt": 4}),
]


def main():
    flat = FlatTest.FLAT
    rf = Rules(from_flat(flat))
    cases = {"entities": ENTS, "docs": {"site": SITE, "more": MORE, "flat": flat}, "decide": [], "settings": [],
             "from_flat": [{"flat": flat, "cheddar": from_flat(flat)}, {"flat": None, "cheddar": from_flat(None)}],
             "flat_settings": [], "problems": [], "versions": []}
    names = {id(SITE): "site", id(MORE): "more"}
    for doc, p, a, r, c in REQUESTS:
        rr = Rules(doc)
        req = {"doc": names[id(doc)], "principal": list(p), "action": list(a), "resource": list(r), "context": c}
        cases["decide"].append(dict(req, answer=rr.decide(p, a, r, c, ENTS)))
        cases["settings"].append(dict(req, answer=rr.settings(p, a, r, c, ENTS)))
    for verb, args in (("stop", {}), ("mow", {}), ("carry", {}), ("sweep", {"mode": "area"}), ("sweep", {"mode": "spot"}), ("sweep", {})):
        cases["flat_settings"].append({"action": ["Action", verb], "args": args,
                                       "answer": rf.settings(("Unit", "a7"), ("Action", verb), ("Site", "site"), {"args": args})})
    bad = [None, {}, dict(SITE, default="maybe"), dict(SITE, policies=[{"id": "x", "effect": "permit", "action": {"op": "near"}}]),
           dict(SITE, policies=[{"id": "x", "effect": "permit", "conditions": [{"kind": "when", "body": {"eval": 1}}]}]),
           dict(SITE, settings=[{"id": "stop-hold", "set": 3}]), SITE, MORE]
    for d in bad:
        cases["problems"].append({"doc": d, "problems": problems(d)})
    for d in (SITE, dict(SITE, version=None), dict(MORE)):
        cases["versions"].append({"doc": d, "version": Rules(d).version})
    with open(os.path.join(ROOT, "tests", "cases.json"), "w") as f:
        json.dump(cases, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    print(f"tests/cases.json: {len(cases['decide'])} decisions, {len(cases['problems'])} documents checked")


if __name__ == "__main__":
    main()
