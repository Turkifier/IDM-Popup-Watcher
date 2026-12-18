#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

test -f src/IDMWatcher.cs
echo "[PASS] src/IDMWatcher.cs exists"

python3 tools/check_csharp5.py src/IDMWatcher.cs
echo "[PASS] C# 5.0 syntax sanity check"

python3 -m unittest discover -s tests -p "test_*.py" -v
echo "[PASS] unit tests passed"
