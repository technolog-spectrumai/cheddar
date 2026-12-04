<p align="center"><img src="docs/logo.svg" alt="Cheddar" width="200"></p>

# Cheddar

Cheddar is Cedar for robotics: the site rules a robot swarm works under.

It takes [Cedar](https://www.cedarpolicy.com)'s policies:
- each rule is `permit` or `forbid`, for a **principal** (the unit), an **action** (the task kind or the motion) and
  a **resource** (a zone, a door, an item);
- `when` / `unless` conditions test their attributes and the **context**;
- a `forbid` that applies always wins;
- there are no loops, no calls and no variables, so every check finishes quickly.

What it adds for robots:
- **Decimals:** numbers may be decimals (distances, speeds).
- **Margins:** every check says by how much each `forbid` is kept or broken, e.g. "0.4 m/s too fast". This is the
  robustness of signal temporal logic.
- **Fail safe:** a `forbid` that cannot be read on a request (a sensor reading missing) refuses, and says so.
- **Settings** beside `permit` and `forbid`: a task's defaults, its quorum, the radio's mana.
- **A copy on every unit:** the same document goes with the site map to every unit, which checks its own actions
  without the server.
- **Old rules convert:** today's flat rules (`tasks`, `quorum`, `mana`) are converted on load.
- To come: tensors for the swarm algorithm in Nomios, time rules, a text form.

The rules come from Aurelian (server-general), go through LugOS with the map, and stay fixed for the shift. The
design is in [docs/design.md](docs/design.md).

| | Where | Install |
|---|---|---|
| Rust crate | `crates/cheddar` | `cheddar = { path = "crates/cheddar" }` (depends on `serde_json`, `sha2`) |
| Python package | `python/cheddar` (no dependencies) | `pip install .` |

The two are kept equal: both answer the same cases in `tests/cases.json`, which `scripts/make_cases.py` writes from
the Python.

## The syntax

A Cheddar document is JSON. It follows Cedar's JSON policy form, with settings and decimals added.

### The document

```json
{"format": "cheddar/1",
 "version": "factory_site/2",
 "default": "deny",
 "policies": [ ... ],
 "settings": [ ... ]}
```

| Key | Meaning |
|---|---|
| `format` | always `cheddar/1` |
| `version` | the site's rules version, named in every message. Optional: without it, `sha256:` of the document. |
| `default` | `deny` or `allow`: what happens when no policy permits. Required. |
| `policies` | the `permit` and `forbid` rules |
| `settings` | values that apply (task defaults, quorum, mana...) |

### A policy

```json
{"id": "z-c-evening",
 "why": "no mowing in zone C after 18:00",
 "effect": "forbid",
 "principal": {"op": "All"},
 "action":    {"op": "==", "entity": {"type": "Action", "id": "mow"}},
 "resource":  {"op": "in", "entity": {"type": "Zone", "id": "C"}},
 "conditions": [{"kind": "when", "body": {">=": {"left": {".": {"left": {"Var": "context"}, "attr": "hour"}},
                                                  "right": {"Value": 18}}}}]}
```

In Cedar's text form, which Cheddar will read later, the same policy is:

```cedar
@id("z-c-evening") @why("no mowing in zone C after 18:00")
forbid (principal, action == Action::"mow", resource in Zone::"C")
when { context.hour >= 18 };
```

| Key | Meaning |
|---|---|
| `id` | unique in the document; every answer names the rules that decided it by their ids |
| `why` | the reason a person reads in a refusal (optional; else the id) |
| `effect` | `permit` or `forbid` |
| `principal`, `action`, `resource` | the scope (below); left out means any |
| `conditions` | a list of `{"kind": "when" or "unless", "body": expression}`; every `when` must hold and every `unless` fail |

### Entities and scopes

- An entity is a type and an id, written `{"type": "Zone", "id": "C"}`. Inside a value it is
  `{"__entity": {"type": "Zone", "id": "C"}}`.
- The types are free; a site uses `Unit`, `Kind`, `Group`, `Action`, `Zone`, `Building`, `Door`, `Item`, `Site`.
- A request lists the entities it refers to, each with its attributes and parents:

```json
[{"uid": {"type": "Unit", "id": "a7"}, "attrs": {"kind": "agv", "battery": 0.8},
  "parents": [{"type": "Kind", "id": "agv"}, {"type": "Group", "id": "crew1"}]},
 {"uid": {"type": "Zone", "id": "C1"}, "attrs": {}, "parents": [{"type": "Zone", "id": "C"}]}]
```

`a in b` holds when `a` is `b`, or `b` is one of its parents, its parents' parents, and so on. So unit `a7` is in
`Kind::"agv"` and in `Group::"crew1"`, and zone `C1` is in zone `C`.

| Scope | Matches |
|---|---|
| `{"op": "All"}` | anything (also when the scope is left out) |
| `{"op": "==", "entity": E}` | exactly `E` |
| `{"op": "in", "entity": E}` | `E` or anything in it |
| `{"op": "in", "entities": [E, ...]}` | anything in one of them |
| `{"op": "is", "entity_type": "Unit"}` | any entity of that type, optionally `"in": E` |

### Expressions

An expression is a JSON object with one key, its operator.

| Expression | Meaning | Margin |
|---|---|---|
| `{"Value": v}` | a literal: true/false, a number (decimals allowed), a string, a list, an object, an entity | true +∞, false −∞ |
| `{"Var": "context"}` | `principal`, `action`, `resource` or `context` | |
| `{".": {"left": e, "attr": "speed"}}` | an attribute of an entity or a record; an error when it is missing | |
| `{"has": {"left": e, "attr": "speed"}}` | whether the attribute is there | ±∞ |
| `{"<": {"left": a, "right": b}}` (also `<=`) | numbers | `b − a` |
| `{">": {"left": a, "right": b}}` (also `>=`) | numbers | `a − b` |
| `{"==": ...}`, `{"!=": ...}` | any values | numbers: the difference (0 when equal); else ±∞ |
| `{"+": ...}`, `{"-": ...}`, `{"*": ...}`, `{"neg": {"arg": e}}` | arithmetic on numbers | |
| `{"&&": {"left": a, "right": b}}` | and (the right is read only if the left holds) | the smaller |
| `{"\|\|": {"left": a, "right": b}}` | or (the right is read only if the left fails) | the larger |
| `{"!": {"arg": e}}` | not | negated |
| `{"in": {"left": e, "right": E or [E, ...]}}` | entity membership (above) | ±∞ |
| `{"contains": ...}`, `{"containsAll": ...}`, `{"containsAny": ...}` | on lists: an element, all of a list, any of a list | ±∞ |
| `{"like": {"left": e, "pattern": "drone*"}}` | string match; `*` is any run of characters | ±∞ |
| `{"if-then-else": {"if": c, "then": a, "else": b}}` | choice | the chosen branch's |
| `{"Set": [e, ...]}`, `{"Record": {"k": e, ...}}` | build a list or an object | |

A tree may be at most 64 levels deep. An unknown operator is refused when the document is loaded.

### Margins

A margin says by how much a condition holds (> 0) or fails (< 0). It is the condition's distance from flipping.

Example: `context.person_m < 2.0 && context.speed > 0.5` with a person at 1.4 m and a speed of 0.9 m/s:
- the distance test holds by `2.0 − 1.4 = 0.6`;
- the speed test holds by `0.9 − 0.5 = 0.4`;
- `&&` takes the smaller, 0.4.

So the forbid fires, and its margin in the answer is −0.4: the unit is 0.4 m/s too fast. At 0.3 m/s the speed test
fails by 0.2, and the answer's margin is +0.2: the unit is clear by 0.2 m/s.

### A setting

The same scope and conditions as a policy, with `set` instead of `effect`:

```json
{"id": "q-area", "set": {"quorum_k": 3},
 "action": {"op": "==", "entity": {"type": "Action", "id": "clean"}},
 "conditions": [{"kind": "when", "body": {"==": {"left": {".": {"left": {".": {"left": {"Var": "context"}, "attr": "args"}},
                                                                     "attr": "mode"}},
                                                  "right": {"Value": "area"}}}}]}
```

For each key, the first setting that applies, in the document's order, gives the value. A value of `null` means the
setting gives nothing for that key, and no later setting fills it.

The keys LugOS reads today:
- `lost_link`, `evidence`, `when_cut_off`: a task's defaults;
- `quorum_k` or `quorum_share`: the quorum;
- `mana`: the radio's quotas.

The keys are free: whoever reads a setting decides what it means.

## The decision

`decide(principal, action, resource, context, entities)`:
1. Every policy whose scope matches is read.
2. If a `forbid` holds, the answer is a refusal. A `forbid` whose conditions cannot be evaluated (an attribute
   missing) also refuses: this is the fail-safe rule.
3. Else, if a `permit` holds, the answer allows.
4. Else, the document's `default` decides.

The answer:

```json
{"allowed": false, "by": ["people-2m"], "why": ["slow near people"],
 "margins": {"people-2m": -0.4}, "errors": []}
```

| Key | Meaning |
|---|---|
| `by` | the forbids that refused, else the permits that allowed, else empty (the default decided) |
| `why` | their reasons |
| `margins` | for every `forbid` whose scope matched: by how much the request keeps it (> 0) or breaks it (< 0); `null` when not numeric |
| `errors` | the policies that could not be evaluated, and why |

## Use

Python:

```python
from cheddar import Rules, entity, load

r = Rules(load(doc))            # a Cheddar document, or today's flat rules converted
r.decide(("Unit", "a7"), ("Action", "move"), ("Site", "site"), {"person_m": 1.4, "speed": 0.9},
         [entity("Unit", "a7", {"kind": "agv"}, [("Kind", "agv")])])
r.settings(("Unit", "a7"), ("Action", "stop"), ("Site", "site"))   # {"set": {...}, "from": {key: setting id}}
```

Rust:

```rust
let rules = cheddar::Rules::new(cheddar::load(&doc)).map_err(|problems| problems.join("\n"))?;
let q = cheddar::Request::new(&json!(["Unit", "a7"]), &json!(["Action", "move"]), &json!(["Site", "site"]),
                              &json!({"person_m": 1.4, "speed": 0.9}), &entities)?;
let answer = rules.decide(&q).json();
```

A document that is not Cheddar is refused, with every problem listed (`problems(doc)` in both).

## Tests

```bash
./test.sh
```

This runs the Rust crate's tests and then the Python package's.

## Licence

Not chosen yet: the owner's decision. Cedar itself is Apache-2.0.
