//! Cheddar's expressions: a subset of Cedar's JSON expression form, evaluated with a margin. The twin of
//! `python/cheddar/expr.py`; see it for the operators. Every boolean comes with its margin (the robustness of
//! signal temporal logic): by how much it holds (> 0) or fails (< 0); anything not numeric by an infinite margin.

use serde_json::{Map, Value as J};
use std::collections::{HashMap, HashSet};
use std::fmt;

pub const MAX_DEPTH: usize = 64;
pub const BINARY: [&str; 15] = [
    "==", "!=", "<", "<=", ">", ">=", "+", "-", "*", "&&", "||", "in", "contains", "containsAll", "containsAny",
];
pub const UNARY: [&str; 2] = ["!", "neg"];
pub const OTHER: [&str; 8] = ["Value", "Var", ".", "has", "like", "if-then-else", "Set", "Record"];
pub const VARS: [&str; 4] = ["principal", "action", "resource", "context"];

/// A rule that cannot be evaluated on this request (a missing attribute, a type mismatch).
#[derive(Debug, Clone, PartialEq)]
pub struct EvalError(pub String);

impl fmt::Display for EvalError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

fn err<T>(s: impl Into<String>) -> Result<T, EvalError> {
    Err(EvalError(s.into()))
}

/// An entity's id: (type, id).
#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Uid {
    pub ty: String,
    pub id: String,
}

impl Uid {
    pub fn new(ty: &str, id: &str) -> Uid {
        Uid { ty: ty.to_string(), id: id.to_string() }
    }
    pub fn json(&self) -> J {
        serde_json::json!({"type": self.ty, "id": self.id})
    }
}

impl fmt::Display for Uid {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}::\"{}\"", self.ty, self.id)
    }
}

/// An entity id from `{"type", "id"}`, `{"__entity": {...}}`, `["Type", "id"]` or `Type::"id"`.
pub fn uid(v: &J) -> Result<Uid, EvalError> {
    match v {
        J::Object(m) => {
            let m = match m.get("__entity") {
                Some(J::Object(inner)) => inner,
                _ => m,
            };
            match (m.get("type"), m.get("id")) {
                (Some(J::String(t)), Some(J::String(i))) => Ok(Uid::new(t, i)),
                _ => err(format!("not an entity: {}", v)),
            }
        }
        J::Array(a) if a.len() == 2 => match (&a[0], &a[1]) {
            (J::String(t), J::String(i)) => Ok(Uid::new(t, i)),
            _ => err(format!("not an entity: {}", v)),
        },
        J::String(s) if s.contains("::\"") && s.ends_with('"') => {
            let (t, i) = s.split_once("::\"").unwrap();
            Ok(Uid::new(t, &i[..i.len() - 1]))
        }
        _ => err(format!("not an entity: {}", v)),
    }
}

/// A value as Cheddar sees it.
#[derive(Debug, Clone, PartialEq)]
pub enum V {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    List(Vec<V>),
    Rec(Vec<(String, V)>),
    Ent(Uid),
}

impl V {
    pub fn from_json(v: &J) -> V {
        match v {
            J::Null => V::Null,
            J::Bool(b) => V::Bool(*b),
            J::Number(n) => V::Num(n.as_f64().unwrap_or(f64::NAN)),
            J::String(s) => V::Str(s.clone()),
            J::Array(a) => V::List(a.iter().map(V::from_json).collect()),
            J::Object(m) => {
                if m.len() == 1 && m.contains_key("__entity") {
                    if let Ok(u) = uid(v) {
                        return V::Ent(u);
                    }
                }
                V::Rec(m.iter().map(|(k, x)| (k.clone(), V::from_json(x))).collect())
            }
        }
    }
    fn get(&self, k: &str) -> Option<&V> {
        match self {
            V::Rec(r) => r.iter().find(|(x, _)| x == k).map(|(_, v)| v),
            _ => None,
        }
    }
}

impl fmt::Display for V {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            V::Ent(u) => write!(f, "{}", u),
            V::Str(s) => write!(f, "'{}'", s),
            V::Num(n) => write!(f, "{}", n),
            V::Bool(b) => write!(f, "{}", if *b { "True" } else { "False" }),
            V::Null => f.write_str("None"),
            other => write!(f, "{:?}", other),
        }
    }
}

/// The entities a request refers to (Cedar's entity list): attributes and parents.
#[derive(Debug, Clone, Default)]
pub struct Entities {
    pub attrs: HashMap<Uid, V>,
    pub parents: HashMap<Uid, Vec<Uid>>,
}

impl Entities {
    /// From `[{"uid": {"type", "id"}, "attrs": {...}, "parents": [...]}, ...]`.
    pub fn from_json(items: &J) -> Result<Entities, EvalError> {
        let mut out = Entities::default();
        if let J::Array(a) = items {
            for e in a {
                let u = uid(e.get("uid").unwrap_or(&J::Null))?;
                let attrs = e.get("attrs").cloned().unwrap_or(J::Object(Map::new()));
                out.attrs.insert(u.clone(), V::from_json(&attrs));
                let mut ps = vec![];
                if let Some(J::Array(p)) = e.get("parents") {
                    for x in p {
                        ps.push(uid(x)?);
                    }
                }
                out.parents.insert(u, ps);
            }
        }
        Ok(out)
    }

    pub fn ancestors(&self, u: &Uid) -> HashSet<Uid> {
        let mut seen = HashSet::new();
        let mut todo: Vec<Uid> = self.parents.get(u).cloned().unwrap_or_default();
        while let Some(p) = todo.pop() {
            if seen.insert(p.clone()) {
                todo.extend(self.parents.get(&p).cloned().unwrap_or_default());
            }
        }
        seen
    }

    pub fn is_in(&self, a: &Uid, b: &Uid) -> bool {
        a == b || self.ancestors(a).contains(b)
    }
}

pub fn like(s: &str, pattern: &str) -> bool {
    let parts: Vec<&str> = pattern.split('*').collect();
    if parts.len() == 1 {
        return s == pattern;
    }
    let (first, last) = (parts[0], parts[parts.len() - 1]);
    if !s.starts_with(first) || !s.ends_with(last) || s.len() < first.len() + last.len() {
        return false;
    }
    let (mut pos, end) = (first.len(), s.len() - last.len());
    for p in &parts[1..parts.len() - 1] {
        match s[pos..end].find(p) {
            Some(k) => pos += k + p.len(),
            None => return false,
        }
    }
    true
}

fn one_op(e: &J) -> Option<(&String, &J)> {
    match e {
        J::Object(m) if m.len() == 1 => m.iter().next(),
        _ => None,
    }
}

/// The problems of an expression's form (no evaluation); empty when it is well formed.
pub fn check(e: Option<&J>, path: &str, depth: usize) -> Vec<String> {
    if depth > MAX_DEPTH {
        return vec![format!("{}: nested deeper than {}", path, MAX_DEPTH)];
    }
    let Some((op, a)) = e.and_then(one_op) else {
        return vec![format!("{}: an expression is an object with one operator", path)];
    };
    let p = format!("{}/{}", path, op);
    let op = op.as_str();
    if !(BINARY.contains(&op) || UNARY.contains(&op) || OTHER.contains(&op)) {
        let all: Vec<&str> = BINARY.iter().chain(UNARY.iter()).chain(OTHER.iter()).copied().collect();
        return vec![format!("{}: unknown operator (Cheddar has {})", p, all.join(", "))];
    }
    match op {
        "Value" => vec![],
        "Var" => match a {
            J::String(s) if VARS.contains(&s.as_str()) => vec![],
            _ => vec![format!("{}: one of {}", p, VARS.join(", "))],
        },
        "." | "has" => match a.get("attr") {
            Some(J::String(_)) => check(a.get("left"), &p, depth + 1),
            _ => vec![format!("{}: {{left, attr}}", p)],
        },
        "like" => match a.get("pattern") {
            Some(J::String(_)) => check(a.get("left"), &p, depth + 1),
            _ => vec![format!("{}: {{left, pattern}}", p)],
        },
        "!" | "neg" => check(a.get("arg"), &p, depth + 1),
        "if-then-else" => {
            if !a.is_object() {
                return vec![format!("{}: {{if, then, else}}", p)];
            }
            ["if", "then", "else"].iter().flat_map(|k| check(a.get(*k), &format!("{}/{}", p, k), depth + 1)).collect()
        }
        "Set" => match a {
            J::Array(xs) => xs.iter().enumerate().flat_map(|(k, x)| check(Some(x), &format!("{}/{}", p, k), depth + 1)).collect(),
            _ => vec![format!("{}: a list", p)],
        },
        "Record" => match a {
            J::Object(m) => m.iter().flat_map(|(k, x)| check(Some(x), &format!("{}/{}", p, k), depth + 1)).collect(),
            _ => vec![format!("{}: an object", p)],
        },
        _ => {
            if !a.is_object() {
                return vec![format!("{}: {{left, right}}", p)];
            }
            let mut out = check(a.get("left"), &format!("{}/left", p), depth + 1);
            out.extend(check(a.get("right"), &format!("{}/right", p), depth + 1));
            out
        }
    }
}

pub struct Env<'a> {
    pub principal: V,
    pub action: V,
    pub resource: V,
    pub context: V,
    pub entities: &'a Entities,
}

fn truth(b: bool) -> (V, Option<f64>) {
    (V::Bool(b), Some(if b { f64::INFINITY } else { f64::NEG_INFINITY }))
}

fn sub<'a>(a: &'a J, k: &str) -> &'a J {
    a.get(k).unwrap_or(&J::Null)
}

fn boolean(v: (V, Option<f64>), what: &str) -> Result<(bool, f64), EvalError> {
    match v {
        (V::Bool(b), m) => Ok((b, m.unwrap_or(if b { f64::INFINITY } else { f64::NEG_INFINITY }))),
        _ => err(format!("{}: not a boolean", what)),
    }
}

/// `(value, margin)`: the margin only for booleans.
pub fn ev(e: &J, env: &Env) -> Result<(V, Option<f64>), EvalError> {
    let Some((op, a)) = one_op(e) else { return err("not an expression") };
    match op.as_str() {
        "Value" => {
            let v = V::from_json(a);
            Ok(match v {
                V::Bool(b) => truth(b),
                v => (v, None),
            })
        }
        "Var" => Ok((
            match a.as_str() {
                Some("principal") => env.principal.clone(),
                Some("action") => env.action.clone(),
                Some("resource") => env.resource.clone(),
                Some("context") => env.context.clone(),
                _ => return err("unknown variable"),
            },
            None,
        )),
        "." | "has" => {
            let attr = a.get("attr").and_then(|x| x.as_str()).unwrap_or("");
            let left = ev(sub(a, "left"), env)?.0;
            let empty = V::Rec(vec![]);
            let rec = match &left {
                V::Ent(u) => env.entities.attrs.get(u).unwrap_or(&empty),
                other => other,
            };
            if !matches!(rec, V::Rec(_)) {
                return err(format!("{}{}: not an entity or a record", op, attr));
            }
            if op == "has" {
                return Ok(truth(rec.get(attr).is_some()));
            }
            match rec.get(attr) {
                None => err(format!("no attribute '{}' on {}", attr, left)),
                Some(V::Bool(b)) => Ok(truth(*b)),
                Some(v) => Ok((v.clone(), None)),
            }
        }
        "!" => {
            let (b, m) = boolean(ev(sub(a, "arg"), env)?, "!")?;
            Ok((V::Bool(!b), Some(-m)))
        }
        "neg" => match ev(sub(a, "arg"), env)?.0 {
            V::Num(n) => Ok((V::Num(-n), None)),
            _ => err("neg: not a number"),
        },
        "&&" | "||" => {
            let (l, lm) = boolean(ev(sub(a, "left"), env)?, op)?;
            if (op == "&&" && !l) || (op == "||" && l) {
                return Ok((V::Bool(l), Some(lm)));
            }
            let (r, rm) = boolean(ev(sub(a, "right"), env)?, op)?;
            Ok((V::Bool(r), Some(if op == "&&" { lm.min(rm) } else { lm.max(rm) })))
        }
        "if-then-else" => {
            let (c, _) = boolean(ev(sub(a, "if"), env)?, "if")?;
            ev(sub(a, if c { "then" } else { "else" }), env)
        }
        "Set" => {
            let mut out = vec![];
            for x in a.as_array().into_iter().flatten() {
                out.push(ev(x, env)?.0);
            }
            Ok((V::List(out), None))
        }
        "Record" => {
            let mut out = vec![];
            for (k, x) in a.as_object().into_iter().flatten() {
                out.push((k.clone(), ev(x, env)?.0));
            }
            Ok((V::Rec(out), None))
        }
        "like" => match ev(sub(a, "left"), env)?.0 {
            V::Str(s) => Ok(truth(like(&s, a.get("pattern").and_then(|x| x.as_str()).unwrap_or("")))),
            _ => err("like: not a string"),
        },
        op => {
            let l = ev(sub(a, "left"), env)?.0;
            let r = ev(sub(a, "right"), env)?.0;
            binary(op, l, r, env)
        }
    }
}

fn binary(op: &str, l: V, r: V, env: &Env) -> Result<(V, Option<f64>), EvalError> {
    match op {
        "<" | "<=" | ">" | ">=" | "+" | "-" | "*" => {
            let (V::Num(x), V::Num(y)) = (&l, &r) else {
                return err(format!("{}: not numbers ({}, {})", op, l, r));
            };
            let (x, y) = (*x, *y);
            Ok(match op {
                "+" => (V::Num(x + y), None),
                "-" => (V::Num(x - y), None),
                "*" => (V::Num(x * y), None),
                "<" => (V::Bool(x < y), Some(y - x)),
                "<=" => (V::Bool(x <= y), Some(y - x)),
                ">" => (V::Bool(x > y), Some(x - y)),
                _ => (V::Bool(x >= y), Some(x - y)),
            })
        }
        "==" | "!=" => {
            let eq = l == r;
            let holds = if op == "==" { eq } else { !eq };
            if let (V::Num(x), V::Num(y)) = (&l, &r) {
                let d = (x - y).abs();
                let m = if eq { 0.0 } else if op == "==" { -d } else { d };
                return Ok((V::Bool(holds), Some(m)));
            }
            Ok(truth(holds))
        }
        "in" => {
            let V::Ent(a) = &l else { return err("in: the left is not an entity") };
            let targets: Vec<&V> = match &r {
                V::List(xs) => xs.iter().collect(),
                other => vec![other],
            };
            let mut any = false;
            for t in targets {
                let V::Ent(b) = t else { return err("in: the right is not an entity or a list of them") };
                any = any || env.entities.is_in(a, b);
            }
            Ok(truth(any))
        }
        "contains" | "containsAll" | "containsAny" => {
            let V::List(xs) = &l else { return err(format!("{}: the left is not a list", op)) };
            if op == "contains" {
                return Ok(truth(xs.contains(&r)));
            }
            let V::List(ys) = &r else { return err(format!("{}: the right is not a list", op)) };
            Ok(truth(if op == "containsAll" {
                ys.iter().all(|y| xs.contains(y))
            } else {
                ys.iter().any(|y| xs.contains(y))
            }))
        }
        _ => err(format!("unknown operator {}", op)),
    }
}
