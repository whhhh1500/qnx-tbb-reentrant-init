#!/bin/sh
# usage: run.sh <tbb build lib dir>   -> builds shim+main against it and runs with a 10 s timeout
set -e; L=$(cd "$1" && pwd); S=$(cd "$(dirname "$0")" && pwd); I=${TBB_INC:-$S/../oneTBB-qnx-v2022.3.0-rc1/include}
W=$(mktemp -d); cp -P $L/libtbb.so* $W/; g++ -O1 -fPIC -shared -I$I $S/shim.cpp -L$W -ltbb -Wl,-soname,libtbbmalloc.so.2 -o $W/libtbbmalloc.so.2
g++ -O1 -I$I $S/main.cpp -L$W -ltbb -ldl -o $W/main
set +e; LD_LIBRARY_PATH=$W timeout 10 $W/main; rc=$?; [ $rc = 124 ] && echo "RESULT: HANG (timeout, deadlock)" || echo "RESULT: exit $rc"
