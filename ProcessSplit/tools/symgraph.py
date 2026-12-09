#!/usr/bin/env python3
"""symgraph.py BUILD_DIR OUT.json.gz

Extract a file-level symbol table from a (non-unified) CMake build:
for every object file listed in compile_commands.json (plus any other .o under BUILD_DIR, e.g. ThirdParty libs),
record strong definitions, weak definitions and undefined references (`nm -m`).

Output (gzipped JSON):
  { "objects": { obj_path: { "src": source_path_or_null, "target": cmake_target_dir_guess,
                             "def": [...], "weak": [...], "undef": [...] } } }
"""
import gzip, json, os, re, subprocess, sys
METH_RE = re.compile(r"\(__TEXT,__text\) non-external ([-+])\[(\S+?)(?:\((\S*)\))? (\S+)\]$")
from concurrent.futures import ThreadPoolExecutor


def nm(obj):
    try:
        out = subprocess.run(["xcrun", "nm", "-m", obj], capture_output=True, text=True, errors="replace").stdout
    except Exception as e:
        return obj, None
    d, w, u, x, meth = [], [], [], [], []
    for line in out.splitlines():
        if "(undefined)" in line:
            sym = line.rsplit(" ", 1)[-1]
            u.append(sym)
            continue
        if " non-external " in line:
            m = METH_RE.search(line)
            if m:
                meth.append([m.group(1), m.group(2), m.group(3) or "", m.group(4)])
            continue
        if line.endswith(":") or not line.strip():
            continue
        if "(absolute)" in line or "(indirect)" in line:
            continue
        sym = line.rsplit(" ", 1)[-1]
        if " private external " not in line:
            x.append(sym)
        if " weak " in line or "(common)" in line:
            w.append(sym)
        else:
            d.append(sym)
    sels = []
    if obj.endswith((".mm.o", ".m.o")):
        o2 = subprocess.run(["xcrun", "otool", "-v", "-s", "__TEXT", "__objc_methname", obj],
                            capture_output=True, text=True, errors="replace").stdout
        for l in o2.splitlines()[2:]:
            parts = l.split(None, 1)
            if len(parts) == 2:
                sels.append(parts[1])
    return obj, (d, w, u, x, meth, sels)


def main():
    build, outp = sys.argv[1], sys.argv[2]
    cc = json.load(open(os.path.join(build, "compile_commands.json")))
    src_of = {}
    for e in cc:
        o = e.get("output")
        if not o:
            continue
        o = o if os.path.isabs(o) else os.path.normpath(os.path.join(e["directory"], o))
        src_of[o] = os.path.realpath(e["file"]) if os.path.isabs(e["file"]) else os.path.realpath(os.path.join(e["directory"], e["file"]))
    objs = set(src_of)
    for root, dirs, files in os.walk(build):
        for f in files:
            if f.endswith(".o"):
                objs.add(os.path.join(root, f))
    objs = sorted(o for o in objs if os.path.exists(o))
    print(f"{len(objs)} objects ({len(src_of)} in compile_commands)", file=sys.stderr)
    res = {}
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
        for i, (o, r) in enumerate(ex.map(nm, objs)):
            if r is None:
                continue
            rel = os.path.relpath(o, build)
            # CMake object dirs look like Source/WebCore/CMakeFiles/WebCore.dir/...; take the X.dir component as target.
            tgt = next((p[:-4] for p in rel.split(os.sep) if p.endswith(".dir")), None)
            res[rel] = {"src": src_of.get(o), "target": tgt, "def": r[0], "weak": r[1], "undef": r[2],
                        "exp": r[3], "meth": r[4], "sels": r[5]}
            if i % 2000 == 0:
                print(f"  {i}/{len(objs)}", file=sys.stderr)
    with gzip.open(outp, "wt") as f:
        json.dump({"build": build, "objects": res}, f)
    print(f"wrote {outp}: {len(res)} objects", file=sys.stderr)


if __name__ == "__main__":
    main()
