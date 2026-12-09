#!/usr/bin/env python3
"""api_compare.py LOG_A LOG_B [label_a label_b]: per-test outcome comparison of two run-api-tests logs."""
import re, sys, collections
pat = re.compile(r'(TestWebKitAPI\.\S+) (Passed|Failed|Crashed|Timeout|Skipped)\b')
def load(p):
    r = {}
    for line in open(p, errors='replace'):
        m = pat.search(line)
        if m: r[m.group(1)] = m.group(2)
    return r
a, b = load(sys.argv[1]), load(sys.argv[2])
la, lb = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else ("A", "B")
for lab, d in ((la, a), (lb, b)):
    print(f"{lab}: {len(d)} tests", dict(sorted(collections.Counter(d.values()).items())))
diff = sorted(t for t in set(a) | set(b) if a.get(t) != b.get(t))
print(f"differences: {len(diff)}")
for t in diff: print(f"  {t}: {la}={a.get(t)} {lb}={b.get(t)}")
