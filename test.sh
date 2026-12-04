#!/usr/bin/env bash
# Cheddar's tests: the Rust crate's (held to tests/cases.json), then the Python package's.
set -euo pipefail
cd "$(dirname "$0")"
cargo test --release
python3 -m unittest discover -s tests -v
