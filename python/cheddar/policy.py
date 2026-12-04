"""A site's rules in Cheddar: Cedar's policies for robotics.

A document (format ``cheddar/1``)::

    {"format": "cheddar/1",
     "version": "factory_site/2",
     "default": "deny",
     "policies": [{"id": "z-c-evening", "why": "no mowing in zone C after 18:00", "effect": "forbid",
                   "action": {"op": "==", "entity": {"type": "Action", "id": "mow"}},
                   "resource": {"op": "in", "entity": {"type": "Zone", "id": "C"}},
                   "conditions": [{"kind": "when", "body": {">=": {"left": {".": {"left": {"Var": "context"},
                                                                                     "attr": "hour"}},
                                                                   "right": {"Value": 18}}}}]}],
     "settings": [{"id": "stop-hold", "set": {"lost_link": "hold"},
                   "action": {"op": "==", "entity": {"type": "Action", "id": "stop"}}}]}

**Policies** (Cedar's): ``permit`` or ``forbid``, scoped to a ``principal`` (the unit), an ``action`` (the task kind
or the motion) and a ``resource`` (a zone, a door, an item), each scope ``{"op": "All"}`` (the default),
``{"op": "==", "entity"}``, ``{"op": "in", "entity"}`` (or ``"entities"``, a list) or ``{"op": "is", "entity_type"}``
(with an optional ``in``); then ``when`` / ``unless`` conditions (``expr``).

**The decision** (Cedar's): a ``forbid`` that applies refuses; else a ``permit`` that applies allows; else the
document's ``default``. **For robotics:** a ``forbid`` that cannot be evaluated (an attribute missing from the
request) refuses too, and says so: a rule is never skipped because the robot lacked a reading. Every answer names the
rules that decided it, with their ``why``, and the **margin** of every ``forbid`` whose scope applies: by how much the
request stays clear of it (> 0) or breaks it (< 0).

**Settings** (Cheddar's, beyond Cedar): the same scopes and conditions with ``set`` instead of an effect: a task's
defaults (``lost_link``, ``evidence``, ``when_cut_off``), its quorum (``quorum_k`` or ``quorum_share``), the radio's
``mana``, a conclusion's ``confidence``... For each key the first setting that applies gives it.

A document is fixed once loaded: a shift's rules never change during the shift.
"""
import copy
import hashlib
import json
import math

from .expr import INF, Entities, Env, EvalError, Uid, check, ev, uid, value

FORMAT = "cheddar/1"
EFFECTS = ("permit", "forbid")
DEFAULTS = ("deny", "allow")
SCOPES = ("principal", "action", "resource")


class CheddarError(ValueError):
    """A document that is not Cheddar: every problem, one per line."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def check_scope(s, path):
    if s is None:
        return []
    if not isinstance(s, dict):
        return [f"{path}: a scope is an object"]
    op = s.get("op")
    try:
        if op == "All":
            return []
        if op == "==":
            uid(s.get("entity"))
            return []
        if op == "in":
            if "entities" in s:
                if not isinstance(s["entities"], list):
                    return [f"{path}: entities: a list"]
                for x in s["entities"]:
                    uid(x)
            else:
                uid(s.get("entity"))
            return []
        if op == "is":
            if not isinstance(s.get("entity_type"), str):
                return [f"{path}: is: entity_type"]
            if s.get("in") is not None:
                uid(s["in"])
            return []
    except EvalError as e:
        return [f"{path}: {e}"]
    return [f"{path}: op is All, ==, in or is"]


def check_rule(r, path, kind):
    if not isinstance(r, dict):
        return [f"{path}: an object"]
    out = []
    if not isinstance(r.get("id"), str) or not r["id"]:
        out.append(f"{path}: id")
    if kind == "policy" and r.get("effect") not in EFFECTS:
        out.append(f"{path}: effect is permit or forbid")
    if kind == "setting" and not isinstance(r.get("set"), dict):
        out.append(f"{path}: set: an object")
    for s in SCOPES:
        out += check_scope(r.get(s), f"{path}/{s}")
    conds = r.get("conditions", [])
    if not isinstance(conds, list):
        return out + [f"{path}/conditions: a list"]
    for k, c in enumerate(conds):
        if not isinstance(c, dict) or c.get("kind") not in ("when", "unless"):
            out.append(f"{path}/conditions/{k}: kind is when or unless")
            continue
        out += check(c.get("body"), f"{path}/conditions/{k}")
    return out


def problems(doc):
    """Everything wrong with a document: a list of strings, empty when it is Cheddar."""
    if not isinstance(doc, dict):
        return ["a document is an object"]
    out = []
    if doc.get("format") != FORMAT:
        out.append(f"format: {FORMAT}")
    if doc.get("default") not in DEFAULTS:
        out.append("default: deny or allow (what happens when no policy permits)")
    ids = set()
    for sec, kind in (("policies", "policy"), ("settings", "setting")):
        rules = doc.get(sec, [])
        if not isinstance(rules, list):
            out.append(f"{sec}: a list")
            continue
        for k, r in enumerate(rules):
            out += check_rule(r, f"{sec}/{k}", kind)
            rid = r.get("id") if isinstance(r, dict) else None
            if isinstance(rid, str):
                if rid in ids:
                    out.append(f"{sec}/{k}: id {rid!r} is used twice")
                ids.add(rid)
    return out


def scope_ok(s, u, entities):
    if s is None or s.get("op") == "All":
        return True
    op = s["op"]
    if op == "==":
        return u == uid(s["entity"])
    if op == "in":
        targets = [uid(x) for x in s["entities"]] if "entities" in s else [uid(s["entity"])]
        return any(entities.is_in(u, t) for t in targets)
    if op == "is":
        return u.type == s["entity_type"] and (s.get("in") is None or entities.is_in(u, uid(s["in"])))
    return False


def conditions(r, env):
    """(holds, margin) of a rule's conditions: every ``when`` holds and every ``unless`` fails (read in order, up to
    the first that does not)."""
    holds, margin = True, INF
    for c in r.get("conditions", []):
        v, m = ev(c["body"], env)
        if not isinstance(v, bool):
            raise EvalError(f"{c['kind']}: not a boolean")
        if c["kind"] == "unless":
            v, m = not v, -m
        holds = holds and v
        margin = min(margin, m)
        if not holds:
            break                                   # Cedar's conditions are and-ed: the rest is not read
    return holds, margin


def finite(m):
    return None if m is None or math.isinf(m) else round(m, 9)


class Rules:
    """A site's rules in Cheddar, read-only. ``version``: the document's, else ``sha256:`` of it."""

    __slots__ = ("_doc", "version")

    def __init__(self, doc):
        bad = problems(doc)
        if bad:
            raise CheddarError(bad)
        doc = copy.deepcopy(doc)
        v = doc.get("version")
        if not (isinstance(v, str) and v):
            text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            v = "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:16]
        object.__setattr__(self, "_doc", doc)
        object.__setattr__(self, "version", v)

    def __setattr__(self, k, v):
        raise AttributeError("the site rules do not change during a shift")

    def doc(self):
        return copy.deepcopy(self._doc)

    @property
    def default(self):
        return self._doc["default"]

    def _request(self, principal, action, resource, context, entities):
        ents = entities if isinstance(entities, Entities) else Entities(entities)
        p, a, r = uid(principal), uid(action), uid(resource)
        return p, a, r, Env(p, a, r, value(context or {}), ents)

    def _applies(self, rule, p, a, r, ents):
        return (scope_ok(rule.get("principal"), p, ents) and scope_ok(rule.get("action"), a, ents)
                and scope_ok(rule.get("resource"), r, ents))

    def decide(self, principal, action, resource, context=None, entities=()):
        """May ``principal`` do ``action`` on ``resource`` now? ``{"allowed", "by": [ids], "why": [...],
        "margins": {forbid id: margin}, "errors": [...]}``. ``by`` names the forbids that refused, else the permits
        that allowed, else is empty (the default decided)."""
        p, a, r, env = self._request(principal, action, resource, context, entities)
        forbids, permits, margins, errors = [], [], {}, []
        for rule in self._doc.get("policies", []):
            if not self._applies(rule, p, a, r, env.entities):
                continue
            try:
                holds, m = conditions(rule, env)
            except EvalError as e:
                errors.append({"id": rule["id"], "error": str(e)})
                if rule["effect"] == "forbid":
                    forbids.append(rule)                   # fail safe: an unreadable forbid refuses
                continue
            if rule["effect"] == "forbid":
                margins[rule["id"]] = finite(-m)
                if holds:
                    forbids.append(rule)
            elif holds:
                permits.append(rule)
        if forbids:
            decided, allowed = forbids, False
        elif permits:
            decided, allowed = permits, True
        else:
            decided, allowed = [], self.default == "allow"
        return {"allowed": allowed, "by": [x["id"] for x in decided],
                "why": [x.get("why") or x["id"] for x in decided] or [f"no policy permits it (default {self.default})"
                                                                      if not allowed else "allowed by default"],
                "margins": margins, "errors": errors}

    def settings(self, principal, action, resource, context=None, entities=()):
        """The settings that apply: ``{key: value}`` and, for each key, the setting that gave it (``from``)."""
        p, a, r, env = self._request(principal, action, resource, context, entities)
        out, src = {}, {}
        for rule in self._doc.get("settings", []):
            if not self._applies(rule, p, a, r, env.entities):
                continue
            try:
                holds, _ = conditions(rule, env)
            except EvalError:
                continue
            if not holds:
                continue
            for k, v in rule["set"].items():
                if k not in out:
                    out[k], src[k] = copy.deepcopy(v), rule["id"]
        return {"set": out, "from": src}


def entity(t, i, attrs=None, parents=()):
    """An entity for a request: ``entity("Unit", "a7", {"kind": "agv"}, [("Group", "crew1")])``."""
    return {"uid": {"type": t, "id": i}, "attrs": attrs or {},
            "parents": [uid(x).json() if not isinstance(x, dict) else x for x in parents]}


__all__ = ["FORMAT", "CheddarError", "Rules", "Uid", "entity", "problems"]
