#!/bin/bash
# check_layering.sh [BUILD]: fail if a non-UI split binary or XPC service loads another process's WebKit/WebCore binary.
B=${1:-$HOME/Work/build-split}; bad=0
allowed() { # binary -> allowed WebKit/WebCore deps (regex)
  case "$1" in
    WebKit_Shared|WebKit_InjectedBundle|WebKit_Tests) echo '^(WebCore|WebKit_Shared)$';;
    WebKit_GPU|*WebKit.GPU*) echo '^(WebCore|WebCore_GPU|WebKit_Shared|WebKit_GPU)$';;
    WebKit_Network|*WebKit.Networking*) echo '^(WebCore|WebCore_Network|WebKit_Shared|WebKit_Network)$';;
    WebKit_WebContent|*WebKit.WebContent*) echo '^(WebCore|WebCore_WebContent|WebKit_Shared|WebKit_WebContent|WebKit_InjectedBundle)$';;
    WebCore_GPU|WebCore_Network|WebCore_UI|WebCore_WebContent) echo '^WebCore$';;
    *) echo '.*';;  # WebKit (UI), WebKitLegacy, WebCore_Legacy, WebCore: unrestricted here
  esac; }
for f in $B/*.framework/Versions/A/WebKit* $B/*.framework/Versions/A/WebCore* $B/WebKit.framework/Versions/A/XPCServices/*.xpc/Contents/MacOS/*; do
  [ -f "$f" ] || continue; n=$(basename "$f"); re=$(allowed "$n")
  for d in $(otool -L "$f" | tail -n +2 | awk '{print $1}' | sed 's|.*/||' | grep -E '^(WebKit|WebCore)' | grep -vx "$n"); do
    echo "$d" | grep -Eq "$re" || { echo "LAYERING VIOLATION: $n loads $d"; bad=1; }
  done
done
# JSC split: nothing the GPU process loads (transitively, among the build's products) may load JavaScriptCore.
closure() { # binary path -> transitive closure of build-product dylibs (names)
  local todo=("$1") seen=" " f n d p
  while [ ${#todo[@]} -gt 0 ]; do
    f=${todo[0]}; todo=("${todo[@]:1}")
    for d in $(otool -L "$f" | tail -n +2 | awk '{print $1}'); do
      n=$(basename "$d"); case "$seen" in *" $n "*) continue;; esac
      p=$B/$n.framework/Versions/A/$n; [ -f "$p" ] || p=$B/$n; [ -f "$p" ] || p=$B/WebKit.framework/Versions/A/Frameworks/$n
      [ -f "$p" ] || continue
      seen="$seen$n "; todo+=("$p"); echo "$n"
    done
  done; }
for g in $B/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.GPU.xpc/Contents/MacOS/* $B/WebKit.framework/Versions/A/Frameworks/libWebKitSwift.dylib; do
  [ -f "$g" ] || continue
  if closure "$g" | grep -qx JavaScriptCore; then echo "LAYERING VIOLATION: $(basename $g) (GPU process) loads JavaScriptCore"; bad=1; fi
done
[ $bad = 0 ] && echo "layering OK"; exit $bad
