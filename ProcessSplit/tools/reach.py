#!/usr/bin/env python3
"""reach.py: per-process file reachability and binary assignment for the process split.

  python3 -I reach.py [--out DIR]

Inputs (in ~/Work/split-notes/data): symgraph.json.gz, message-receivers.tsv, safari-imports-{ui,webcontent}.tsv,
plus the rules in split_rules.py (roots, cut edges, families).
Outputs (DIR, default data/assign): assignment.tsv (object, src, family, bucket, binary, reached-by),
binaries.txt (summary), libs.tsv (which processes need which non-split libraries), why/ (reach paths for queries).
"""
import argparse, collections, gzip, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import split_rules as R

NOTES = os.environ.get("SPLIT_NOTES", os.path.expanduser("~/Work/split-notes"))  # work dir with data/


def load_graph():
    g = json.load(gzip.open(os.path.join(NOTES, "data/symgraph.json.gz"), "rt"))
    return g["objects"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(NOTES, "data/assign"))
    ap.add_argument("--why", nargs="*", default=[], help="source-path substrings to explain (print a root path per process)")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    objs = load_graph()
    names = sorted(objs)
    idx = {n: i for i, n in enumerate(names)}
    fam = [R.family_of(objs[n]["target"], n) for n in names]
    src = [objs[n]["src"] or n for n in names]

    # Symbol -> strong defining objects.
    defs = collections.defaultdict(list)
    for i, n in enumerate(names):
        if fam[i] in R.IGNORE_FAMILIES:
            continue
        for s in objs[n]["def"]:
            defs[s].append(i)

    def is_prod(i):
        return fam[i] not in R.TOOL_FAMILIES

    tgt = [objs[n]["target"] for n in names]

    def resolve(i, s):
        c = defs.get(s)
        if not c:
            return None
        if len(c) == 1:
            return c[0]
        same = [j for j in c if tgt[j] == tgt[i]]
        if same:
            return same[0]
        prod = [j for j in c if is_prod(j)]
        return (prod or c)[0]

    cut = R.cut_edges()  # list of (src_regex, sym_regex)
    cut_c = [(re.compile(a), re.compile(b)) for a, b in cut]

    # Build adjacency (object -> set of objects).
    adj = [set() for _ in names]
    unresolved_from_split = collections.Counter()
    for i, n in enumerate(names):
        if fam[i] in R.IGNORE_FAMILIES:
            continue
        cuts = [b for a, b in cut_c if a.search(src[i])]
        for s in objs[n]["undef"]:
            if cuts and any(b.search(s) for b in cuts):
                continue
            j = resolve(i, s)
            if j is not None and j != i:
                adj[i].add(j)

    # ObjC: pin categories on our own classes to the class's object (class obj -> category obj),
    # and selector edges to categories on system classes / underscore-prefixed category methods.
    class_def = {}
    for i, n in enumerate(names):
        for s in objs[n]["def"]:
            if s.startswith("_OBJC_CLASS_$_"):
                class_def.setdefault(s[len("_OBJC_CLASS_$_"):], i)
    sel_providers = collections.defaultdict(set)
    for i, n in enumerate(names):
        if fam[i] in R.IGNORE_FAMILIES:
            continue
        for kind, cls, cat, sel in objs[n].get("meth", []):
            if not cat:
                continue
            ci = class_def.get(cls)
            if ci is not None and ci != i:
                adj[ci].add(i)
            elif ci is None and R.selector_edge_ok(sel):
                sel_providers[sel].add(i)
    for i, n in enumerate(names):
        if fam[i] in R.IGNORE_FAMILIES:
            continue
        for sel in objs[n].get("sels", []):
            for j in sel_providers.get(sel, ()):
                if j != i:
                    adj[i].add(j)

    # Roots per consumer.
    roots = R.roots(objs, names, idx, fam, src, defs, NOTES)
    reached = {}
    parent = {}
    for consumer, rs in roots.items():
        seen = {}
        stack = []
        for r in rs:
            if r not in seen:
                seen[r] = -1
                stack.append(r)
        while stack:
            i = stack.pop()
            for j in adj[i]:
                if j not in seen:
                    seen[j] = i
                    stack.append(j)
        reached[consumer] = set(seen)
        parent[consumer] = seen

    procs = R.PROCESSES
    rows = []
    summary = collections.Counter()
    libs = collections.defaultdict(set)
    for i, n in enumerate(names):
        f = fam[i]
        by = [c for c in roots if i in reached[c]]
        pby = [c for c in by if c in procs]
        if f in R.SPLIT_FAMILIES:
            if len(pby) == 1:
                bucket = pby[0]
            elif len(pby) > 1:
                bucket = "Shared"
            elif by:
                bucket = "Legacy"
            else:
                bucket = "Dead"
            binary = R.binary_name(f, bucket)
        elif f in R.LIB_FAMILIES:
            bucket, binary = "lib", f
            for c in by:
                libs[f].add(c)
        else:
            bucket, binary = "other", f
        summary[(binary, bucket)] += 1
        rows.append((n, src[i], f, bucket, binary, ",".join(by)))

    with open(os.path.join(args.out, "assignment.tsv"), "w") as fo:
        fo.write("object\tsrc\tfamily\tbucket\tbinary\treached_by\n")
        for r in rows:
            fo.write("\t".join(r) + "\n")
    with open(os.path.join(args.out, "binaries.txt"), "w") as fo:
        for (b, k), c in sorted(summary.items()):
            fo.write(f"{c:6d}  {b:28s} {k}\n")
    with open(os.path.join(args.out, "libs.tsv"), "w") as fo:
        for f, cs in sorted(libs.items()):
            fo.write(f"{f}\t{','.join(sorted(cs))}\n")
    # Binary-level dependency edges (for link lists and closure checks).
    bin_of = {i: rows[i][4] for i in range(len(names))}
    bdeps = collections.defaultdict(collections.Counter)
    for i in range(len(names)):
        if fam[i] not in R.SPLIT_FAMILIES:
            continue
        for j in adj[i]:
            if bin_of[j] != bin_of[i]:
                bdeps[bin_of[i]][bin_of[j]] += 1
    with open(os.path.join(args.out, "binary-deps.txt"), "w") as fo:
        for b in sorted(bdeps):
            fo.write(b + ": " + ", ".join(f"{d}({c})" for d, c in bdeps[b].most_common()) + "\n")
    # Explain queries.
    if args.why:
        for q in args.why:
            for i in range(len(names)):
                if q in src[i]:
                    print(f"== {src[i]}  [{rows[i][4]}]")
                    for c in roots:
                        if i in parent[c]:
                            path, k = [], i
                            while k != -1 and len(path) < 40:
                                path.append(os.path.basename(src[k]))
                                k = parent[c][k]
                            print(f"  {c}: " + " <- ".join(path))
    print(open(os.path.join(args.out, "binaries.txt")).read())


if __name__ == "__main__":
    main()
