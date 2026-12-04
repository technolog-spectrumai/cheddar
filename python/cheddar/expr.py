"""Cheddar's expressions: a subset of Cedar's JSON expression form, evaluated with a margin.

An expression is one JSON object with one key, its operator (Cedar's JSON policy format):

- ``{"Value": v}``: a literal (a boolean, a number, a string, a list, an object, or an entity
  ``{"__entity": {"type": "Zone", "id": "C"}}``);
- ``{"Var": "principal" | "action" | "resource" | "context"}``;
- ``{".": {"left": e, "attr": "speed"}}`` and ``{"has": {"left": e, "attr": "speed"}}``;
- ``{"<": {"left": a, "right": b}}`` and the same for ``<=``, ``>``, ``>=``, ``==``, ``!=``, ``+``, ``-``, ``*``;
- ``{"&&": {...}}``, ``{"||": {...}}``, ``{"!": {"arg": e}}``, ``{"neg": {"arg": e}}``;
- ``{"in": {"left": a, "right": b}}``: entity membership (``a`` is ``b`` or one of its ancestors' children; ``b``
  may be a list);
- ``{"contains": ...}``, ``{"containsAll": ...}``, ``{"containsAny": ...}``: on lists;
- ``{"like": {"left": e, "pattern": "drone*"}}``: ``*`` matches any run of characters;
- ``{"if-then-else": {"if": c, "then": a, "else": b}}``;
- ``{"Set": [e, ...]}`` and ``{"Record": {"k": e, ...}}``.

**Beyond Cedar, for robotics:** numbers may be decimals (distances, speeds), and every boolean comes with its
**margin** (the robustness of signal temporal logic): by how much it holds (> 0) or fails (< 0). A comparison of
numbers gives the difference (``d < 2.0`` with d = 1.4 holds by 0.6); ``&&`` the smaller, ``||`` the larger, ``!`` the
negation; anything not numeric holds or fails by an infinite margin. A rule can then say "1.1 m too close" instead of
only "no".

There are no loops, no calls and no variables: every evaluation ends after one walk over the tree.
"""
import math

INF = math.inf
BINARY = ("==", "!=", "<", "<=", ">", ">=", "+", "-", "*", "&&", "||", "in", "contains", "containsAll",
          "containsAny")
UNARY = ("!", "neg")
OPS = BINARY + UNARY + ("Value", "Var", ".", "has", "like", "if-then-else", "Set", "Record")
VARS = ("principal", "action", "resource", "context")
MAX_DEPTH = 64


class EvalError(Exception):
    """A rule that cannot be evaluated on this request (a missing attribute, a type mismatch)."""


class Uid(tuple):
    """An entity's id: (type, id)."""

    def __new__(cls, t, i):
        return super().__new__(cls, (t, i))

    @property
    def type(self):
        return self[0]

    @property
    def id(self):
        return self[1]

    def __repr__(self):
        return f'{self[0]}::"{self[1]}"'

    def json(self):
        return {"type": self[0], "id": self[1]}


def uid(v):
    """An entity id from ``{"type", "id"}``, ``{"__entity": {...}}``, a (type, id) pair or ``'Type::"id"'``."""
    if isinstance(v, Uid):
        return v
    if isinstance(v, dict):
        if "__entity" in v:
            v = v["__entity"]
        if isinstance(v.get("type"), str) and isinstance(v.get("id"), str):
            return Uid(v["type"], v["id"])
    if isinstance(v, (tuple, list)) and len(v) == 2 and all(isinstance(x, str) for x in v):
        return Uid(v[0], v[1])
    if isinstance(v, str) and '::"' in v and v.endswith('"'):
        t, i = v.split('::"', 1)
        return Uid(t, i[:-1])
    raise EvalError(f"not an entity: {v!r}")


def value(v):
    """A JSON value as Cheddar sees it: entity references become ``Uid``."""
    if isinstance(v, dict):
        if set(v) == {"__entity"}:
            return uid(v)
        return {k: value(x) for k, x in v.items()}
    if isinstance(v, list):
        return [value(x) for x in v]
    return v


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Entities:
    """The entities a request refers to (Cedar's entity list): each with its attributes and parents.
    ``[{"uid": {"type", "id"}, "attrs": {...}, "parents": [{"type", "id"}, ...]}, ...]``"""

    def __init__(self, items=()):
        self.attrs, self.parents = {}, {}
        for e in items or ():
            u = uid(e["uid"])
            self.attrs[u] = value(e.get("attrs") or {})
            self.parents[u] = [uid(p) for p in e.get("parents") or ()]

    def ancestors(self, u):
        seen, todo = set(), list(self.parents.get(u, ()))
        while todo:
            p = todo.pop()
            if p not in seen:
                seen.add(p)
                todo.extend(self.parents.get(p, ()))
        return seen

    def is_in(self, a, b):
        return a == b or b in self.ancestors(a)


def like(s, pattern):
    parts = pattern.split("*")
    if len(parts) == 1:
        return s == pattern
    if not s.startswith(parts[0]) or not s.endswith(parts[-1]) or len(s) < len(parts[0]) + len(parts[-1]):
        return False
    pos, end = len(parts[0]), len(s) - len(parts[-1])
    for p in parts[1:-1]:
        k = s.find(p, pos, end)
        if k < 0:
            return False
        pos = k + len(p)
    return True


def check(e, path="", depth=0):
    """The problems of an expression's form (no evaluation): a list of strings, empty when it is well formed."""
    if depth > MAX_DEPTH:
        return [f"{path}: nested deeper than {MAX_DEPTH}"]
    if not isinstance(e, dict) or len(e) != 1:
        return [f"{path}: an expression is an object with one operator"]
    op, a = next(iter(e.items()))
    p = f"{path}/{op}"
    if op not in OPS:
        return [f"{p}: unknown operator (Cheddar has {', '.join(OPS)})"]
    if op == "Value":
        return []
    if op == "Var":
        return [] if a in VARS else [f"{p}: one of {', '.join(VARS)}"]
    if op in (".", "has"):
        if not isinstance(a, dict) or not isinstance(a.get("attr"), str):
            return [f"{p}: {{left, attr}}"]
        return check(a.get("left"), p, depth + 1)
    if op == "like":
        if not isinstance(a, dict) or not isinstance(a.get("pattern"), str):
            return [f"{p}: {{left, pattern}}"]
        return check(a.get("left"), p, depth + 1)
    if op in UNARY:
        return check(a.get("arg") if isinstance(a, dict) else None, p, depth + 1)
    if op in BINARY:
        if not isinstance(a, dict):
            return [f"{p}: {{left, right}}"]
        return check(a.get("left"), p + "/left", depth + 1) + check(a.get("right"), p + "/right", depth + 1)
    if op == "if-then-else":
        if not isinstance(a, dict):
            return [f"{p}: {{if, then, else}}"]
        return [x for k in ("if", "then", "else") for x in check(a.get(k), f"{p}/{k}", depth + 1)]
    if op == "Set":
        if not isinstance(a, list):
            return [f"{p}: a list"]
        return [x for k, v in enumerate(a) for x in check(v, f"{p}/{k}", depth + 1)]
    if op == "Record":
        if not isinstance(a, dict):
            return [f"{p}: an object"]
        return [x for k, v in a.items() for x in check(v, f"{p}/{k}", depth + 1)]
    return [f"{p}: unknown operator"]


class Env:
    def __init__(self, principal, action, resource, context, entities):
        self.vars = {"principal": principal, "action": action, "resource": resource, "context": context}
        self.entities = entities


def truth(v, margin):
    return (v, margin if margin is not None else (INF if v else -INF))


def ev(e, env):
    """``(value, margin)``: the margin only for booleans (None otherwise)."""
    op, a = next(iter(e.items()))
    if op == "Value":
        v = value(a)
        return (v, (INF if v else -INF)) if isinstance(v, bool) else (v, None)
    if op == "Var":
        return env.vars[a], None
    if op in (".", "has"):
        left = ev(a["left"], env)[0]
        rec = env.entities.attrs.get(left) if isinstance(left, Uid) else left
        if isinstance(left, Uid) and rec is None:
            rec = {}
        if not isinstance(rec, dict):
            raise EvalError(f"{op}{a['attr']}: not an entity or a record")
        if op == "has":
            return truth(a["attr"] in rec, None)
        if a["attr"] not in rec:
            raise EvalError(f"no attribute {a['attr']!r} on {left!r}")
        v = rec[a["attr"]]
        return (v, INF if v else -INF) if isinstance(v, bool) else (v, None)
    if op == "!":
        v, m = ev(a["arg"], env)
        if not isinstance(v, bool):
            raise EvalError("!: not a boolean")
        return not v, -m
    if op == "neg":
        v = ev(a["arg"], env)[0]
        if not is_num(v):
            raise EvalError("neg: not a number")
        return -v, None
    if op == "&&":
        l, lm = ev(a["left"], env)
        if not isinstance(l, bool):
            raise EvalError("&&: not a boolean")
        if not l:
            return False, lm
        r, rm = ev(a["right"], env)
        if not isinstance(r, bool):
            raise EvalError("&&: not a boolean")
        return r, min(lm, rm)
    if op == "||":
        l, lm = ev(a["left"], env)
        if not isinstance(l, bool):
            raise EvalError("||: not a boolean")
        if l:
            return True, lm
        r, rm = ev(a["right"], env)
        if not isinstance(r, bool):
            raise EvalError("||: not a boolean")
        return r, max(lm, rm)
    if op == "if-then-else":
        c = ev(a["if"], env)[0]
        if not isinstance(c, bool):
            raise EvalError("if: not a boolean")
        return ev(a["then"] if c else a["else"], env)
    if op == "Set":
        return [ev(x, env)[0] for x in a], None
    if op == "Record":
        return {k: ev(x, env)[0] for k, x in a.items()}, None
    if op == "like":
        s = ev(a["left"], env)[0]
        if not isinstance(s, str):
            raise EvalError("like: not a string")
        return truth(like(s, a["pattern"]), None)
    l, r = ev(a["left"], env)[0], ev(a["right"], env)[0]
    if op in ("<", "<=", ">", ">=", "+", "-", "*"):
        if not (is_num(l) and is_num(r)):
            raise EvalError(f"{op}: not numbers ({l!r}, {r!r})")
        if op == "+":
            return l + r, None
        if op == "-":
            return l - r, None
        if op == "*":
            return l * r, None
        holds = {"<": l < r, "<=": l <= r, ">": l > r, ">=": l >= r}[op]
        return holds, (r - l) if op in ("<", "<=") else (l - r)
    if op == "==":
        if is_num(l) and is_num(r):
            return l == r, -abs(l - r) if l != r else 0.0
        return truth(l == r, None)
    if op == "!=":
        if is_num(l) and is_num(r):
            return l != r, abs(l - r) if l != r else 0.0
        return truth(l != r, None)
    if op == "in":
        if not isinstance(l, Uid):
            raise EvalError("in: the left is not an entity")
        targets = r if isinstance(r, list) else [r]
        if not all(isinstance(t, Uid) for t in targets):
            raise EvalError("in: the right is not an entity or a list of them")
        return truth(any(env.entities.is_in(l, t) for t in targets), None)
    if op in ("contains", "containsAll", "containsAny"):
        if not isinstance(l, list):
            raise EvalError(f"{op}: the left is not a list")
        if op == "contains":
            return truth(r in l, None)
        if not isinstance(r, list):
            raise EvalError(f"{op}: the right is not a list")
        return truth(all(x in l for x in r) if op == "containsAll" else any(x in l for x in r), None)
    raise EvalError(f"unknown operator {op}")
