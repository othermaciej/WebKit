#!/usr/bin/env python3
"""classify_crashes.py RUN_PREFIX: attribute crash reports to TestWebKitAPI tests of one run-api-tests run.

Inputs (in ~/Work/split-notes/logs/api): RUN_PREFIX.start (local start time), RUN_PREFIX-ps.txt (samples of
"pid command" lines of TestWebKitAPI --filter processes), RUN_PREFIX.json (run-api-tests results).
Crash reports from ~/Library/Logs/DiagnosticReports captured after the start time are mapped to a test through their
pid (TestWebKitAPI itself) or responsiblePid (its XPC services). Prints per-test crash signatures and a summary of
non-passing tests by signature.
"""
import collections
import glob
import json
import os
import re
import sys
import time

prefix = sys.argv[1]
d = os.path.expanduser("~/Work/split-notes/logs/api")
start = time.mktime(time.strptime(open(f"{d}/{prefix}.start").read().strip(), "%Y-%m-%d %H:%M:%S"))

pid_test = {}
for line in open(f"{d}/{prefix}-ps.txt", errors="replace"):
    m = re.match(r"\s*(\d+)\s+\S*TestWebKitAPI --filter (\S+)", line)
    if m:
        pid_test[m.group(1)] = "TestWebKitAPI." + m.group(2)

results = json.load(open(f"{d}/{prefix}.json"))
status = {}
for key, label in (("Failed", "Failed"), ("Crashed", "Crashed"), ("Timedout", "Timeout")):
    for x in results.get(key, []):
        status[x["name"] if isinstance(x, dict) else x] = label


def frame_name(images, frame):
    idx = frame.get("imageIndex")
    image = images[idx].get("name", "?") if idx is not None and idx < len(images) else "?"
    symbol = frame.get("symbol") or hex(frame.get("imageOffset", 0))
    return f"{image}`{symbol}"


test_crashes = collections.defaultdict(list)
for path in glob.glob(os.path.expanduser("~/Library/Logs/DiagnosticReports/*.ips")) + glob.glob(os.path.expanduser("~/Library/Logs/DiagnosticReports/Retired/*.ips")):
    if os.path.getmtime(path) < start:
        continue
    try:
        body = json.loads(open(path).read().split("\n", 1)[1])
    except Exception:
        continue
    pid, rpid = str(body.get("pid", "")), str(body.get("responsiblePid", ""))
    test = pid_test.get(pid) or pid_test.get(rpid)
    if not test:
        continue
    proc = os.path.basename(body.get("procPath", "?"))
    exc = body.get("exception", {})
    images = body.get("usedImages", [])
    frames = []
    for th in body.get("threads", []):
        if th.get("triggered"):
            frames = [frame_name(images, f) for f in th.get("frames", [])]
    # Skip assertion/crash plumbing frames to find the interesting one.
    interesting = [f for f in frames if not re.search(r"WTFCrash|CRASH_WITH_INFO|abort|__pthread_kill|pthread_kill|__assert|objc_exception|_objc_terminate|std::__terminate|libc\+\+abi|WTFReportBacktrace|raise", f)]
    sig = f"{proc} {exc.get('type', '?')} {exc.get('subtype', '')[:40]} @ {' <- '.join(x[:110] for x in interesting[:2])}"
    test_crashes[test].append(sig)

by_sig = collections.defaultdict(list)
for test, label in sorted(status.items()):
    sigs = sorted(set(test_crashes.get(test, [])))
    key = sigs[0] if sigs else f"<no crash report; {label}>"
    by_sig[key].append(test)

print(f"tests run: non-passing {len(status)}; tests with crash reports {len([t for t in status if t in test_crashes])}")
for key, tests in sorted(by_sig.items(), key=lambda kv: -len(kv[1])):
    suites = collections.Counter(t.split(".", 1)[1].split(".")[0].split("/")[0] for t in tests)
    print(f"{len(tests):4}  {key}\n      {dict(suites.most_common(5))}")
json.dump({t: sorted(set(test_crashes.get(t, []))) for t in status}, open(f"{d}/{prefix}-crashes.json", "w"), indent=1)
