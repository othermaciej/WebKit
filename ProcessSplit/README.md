# Process split prototype

A prototype that splits WebKit, WebCore and JavaScriptCore into one framework binary per process that runs the code
(UI, WebContent, Network, GPU, plus shared binaries), on the Mac CMake build. It builds and passes tests on par with the
unsplit build, but it is **not landable as-is**; see [docs/LANDING-BLOCKERS-SHORT.md](docs/LANDING-BLOCKERS-SHORT.md)
(the detailed version is [docs/LANDING-BLOCKERS.md](docs/LANDING-BLOCKERS.md)).

## Start here
- **[docs/SPLIT-SUMMARY.md](docs/SPLIT-SUMMARY.md):** what each framework was split into, what each process loads, test
  results and findings.
- **[viz/split-breakdown.html](viz/split-breakdown.html):** interactive breakdown with every file: processes → loaded
  binaries → directories → files, and frameworks → split binaries → files, with file counts, lines of code and
  percentages of the Mac build. Download it and open it in a browser (it is self-contained).
- **[viz/split-data.json](viz/split-data.json):** the data behind the visualization, one file, binary, process or
  framework per line (format described in [tools/split_viz_data.py](tools/split_viz_data.py)).
- **[docs/HANDOFF.md](docs/HANDOFF.md):** the working log and design decisions; §0 is the current state, §7 the
  JavaScriptCore split.

## Building the split
Mac CMake only:

    cmake -DPORT=Cocoa -DENABLE_PROCESS_SPLIT=ON -DENABLE_UNIFIED_BUILDS=OFF -DUSE_PCH_CODEGEN=OFF ...

The build pieces are in `Source/cmake/WebKitProcessSplit.cmake`, `Source/WebKit/ProcessSplit.cmake`,
`Source/JavaScriptCore/ProcessSplit.cmake`, the `ENABLE_PROCESS_SPLIT` sections of the WebCore, PAL, WebKitLegacy and
Tools CMake files, and the file → binary assignment in `Source/cmake/ProcessSplit/` (generated `*.tsv` plus the
hand-maintained `overrides.tsv`).

## What's here
- **docs/**
  - `SPLIT-SUMMARY.md` and `SPLIT-SUMMARY-slack.txt`: results summary.
  - `LANDING-BLOCKERS.md` and `LANDING-BLOCKERS-SHORT.md`: what blocks landing.
  - `HANDOFF.md`: working log and decisions.
  - `IMPL-BRIEF.md`: the implementation contract.
  - `impl-*.md`: implementation notes per area.
  - `cmake-mechanics.md`: the initial study of the CMake build.
- **tools/**
  - The analysis pipeline:
    - `symgraph.py`: symbol extraction from a non-unified build.
    - `run_atoms.py` + `atomgraph.cpp`: atom-level reachability; `split_rules.py` holds the roots and cut edges.
    - `gen_split_lists.py`: writes `Source/cmake/ProcessSplit/*.tsv`.
  - Visualization:
    - `split_viz_data.py`: build → `viz/split-data.json`.
    - `split_viz_render.py` + `split_viz_template.html`: data → `viz/split-breakdown.html`.
  - Checks and test helpers: `check_layering.sh`, `api_compare_json.py`, `lt_compare.py`, `classify_crashes.py`,
    `system_webkit_holes.py`.
- **data/:** the analysis inputs (message receivers, API header classification, entry specs) and its
  outputs: `atoms-out/assignment.tsv` (every file's assignment and why), `atoms-out/dead-files.tsv` (files no process
  reaches).
- **scratch/:** the inspector-test investigation (`inspector/`) and a WKWebView snapshot tool used to check the
  visualization (`viz/snapshot.swift`).

Not in this public version: the study of Safari's imports, the process-roots study (which names Apple-internal sources),
Apple-internal file names in the data, and the Claude Code session transcripts. They are shared separately inside Apple.

## Regenerating
The tools were run from a work directory (`~/Work/split-notes`), with the source in `~/Work/src/split` and builds in
`~/Work/build-split` (split) and `~/Work/build-split-analysis` (non-unified, unsplit; the analysis input). Paths can be
overridden: `SPLIT_NOTES` (work directory containing `data/`), `SPLIT_SRC`, `SPLIT_INTERNAL`, `SPLIT_ANALYSIS_BUILD`.
The large intermediate files (the 90 MB symbol graph, reachability outputs, test logs) are not checked in.

    tools/symgraph.py <analysis build> $SPLIT_NOTES/data/symgraph.json.gz   # ~10 min
    tools/run_atoms.py && tools/gen_split_lists.py                         # seconds; rewrites Source/cmake/ProcessSplit
    tools/split_viz_data.py --build <split build> --out viz/split-data.json
    tools/split_viz_render.py --data viz/split-data.json --out viz/split-breakdown.html
