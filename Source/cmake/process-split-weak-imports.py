#!/usr/bin/env python3
# Copyright (C) 2026 Apple Inc. All rights reserved.
#
# Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
# following conditions are met:
# 1. Redistributions of source code must retain the above copyright notice, this list of conditions and the
#    following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the
#    following disclaimer in the documentation and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY APPLE INC. AND ITS CONTRIBUTORS ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES,
# INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL APPLE INC. OR ITS CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
# WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE
# USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

"""Compute the weak flat-namespace imports of one process-split binary (see Source/cmake/WebKitProcessSplit.cmake).

weak = (undefined symbols of this binary's objects) - (defined by them)
       intersected with (defined by any split binary, or by a source that is not compiled)
       minus (defined by the split binaries this binary links),
       plus (with --weak-regex) the undefined symbols that match the regex.

Writes <out-dir>/weak-imports.rsp ("-Xlinker -U -Xlinker <sym>" lines plus the path of an object with a .weak_reference for each
symbol) and <out-dir>/weak-imports.txt (the symbol list, for review).
"""

import argparse
import re
import glob
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor


def read_list(path):
    if not path or not os.path.exists(path):
        return []
    with open(path) as f:
        return [line.strip() for line in f if line.strip()]


def symbols(obj, cache_dir):
    """(defined, undefined) external symbol sets of an object, cached by mtime."""
    st = os.stat(obj)
    cache = os.path.join(cache_dir, obj.replace("/", "_") + ".syms")
    try:
        if os.stat(cache).st_mtime >= st.st_mtime:
            with open(cache) as f:
                d, u = f.read().split("\n--\n")
                return set(d.split()), set(u.split())
    except (OSError, ValueError):
        pass
    out = subprocess.run(["xcrun", "nm", "-m", obj], capture_output=True, text=True, errors="replace").stdout
    defined, undefined = set(), set()
    for line in out.splitlines():
        if not line.strip() or line.endswith(":"):
            continue
        sym = line.rsplit(" ", 1)[-1]
        if "(undefined)" in line:
            undefined.add(sym)
        elif " non-external " not in line and "(absolute)" not in line and "(indirect)" not in line:
            defined.add(sym)
    tmp = cache + ".tmp%d" % os.getpid()
    with open(tmp, "w") as f:
        f.write(" ".join(defined) + "\n--\n" + " ".join(undefined))
    os.replace(tmp, cache)
    return defined, undefined


def defs_of(objects, cache_dir):
    result = set()
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
        for d, _ in ex.map(lambda o: symbols(o, cache_dir), objects):
            result |= d
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--objects", required=True)
    ap.add_argument("--depends", default="")
    ap.add_argument("--all-dir", required=True)
    ap.add_argument("--dead-symbols", default="")
    ap.add_argument("--cc", required=True)
    ap.add_argument("--sysroot", default="")
    ap.add_argument("--arch", default="arm64")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--weak-regex", default="", help="also make the undefined symbols that match this regex weak")
    args = ap.parse_args()

    cache_dir = os.path.join(args.all_dir, "symcache")
    os.makedirs(cache_dir, exist_ok=True)
    own = [o for o in read_list(args.objects) if os.path.exists(o)]
    own_def, own_undef = set(), set()
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
        for d, u in ex.map(lambda o: symbols(o, cache_dir), own):
            own_def |= d
            own_undef |= u
    needed = own_undef - own_def

    all_lists = glob.glob(os.path.join(args.all_dir, "*.objects"))
    split_defs = defs_of([o for p in all_lists for o in read_list(p) if os.path.exists(o)], cache_dir)
    split_defs |= set(read_list(args.dead_symbols))
    dep_lists = [p for p in args.depends.split(",") if p]
    dep_defs = defs_of([o for p in dep_lists for o in read_list(p) if os.path.exists(o)], cache_dir)

    weak = (needed & split_defs) - dep_defs
    if args.weak_regex:
        weak_re = re.compile(args.weak_regex)
        weak |= {s for s in needed if weak_re.search(s)}
    weak = sorted(weak)
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "weak-imports.txt"), "w") as f:
        f.write("\n".join(weak) + ("\n" if weak else ""))
    asm = os.path.join(args.out_dir, "weak-imports.s")
    obj = os.path.join(args.out_dir, "weak-imports.o")
    # A .weak_reference alone is ignored by the linker unless the object actually references the symbol, so emit a
    # pointer to each one from a data atom that dead stripping keeps; -weak_reference_mismatches,weak then makes
    # every reference to the symbol in the binary weak.
    with open(asm, "w") as f:
        f.write(".section __DATA,__const\n.p2align 3\n.no_dead_strip l_process_split_weak_refs\nl_process_split_weak_refs:\n")
        for s in weak:
            f.write(f".weak_reference {s}\n.quad {s}\n")
    cmd = [args.cc, "-c", asm, "-o", obj, "-arch", args.arch]
    if args.sysroot:
        cmd += ["-isysroot", args.sysroot]
    subprocess.run(cmd, check=True)
    with open(os.path.join(args.out_dir, "weak-imports.rsp"), "w") as f:
        for s in weak:
            f.write(f"-Xlinker -U -Xlinker {s}\n")
        f.write(obj + "\n")
    print(f"process-split: {len(weak)} weak imports for {os.path.basename(args.out_dir)}", file=sys.stderr)


if __name__ == "__main__":
    main()
