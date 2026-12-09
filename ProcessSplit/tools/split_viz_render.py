#!/usr/bin/env python3
"""split_viz_render.py: render the process-split breakdown page from the data file.

Usage: split_viz_render.py [--data ~/Work/split-notes/viz/split-data.json] [--out ~/Work/split-notes/viz/split-breakdown.html]

The data file comes from split_viz_data.py (rerun that after rebuilding). The page is split_viz_template.html with the
data embedded, so it is a single self-contained file.
"""
import argparse
import json
import os
import sys

HOME = os.path.expanduser("~")

# The GPU process breakdown near the top of the page: cumulative steps, each a set of the binaries the GPU process
# loads. "GPU-only" binaries are the ones no other process loads (computed from the data).
GPU_STEPS = [
    ("ANGLE and WebGPU", "libANGLE-shared.dylib and WebGPU.framework (with WGSL)",
     lambda gpu, only: {"libANGLE-shared.dylib", "WebGPU"}),
    ("ANGLE, WebGPU and GPU process exclusive code", "adds the GPU process's own binaries: {only}",
     lambda gpu, only: {"libANGLE-shared.dylib", "WebGPU"} | only),
    ("All GPU process code except libwebrtc", "adds the shared binaries (WebCore, WebKit_Shared, JavaScriptCore_Shared, ...)",
     lambda gpu, only: set(gpu) - {"libwebrtc.dylib"}),
    ("All GPU process code", "adds libwebrtc.dylib",
     lambda gpu, only: set(gpu)),
]
# Other subsets of the GPU process, shown separately (they don't extend the cumulative steps).
GPU_SUBSETS = [
    ("All GPU process code except ANGLE and libwebrtc", "everything the GPU process loads except libANGLE-shared.dylib and libwebrtc.dylib",
     lambda gpu, only: set(gpu) - {"libANGLE-shared.dylib", "libwebrtc.dylib"}),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=f"{HOME}/Work/split-notes/viz/split-data.json")
    ap.add_argument("--out", default=f"{HOME}/Work/split-notes/viz/split-breakdown.html")
    args = ap.parse_args()
    data = json.load(open(args.data))
    files = data["files"]
    binaries = data["binaries"]
    total_lines = data["total"]["lines"]

    procs = {p["name"]: p for p in data["processes"]}
    loaded_by = {}
    for p in data["processes"]:
        for b in p["binaries"]:
            loaded_by.setdefault(b, set()).add(p["name"])
    gpu = procs["GPU"]["binaries"]
    # GPU process exclusive code: the stub and the binaries the split made for the GPU process (WebKit_GPU, WebCore_GPU).
    # (The UI process also loads WebCore_GPU, but only through the WebKitLegacy re-export, the accepted hole.)
    only = {b for b in gpu if b == procs["GPU"]["stub"] or (binaries[b]["split"] and b.endswith("_GPU"))}
    steps = []
    for cumulative, (label, desc, pick) in [(True, x) for x in GPU_STEPS] + [(False, x) for x in GPU_SUBSETS]:
        bins = [b for b in gpu if b in pick(gpu, only)]
        ids = {i for b in bins for i in binaries[b]["files"]}
        lines = sum(files[i]["lines"] for i in ids)
        steps.append({"label": label, "cumulative": cumulative, "description": desc.format(only=", ".join(sorted(only))), "binaries": bins,
                      "files": len(ids), "lines": lines, "pctLines": 100 * lines / total_lines})
        print(f"{label}: {lines} lines, {steps[-1]['pctLines']:.1f}% ({', '.join(bins)})", file=sys.stderr)

    page = {
        "generated": data["generated"],
        "build": data["build"],
        "total": data["total"],
        "files": [[f["path"], f["family"], f["lines"], 1 if f["generated"] else 0] for f in files],
        "binaries": {n: {"kind": b["kind"], "split": b["split"], "files": b["files"],
                         "loadedBy": sorted(loaded_by.get(n, ()))} for n, b in binaries.items()},
        "processes": data["processes"],
        "frameworks": data["frameworks"],
        "gpuSteps": steps,
        "dataFile": os.path.relpath(os.path.abspath(args.data), os.path.dirname(os.path.abspath(args.out))),
    }
    template = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "split_viz_template.html")).read()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        f.write(template.replace("/*__DATA__*/null", json.dumps(page, separators=(",", ":"))))
    print(f"wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
