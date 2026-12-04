"""The Python still gives tests/cases.json's answers (the Rust is held to the same file)."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))
from cheddar import Rules, from_flat, problems  # noqa: E402

with open(os.path.join(ROOT, "tests", "cases.json")) as f:
    CASES = json.load(f)


def tup(x):
    return tuple(x)


class CasesTest(unittest.TestCase):
    def test_decide_and_settings(self):
        for sec, fn in (("decide", "decide"), ("settings", "settings")):
            for c in CASES[sec]:
                r = Rules(CASES["docs"][c["doc"]])
                got = getattr(r, fn)(tup(c["principal"]), tup(c["action"]), tup(c["resource"]), c["context"],
                                     CASES["entities"])
                self.assertEqual(json.loads(json.dumps(got)), c["answer"], c)

    def test_flat_problems_versions(self):
        for c in CASES["from_flat"]:
            self.assertEqual(from_flat(c["flat"]), c["cheddar"])
        for c in CASES["problems"]:
            self.assertEqual(problems(c["doc"]), c["problems"])
        for c in CASES["versions"]:
            self.assertEqual(Rules(c["doc"]).version, c["version"])


if __name__ == "__main__":
    unittest.main()
