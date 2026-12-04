//! A site's rules in Cheddar: the twin of `python/cheddar/policy.py` (see it for the document and the decision).

use crate::expr::{check, ev, uid, Entities, Env, EvalError, Uid, V};
use serde_json::{json, Map, Value as J};

pub const FORMAT: &str = "cheddar/1";
const SCOPES: [&str; 3] = ["principal", "action", "resource"];

fn check_scope(s: Option<&J>, path: &str) -> Vec<String> {
    let Some(s) = s else { return vec![] };
    if s.is_null() {
        return vec![];
    }
    let J::Object(m) = s else { return vec![format!("{}: a scope is an object", path)] };
    let res: Result<(), EvalError> = match m.get("op").and_then(|x| x.as_str()) {
        Some("All") => Ok(()),
        Some("==") => uid(m.get("entity").unwrap_or(&J::Null)).map(|_| ()),
        Some("in") => match m.get("entities") {
            Some(J::Array(xs)) => xs.iter().try_for_each(|x| uid(x).map(|_| ())),
            Some(_) => return vec![format!("{}: entities: a list", path)],
            None => uid(m.get("entity").unwrap_or(&J::Null)).map(|_| ()),
        },
        Some("is") => {
            if !matches!(m.get("entity_type"), Some(J::String(_))) {
                return vec![format!("{}: is: entity_type", path)];
            }
            match m.get("in") {
                Some(x) if !x.is_null() => uid(x).map(|_| ()),
                _ => Ok(()),
            }
        }
        _ => return vec![format!("{}: op is All, ==, in or is", path)],
    };
    match res {
        Ok(()) => vec![],
        Err(e) => vec![format!("{}: {}", path, e)],
    }
}

fn check_rule(r: &J, path: &str, policy: bool) -> Vec<String> {
    let J::Object(m) = r else { return vec![format!("{}: an object", path)] };
    let mut out = vec![];
    if !matches!(m.get("id"), Some(J::String(s)) if !s.is_empty()) {
        out.push(format!("{}: id", path));
    }
    if policy && !matches!(m.get("effect").and_then(|x| x.as_str()), Some("permit" | "forbid")) {
        out.push(format!("{}: effect is permit or forbid", path));
    }
    if !policy && !matches!(m.get("set"), Some(J::Object(_))) {
        out.push(format!("{}: set: an object", path));
    }
    for s in SCOPES {
        out.extend(check_scope(m.get(s), &format!("{}/{}", path, s)));
    }
    let conds = match m.get("conditions") {
        None => return out,
        Some(J::Array(c)) => c,
        Some(_) => {
            out.push(format!("{}/conditions: a list", path));
            return out;
        }
    };
    for (k, c) in conds.iter().enumerate() {
        if !matches!(c.get("kind").and_then(|x| x.as_str()), Some("when" | "unless")) {
            out.push(format!("{}/conditions/{}: kind is when or unless", path, k));
            continue;
        }
        out.extend(check(c.get("body"), &format!("{}/conditions/{}", path, k), 0));
    }
    out
}

/// Everything wrong with a document; empty when it is Cheddar.
pub fn problems(doc: &J) -> Vec<String> {
    let J::Object(d) = doc else { return vec!["a document is an object".into()] };
    let mut out = vec![];
    if d.get("format").and_then(|x| x.as_str()) != Some(FORMAT) {
        out.push(format!("format: {}", FORMAT));
    }
    if !matches!(d.get("default").and_then(|x| x.as_str()), Some("deny" | "allow")) {
        out.push("default: deny or allow (what happens when no policy permits)".into());
    }
    let mut ids = std::collections::HashSet::new();
    for (sec, policy) in [("policies", true), ("settings", false)] {
        let rules = match d.get(sec) {
            None => continue,
            Some(J::Array(a)) => a,
            Some(_) => {
                out.push(format!("{}: a list", sec));
                continue;
            }
        };
        for (k, r) in rules.iter().enumerate() {
            out.extend(check_rule(r, &format!("{}/{}", sec, k), policy));
            if let Some(J::String(id)) = r.get("id") {
                if !ids.insert(id.clone()) {
                    out.push(format!("{}/{}: id '{}' is used twice", sec, k, id));
                }
            }
        }
    }
    out
}

fn scope_ok(s: Option<&J>, u: &Uid, ents: &Entities) -> bool {
    let Some(s) = s.filter(|x| !x.is_null()) else { return true };
    match s.get("op").and_then(|x| x.as_str()) {
        Some("All") => true,
        Some("==") => uid(&s["entity"]).map(|e| &e == u).unwrap_or(false),
        Some("in") => {
            let targets: Vec<J> = match s.get("entities") {
                Some(J::Array(xs)) => xs.clone(),
                _ => vec![s.get("entity").cloned().unwrap_or(J::Null)],
            };
            targets.iter().any(|t| uid(t).map(|t| ents.is_in(u, &t)).unwrap_or(false))
        }
        Some("is") => {
            u.ty == s.get("entity_type").and_then(|x| x.as_str()).unwrap_or("")
                && match s.get("in") {
                    Some(x) if !x.is_null() => uid(x).map(|t| ents.is_in(u, &t)).unwrap_or(false),
                    _ => true,
                }
        }
        _ => false,
    }
}

/// (holds, margin): every `when` holds and every `unless` fails.
fn conditions(r: &J, env: &Env) -> Result<(bool, f64), EvalError> {
    let (mut holds, mut margin) = (true, f64::INFINITY);
    for c in r.get("conditions").and_then(|x| x.as_array()).into_iter().flatten() {
        let kind = c.get("kind").and_then(|x| x.as_str()).unwrap_or("when");
        let (v, m) = ev(c.get("body").unwrap_or(&J::Null), env)?;
        let V::Bool(mut v) = v else { return Err(EvalError(format!("{}: not a boolean", kind))) };
        let mut m = m.unwrap_or(if v { f64::INFINITY } else { f64::NEG_INFINITY });
        if kind == "unless" {
            v = !v;
            m = -m;
        }
        holds = holds && v;
        margin = margin.min(m);
        if !holds {
            break; // Cedar's conditions are and-ed: the rest is not read
        }
    }
    Ok((holds, margin))
}

/// A margin for JSON: rounded to 9 decimals, `null` when infinite.
pub fn finite(m: f64) -> J {
    if m.is_infinite() || m.is_nan() {
        J::Null
    } else {
        json!((m * 1e9).round() / 1e9)
    }
}

/// A site's rules in Cheddar, read-only: fixed for the shift.
#[derive(Debug, Clone)]
pub struct Rules {
    doc: J,
    pub version: String,
}

/// What `decide` answers (as JSON: `{"allowed", "by", "why", "margins", "errors"}`).
#[derive(Debug, Clone)]
pub struct Decision {
    pub allowed: bool,
    pub by: Vec<String>,
    pub why: Vec<String>,
    pub margins: Map<String, J>,
    pub errors: Vec<(String, String)>,
}

impl Decision {
    pub fn json(&self) -> J {
        json!({"allowed": self.allowed, "by": self.by, "why": self.why, "margins": self.margins,
               "errors": self.errors.iter().map(|(i, e)| json!({"id": i, "error": e})).collect::<Vec<_>>()})
    }
}

/// A request's parts, parsed.
pub struct Request {
    p: Uid,
    a: Uid,
    r: Uid,
    context: V,
    entities: Entities,
}

impl Request {
    pub fn new(principal: &J, action: &J, resource: &J, context: &J, entities: &J) -> Result<Request, EvalError> {
        let ctx = if context.is_null() { J::Object(Map::new()) } else { context.clone() };
        Ok(Request {
            p: uid(principal)?,
            a: uid(action)?,
            r: uid(resource)?,
            context: V::from_json(&ctx),
            entities: Entities::from_json(entities)?,
        })
    }
    fn env(&self) -> Env<'_> {
        Env {
            principal: V::Ent(self.p.clone()),
            action: V::Ent(self.a.clone()),
            resource: V::Ent(self.r.clone()),
            context: self.context.clone(),
            entities: &self.entities,
        }
    }
}

impl Rules {
    /// A document's rules, or every problem with it.
    pub fn new(doc: J) -> Result<Rules, Vec<String>> {
        let bad = problems(&doc);
        if !bad.is_empty() {
            return Err(bad);
        }
        let version = match doc.get("version") {
            Some(J::String(v)) if !v.is_empty() => v.clone(),
            _ => format!("sha256:{}", crate::sha::hex16(&crate::sha::canonical(&doc))),
        };
        Ok(Rules { doc, version })
    }

    pub fn doc(&self) -> &J {
        &self.doc
    }

    pub fn default_allows(&self) -> bool {
        self.doc["default"] == "allow"
    }

    fn rules(&self, sec: &str) -> &[J] {
        self.doc.get(sec).and_then(|x| x.as_array()).map(|v| v.as_slice()).unwrap_or(&[])
    }

    fn applies(&self, rule: &J, q: &Request) -> bool {
        scope_ok(rule.get("principal"), &q.p, &q.entities)
            && scope_ok(rule.get("action"), &q.a, &q.entities)
            && scope_ok(rule.get("resource"), &q.r, &q.entities)
    }

    /// May the principal do the action on the resource now?
    pub fn decide(&self, q: &Request) -> Decision {
        let env = q.env();
        let (mut forbids, mut permits, mut margins, mut errors) = (vec![], vec![], Map::new(), vec![]);
        for rule in self.rules("policies") {
            if !self.applies(rule, q) {
                continue;
            }
            let forbid = rule["effect"] == "forbid";
            match conditions(rule, &env) {
                Err(e) => {
                    errors.push((rule["id"].as_str().unwrap_or("").to_string(), e.0));
                    if forbid {
                        forbids.push(rule); // fail safe: an unreadable forbid refuses
                    }
                }
                Ok((holds, m)) => {
                    if forbid {
                        margins.insert(rule["id"].as_str().unwrap_or("").to_string(), finite(-m));
                        if holds {
                            forbids.push(rule);
                        }
                    } else if holds {
                        permits.push(rule);
                    }
                }
            }
        }
        let (decided, allowed) = if !forbids.is_empty() {
            (forbids, false)
        } else if !permits.is_empty() {
            (permits, true)
        } else {
            (vec![], self.default_allows())
        };
        let id = |x: &J| x["id"].as_str().unwrap_or("").to_string();
        let mut why: Vec<String> =
            decided.iter().map(|x| x.get("why").and_then(|w| w.as_str()).map(String::from).unwrap_or_else(|| id(x))).collect();
        if why.is_empty() {
            why.push(if allowed {
                "allowed by default".to_string()
            } else {
                format!("no policy permits it (default {})", self.doc["default"].as_str().unwrap_or(""))
            });
        }
        Decision { allowed, by: decided.iter().map(|x| id(x)).collect(), why, margins, errors }
    }

    /// The settings that apply: `{"set": {key: value}, "from": {key: setting id}}`.
    pub fn settings(&self, q: &Request) -> J {
        let env = q.env();
        let (mut set, mut from) = (Map::new(), Map::new());
        for rule in self.rules("settings") {
            if !self.applies(rule, q) {
                continue;
            }
            match conditions(rule, &env) {
                Ok((true, _)) => {}
                _ => continue,
            }
            for (k, v) in rule["set"].as_object().into_iter().flatten() {
                if !set.contains_key(k) {
                    set.insert(k.clone(), v.clone());
                    from.insert(k.clone(), rule["id"].clone());
                }
            }
        }
        json!({"set": set, "from": from})
    }
}
