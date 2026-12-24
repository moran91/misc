#!/usr/bin/env bash
# Runs the test files side by side. Exit code is non-zero if any of them fails.
cd "$(dirname "$0")" || exit 1
fail=0; pids=(); names=(recipes cooking faults modbus server service); out=$(mktemp -d)
for n in "${names[@]}"; do
  [ -f "tests/test_$n.py" ] || continue
  python3 -m pytest -q -p no:cacheprovider "tests/test_$n.py" "$@" >"$out/$n" 2>&1 & pids+=("$!:$n")
done
for p in "${pids[@]}"; do wait "${p%%:*}" || { fail=1; cat "$out/${p##*:}"; }; done
for p in "${pids[@]}"; do echo "${p##*:}: $(tail -1 "$out/${p##*:}")"; done
rm -r "$out"; exit $fail
