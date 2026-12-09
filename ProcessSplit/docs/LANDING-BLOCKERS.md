# Process split: what makes it unlandable as-is

State as of 2026-12-09 (Mac CMake Debug prototype, `~/Work/src/split`, uncommitted). Each item says what the problem
is, why it blocks landing, and what fixing it would take. Numbers come from `~/Work/build-split`; see
`SPLIT-SUMMARY.md` and `viz/split-breakdown.html`.

## Runtime cost

**Process launch time regression.**
- Each split process spends about 0.6 s more in dyld than the baseline.
- Example: a warm load of WebContent's frameworks takes ~700 ms vs ~120 ms.
- As a result, tests run 2-2.5x slower; the full API run takes 2h18m vs 1h02m.
- The likely cause is binding thousands of flat-namespace weak imports, plus more images per process.
- Unknown: how much of this the dyld shared cache would recover in an installed build.
- Fix: far fewer cut edges, so that shared code stops referencing process code. Then measure an installed,
  shared-cache build.

**No performance validation.**
- No page-load, memory or binary-size measurements yet; only test run times.
- Missing: PGO profiles and order files for the 12 new binaries.
- `-fvisibility=default` everywhere (see below) gives up optimizations that hidden visibility allows.
- Fix: benchmark Release builds before and after.

## Linking model

**Lots of weak linking.**
- Weak imports per binary: WebKit_Shared 6,303, WebCore 2,653, WebKit_InjectedBundle 225, JavaScriptCore_Shared 66,
  plus a few dozen elsewhere.
- How it works: shared code that statically reaches another process's code on paths that "never run" there gets a weak
  flat-namespace import. The import is NULL in the processes that don't load that code.
- No safety net: correctness rests entirely on the static analysis being right. A wrong guess is a NULL call at
  runtime (on arm64e a pointer-authentication crash in a dyld stub), not a build error. Several such bugs were only
  found by tests.
- Flat-namespace binding picks whichever loaded image exports the symbol first.
- `-weak_reference_mismatches,weak` makes every reference to those symbols weak.
- Fix: turn each cut edge into a real layering fix (move code, virtual interfaces, per-process tables) so the
  binaries link normally. The cut edges are listed in `tools/split_rules.py` (C2-C16, C11, J1-J3).

**All symbols exported.**
- In split mode, WebCore, WebKit, JavaScriptCore, WTF and bmalloc compile with `-fvisibility=default`, and libpas is
  exported (`PAS_BMALLOC_HIDDEN=0`).
- Internals then cross the new image boundaries without export annotations.
- Cost: huge export tables, internal symbols effectively become ABI, larger binaries and weaker optimization.
- Fix: annotate what really crosses a boundary (fewer crossings first), and return to hidden visibility.

**Function-local statics are duplicated per image.**
- Statics inside inline header functions (`-fvisibility-inlines-hidden`) get one copy per binary that uses them.
- One stateful case (privacy-list singletons) was found and fixed. The audit (`data/duplicated-statics.tsv`) only
  covered function-local statics.
- Any other singleton like it silently splits into two.
- Fix: a complete audit, plus a build-time check.

**Behavior that static analysis can't see is pinned by hand.**
- Soft links, ObjC categories, Swift calls, `dlsym` lookups and bundle-class lookups don't show up as symbol
  references.
- These are covered by hand-maintained pins (`Source/cmake/ProcessSplit/overrides.tsv`) and by rules in the analysis.
- Misses fail silently, as wrong behavior rather than crashes. Examples found so far: WritingTools, data-detector
  highlights, drag and drop, service worker routes.
- Fix: model these dependencies in source (explicit registration) instead of relying on the analysis.

**ObjC classes from another process's binary are Nil.**
- 62 of the 81 API wrapper classes live in WebKit (UI).
- In other processes, `API::Object::newObject` now falls back to the generic WKObject wrapper. That's a behavior
  change, made to avoid a crash.
- Fix: per-process wrapper tables.

## Clients and the OS

**Injected-bundle clients must link a different framework.**
- Bundle SPI (WKBundle*, WKWebProcessPlugIn*, WKDOM*) moved to `WebKit_InjectedBundle`, nested in WebKit.framework.
- WebKit re-exports it, so old clients still link and run. But a bundle that links WebKit.framework loads WebKit (UI),
  and through it WebKitLegacy and every WebCore binary, into the WebContent process.
- The in-tree bundles (WebKitTestRunner, TestWebKitAPI) now link `WebKit_InjectedBundle` directly.
- A bundle that links other frameworks which link WebKit would have the same problem.
- Fix: clients relink against the new framework (an SPI migration), or a link-time redirect.

**System frameworks that link WebKit pull the wrong code into a process.**
- DataDetectors, AVKit, Reveal, Lookup and UIKitMacHelper link WebKit.framework, and WebKit loads them in WebContent.
  DataDetectors is also reachable in Network (`logs/system-webkit-holes.txt`).
- In a development build they loaded the OS's WebKit from the shared cache next to the build's WebCore. That produced
  118k dyld errors and broke tests.
- The temporary fix has two parts:
  - In relocated (local) builds only, the WebContent, GPU and Network sandbox profiles may map the build's
    WebKit-family binaries after launch.
  - A load monitor logs `PROCESS SPLIT VIOLATION`.
- In an installed split, those frameworks would load WebKit (UI), WebKitLegacy and every WebCore binary into
  WebContent, defeating the split there.
- Fix: those frameworks stop linking WebKit.framework (link a small shared framework, or stop importing WebKit
  symbols), or WebKit stops loading them in non-UI processes. Then remove the sandbox exception.

**WebKitLegacy keeps the UI process unsplit.**
- WebKit re-exports WebKitLegacy (kept by decision). WebKitLegacy links every WebCore binary.
- So the UI process loads 90% of the build's code, including WebContent's DOM and rendering.
- Fix: stop re-exporting WebKitLegacy, or split it.

**Linking restrictions on WebCore are dropped.**
- In split mode WebCore has no `-umbrella WebKit` / `-allowable_client` restriction, so any client can link it and
  its new siblings directly.
- Fix: restore the umbrella and allowable-client lists for every new binary.

**Not shipping-ready packaging.**
- 12 new frameworks need install locations, B&I/Xcode projects, shared-cache inclusion, versioning and SDK/TBD
  decisions. `JavaScriptCore_Shared` is in PrivateFrameworks; `WebKit_InjectedBundle` is nested in WebKit.framework.
- `JavaScriptCore_Shared` holds WTF, which moves WTF out of the image that keys JSC's bytecode cache version
  (`computeJSCBytecodeCacheVersion` uses JavaScriptCore's image UUID). WTF changes no longer invalidate the cache.

## Build system

**Only Mac CMake.**
- No Xcode projects, so the new source files aren't in the `.xcodeproj` files either.
- No iOS family, visionOS, watchOS or tvOS, which have their own processes, WebKitLegacy story and bundle rules.
- No GTK/WPE.
- Fix: port the partition to Xcode and the other platforms, or make it platform-independent.

**The assignment is a generated snapshot, made with tools outside the tree.**
- The source lists come from an offline analysis of a non-unified build: symbol extraction (~10 min) plus atom-level
  reachability, using tools in `~/Work/split-notes/tools`.
- The output is checked in as `Source/cmake/ProcessSplit/*.tsv`.
- Any source change can invalidate it. New files silently default to the framework's home binary, and nothing checks
  that the assignment is still right.
- Fix: put the tools in the tree and run them in the build or on the bots, or replace the analysis with explicit
  per-file ownership plus a layering checker.

**Unified builds and PCH codegen are off.**
- Split mode requires `ENABLE_UNIFIED_BUILDS=OFF` and `USE_PCH_CODEGEN=OFF`, which makes builds much slower.
- Fix: per-binary unified bundling.

**Build hacks.**
- Link launchers rewrite link lines: one takes Swift objects off WebKit's link, another drops JavaScriptCore from
  WebCore's.
- A script extracts the IPC-testing code from a generated message receiver.
- Some WebKit Swift files link into two binaries, with Swift autolinking disabled.
- `JavaScriptCore_Shared` recognizes its engine references by a name regex.
- Every split binary's link waits for every split object.
- Fix: model these in CMake properly, or remove the need for them (layering fixes).

## Coverage and confidence

**Only Debug was analyzed and tested.**
- Release differs in inlining, in what survives dead-stripping, in assertions, and in the IPC-testing code (Debug
  only). Any of these can change which cut edges matter and which weak imports a path hits.
- Fix: analyze and test Release.

**Test coverage is partial.**
- Done:
  - one full API run, before the JSC split;
  - targeted API suites (803 tests) after it;
  - two layout-test passes covering 36 directories.
- Not done:
  - a full layout-test run;
  - Safari itself, real browsing, performance tests;
  - Lockdown Mode, Enhanced Security and Captive Portal WebContent variants.
- Fix: full test runs and Safari-based testing on a Release split build.

**Failures are hard to diagnose.**
- A NULL weak-import call shows up as a pointer-authentication crash in a dyld stub. Crash reports were often not
  written; diagnosing needed lldb attached to the service.
- Fix: fewer weak imports. Until then, a symbolicated NULL-stub diagnostic.

**Dead files are left out of the build.**
- 519 files no process reaches on macOS aren't compiled. 95 of them contain code
  (`data/atoms-out/dead-files.tsv`).
- Some may be needed through paths the analysis doesn't model, or in configurations it didn't see.
- Fix: review them, and delete or keep each one deliberately.

## Changes riding along that should land separately

- **A pre-existing WebKit bug fix:** `SWServer.cpp` `addFetchMetadataHeaders()` returns early instead of asserting
  for non-trustworthy URLs.
- **Source changes the split needed:** the `@package` → `@public` ivars; the `NS_ERROR_ENUM` typedef fix; the
  WebKitFrameworkBundle anchor; LinkPresentation loaded before its NSURL category is used; out-of-line privacy
  singletons; the `WKMain.mm` and `IPCTestingAPI.cpp` file splits; `JSC::initializeWithoutJavaScript()` and the GPU
  init path. Each needs review and landing on its own.
- **The sandbox exceptions and the load monitor** are development aids. They must not ship as they are.
