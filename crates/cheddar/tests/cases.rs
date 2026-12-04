//! The Rust answers `tests/cases.json` (written from the Python by scripts/make_cases.py) the same as the Python.
use cheddar::{from_flat, problems, Request, Rules};
use serde_json::Value as J;

fn cases() -> J {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../../tests/cases.json");
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// JSON equal, numbers within 1e-9 (the Python keeps 1 and 1.0 apart; the Rust need not).
fn same(a: &J, b: &J) -> bool {
    match (a, b) {
        (J::Number(x), J::Number(y)) => (x.as_f64().unwrap() - y.as_f64().unwrap()).abs() < 1e-9,
        (J::Array(x), J::Array(y)) => x.len() == y.len() && x.iter().zip(y).all(|(p, q)| same(p, q)),
        (J::Object(x), J::Object(y)) => x.len() == y.len() && x.iter().all(|(k, v)| y.get(k).is_some_and(|w| same(v, w))),
        _ => a == b,
    }
}

fn request(c: &J, ents: &J, context: &J) -> Request {
    Request::new(&c["principal"], &c["action"], &c["resource"], context, ents).unwrap()
}

#[test]
fn decisions_match_the_python() {
    let cs = cases();
    for c in cs["decide"].as_array().unwrap() {
        let r = Rules::new(cs["docs"][c["doc"].as_str().unwrap()].clone()).unwrap();
        let mut got = r.decide(&request(c, &cs["entities"], &c["context"])).json();
        let mut want = c["answer"].clone();
        // the errors' wording may differ: compare which rules erred
        for x in [&mut got, &mut want] {
            let ids: Vec<J> = x["errors"].as_array().unwrap().iter().map(|e| e["id"].clone()).collect();
            x["errors"] = J::Array(ids);
        }
        assert!(same(&got, &want), "{}\n got  {}\n want {}", c, got, want);
    }
}

#[test]
fn settings_match_the_python() {
    let cs = cases();
    for c in cs["settings"].as_array().unwrap() {
        let r = Rules::new(cs["docs"][c["doc"].as_str().unwrap()].clone()).unwrap();
        let got = r.settings(&request(c, &cs["entities"], &c["context"]));
        assert!(same(&got, &c["answer"]), "{}\n got {}", c, got);
    }
}

#[test]
fn the_flat_rules_convert_as_in_the_python() {
    let cs = cases();
    for c in cs["from_flat"].as_array().unwrap() {
        assert!(same(&from_flat(&c["flat"]), &c["cheddar"]), "{}", c["flat"]);
    }
    let r = Rules::new(from_flat(&cs["docs"]["flat"])).unwrap();
    for c in cs["flat_settings"].as_array().unwrap() {
        let ctx = serde_json::json!({"args": c["args"]});
        let q = Request::new(&serde_json::json!(["Unit", "a7"]), &c["action"], &serde_json::json!(["Site", "site"]),
                             &ctx, &J::Array(vec![])).unwrap();
        assert!(same(&r.settings(&q), &c["answer"]), "{}", c);
    }
}

#[test]
fn problems_match_the_python() {
    for c in cases()["problems"].as_array().unwrap() {
        assert_eq!(problems(&c["doc"]), c["problems"].as_array().unwrap().iter().map(|x| x.as_str().unwrap().to_string()).collect::<Vec<_>>(), "{}", c["doc"]);
    }
}

#[test]
fn versions_match_the_python() {
    for c in cases()["versions"].as_array().unwrap() {
        assert_eq!(Rules::new(c["doc"].clone()).unwrap().version, c["version"].as_str().unwrap());
    }
}
