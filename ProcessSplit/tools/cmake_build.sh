#!/bin/bash
# cmake_build.sh SRC OUT CONFIG [extra cmake -D args...] -- [ninja targets...]
# Mac CMake (PORT=Cocoa) configure-once + ninja build. arm64e: WebKit default for internal SDK; arm64 breaks WTF hardened exception handler (HANDOFF open issue 1). Refuses ~/Work/build and other sessions' dirs.
set -e
SRC=$1; OUT=$2; CONFIG=$3; shift 3
case "$OUT" in "$HOME/Work/build-split"|"$HOME/Work/build-split-analysis") ;; *) echo "refusing OUT=$OUT"; exit 2;; esac
CMARGS=(); while [ $# -gt 0 ] && [ "$1" != "--" ]; do CMARGS+=("$1"); shift; done; [ "$1" = "--" ] && shift
SDK=macosx.internal
mkdir -p "$OUT"; cd "$OUT"
if [ ! -f build.ninja ]; then
  xcrun --sdk $SDK cmake -DPORT=Cocoa -DCMAKE_OSX_SYSROOT=$SDK -DCMAKE_OSX_ARCHITECTURES=arm64e \
    -DCMAKE_BUILD_TYPE="$CONFIG" -G Ninja -DCMAKE_MAKE_PROGRAM="$SRC/Source/cmake/ninja-wrapper" \
    -DDEVELOPER_MODE=ON -DCMAKE_EXPORT_COMPILE_COMMANDS=ON "${CMARGS[@]}" "$SRC"
fi
export CCACHE_BASEDIR="$SRC"
exec xcrun --sdk $SDK "$SRC/Source/cmake/ninja-wrapper" -k 0 "$@"
