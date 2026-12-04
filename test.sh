#!/usr/bin/env bash
# Cheddar's tests (the Python first; the Rust follows).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -v
