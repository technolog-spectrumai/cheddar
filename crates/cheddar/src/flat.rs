//! Today's flat site rules (`tasks`, `quorum`, `mana`) as a Cheddar document: the twin of `python/cheddar/flat.py`.
use crate::policy::FORMAT;
use serde_json::{json, Map, Value as J};

const TASK_KEYS: [&str; 3] = ["lost_link", "evidence", "when_cut_off"];

fn ctx_args() -> J {
    json!({".": {"left": {"Var": "context"}, "attr": "args"}})
}

fn arg_cond(key: &str, want: &J) -> J {
    let vals = match want {
        J::Array(a) => J::Array(a.clone()),
        other => J::Array(vec![other.clone()]),
    };
    json!({"&&": {"left": {"has": {"left": ctx_args(), "attr": key}},
                  "right": {"contains": {"left": {"Value": vals}, "right": {".": {"left": ctx_args(), "attr": key}}}}}})
}

fn scope_and_conditions(r: &Map<String, J>, out: &mut Map<String, J>) {
    if let Some(J::Array(kinds)) = r.get("kinds").or_else(|| r.get("verbs")) {
        let ents: Vec<J> = kinds.iter().filter_map(|k| k.as_str()).map(|k| json!({"type": "Action", "id": k})).collect();
        out.insert("action".into(), json!({"op": "in", "entities": ents}));
    }
    if let Some(J::Object(want)) = r.get("args") {
        let mut body: Option<J> = None;
        for (k, v) in want {
            let c = arg_cond(k, v);
            body = Some(match body {
                None => c,
                Some(b) => json!({"&&": {"left": b, "right": c}}),
            });
        }
        if let Some(b) = body {
            out.insert("conditions".into(), json!([{"kind": "when", "body": b}]));
        }
    }
}

fn rule_id(r: &Map<String, J>, fallback: String) -> String {
    match r.get("id") {
        Some(J::String(s)) => s.clone(),
        _ => fallback,
    }
}

/// A Cheddar document from a flat one (`null` or `{}`: no rules, everything allowed).
pub fn from_flat(doc: &J) -> J {
    let empty = Map::new();
    let d = doc.as_object().unwrap_or(&empty);
    let mut settings: Vec<Map<String, J>> = vec![];
    for (k, r) in d.get("tasks").and_then(|x| x.as_array()).into_iter().flatten().enumerate() {
        let Some(r) = r.as_object() else { continue };
        let mut s = Map::new();
        s.insert("id".into(), J::String(rule_id(r, format!("tasks-{}", k))));
        let set: Map<String, J> = TASK_KEYS.iter().map(|x| (x.to_string(), r.get(*x).cloned().unwrap_or(J::Null))).collect();
        s.insert("set".into(), J::Object(set));
        scope_and_conditions(r, &mut s);
        settings.push(s);
    }
    for (k, r) in d.get("quorum").and_then(|x| x.as_array()).into_iter().flatten().enumerate() {
        let Some(r) = r.as_object() else { continue };
        let q = match r.get("k") {
            Some(J::Number(n)) if n.is_u64() => json!({"quorum_k": n, "quorum_share": null}),
            _ => {
                let sh = match r.get("share") {
                    Some(J::Number(n)) => n.as_f64().unwrap_or(1.0),
                    _ => 1.0,
                };
                json!({"quorum_k": null, "quorum_share": sh})
            }
        };
        let mut s = Map::new();
        s.insert("id".into(), J::String(rule_id(r, format!("quorum-{}", k))));
        s.insert("set".into(), q);
        scope_and_conditions(r, &mut s);
        settings.push(s);
    }
    if let Some(m @ J::Object(_)) = d.get("mana") {
        let mut s = Map::new();
        s.insert("id".into(), json!("mana"));
        s.insert("set".into(), json!({"mana": m}));
        settings.push(s);
    }
    let mut seen = std::collections::HashSet::new();
    for s in settings.iter_mut() {
        let base = s["id"].as_str().unwrap_or("").to_string();
        let (mut id, mut n) = (base.clone(), 1);
        while seen.contains(&id) {
            n += 1;
            id = format!("{}-{}", base, n);
        }
        seen.insert(id.clone());
        s.insert("id".into(), J::String(id));
    }
    let mut out = json!({"format": FORMAT, "default": "allow", "policies": [],
                         "settings": settings.into_iter().map(J::Object).collect::<Vec<_>>()});
    if let Some(J::String(v)) = d.get("version") {
        if !v.is_empty() {
            out["version"] = J::String(v.clone());
        }
    }
    out
}

/// A Cheddar document as it is, or a flat one converted.
pub fn load(doc: &J) -> J {
    if doc.get("format").and_then(|x| x.as_str()) == Some(FORMAT) {
        doc.clone()
    } else {
        from_flat(doc)
    }
}
