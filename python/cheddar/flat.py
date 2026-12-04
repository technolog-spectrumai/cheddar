"""Today's flat site rules (LugOS's ``tasks``, ``quorum`` and ``mana`` sections) as a Cheddar document, so rules
written before Cheddar keep working unchanged.

- each ``tasks`` rule becomes a setting of ``lost_link``, ``evidence`` and ``when_cut_off`` (``None`` where it gives
  none, so a later rule does not fill them: in the flat form the first rule that matches gives all three);
- each ``quorum`` rule becomes a setting of ``quorum_k`` and ``quorum_share`` (one of them ``None``);
- ``mana`` becomes one setting that applies to everything;
- the default is ``allow`` and there are no policies: the flat form refused nothing.

A rule's ``kinds`` (or ``verbs``) becomes its action scope (``Action::"<kind>"``); its ``args`` become conditions on
``context.args``.
"""
from .policy import FORMAT

TASK_KEYS = ("lost_link", "evidence", "when_cut_off")


def ctx_args():
    return {".": {"left": {"Var": "context"}, "attr": "args"}}


def arg_cond(key, want):
    vals = list(want) if isinstance(want, (list, tuple)) else [want]
    has = {"has": {"left": ctx_args(), "attr": key}}
    inside = {"contains": {"left": {"Value": vals}, "right": {".": {"left": ctx_args(), "attr": key}}}}
    return {"&&": {"left": has, "right": inside}}


def scope_and_conditions(r):
    out = {}
    kinds = r.get("kinds", r.get("verbs"))
    if isinstance(kinds, list):
        out["action"] = {"op": "in", "entities": [{"type": "Action", "id": k} for k in kinds if isinstance(k, str)]}
    want = r.get("args")
    if isinstance(want, dict) and want:
        body = None
        for k, v in want.items():
            c = arg_cond(k, v)
            body = c if body is None else {"&&": {"left": body, "right": c}}
        out["conditions"] = [{"kind": "when", "body": body}]
    return out


def from_flat(doc):
    """A Cheddar document from a flat one (``None`` or ``{}``: no rules, everything allowed)."""
    doc = doc if isinstance(doc, dict) else {}
    settings = []
    for k, r in enumerate(doc.get("tasks") or []):
        if isinstance(r, dict):
            settings.append({"id": r.get("id") if isinstance(r.get("id"), str) else f"tasks-{k}",
                             "set": {x: r.get(x) for x in TASK_KEYS}, **scope_and_conditions(r)})
    for k, r in enumerate(doc.get("quorum") or []):
        if not isinstance(r, dict):
            continue
        kk = r.get("k")
        if isinstance(kk, int) and not isinstance(kk, bool) and kk >= 0:
            q = {"quorum_k": kk, "quorum_share": None}
        else:
            sh = r.get("share")
            q = {"quorum_k": None,
                 "quorum_share": float(sh) if isinstance(sh, (int, float)) and not isinstance(sh, bool) else 1.0}
        settings.append({"id": r.get("id") if isinstance(r.get("id"), str) else f"quorum-{k}", "set": q,
                         **scope_and_conditions(r)})
    if isinstance(doc.get("mana"), dict):
        settings.append({"id": "mana", "set": {"mana": doc["mana"]}})
    seen, out = set(), []
    for s in settings:                                      # ids stay unique
        base, n = s["id"], 1
        while s["id"] in seen:
            n += 1
            s["id"] = f"{base}-{n}"
        seen.add(s["id"])
        out.append(s)
    res = {"format": FORMAT, "default": "allow", "policies": [], "settings": out}
    if isinstance(doc.get("version"), str) and doc["version"]:
        res["version"] = doc["version"]
    return res


def load(doc):
    """A Cheddar document as it is, or a flat one converted."""
    if isinstance(doc, dict) and doc.get("format") == FORMAT:
        return doc
    return from_flat(doc)
