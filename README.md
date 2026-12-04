# Cheddar

Cheddar is Cedar for robotics: the site rules a robot swarm works under.

It takes [Cedar](https://www.cedarpolicy.com)'s policies: `permit` or `forbid`, for a **principal** (the unit), an
**action** (the task kind or the motion) and a **resource** (a zone, a door, an item), with `when` / `unless`
conditions over their attributes and the **context**. A `forbid` that applies always wins. There are no loops, no
calls and no variables, so every check finishes quickly. Policies are stored as a JSON AST in Cedar's form.

What it adds for robots:
- **Decimals:** numbers may be decimals (distances, speeds).
- **Margins:** every check says by how much each `forbid` is kept or broken, e.g. "0.4 m/s too fast". This is the
  robustness of signal temporal logic.
- **Fail safe:** a `forbid` that cannot be read on a request (a sensor reading missing) refuses, and says so.
- **Settings** beside `permit` and `forbid`: a task's defaults, its quorum, the radio's mana, a conclusion's
  confidence.
- **A copy on every unit:** the same document goes with the site map to every unit, which checks its own actions
  without the server.
- **Old rules convert:** today's flat rules (`tasks`, `quorum`, `mana`) are converted on load.
- To come: tensors for the swarm algorithm in Nomios, time rules, a text form, the Rust twin.

The rules come from Aurelian (server-general), go through LugOS with the map, and stay fixed for the shift. The
design is in [docs/design.md](docs/design.md).

## Use

```python
from cheddar import Rules, entity

r = Rules({"format": "cheddar/1", "version": "factory_site/2", "default": "deny",
           "policies": [{"id": "move-any", "effect": "permit",
                         "action": {"op": "==", "entity": {"type": "Action", "id": "move"}}},
                        {"id": "people-2m", "why": "slow near people", "effect": "forbid",
                         "conditions": [{"kind": "when", "body": {"&&": {
                             "left":  {"<": {"left": {".": {"left": {"Var": "context"}, "attr": "person_m"}}, "right": {"Value": 2.0}}},
                             "right": {">": {"left": {".": {"left": {"Var": "context"}, "attr": "speed"}}, "right": {"Value": 0.5}}}}}}]}]})
r.decide(("Unit", "a7"), ("Action", "move"), ("Site", "site"), {"person_m": 1.4, "speed": 0.9},
         [entity("Unit", "a7", {"kind": "agv"}, [("Kind", "agv")])])
# {"allowed": False, "by": ["people-2m"], "why": ["slow near people"], "margins": {"people-2m": -0.4}, "errors": []}
```

- `Rules(doc)` refuses a document that is not Cheddar, listing every problem (`cheddar.problems(doc)`).
- `decide(principal, action, resource, context, entities)` gives the decision, the rules that made it, and the margins.
- `settings(...)` gives what the settings set, and where each value came from.
- `cheddar.load(doc)` takes a Cheddar document as it is, or converts a flat one.

## Tests

```bash
./test.sh
```

## Licence

Not chosen yet (the owner's decision). Cedar itself is Apache-2.0.
