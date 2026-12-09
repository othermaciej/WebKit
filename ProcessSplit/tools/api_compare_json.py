#!/usr/bin/env python3
"""api_compare_json.py A.json B.json [labelA labelB] [out.json]: per-test comparison of two run-api-tests --json-output files.

Non-passing = Failed, Crashed or Timedout; tests not listed as non-passing count as passing (both runs must cover the
same test list). Prints totals, the tests that differ grouped by suite, and writes the lists to out.json.
"""
import collections
import json
import sys


def load(path):
    data = json.load(open(path))
    result = {}
    for key, label in (("Failed", "Failed"), ("Crashed", "Crashed"), ("Timedout", "Timeout")):
        for entry in data.get(key, []):
            result[entry["name"] if isinstance(entry, dict) else entry] = label
    return result, data


def suite(name):
    return name.split(".", 1)[1].split(".")[0].split("/")[0] if name.count(".") >= 2 else name


a_path, b_path = sys.argv[1], sys.argv[2]
la, lb = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else ("A", "B")
out_path = sys.argv[5] if len(sys.argv) > 5 else None
a, ad = load(a_path)
b, bd = load(b_path)
for label, d in ((la, ad), (lb, bd)):
    print(label, {k: len(d.get(k, [])) for k in ("Failed", "Crashed", "Timedout", "Skipped")})

only_a = sorted(t for t in a if t not in b)
only_b = sorted(t for t in b if t not in a)
both = sorted(t for t in a if t in b)
print(f"non-passing only in {la}: {len(only_a)}; only in {lb}: {len(only_b)}; in both: {len(both)}")
for label, tests, results in ((la, only_a, a), (lb, only_b, b)):
    print(f"\nonly in {label}, by suite:")
    for name, count in collections.Counter(suite(t) for t in tests).most_common():
        kinds = collections.Counter(results[t] for t in tests if suite(t) == name)
        print(f"  {count:4} {name}  {dict(kinds)}")
if out_path:
    json.dump({f"only_{la}": {t: a[t] for t in only_a}, f"only_{lb}": {t: b[t] for t in only_b}, "both": both},
              open(out_path, "w"), indent=1)
