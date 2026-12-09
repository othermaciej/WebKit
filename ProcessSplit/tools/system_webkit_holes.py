#!/usr/bin/env python3
"""system_webkit_holes.py: list system frameworks that a split non-UI binary loads (directly or by soft linking) and
that link WebKit.framework, WebKitLegacy or WebCore (from the OS), with the dependency chain.

Candidates: SOFT_LINK_*FRAMEWORK* uses in Source/{WebKit,WebCore,WebCore/PAL} (mapped to the split binary their file
is assigned to via Source/cmake/ProcessSplit/*.tsv) and the direct dependencies of every split binary in the build.
"""
import collections
import functools
import glob
import os
import re
import subprocess
import sys

SRC = os.path.expanduser("~/Work/src/split/OpenSource")
BUILD = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/Work/build-split")
TARGETS = re.compile(r"/(WebKit|WebKitLegacy)\.framework/Versions/A/(WebKit|WebKitLegacy)$|/WebCore\.framework/Versions/A/WebCore$")
NON_UI = {"WebKit_Shared", "WebKit_WebContent", "WebKit_Network", "WebKit_GPU", "WebKit_InjectedBundle",
          "WebCore", "WebCore_WebContent", "WebCore_Network", "WebCore_GPU"}

assign = {}
for tsv in glob.glob(f"{SRC}/Source/cmake/ProcessSplit/*.tsv"):
    for line in open(tsv):
        parts = line.rstrip("\n").split("\t")
        if len(parts) >= 2 and parts[0].startswith("SRC/"):
            assign[parts[0][4:]] = parts[1]

soft = collections.defaultdict(set)  # framework name -> {binary}
macro = re.compile(r"SOFT_LINK_(?:PRIVATE_)?FRAMEWORK(?:_OPTIONAL|_FOR_SOURCE|_FOR_HEADER|_IN_UMBRELLA)?\w*\(\s*(?:\w+\s*,\s*)?(\w+)")
grep = subprocess.run(["git", "-C", SRC, "grep", "-n", "-E", r"SOFT_LINK_(PRIVATE_)?FRAMEWORK", "--", "Source/WebKit", "Source/WebCore"],
                      capture_output=True, text=True).stdout
for line in grep.splitlines():
    path, _, rest = line.split(":", 2)
    for m in macro.finditer(rest):
        name = m.group(1)
        if name in ("functionName", "framework", "frameworkName"):
            continue
        soft[name].add(assign.get(path, "header/unassigned"))


def framework_path(name):
    for base in ("/System/Library/Frameworks", "/System/Library/PrivateFrameworks"):
        p = f"{base}/{name}.framework/{name}"
        if os.path.exists(p) or subprocess.run(["xcrun", "dyld_info", "-platform", p], capture_output=True).returncode == 0:
            return p
    return None


@functools.lru_cache(maxsize=None)
def dependents(path):
    out = subprocess.run(["xcrun", "dyld_info", "-dependents", path], capture_output=True, text=True).stdout
    deps = []
    for line in out.splitlines()[1:]:
        tokens = line.split()
        if tokens and tokens[-1].startswith("/"):
            deps.append((tokens[-1], "delay-init" in line or "weak" in line))
    return deps


def chain_to_webkit(path, limit=6):
    queue = collections.deque([(path, [path])])
    seen = {path}
    while queue:
        cur, chain = queue.popleft()
        for dep, lazy in dependents(cur):
            if TARGETS.search(dep):
                return chain + [dep + (" (delay-init/weak)" if lazy else "")]
            if dep in seen or len(chain) >= limit or not dep.startswith("/System/"):
                continue
            seen.add(dep)
            queue.append((dep, chain + [dep]))
    return None


candidates = collections.defaultdict(set)
for name, binaries in soft.items():
    p = framework_path(name)
    if p:
        candidates[p] |= {f"{b} (soft link)" for b in binaries}
for binary in NON_UI:
    f = f"{BUILD}/{binary}.framework/Versions/A/{binary}"
    if os.path.exists(f):
        for dep, _ in dependents(f):
            if dep.startswith("/System/") and not TARGETS.search(dep):
                candidates[dep].add(f"{binary} (links)")

holes = []
for path, users in sorted(candidates.items()):
    if not any(u.split()[0] in NON_UI or u.startswith("header") for u in users):
        continue
    chain = chain_to_webkit(path)
    if chain:
        holes.append((path, users, chain))

print(f"candidates checked: {len(candidates)}; frameworks reaching WebKit/WebKitLegacy/WebCore: {len(holes)}")
for path, users, chain in holes:
    print(f"\n{os.path.basename(path)}  <- {', '.join(sorted(users))}")
    def short(c):
        m = re.findall(r"([^/]+)\.framework", c)
        return (m[-1] if m else os.path.basename(c)) + (" (delay-init/weak)" if "delay-init" in c else "")
    print("   " + " -> ".join(short(c) for c in chain))
