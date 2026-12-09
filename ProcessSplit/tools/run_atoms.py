#!/usr/bin/env python3
"""run_atoms.py [--promote-live=all] : write atomgraph inputs from symgraph + split_rules, run it, name binaries."""
import collections, csv, gzip, json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import split_rules as R
NOTES = os.environ.get("SPLIT_NOTES", os.path.expanduser("~/Work/split-notes"))  # work dir with data/
IN = os.path.join(NOTES, "data/atoms-in"); OUT = os.path.join(NOTES, "data/atoms-out")
os.makedirs(IN, exist_ok=True); os.makedirs(OUT, exist_ok=True)
g = json.load(gzip.open(os.path.join(NOTES, "data/symgraph.json.gz"), "rt"))
build = g["build"]; objs = g["objects"]; names = sorted(objs)
fam = [R.family_of(objs[n]["target"], n) for n in names]
src = [objs[n]["src"] or n for n in names]
with open(f"{IN}/objects.tsv", "w") as f:
    for i, n in enumerate(names):
        k = R.kind_of(fam[i])
        f.write(f"{i}\t{os.path.join(build, n)}\t{objs[n]['target']}\t{fam[i]}\t{k}\t{0 if k == 'free' and fam[i] == 'tool' else 1}\n")
cons = R.PROCESSES + ["Legacy", "Test"]
with open(f"{IN}/consumers.tsv", "w") as f:
    for c in cons:
        f.write(f"{c}\t{1 if c in R.PROCESSES else 0}\n")
defsrc = collections.defaultdict(list)
for i, n in enumerate(names):
    for s in objs[n]["def"]:
        defsrc[s].append(src[i])
dropped = []
with open(f"{IN}/roots.tsv", "w") as f:
    for c, k, v in R.roots(objs, names, fam, src, None, NOTES):
        if k == "safari":
            ds = defsrc.get(v, [])
            if any("/Source/WebKitLegacy/" in d for d in ds):
                f.write(f"Legacy\tsym\t{v}\n")
                dropped.append((c + "->Legacy", v))
                continue
            if not all(R.safari_root_ok(c, d) for d in ds):
                dropped.append((c, v))
                continue
            k = "sym"
        f.write(f"{c}\t{k}\t{v}\n")
with open(f"{OUT}/dropped-safari-roots.tsv", "w") as f:
    for c, v in dropped:
        f.write(f"{c}\t{v}\n")
# File edges: ObjC categories on our own classes follow the class; selector edges to categories on system classes.
class_def = {}
for i, n in enumerate(names):
    for s in objs[n]["def"]:
        if s.startswith("_OBJC_CLASS_$_"):
            class_def.setdefault(s[14:], i)
fe = set(); prov = collections.defaultdict(set)
for i, n in enumerate(names):
    if R.kind_of(fam[i]) not in ("split", "lib"):
        continue
    for kind, cls, cat, sel in objs[n].get("meth", []):
        if not cat:
            continue
        ci = class_def.get(cls)
        if ci is not None:
            if ci != i:
                fe.add((ci, i))
        elif R.selector_edge_ok(sel):
            prov[sel].add(i)
def sels_of(n):
    # Selector-stub sends (-fobjc-msgsend-selector-stubs) reference _objc_msgSend$<sel>; the selector string then
    # lives in a linker-synthesized stub, not in the object's __objc_methname section.
    out = set(objs[n].get("sels", []))
    out.update(s_[len("_objc_msgSend$"):] for s_ in objs[n]["undef"] if s_.startswith("_objc_msgSend$"))
    return out


for i, n in enumerate(names):
    for sel in sels_of(n):
        for j in prov.get(sel, ()):
            if j != i:
                fe.add((i, j))
# Selectors used by inline functions that PCH codegen emitted into a PCH object belong to every object that uses
# that PCH object's definitions (a build without PCH codegen emits those inlines, and their selrefs, per TU).
pch_objs = [i for i, n in enumerate(names) if "_pch" in n or "cmake_pch" in n]
pch_providers = {}
for pi in pch_objs:
    ps = set()
    for sel in sels_of(names[pi]):
        ps |= prov.get(sel, set())
    if ps:
        pch_providers[pi] = ps
if pch_providers:
    def_obj = {}
    for pi in pch_providers:
        for s_ in objs[names[pi]]["def"] + objs[names[pi]]["weak"]:
            def_obj.setdefault(s_, set()).add(pi)
    for i, n in enumerate(names):
        if i in pch_providers:
            continue
        used = set()
        for s_ in objs[n]["undef"]:
            used |= def_obj.get(s_, set())
        for pi in used:
            for j in pch_providers[pi]:
                if j != i:
                    fe.add((i, j))
with open(f"{IN}/fileedges.tsv", "w") as f:
    for a, b in sorted(fe):
        f.write(f"{a}\t{b}\n")
import re
definer = collections.defaultdict(set)
for i, n in enumerate(names):
    for s in objs[n]["def"]:
        definer[s].add(src[i])
bitof = {c: 1 << k for k, c in enumerate(cons)}
with open(f"{IN}/cuts.tsv", "w") as f:
    for cut in R.cut_edges():
        sre, yre, dre, owners = cut["src"], cut["sym"], cut.get("definer"), cut.get("owners", [])
        mask = sum(bitof[c] for c in R.PROCESSES if c not in owners)
        sc, yc = re.compile(sre), re.compile(yre)
        dc = re.compile(dre) if dre else None
        for i, n in enumerate(names):
            if sc.search(src[i]):
                for s in objs[n]["undef"]:
                    if yc.fullmatch(s) and (dc is None or any(dc.search(t or "") for t in definer.get(s, ()))):
                        f.write(f"{i}\t{s}\t{mask}\n")
with open(f"{IN}/splits.tsv", "w") as f:
    for sre, are, nm in R.file_splits():
        sc = re.compile(sre)
        for i in range(len(names)):
            if sc.search(src[i]):
                f.write(f"{i}\t{are}\t{nm}\n")
r = subprocess.run([os.path.join(HERE, "atomgraph"), IN, OUT, "--entries=" + os.path.join(NOTES, "data/entries-spec.tsv")] + sys.argv[1:])
if r.returncode:
    sys.exit(r.returncode)
# Name binaries.
rows = list(csv.DictReader(open(f"{OUT}/buckets.tsv"), delimiter="\t"))
summ = collections.Counter(); summ0 = collections.Counter()
with open(f"{OUT}/assignment.tsv", "w") as f:
    f.write("src\tfamily\tinitial\tfinal\tbinary\tlinked_by\tatoms\treached\tpromoted_by\tpromoted_sym\n")
    for row in rows:
        i = int(row["idx"])
        if i >= len(names):
            orig, nm = row["path"].split("#", 1)
            oi = names.index(os.path.relpath(orig, build))
            fam.append(fam[oi]); src.append(os.path.join(os.path.dirname(src[oi]), nm) + "  [split from " + os.path.basename(src[oi]) + "]")
        fm = fam[i]
        if R.kind_of(fm) == "split":
            b = R.binary_name(fm, row["final"]); b0 = R.binary_name(fm, row["initial"])
        elif R.kind_of(fm) == "lib":
            b = f"{fm}[{row['final']}]"; b0 = f"{fm}[{row['initial']}]"
        else:
            b = b0 = fm
        summ[b] += 1; summ0[b0] += 1
        pb = src[int(row["promoted_by"])] if row["promoted_by"] else ""
        f.write(f"{src[i]}\t{fm}\t{row['initial']}\t{row['final']}\t{b}\t{row['linked_by']}\t{row['atoms']}\t{row['reached_atoms']}\t{pb}\t{row['promoted_sym']}\n")
with open(f"{OUT}/binaries.txt", "w") as f:
    f.write(f"{'binary':34s} {'before-promotion':>16s} {'final':>8s}\n")
    for b in sorted(set(summ) | set(summ0)):
        f.write(f"{b:34s} {summ0[b]:16d} {summ[b]:8d}\n")
print(open(f"{OUT}/binaries.txt").read())
print(open(f"{OUT}/stats.txt").read())
