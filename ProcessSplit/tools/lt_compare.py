#!/usr/bin/env python3
"""lt_compare.py SPLIT_RESULTS_DIR BASELINE_RESULTS_DIR [out.json]: compare two run-webkit-tests result directories.

Reads <dir>/full_results.json (JSONP "ADD_RESULTS(...);"), flattens the test tree, and keeps tests whose result was
unexpected (is_unexpected). Prints totals, unexpected results only in split / only in baseline / in both, grouped by
directory and by actual result.
"""
import collections
import json
import os
import re
import sys


def load(results_dir):
    text = open(os.path.join(results_dir, "full_results.json")).read()
    text = re.sub(r"^\s*ADD_RESULTS\(", "", text)
    text = re.sub(r"\);?\s*$", "", text)
    data = json.loads(text)
    tests = {}

    def walk(node, path):
        if isinstance(node, dict) and "actual" in node and "expected" in node:
            tests["/".join(path)] = node
            return
        for key, child in (node or {}).items():
            walk(child, path + [key])

    walk(data.get("tests", {}), [])
    # Unexpected results carry "report": REGRESSION (failed every time), FLAKY (failed, then passed on retry) or MISSING.
    unexpected = {name: f'{r.get("report")}: {r["actual"]}' for name, r in tests.items()
                  if r.get("report") in ("REGRESSION", "MISSING")}
    return tests, unexpected, data


def group(name):
    parts = name.split("/")
    return "/".join(parts[:3] if parts[0] == "http" else parts[:2])


split_tests, split_bad, split_data = load(sys.argv[1])
base_tests, base_bad, base_data = load(sys.argv[2])
out = sys.argv[3] if len(sys.argv) > 3 else None
for label, tests, bad, data in (("split", split_tests, split_bad, split_data), ("baseline", base_tests, base_bad, base_data)):
    print(f"{label}: {len(tests)} tests in results, {len(bad)} unexpected; num_regressions={data.get('num_regressions')} "
          f"num_flaky={data.get('num_flaky')}")
# full_results.json only lists tests with a non-PASS result or stderr: an absent test passed as expected.
only_split = sorted(t for t in split_bad if t not in base_bad)
only_base = sorted(t for t in base_bad if t not in split_bad)
both = sorted(t for t in split_bad if t in base_bad)
not_in_base = sorted(t for t in split_bad if t not in base_tests)
print(f"unexpected only in split: {len(only_split)}; only in baseline: {len(only_base)}; both: {len(both)}; "
      f"split-unexpected tests missing from baseline results: {len(not_in_base)}")
for label, names, bad in (("only in split", only_split, split_bad), ("only in baseline", only_base, base_bad)):
    print(f"\n{label}, by directory (actual result):")
    by_dir = collections.defaultdict(collections.Counter)
    for name in names:
        by_dir[group(name)][bad[name]] += 1
    for directory, counts in sorted(by_dir.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"  {sum(counts.values()):4} {directory}  {dict(counts)}")
if out:
    json.dump({"only_split": {t: split_bad[t] for t in only_split}, "only_baseline": {t: base_bad[t] for t in only_base},
               "both": both, "split_not_in_baseline": not_in_base}, open(out, "w"), indent=1)
