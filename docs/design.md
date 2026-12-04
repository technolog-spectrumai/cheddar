# Cheddar: the site rules (proposal for stage 3)

**Cheddar** is Cedar for robotics: Cedar's policy model, AST and evaluation, with what a robot site needs on top:
- **space:** zones and distances as conditions;
- **margins:** by how much a rule holds or fails;
- **settings** beside permit and forbid;
- **a copy on every device**, checked without the site server;
- **tensors** for the swarm algorithm in Nomios;
- **time rules** later.

The format's version is `cheddar/1`.

Status: the first version is built in Python (`python/cheddar`): policies, settings, margins, the flat rules converted. The tensors, the time rules, the text form and the Rust twin are to come.

Decided by the owner (decisions 20):
- the rules are an abstract graph;
- they come from Aurelian (server-general) and reach every unit with the map, through LugOS;
- they are an input to the swarm algorithm in Nomios;
- they follow Cedar's style of AST, and are named Cheddar.

## Cedar's model, applied to a site

[Cedar](https://www.cedarpolicy.com) is AWS's policy language. Every policy is `permit` or `forbid`, scoped to a
**principal**, an **action** and a **resource**, with `when` / `unless` conditions over their attributes and a
**context**. There are no loops and no side effects, so every check finishes quickly. A `forbid` that matches
always beats a `permit`. Policies are stored as a JSON AST.

| Cedar | On a site |
|---|---|
| principal | the unit: `Unit::"a7"`, its kind, its group, its capabilities (from Aurelian) |
| action | the task kind or the motion: `Action::"mow"`, `Action::"move"`, `Action::"carry_pallet"` |
| resource | where or what: a zone, a building, a door, an item: `Zone::"C"`, `Item::"pallet-12"` |
| context | the moment: the site time, the shift, people near and how far, the unit's speed, confidence |
| `in` | membership: a unit in a group or a kind, a zone in an area (the map's hierarchy) |

Examples (written in Cedar's text form; sent as its JSON AST):

```cedar
@id("cap-carry") @why("only ground units carry pallets")
permit (principal, action == Action::"carry_pallet", resource)
when { principal.kind in ["agv", "forklift"] };

@id("z-c-evening") @why("no mowing in zone C after 18:00")
forbid (principal, action == Action::"mow", resource in Zone::"C")
when { context.hour >= 18 || context.hour < 6 };

@id("people-2m") @why("slow near people")
forbid (principal, action == Action::"move", resource)
when { context.person_m < 2.0 && context.speed > 0.5 };
```

## Beyond allow and deny: settings

Cedar decides only allow or deny. Our rules also carry settings:
- a task's defaults (lost link, evidence, cut-off behaviour);
- the quorum;
- the radio's mana;
- the confidence a conclusion needs.

These use the same scope and conditions, with a `set` instead of an effect:

```cedar
@id("stop-hold") set { lost_link: "hold" } (principal, action == Action::"stop", resource);
@id("q-area")    set { quorum_k: 3 }       (principal in Group::"*", action == Action::"clean", resource)
                 when { context.args.mode == "area" };
```

For settings, each key comes from the first setting that applies, in the document's order. Today's flat `tasks`, `quorum` and `mana` sections are
converted into settings on load, so Taranis's `site_work/1` keeps working unchanged.

## What LugOS does with it

- **Check:** `check(unit, action, resource, context)` answers allowed, or refused with the policy's `@id` and
  `@why`.
  - It runs in the queues (the reserved `rule` refusal code) and on every device against its own copy, as the
    shield in front of Garcia's actions.
  - The emergency stop is not checked: it always passes.
- **Margins:** a condition that compares a distance or a speed also reports by how much it holds or fails, e.g.
  "0.4 m to spare" or "1.1 m too close". Nomios can train with that as a cost.
- **Delivery:**
  - with the map (`POST /map`, the `rules` key), hashed and versioned;
  - each message names the version;
  - a mid-shift change is refused.
- **Our own small evaluator** (`python/cheddar/expr.py`). It is Python first and Rust later, over a fixed subset of Cedar's expressions:
  - `==`, `!=`, `<`, `<=`, `>`, `>=`;
  - `&&`, `||`, `!`;
  - `in`, `has`, `like`;
  - sets and records.

  There are no extension functions until they are needed. The AST follows Cedar's JSON policy format, so the
  official `cedar-policy` Rust crate (Apache-2.0) and its policy validator can be used later.

## What Nomios gets

- The policies as a graph: one node per policy, scope and condition node, with edges for the tree.
- Its tensors, in the style of the route graph GarciaNet reads:
  - per node: its type, operator and attribute, as one-hot features, plus its numbers;
  - per edge: its type;
  - per unit: which policies apply to it now, as a mask, plus their margins.
- An encoder over such a tree is the LTL2Action approach (a GNN over a rule's AST). The caps and features are
  agreed with the Nomios session.

## Open

1. **Default deny or default allow** when no `permit` matches. For now each document must say (`"default"`); the converted flat rules say `allow`.
   - Cedar's own default is deny.
   - With deny, Aurelian's work-type capabilities become the `permit` policies, which is the safer default.
   - Today's flat rules would convert with a permit-all policy, so nothing that works now is refused.
2. **The first policies and their numbers.** The plan proposes 2 m near people walking, 5 m near vehicles, 0.7
   confidence for a door and 0.9 for a spill.
3. **Time rules** ("always within T", "leave within 10 minutes"). These are a later format version, in the style of
   STL (Signal Temporal Logic).
4. **The tensor caps and features**, with Nomios.
5. **Who writes the policies in Aurelian:** a form, or Cedar text per site.
