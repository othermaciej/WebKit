#!/usr/bin/env python3
"""split_viz_data.py: regenerate the process-split breakdown data (JSON) from the build and the source tree.

Usage: split_viz_data.py [--build ~/Work/build-split] [--src ~/Work/src/split/OpenSource]
                         [--internal ~/Work/src/split/Internal] [--out ~/Work/split-notes/viz/split-data.json]
                         [--redact-internal]

Rerun it after rebuilding; then split_viz_render.py turns the data into the HTML page. Everything comes from the
built products:
  * Files per binary: the debug map (N_OSO stabs, `nm -pa`) of every Debug binary lists each object file linked into
    it, including static-archive members (libPAL.a, libdav1d.a). Objects map to sources through
    compile_commands.json, or the CMake object path convention (Swift objects). Generated sources (DerivedSources)
    are included like any other compiled file; headers, hand-written or generated, are not counted.
  * Binaries per process: the transitive closure of each process's executable over load commands (`otool -L`:
    regular, weak and re-exported dylibs) restricted to the build's own products, plus the dylibs WebKit loads with
    dlopen (DLOPENED below).
  * Files that the split leaves out of the build: the "dead" lines of Source/cmake/ProcessSplit/*.tsv.
  * Lines of code: non-blank lines that aren't only comments.
"total" is every source file the regular Mac build compiles into WebKit's products (frameworks, dylibs, XPC
services, daemons; not test tools): the files in the split build's product binaries plus the files the split leaves
out.

Data format (JSON):
  files:      [{"path": display path, "source": SRC/..., INTERNAL/... or BUILD/..., "family": source family,
                "lines": n, "generated": bool}]   (a file's id is its index)
  binaries:   {name: {"kind": framework|dylib|xpc|daemon, "split": made by the split, "path": in the build dir,
                      "links": [binaries it loads], "files": [file ids]}}
  processes:  [{"name", "description", "stub": executable binary or null, "binaries": [load closure], "dlopened"}]
  frameworks: [{"name", "families", "parts": [{"binary", "kind", "files": [file ids]}]}]  (kind "dead" = not built)
  total:      {"files", "lines", "notBuiltFiles"}
"""
import argparse
import collections
import concurrent.futures
import datetime
import json
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~")

# Frameworks whose code the split divides, and the source families each one's binaries hold.
SPLIT_FRAMEWORKS = [
    ("WebKit", {"WebKit"}),
    ("WebCore", {"WebCore", "PAL"}),
    ("JavaScriptCore", {"JavaScriptCore"}),
]
# Test-only products: not counted as part of WebKit's products.
TEST_PRODUCTS = re.compile(r"^(libgtest|libmbmalloc|libWebCoreTestSupport|_?Testing.*)$")
# Dylibs that a process loads with dlopen (soft linking), so they aren't in its load-command closure.
DLOPENED = {
    "UI": ["libWebKitSwift.dylib"],
    "WebContent": ["libWebKitSwift.dylib"],
    "GPU": ["libWebKitSwift.dylib"],
}
PROCESS_DESCRIPTIONS = {
    "UI": "The app's process: everything WebKit.framework loads (no stub of its own; the app links WebKit).",
    "WebContent": "com.apple.WebKit.WebContent XPC service",
    "Network": "com.apple.WebKit.Networking XPC service",
    "GPU": "com.apple.WebKit.GPU XPC service",
    "adattributiond": "Private Click Measurement daemon",
    "webpushd": "Web Push daemon",
}


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace").stdout


class Build:
    def __init__(self, build, src, internal):
        self.build = os.path.realpath(build)
        self.src = os.path.realpath(src)
        self.internal = os.path.realpath(internal)
        cc = json.load(open(os.path.join(self.build, "compile_commands.json")))
        self.obj_to_src = {}
        self.by_target_base = collections.defaultdict(list)
        for e in cc:
            out = e.get("output")
            if not out:
                continue
            out = os.path.normpath(os.path.join(e.get("directory", self.build), out))
            src_path = os.path.normpath(os.path.join(e.get("directory", self.build), e["file"]))
            self.obj_to_src[out] = src_path
            m = re.search(r"/CMakeFiles/([^/]+)\.dir/", out)
            if m:
                self.by_target_base[(m.group(1), os.path.basename(out))].append(src_path)

    def source_of(self, obj):
        """Source path of an object, or for 'archive.a(member.o)' the list of sources compiled to that member name; None
        for objects with no source of their own."""
        m = re.match(r"(.*/)?lib([^/]+)\.a\((.*)\)$", obj)
        if m:
            cands = self.by_target_base.get((m.group(2), m.group(3)), [])
            if not cands:  # archives built from several object targets (libdav1d.a: dav1d_generic, ...)
                cands = sorted({s for (t, b), v in self.by_target_base.items() if b == m.group(3) and t.startswith(m.group(2))
                                for s in v})
            # Several members with the same name (dav1d's cpu.c and arm/cpu.c): the archive holds all of them.
            return cands or None
        obj = os.path.normpath(obj)
        if obj in self.obj_to_src:
            return self.obj_to_src[obj]
        # CMake object path convention: <build>/<dir>/CMakeFiles/<target>.dir/<source relative to <dir>, ".." as "__">.o
        m = re.match(re.escape(self.build) + r"/(.*?)/?CMakeFiles/[^/]+\.dir/(.*)\.o$", obj)
        if not m:
            return None
        rel = "/".join(".." if p == "__" else p for p in m.group(2).split("/"))
        for root in (self.src, self.internal):
            cand = os.path.normpath(os.path.join(root, m.group(1), rel))
            if os.path.exists(cand):
                return cand
        cand = os.path.normpath(os.path.join(self.build, m.group(1), rel))
        return cand if os.path.exists(cand) else None

    def display(self, path):
        """(display path, family). Display paths start with the family-level directory."""
        p = os.path.realpath(path)
        if p.startswith(self.src + "/"):
            rel = p[len(self.src) + 1:]
            if rel.startswith("Source/"):
                rel = rel[len("Source/"):]
            parts = rel.split("/")
            fam = parts[0]
            if "ThirdParty" in parts[1:-1]:
                # Third-party code vendored inside a framework's directory (WebCore/PAL/ThirdParty/dav1d).
                k = parts.index("ThirdParty", 1)
                return "/".join(parts[k + 1:]), parts[k + 1]
            if parts[0] == "WebCore" and len(parts) > 1 and parts[1] == "PAL":
                fam = "PAL"
                rel = "/".join(parts[1:])
            elif parts[0] == "ThirdParty" and len(parts) > 1:
                fam = parts[1]
                rel = "/".join(parts[1:])
            elif parts[0] == "WebGPU":
                fam = "WebGPU"
            return rel, fam
        if p.startswith(self.internal + "/"):
            rel = p[len(self.internal) + 1:]
            return "Internal/" + rel, "WebKitAdditions"
        if p.startswith(self.build + "/"):
            rel = p[len(self.build) + 1:]
            parts = rel.split("/")
            if len(parts) > 2 and parts[1] == "DerivedSources":
                fam = parts[0]
                if fam == "WebCore" and "PAL" in parts[2:3]:
                    fam = "PAL"
                return f"{parts[0]}/DerivedSources/" + "/".join(parts[2:]), fam
            if parts[0] == "Source" and len(parts) > 1:
                return "/".join(parts[1:]) + "  (generated)", parts[1]
            return "build/" + rel, "build"
        return p, "other"


COMMENT_ONLY = re.compile(r"^\s*(//.*)?$")


def count_loc(path):
    """Non-blank lines that aren't only comments (C, C++, Objective-C, Swift; '#' comments for assembly/Python)."""
    try:
        with open(path, errors="replace") as f:
            text = f.read()
    except OSError:
        return 0
    n = 0
    in_block = False
    for line in text.split("\n"):
        s = line.strip()
        if in_block:
            end = s.find("*/")
            if end < 0:
                continue
            s = s[end + 2:].strip()
            in_block = False
        while s.startswith("/*"):
            end = s.find("*/", 2)
            if end < 0:
                in_block = True
                s = ""
                break
            s = s[end + 2:].strip()
        if not s or s.startswith("//"):
            continue
        n += 1
    return n


def macho_type(path):
    try:
        with open(path, "rb") as f:
            magic = f.read(4)
    except OSError:
        return False
    return magic in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")


def find_products(build):
    """name -> (path, kind) for the build's Mach-O products."""
    prods = {}
    for entry in sorted(os.listdir(build)):
        p = os.path.join(build, entry)
        if entry.endswith(".framework"):
            name = entry[:-len(".framework")]
            binp = os.path.join(p, "Versions", "A", name)
            if macho_type(binp):
                prods[name] = (binp, "framework")
            fdir = os.path.join(p, "Versions", "A", "Frameworks")
            if os.path.isdir(fdir):
                for sub in sorted(os.listdir(fdir)):
                    sp = os.path.join(fdir, sub)
                    if sub.endswith(".dylib") and macho_type(sp) and not os.path.islink(sp):
                        prods.setdefault(sub, (sp, "dylib"))
            xdir = os.path.join(p, "Versions", "A", "XPCServices")
            if os.path.isdir(xdir):
                for xpc in sorted(os.listdir(xdir)):
                    mdir = os.path.join(xdir, xpc, "Contents", "MacOS")
                    for exe in sorted(os.listdir(mdir)) if os.path.isdir(mdir) else []:
                        if macho_type(os.path.join(mdir, exe)):
                            prods[xpc[:-len(".xpc")]] = (os.path.join(mdir, exe), "xpc")
        elif entry.endswith(".dylib") and macho_type(p) and not os.path.islink(p):
            prods[entry] = (p, "dylib")
    for daemon in ("adattributiond", "webpushd", "webpushtool"):
        p = os.path.join(build, daemon)
        if macho_type(p):
            prods[daemon] = (p, "daemon")
    return {n: v for n, v in prods.items() if not TEST_PRODUCTS.match(n.replace(".dylib", ""))}


def load_deps(path):
    """Install names of the dylibs a binary loads (regular, weak, re-exported), minus its own id."""
    out = run(["otool", "-L", path]).splitlines()[1:]
    own = run(["otool", "-D", path]).splitlines()[1:]
    own = own[0].strip() if own else None
    deps = []
    for line in out:
        line = line.strip()
        if not line:
            continue
        name = line.split(" (")[0]
        if name != own:
            deps.append(name)
    return deps


def product_for_install_name(name, prods):
    m = re.search(r"/([^/]+)\.framework/(Versions/[^/]+/)?\1$", name)
    if m and m.group(1) in prods:
        return m.group(1)
    base = os.path.basename(name)
    return base if base in prods else None


def oso_objects(path):
    objs = []
    for line in run(["nm", "-pa", path]).splitlines():
        if " OSO " in line:
            objs.append(line.split(" OSO ", 1)[1].strip())
    return objs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default=f"{HOME}/Work/build-split")
    ap.add_argument("--src", default=f"{HOME}/Work/src/split/OpenSource")
    ap.add_argument("--internal", default=f"{HOME}/Work/src/split/Internal")
    ap.add_argument("--out", default=f"{HOME}/Work/split-notes/viz/split-data.json")
    ap.add_argument("--redact-internal", action="store_true",
                    help="replace the names of sources from the Apple-internal repository with placeholders (counts and "
                         "lines are kept), for publishing")
    args = ap.parse_args()

    B = Build(args.build, args.src, args.internal)
    prods = find_products(B.build)
    print(f"{len(prods)} products", file=sys.stderr)

    # Files per binary.
    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
        objs = dict(zip(prods, ex.map(lambda n: oso_objects(prods[n][0]), prods)))
        deps = dict(zip(prods, ex.map(lambda n: load_deps(prods[n][0]), prods)))
    files = {}           # source path -> id
    file_rows = []       # [display path, family, loc, generated]
    unmapped = collections.Counter()

    def file_id(src_path):
        if src_path in files:
            return files[src_path]
        disp, fam = B.display(src_path)
        generated = src_path.startswith(B.build + "/")
        files[src_path] = len(file_rows)
        file_rows.append([disp, fam, 0, 1 if generated else 0, src_path])
        return files[src_path]

    binaries = {}
    for name, (path, kind) in sorted(prods.items()):
        ids = set()
        for o in objs[name]:
            if re.search(r"(_pch_obj\.(cpp|mm)|cmake_pch[^/]*|weak-imports|SwiftRebuildTrigger|SwiftCompileAfter[A-Za-z]*|"
                         r"FlagsChanged)\.(swift\.)?o$|/ProcessSplit/[^/]+/weak-imports\.o$", o):
                continue  # build artifacts with no source of their own
            s = B.source_of(o)
            if s is None:
                unmapped[name] += 1
                continue
            for one in (s if isinstance(s, list) else [s]):
                ids.add(file_id(one))
        split_made = re.match(r"^(WebKit|WebCore|JavaScriptCore)(_(Shared|UI|WebContent|Network|GPU|Legacy|InjectedBundle|Tests))?$", name)
        binaries[name] = {"kind": kind, "split": bool(split_made), "path": os.path.relpath(path, B.build),
                          "links": sorted({d for d in (product_for_install_name(x, prods) for x in deps[name]) if d}),
                          "files": sorted(ids)}
    if unmapped:
        print("objects without a source:", dict(unmapped), file=sys.stderr)

    # Files the split leaves out of the build.
    dead = collections.defaultdict(list)
    for fw in ("WebCore", "WebKit", "JavaScriptCore"):
        tsv = os.path.join(B.src, "Source/cmake/ProcessSplit", f"{fw}.tsv")
        if not os.path.exists(tsv):
            continue
        for line in open(tsv):
            if line.startswith("#") or "\t" not in line:
                continue
            key, binary = line.rstrip("\n").split("\t")[:2]
            if binary.strip() != "dead":
                continue
            tag, rest = key.split("/", 1)
            root = {"SRC": B.src, "INTERNAL": B.internal, "BUILD": B.build}[tag]
            p = os.path.join(root, rest)
            if os.path.exists(p):
                dead[fw].append(file_id(p))

    # Lines of code.
    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
        for row, loc in zip(file_rows, ex.map(lambda r: count_loc(r[4]), file_rows)):
            row[2] = loc
    def key(path):
        for root, tag in ((B.src, "SRC"), (B.internal, "INTERNAL"), (B.build, "BUILD")):
            if path.startswith(root + "/"):
                return tag + path[len(root):]
        return path
    file_objs = [{"path": r[0], "source": key(r[4]), "family": r[1], "lines": r[2], "generated": bool(r[3])}
                 for r in file_rows]
    if args.redact_internal:
        # Every file of a binary built from the Apple-internal repository (its sources and the ones generated for it).
        internal = {i for b in binaries.values() if any(file_objs[i]["source"].startswith("INTERNAL/") for i in b["files"])
                    for i in b["files"]}
        for k, i in enumerate(sorted(internal), 1):
            file_objs[i].update(path=f"Internal/(redacted)/source-{k}", source="INTERNAL/(redacted)", family="Internal")

    # Processes: executable + load closure (+ dlopened dylibs).
    def closure(roots):
        seen, order, stack = set(), [], list(roots)
        while stack:
            n = stack.pop(0)
            if n in seen or n not in binaries:
                continue
            seen.add(n)
            order.append(n)
            stack.extend(binaries[n]["links"])
        return order

    procs = []
    proc_roots = [("UI", None, ["WebKit"]), ("WebContent", "com.apple.WebKit.WebContent", []),
                  ("Network", "com.apple.WebKit.Networking", []), ("GPU", "com.apple.WebKit.GPU", []),
                  ("adattributiond", "adattributiond", []), ("webpushd", "webpushd", [])]
    for pname, stub, extra in proc_roots:
        if stub and stub not in binaries:
            continue
        roots = ([stub] if stub else []) + extra
        loaded = closure(roots)
        dl = [d for d in DLOPENED.get(pname, []) if d in binaries and d not in loaded]
        for d in dl:
            loaded += [x for x in closure([d]) if x not in loaded]
        procs.append({"name": pname, "description": PROCESS_DESCRIPTIONS.get(pname, ""), "stub": stub,
                      "binaries": loaded, "dlopened": dl})

    # Split frameworks: which binaries hold their files.
    frameworks = []
    for fw, fams in SPLIT_FRAMEWORKS:
        parts = []
        for name, b in sorted(binaries.items()):
            ids = [i for i in b["files"] if file_objs[i]["family"] in fams]
            if ids:
                parts.append({"binary": name, "kind": b["kind"], "files": ids})
        if dead.get(fw):
            parts.append({"binary": "Not built", "kind": "dead", "files": sorted(set(dead[fw]))})
        frameworks.append({"name": fw, "families": sorted(fams), "parts": parts})

    product_files = set(i for b in binaries.values() for i in b["files"])
    all_dead = set(i for v in dead.values() for i in v)
    total_ids = product_files | all_dead
    data = {
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "build": B.build,
        "total": {"files": len(total_ids), "lines": sum(file_objs[i]["lines"] for i in total_ids),
                  "notBuiltFiles": len(all_dead - product_files)},
        "processes": procs,
        "frameworks": frameworks,
        "binaries": binaries,
        "files": file_objs,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        # One entry (file, binary, process, framework) per line: diffable, and readable without tools.
        one = lambda v: json.dumps(v, separators=(", ", ": "))
        f.write("{\n")
        for i, (k, v) in enumerate(data.items()):
            end = ",\n" if i < len(data) - 1 else "\n"
            if isinstance(v, list):
                f.write(f' "{k}": [\n' + ",\n".join("  " + one(x) for x in v) + "\n ]" + end)
            elif k == "binaries":
                f.write(f' "{k}": {{\n' + ",\n".join(f"  {one(n)}: {one(x)}" for n, x in v.items()) + "\n }" + end)
            else:
                f.write(f" {one(k)}: {one(v)}" + end)
        f.write("}\n")
    print(f"wrote {args.out}: {len(file_objs)} files, {len(binaries)} binaries, {len(procs)} processes", file=sys.stderr)


if __name__ == "__main__":
    main()
