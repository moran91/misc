#!/bin/bash
# Usage: run_tests.sh <folder with lvgl 8.4.0> [output folder]
# Tests the dispensing logic and the touch interface on a PC. Needs g++, gcc, make tools only.
set -e
here="$(cd "$(dirname "$0")" && pwd)"; lvgl="$(cd "$1" && pwd)"; out="${2:-$here/out}"; mkdir -p "$out"; cd "$out"
cmp "$here/../firmware/dispenser/proto.h" "$here/../firmware/screen/proto.h" && echo "proto.h identical"
g++ -O2 -std=c++17 "$here/sim_test.cpp" -o sim_test && ./sim_test > sim.txt || { cat sim.txt; exit 1; }; tail -1 sim.txt
flags="$(grep '^-DLV' "$here/../firmware/screen/build_opt.h" | tr '\n' ' ') -I$lvgl -O1 -w"
mkdir -p obj
find "$lvgl/src" -name '*.c' | xargs -P "$(nproc)" -I{} sh -c 'o=obj/$(echo {} | md5sum | cut -c1-12).o; [ -s $o ] || gcc '"$flags"' -c {} -o $o'
g++ -std=c++17 $flags "$here/ui_test.cpp" "$here/../firmware/screen/ui.cpp" obj/*.o -lm -o ui_test && ./ui_test
