# Process-split prototype: handoff (updated 2026-12-09)

## 0. RESUME HERE

**Latest (2026-12-09): JavaScriptCore is split too (details: §7).** `JavaScriptCore_Shared` (WTF, bmalloc and 20 JSC
files: ArrayBuffer/DataView, Yarr, Options) loads everywhere. `JavaScriptCore` (the engine) re-exports it and is loaded
only by UI, WebContent and Network; GPU and the daemons don't load it (verified with otool closures,
`tools/check_layering.sh` and vmmap at runtime). Tests after the JSC split are on par with the baseline (§7).
- **Visualization:** `viz/split-breakdown.html`. Two steps, rerun after any rebuild (~10 s):
  `tools/split_viz_data.py` (build + source tree -> data file `viz/split-data.json`, one entry per line), then
  `tools/split_viz_render.py` (data file + `tools/split_viz_template.html` -> HTML, incl. the GPU breakdown steps).
  The data comes from the binaries' debug maps, so it reflects what was actually linked.
- **Summaries regenerated:** `SPLIT-SUMMARY.md` and `SPLIT-SUMMARY-slack.txt` (current counts plus findings).
- **What blocks landing:** `LANDING-BLOCKERS.md`.
- **Inspector layout failure (old open issue 1): not a split bug.** It is a pre-existing race that the split's slower
  launches expose (§7). A test-only fix is in `scratch/inspector/proposed.diff`, not applied.
- **Render the HTML without a browser:** `scratch/viz/snapshot <html> <png> [w h] [js]` (WKWebView snapshot).

**State (2026-12-08 evening, still valid):** the prototype builds, runs, and tests on par with the non-split baseline.
- **Builds:** both build dirs are **arm64e**, 0 failures, built from the same tree:
  `~/Work/build-split` (split) and `~/Work/build-split-analysis` (non-split baseline, also the analysis input).
- **API tests (full run, 13,198 tests):** split 13,093 / baseline 13,087 successful. The split-only failures left are
  MacTouchSupport flakiness (flaky on both builds) and timeouts that pass on retry. The IPC-testing gap and the
  ServiceWorker assertion found in that run are fixed since. Details: §6 item 1c.
- **Layout tests:** pass 1 (17 dirs most exposed to the split, 3,225 tests) and pass 2 (19 more dirs, 5,296 tests).
  Split and baseline are on par: pass 1 split 10 vs baseline 11 regressions, pass 2 identical. One open split-only
  bug, see "Open issues".
- **Performance:** split processes launch slower: about 0.6 s extra dyld time per process (warm load of WebContent's
  frameworks: ~700 ms vs ~120 ms), so tests take ~2-2.5x longer and the full API run takes 2h18m vs 1h02m.
- **Nothing is committed** (user rule). OpenSource worktree: 57 modified + 13 untracked paths at d0d07bebdbd4;
  Internal (75de935c4cd4) unchanged.
- **Summaries for the user:** `SPLIT-SUMMARY.md` and `SPLIT-SUMMARY-slack.txt` are **stale** (Dec 6 counts and
  results). The user asked to have them regenerated with current counts plus the findings below; not done yet.

**Where things are:**
- **Source:** `~/Work/src/split/OpenSource` (detached at d0d07bebdbd4) and `~/Work/src/split/Internal`. `git status`
  in OpenSource shows every edit; new files are untracked.
- **Notes:** `~/Work/split-notes/` (this file; `impl-*.md`, `cmake-mechanics.md`, `roots.md` (not in the public version), `safari-imports.md` (not in the public version),
  `IMPL-BRIEF.md`). Logs: `logs/api/`, `logs/lt/`, build logs in `logs/`. Scratch probes: `scratch/`.
  Backup of this file before the 2026-12-08 restructuring: `HANDOFF.md.bak-2026-12-08`.
- **Build:** `~/Work/split-notes/tools/cmake_build.sh ~/Work/src/split/OpenSource <build dir> Debug`. It only
  accepts the two build dirs above and configures arm64e for a fresh dir (flags for a fresh split dir:
  `-DENABLE_PROCESS_SPLIT=ON -DENABLE_UNIFIED_BUILDS=OFF -DUSE_PCH_CODEGEN=OFF`). After editing CMake files or
  `Source/cmake/ProcessSplit/overrides.tsv`, run `xcrun --sdk macosx.internal cmake .` in the build dir first.
  Run builds unsandboxed (signing needs the keychain) and with `tools/diskguard.sh <build dir> <log>`, which stops the
  build below 5 GiB free disk. Free disk was ~27 GiB; other sessions' build dirs share the volume.
- **Analysis pipeline** (`tools/`): `symgraph.py` (~10 min, re-extract after source changes) -> `run_atoms.py` ->
  `gen_split_lists.py`, which writes `Source/cmake/ProcessSplit/{WebCore,WebKit}.tsv`, `dead-symbols.txt` and
  `data/atoms-out/dead-files.tsv`. `overrides.tsv` is hand-maintained; **no `;` in its comments** (CMake splits
  on it). atomgraph queries: `--why=<Consumer>:<objidx>` (object level) and
  `--why-atom=<Consumer>:<objsubstr>:<regex>` (atom level, added 2026-12-07, slow on wide regexes).
- **Checks and tools:**
  - `tools/check_layering.sh`: verifies no split binary or XPC service loads another process's WebKit/WebCore binary.
  - `tools/api_compare_json.py` and `tools/lt_compare.py`: compare split vs baseline API and layout results.
  - `tools/classify_crashes.py`: maps crash reports to tests via sampled PIDs.
  - `tools/system_webkit_holes.py`: lists system frameworks reachable from split binaries that link WebKit.

**How to run tests** (memory note `background-runs-sandboxed`):
- Launch run-api-tests / run-webkit-tests with nohup from a FOREGROUND, unsandboxed command whose text names the
  script, e.g.
  `nohup bash -c "cd ~/Work/src/split/OpenSource && Tools/Scripts/run-webkit-tests --debug --no-build --root=$HOME/Work/build-split --no-show-results --no-new-test-results --results-directory=<dir> <tests> > <log> 2>&1; echo EXIT \$? >> <log>" > /dev/null 2>&1 & disown`.
  Same shape for run-api-tests with `--json-output=<file>`. Always bound waits (watch for `EXIT`, plus a 20-minute
  no-progress check).
- **Stopping a run:** write the chain's PID with `echo \$\$ > file` inside `bash -c`, then `kill -TERM -<pgid>`,
  then `kill -KILL -<pgid>` (the Python workers ignore SIGTERM). Also stop that run's httpd (match its
  `<results-dir>/httpd.conf`), and check that no wptserve is left: a leftover WPT server makes the next run skip
  starting one, and every `http/wpt` test fails (this caused 85 false failures). Don't pkill by generic names; other
  sessions run tests too.
- **Crash reports** are often not written now. To get a crash: `lldb --batch -o "process attach -n
  com.apple.WebKit.<Service>.Development -w" -o continue ...` before starting the test. A call through a NULL weak
  import shows as `EXC_BAD_ACCESS ... 0xd71f0a11` (pointer-authentication failure); lldb labels the dyld stub at `$pc`
  with the symbol it is for. TestWebKitAPI can run directly under lldb with
  `DYLD_FRAMEWORK_PATH`/`DYLD_LIBRARY_PATH`/`__XPC_DYLD_*` set to the build dir.
- Every test WebContent prints `PROCESS SPLIT VIOLATION` lines for WebCore_UI/GPU/Network/Legacy: expected, because
  `libWebCoreTestSupport.dylib` links them (test-only).

**How the split works:**
- **Assignment:** per-process reachability (atom level, placed by whole file). A file goes to the one process that
  reaches it; to WebCore / WebKit_Shared if several do; to WebCore_Legacy / WebKit_Tests if only WebKitLegacy or tests
  do; and is dropped ("dead") if nothing does.
- **Cut edges:** static paths that never run in a process (`split_rules.py` C2-C16 plus the WebContent-only region C11)
  become weak flat-namespace imports, generated at link time by `Source/cmake/process-split-weak-imports.py`. A call
  to a cut edge from the wrong process is a NULL call, so it fails closed. Most bugs fixed in this session were static
  edges that do run (fixed with `overrides.tsv` pins), or calls the static analysis can't see (category methods,
  soft links, Swift, statics duplicated per image).
- **Binaries:**
  - WebCore (shared) and WebCore_{UI,WebContent,Network,GPU,Legacy};
  - WebKit (UI) and WebKit_{Shared,WebContent,Network,GPU,InjectedBundle,Tests};
  - daemon-only code goes into the daemon executables (linked `-export_dynamic`);
  - WebKit re-exports WebKit_Shared, WebKit_InjectedBundle and WebKitLegacy;
  - JavaScriptCore and JavaScriptCore_Shared (since 2026-12-09, §7).
- **Main CMake:** `Source/cmake/WebKitProcessSplit.cmake`, `Source/WebKit/ProcessSplit.cmake`, the split sections of
  `Source/WebCore/{CMakeLists.txt,PlatformCocoa.cmake}`, `PAL/pal/CMakeLists.txt`, `Tools/CMakeLists.txt`,
  `Tools/TestWebKitAPI/PlatformCocoa.cmake` and `Source/WebKitLegacy/CMakeLists.txt`.

**Changes made 2026-12-06..08** (all uncommitted; details and verification in §6):
- **Build/test setup:**
  - **arm64e:** fixes the WebContent setExceptionPorts assert. On arm64, WTF registers its hardened exception handler
    with key 0, which this kernel rejects; WTF then falls back to `thread_set_exception_ports`, which the WebContent
    sandbox denies.
  - **Sandbox profiles** (WebProcess, GPUProcess, NetworkProcess `.sb.in`; local relocated builds only): allow
    mapping the build's WebKit-family binaries after launch, so system frameworks that link WebKit.framework load the
    build's copy instead of the shared-cache one.
  - **Load monitor** (`Shared/Cocoa/AuxiliaryProcessCocoa.mm`, split only): logs `PROCESS SPLIT VIOLATION`.
- **Swift:**
  - Swift files assigned to WebKit_Shared link into WebKit_Shared. Three helpers stay in both binaries; the others
    are taken off WebKit's link by `process-split-filter-link.py`.
  - WebKit's Swift is built with `-disable-autolink-framework WebKit`, so WebKit_Shared doesn't load WebKit (UI).
  - `WebKitSwiftSoftLink.mm` finds libWebKitSwift via the WebKit bundle.
- **Runtime fixes:**
  - **API wrapper fallback** (`APIObject.mm`): use the generic WKObject wrapper outside the UI process.
  - **Privacy singletons** (`WebPrivacyHelpers`): `ListDataController::sharedSingleton()` defined out of line.
  - **LinkPresentation** (`DragControllerCocoa.mm`): load it explicitly before calling its NSURL category.
  - **IPC-testing decoders** for WebBackForwardList messages extracted into WebKit_Shared
    (`process-split-extract-ipc-testing.py`, own custom target to avoid a Ninja cycle).
  - **`overrides.tsv` pins** to shared WebCore: LinkPresentationSoftLink.mm, VisionKitCoreSoftLink.mm,
    SecurityContext.cpp, URLDecomposition.cpp.
  - **Daemons** link with `-export_dynamic`.
  - **WebCore_GPU** links WebGPU strongly (`-u _wgpuInstanceRelease`): the user asked to keep the GPU process's de
    facto loading.
  - **Test bundles** (`Tools/TestWebKitAPI/PlatformCocoa.cmake`): references to split binaries they don't link become
    weak imports, so the bundles dlopen in WebContent.
- **Pre-existing WebKit bug fixed** (not a split issue; would need landing on its own): `SWServer.cpp`
  `addFetchMetadataHeaders()` returns early instead of asserting for non-trustworthy URLs.

**Open issues / next steps:**
1. **Inspector layout failure: resolved as pre-existing** (§7). Report to the user; the inspector bug should be filed.
2. **More layout coverage** if wanted: the full suite, or `imported/w3c` and the rest of `fast/` (pass dirs:
   `logs/lt/pass{1,2}-dirs.txt`). Ask before long runs; the user stops runs sometimes.
3. **Summaries: done 2026-12-09** (from `viz/split-data.json`). Regenerate after changes.
4. **Design issues to report (not fixed):**
   - **System frameworks pull WebKit (UI) into other processes:** DataDetectors, AVKit, Reveal and UIKitMacHelper do
     in WebContent, and DataDetectors also in Network (via `CoreIPCDDSecureActionContext::toID`). Inventory in
     `logs/system-webkit-holes.txt`. An installed split would load WebKit, WebKitLegacy and every WebCore_* there.
   - **WebGPU/ANGLE/libwebrtc load in every process,** because shared WebCore links them. ANGLE's GraphicsContextGL
     files are shared because WebContent statically reaches the in-process WebGL path. `GraphicsContextGLANGLEWebGPU.cpp`
     (WebGL on WebGPU) is reached only from WebContent, which looks odd for WebGL.
   - **Launch cost** from flat-namespace weak imports; the mitigation is fewer cut edges.
   - **Duplicated statics:** `data/duplicated-statics.tsv` covers function-local statics only.
5. **Final report items** (unchanged): dead files with code (`data/atoms-out/dead-files.tsv`), cut edges as
   refactoring to-dos (`split_rules.py`), weak-import counts, binary sizes, known gaps (§6 item 4).
6. **Not done / deferred:** JSC split for the Network process (needs the content-extension regex-substitution redirect
   rewritten on Yarr, §5); Xcode and other platforms; unified builds in split mode; PGO/order files.
7. **Possible next big win:** libwebrtc/ANGLE/WebGPU/dav1d are ~60% of what GPU loads, and load everywhere because
   shared WebCore links them (see the visualization).

**User decisions to respect** (§2/§2a, plus this session):
- no commits;
- WebKitLegacy re-export kept;
- cut edges become weak imports, not source refactors;
- dead files are left out of the build and listed for review;
- one `_Legacy` bucket for WebCore; the test-only WebKit bucket is named WebKit_Tests;
- JSC split: done for GPU (user asked 2026-12-08); Network may keep the whole engine;
- the boundary inside WebKit matters most;
- arm64e builds;
- the short-term testing approach is approved (sandbox exception plus load monitor plus static inventory);
- WebCore_GPU's strong WebGPU link;
- don't touch `~/Work/build`, `~/Work/src/Safari` or any `sr-*` trees and build dirs (other sessions);
- tell the user before starting a full run-api-tests pass.

## 1. Goal (from the original request)

Prototype splitting the framework code that runs in different WebKit processes into separate binaries. Files are
NOT moved on disk; only what each binary contains changes.

- WebKit.framework is split into:
  - `WebKit.framework`: code used only in the UI process. It keeps its name because it is the public API.
  - `WebKit_GPU.framework`: code used only in the GPU process (private).
  - `WebKit_Network.framework`: code used only in the Network process (private).
  - `WebKit_WebContent.framework`: code used only in the WebContent process (private). The request said
    "WebKit_WebCorent"; this was read as a typo for WebContent.
  - `WebKit_Shared.framework`: code used by more than one process.
  - The same pattern applies to any other process type.
- Each framework links only the frameworks and libraries it actually needs.
- Other frameworks (WebCore, JavaScriptCore/WTF, PAL, ...) are split the same way as needed. **Don't split** WebGPU,
  bmalloc, or anything in ThirdParty, but don't link them into processes that don't need them.
- Nothing from Tools/ goes into the frameworks except what's needed to keep things building. WebKitAdditions in
  Internal is included.
- **Roots** (what makes code "needed" in a process):
  - UI process: everything reachable from public API, plus everything reachable from the handlers for CoreIPC
    messages the UI process receives.
  - Other processes: everything reachable from the process's stub executable, from handlers for CoreIPC messages
    that process receives, or from injected-bundle SPI exposed in that process.
  - Other reasons something is needed in a process must be identified too (dynamic lookups, etc.).
- A libclang-style call-graph tool may be needed. None was found in Tools/.
- Verify by building the **Mac CMake Debug** build. Change only the Mac CMake build for now; Xcode and other
  platforms come later.
- Split at whole-file granularity. Exceptions are fine where a process needs only a tiny piece of a file and
  taking the whole file would drag lots of other code into Shared.
- Don't commit anything. Don't step on build directories used by other sessions.

## 2. Decisions from the clarifying Q&A

- **Locations:**
  - Worktrees: `~/Work/src/split/OpenSource` (detached at `d0d07bebdbd4`) and `~/Work/src/split/Internal` (detached
    at `75de935c4cd4`).
  - Build dirs: `~/Work/build-split` (split build) and `~/Work/build-split-analysis` (non-unified analysis build).
  - Notes and data: `~/Work/split-notes/`.
  - Never touch `~/Work/build` (read-only inspection only), the `~/Work/src/Safari` checkouts, or any
    `sr-*` worktrees/build dirs.
- **WebKitLegacy** (user's answer, paraphrased closely):
  - WebKitLegacy is public API used from a UI process, so code reachable from its public API/SPI is potentially
    needed in a UI process.
  - WebKit and Safari don't generally need it, except for some utility classes and methods that don't need a
    WebView but may pull in a bit of WebCore. **Parts of WebKitLegacy used from modern WebKit or Safari count as
    UI.**
  - Everything else goes in a separate category that **may link the frameworks of every process**, so it doesn't
    all end up in Shared. WebKitLegacy has a single-process model, so it can use anything.
  - This must **not** become a hole in the split: whatever modern WebKit or Safari actually needs is still split
    by process, even if WebKitLegacy ends up linking all of those pieces too.
- **Testing** may likewise link code from every process, to the extent it unit-tests individual classes.
  - There's probably little code reached *only* by WebKitLegacy and/or tests; the main thing they need is the
    ability to link everything.
  - One bucket (`*_Legacy`) is fine if that's most practical. Use two only if there's no real overlap.
  - Report how much ends up there.
- **Entirely dead files** (nothing reaches them): leave them out of all builds, and **list them at the end for
  review**.
- **Injected-bundle SPI:**
  - User's instruction: put SPI used only inside the bundle into a separate framework, as a subframework of
    WebKit.framework, so SPI clients' builds don't break ("or something like that").
  - Caveat: dyld loads everything a dylib re-exports. If WebKit re-exported the subframework, the UI process would
    load it along with WebKit_WebContent.
  - Current default: `WebKit.framework/Versions/A/Frameworks/WebKit_InjectedBundle.framework`, NOT re-exported.
    Headers stay in WebKit.framework, so source compatibility is kept. Try a link-time .tbd redirect so unchanged
    clients still link. Otherwise in-tree bundles (WebKitTestRunner, TestWebKitAPI) link the subframework
    directly. Confirm with the user if this turns out to matter.
- **Safari as roots:**
  - Imports of Safari's products (inspected read-only with nm/otool) are UI roots.
  - Imports of Safari's injected bundle(s) are WebContent roots.

## 2a. Later decisions
- **WebKitLegacy re-export** (user: option 2): the prototype keeps WebKit.framework's re-export of WebKitLegacy.
  That makes UI processes load WebKitLegacy and everything it links. This is a known, documented hole; being
  precise about UI-process code and client linking isn't critical yet. **The boundary inside WebKit itself
  matters most:** WebKit.framework's own code and the WebKit_* and WebCore_* process frameworks must never
  depend on another process's frameworks.
- **Bundle SPI:** still the non-re-exported subframework, because re-exporting would load WebContent code into
  WebKit's own UI process.
- **Implementation approach** (from cmake-mechanics.md):
  - Keep compiling in the existing object targets (WebKit already has WebKitUIProcess, WebKitWebProcess,
    WebKitGPUProcess, WebKitNetworkProcess and WebKitShared object subtargets).
  - Each split binary is a link-only framework whose object list comes from the generated file→binary mapping.
  - Keep the target names `WebCore` (for the WebCore Shared binary, which keeps resources, bundle id,
    `WEB_UI_STRING`) and `WebKit` (UI).
  - Milestone 1: non-unified split build. Milestone 2: per-binary unified bundling.

- **Cut edges via weak dynamic-lookup imports** (user approved 2026-12-06, assuming no significant perf
  regression):
  - When shared code statically reaches one process's code on a path that only runs in that process (e.g.
    `ScriptExecutionContext::deref` → `Document::deref` → `Node::removedLastRef`), the referencing binary
    weak-imports the symbol: `-Wl,-U,_sym`, a generated `.weak_reference` asm file, and
    `-Wl,-weak_reference_mismatches,weak`.
  - The symbol binds in the owning process and stays NULL elsewhere, so a call from the wrong process crashes
    (fail-closed).
  - Verified with ld-prime 27037 (/tmp/weaktest).
  - Structural cases still get source changes (WKMain split, XPC bootstrap, bundle anchors, maybe APIObject table).
  - Every cut edge goes in the final report as a refactoring to-do.
  - The analysis keeps each cut edge live for its owning process(es) and cuts it for the others.
  - Perf notes given to user: per-call cost equals a normal cross-dylib call; launch cost is proportional to the
    number of flat lookups (possibly not shared-cache optimized). The split itself is the bigger risk:
    cross-binary calls on hot paths, more images, dirty pages. Measure once it runs.

## 3. Plan

0. **Workspace.** Worktrees created. Disk: about 126 GB free at the start; a CMake Debug build is about 16 GB. Watch it.
1. **Study (parallel agents, read-only), outputs in `~/Work/split-notes/`:**
   - `cmake-mechanics.md`: target definitions, which binary absorbs what (WTF/bmalloc are OBJECT libs inside JSC;
     PAL is static; JSC, WebCore, WebKit and WebGPU are SHARED), the unified source bundler, XPC stubs and how they
     bootstrap, link/export/install-name setup, and anything that assumes a single binary (bundle-identifier
     resource lookups, etc.).
   - `roots.md` (not in the public version) + `data/message-receivers.tsv`, `data/api-header-classification.tsv`: process types and entry
     points, which process receives each messages.in, public API vs bundle SPI vs both, what a static graph
     misses (NSClassFromString, +load, dlsym, plists, Swift, WebKitAdditions hooks), and hub files.
   - `safari-imports.md` (not in the public version) + `data/safari-imports-{ui,webcontent}.tsv`.
2. **Analysis tool** (in `~/Work/split-notes/tools/`):
   - Do a non-unified (`ENABLE_UNIFIED_BUILDS=OFF`) Mac CMake Debug build in `~/Work/build-split-analysis`, so each
     source file gets its own .o.
   - Build a file-level graph from each .o's defined and undefined symbols (`nm`), with weak/inline definitions
     handled sensibly. Vtable references give conservative virtual-dispatch edges, like the linker's dead-stripping.
   - Roots per consumer:
     - UI: public API symbols, Safari's UI imports, the UI connection's dispatch.
     - WebContent / Network / GPU / ...: the service initializers.
     - WebContent additionally: bundle SPI and Safari's bundle imports.
     - Legacy: WebKitLegacy's exports.
     - Tests: the test executables' imports.
     - All consumers: dynamic-lookup roots.
   - Assign each file:
     - Reached by exactly one process → that process.
     - Reached by two or more processes → Shared.
     - Reached only by Legacy and/or tests → `_Legacy`.
     - Reached by nothing → dropped (and listed).
   - Reachability makes the result closed: Shared never needs process-specific code, and process frameworks need
     only themselves plus Shared. Legacy and tests may link everything.
   - Report hub files that pull a lot into Shared. These are candidates for the file-split exception, e.g. the
     `API::Object::newObject` wrapper switch and generated IPC serializers.
   - Map each file to its framework: WebKit / WebCore (+PAL) / JSC / WTF.
3. **CMake changes** (Mac/Cocoa only):
   - Separate per-binary source lists with separate unified bundling.
   - New framework targets: `WebKit_{Shared,WebContent,Network,GPU}`, `WebKit_InjectedBundle`, and
     `WebCore_{Shared,UI,WebContent,Network,GPU,Legacy}` as needed. Likewise for JSC/WTF if analysis shows it's
     worth it (e.g. a standalone WTF framework so Network/GPU don't load JSC).
   - Link XPC stubs to their process framework instead of WebKit.framework.
   - Each binary links only what it needs: explicit lists, checked with `-dead_strip_dylibs` and `otool -L`.
4. **Build and fix** (`~/Work/build-split`), fanning out agents per framework. Expect missing-include and static
   name-collision errors from the new unified bundling. Fix them properly.
5. **Verify:**
   - `otool -L` for every binary against the intended dependency graph.
   - No unexpected undefined symbols; no framework links a process framework it shouldn't.
   - MiniBrowser smoke test (all processes launch and load a page). Maybe a few API tests.
   - Final report: per-binary file counts and sizes, `_Legacy` contents, dropped dead files, file-split
     exceptions, and anything that assumes one binary.

## 3a. Findings that affect the design (from roots.md, not in the public version)
- **macOS processes:** UI, WebContent (CaptivePortal/EnhancedSecurity/Development variants share its code), Networking,
  GPU. Model process is off on mac; model rendering runs in GPU. No WebAuthn process; that code runs in UI.
- **Daemons linking WebKit:** adattributiond (shares PCM code with Networking), webpushd, webpushtool.
- **Service bootstrap:** each stub calls `WKXPCServiceMain`, which looks up `<X>ServiceInitializer` by name in the
  `com.apple.WebKit` bundle (`XPCServiceMain.mm:236-242`). Must change: stubs link and call their process framework
  directly.
- **WKMain.mm** holds every service and daemon main function in one file, so it is a hub. Split it per process
  (file-split exception).
- **Aux processes find the WebKit bundle via `bundleForClass:NSClassFromString(@"WKWebView")`** (sandbox profiles,
  resources; e.g. `Shared/mac/AuxiliaryProcessMac.mm:505`). Needs a non-UI anchor: a class or path in WebKit_Shared.
- **WebKit.framework re-exports WebKitLegacy** (`PlatformCocoa.cmake:2091`). If that stays, UI loads WebKitLegacy and
  all its WebCore pieces. Open question for the user (see section 5).
- **libWebKitSwift links WebKit:** the same issue as WebKitLegacy, if it is loaded outside UI.
- **ObjC message sends have no symbol edges:** add selector-based edges for category-only files and SPI called by
  selector. No `+load` or constructor functions exist in WebKit, WebCore or WebKitAdditions.
- **Hubs:**
  - `APIObject.mm newObject`: ~70 UI and 8 bundle wrapper classes. Convert to a table filled per process.
  - Generated serializers: about 1,300 WebCore types.
  - `MessageArgumentDescriptions.cpp`: Debug only, references every message's argument types.
  - WebPreferences generated code, RemoteLayerTree files, `WebKitSwiftSoftLink.mm`, `WebExtensionAdditionsHook.mm`.
- **Receivers:** `.messages.in` files declare `DispatchedTo`/`DispatchedFrom`, so the receiving process is known
  (`data/message-receivers.tsv`). Generated receiver code is reached via receiver vtables.

## 3b. Safari findings
*(Apple-internal details omitted from the public version.)*

## 4. Status log
- 2026-12-06 (after watchdog restart): reviewed state.
  - **Done:** Q&A/decisions; worktrees (clean, no source edits yet); non-unified analysis build
    (`~/Work/build-split-analysis`, 18 GB); study reports (`cmake-mechanics.md`, `roots.md` (not in the public version), `safari-imports.md` (not in the public version));
    symbol graph (`data/symgraph.json.gz`); atomgraph and `run_atoms` tooling.
  - **Analysis rules:** cuts C2–C16 plus the C11 WebContent-only region, with exemptions for what Network and GPU
    legitimately use; file splits S1 (WKMain) and S2 (IPCTestingAPI decoding).
  - **Rule checkpoint:** `tools/split_rules.checkpoint-1.py`.
  - **Current partition:** WebCore 1163 Shared / 4778 WebContent / 101 UI / 44 Network / 23 GPU / 46 Legacy /
    373 dead; WebKit 753 UI / 450 Shared / 480 WebContent / 122 Network / 99 GPU / 8 Legacy / 267 dead (mostly
    iOS-only files that are empty on macOS).
  - **Interrupted:** the JSC-split experiment. Per the user, it is deferred to a later step (see section 5): the
    rules were reverted to unsplit JSC, and the experiment is kept in `tools/split_rules_jsc_experiment.py`.
  - **Not started:** CMake implementation, source changes, per-binary weak-import tooling, split build in
    `~/Work/build-split`.
- 2026-12-06: implementation phase started.
  - **Coordinator-written pieces (in the worktree):**
    - `Source/cmake/WebKitProcessSplit.cmake`: PARTITION, REGISTER_OBJECTS, ADD_WEAK_IMPORTS, FINALIZE.
    - `Source/cmake/process-split-weak-imports.py`.
    - `Source/cmake/ProcessSplit/{WebCore,WebKit}.tsv`, from `tools/gen_split_lists.py`.
    - `Source/cmake/ProcessSplit/overrides.tsv` and `dead-symbols.txt`.
    - The `ENABLE_PROCESS_SPLIT` option in `OptionsCocoa.cmake`; FINALIZE at the end of `Source/CMakeLists.txt`.
  - **Contract:** `~/Work/split-notes/IMPL-BRIEF.md`.
  - **Agents launched in parallel,** each with notes in `impl-<name>.md`:
    - webcore: WebCore/PAL CMake and the per-image JIT operations;
    - webkit: WebKit CMake, XPC stubs, daemons, libWebKitSwift;
    - source: XPC lookup, anchors, WKMain/IPCTestingAPI splits, inspector URL helper;
    - tools: WebKitLegacy and Tools linking.
  - **Split build configure flags:** `-DENABLE_PROCESS_SPLIT=ON -DENABLE_UNIFIED_BUILDS=OFF -DUSE_PCH_CODEGEN=OFF`.
- Dead files for the final review: `data/atoms-out/dead-files.tsv` (100 with code, 473 empty on macOS).
- 2026-12-06: analysis build done in build-split-analysis (non-unified; 3 non-unified-only compile errors in
  WebView.mm, WebViewRenderingUpdateScheduler.mm and ProcessSwapOnNavigation.mm; their .o files were rebuilt with
  -Wno-error for analysis). symgraph extraction running.
- 2026-12-06: Q&A done; worktrees created; study agents launched (cmake mechanics, roots, Safari imports).

## 5. JSC in non-JS processes (finding, 2026-12-06; implemented for GPU 2026-12-09, see §7)
- Every process calls the full `JSC::initialize()` from `InitializeWebKit2` (`Shared/Cocoa/WebKit2InitializeCocoa.mm`),
  and also from `WebCoreSharedBufferData +initialize` (`platform/cocoa/SharedBufferCocoa.mm:53`). That sets up
  options, JIT operation lists, the executable allocator, LLInt, Wasm thunks and VMTraps signals. Only the
  WTF/Config/libpas part is relevant outside UI/WebContent.
- With these cuts, GPU needs 14 JSC files and Network needs 12 (out of ~1200):
  - `JSC::initialize`;
  - the IPC-testing JS conversions in generated receivers (Debug, WebContent-only);
  - other JS-object-model references;
  - `ArrayBuffer`'s GC-retry `Heap`/`VM` path.

  What's left: `ArrayBuffer`, `ArrayBufferView`, `DataView`, the Yarr interpreter and `RegularExpression`,
  `SuperSampler`, and for Network, Inspector `ScriptCallStack`. Experiment rules are in
  `tools/split_rules_jsc_experiment.py`.
- Real JS execution outside WebContent: `RedirectAction::RegexSubstitutionAction::applyToURL`
  (`contentextensions/ContentExtensionActions.cpp:455`) creates a `JSContext` to run a RegExp substitution. If Network
  applies regex-substitution redirects, it needs the engine. The fix would be to use Yarr directly.
- Proposed: JavaScriptCore_Shared (WTF + bmalloc + the ~15 data/regex files) loaded everywhere; JavaScriptCore.framework
  (engine and public API) re-exports it for compatibility (Safari imports WTF via JSC) and is linked only by UI and
  WebContent; a lightweight non-JS-process init.
- 2026-12-06: Agents "source" and "tools" finished (impl-source.md, impl-tools.md).
  - **Analysis fixes from the tools agent's findings** (atomgraph, gen_split_lists):
    - A weak definition with exactly one provider, where that provider is neither a PCH object nor a Swift object,
      now links its file. These are genuine out-of-line templates, e.g. `ArgumentCoder<String>::decode` in
      `ArgumentCoders.cpp`, which was wrongly "dead".
    - Daemon-only code that tests or Legacy also reach goes to the shared binary (e.g. PushDatabase).
  - **Partition:** WebCore 1173/4822/101/44/23/46 (Shared/WC/UI/Net/GPU/Legacy); WebKit 761 UI / 451 Shared /
    446 WC + 34 bundle / 122 Net / 99 GPU / 8 Legacy; 524 dead (100 with code).
  - **overrides.tsv:** PlatformResourceCocoa.mm → WebCore; WebKitFrameworkBundle.mm → WebKit_Shared.
  - **To check at link and run time:**
    - DumpRenderTree wasn't in the analysis build;
    - the InjectedBundleTestWebKitAPI references to WKContext* UI functions it never calls;
    - sandbox map-executable grants for the new frameworks.
- 2026-12-06: Agent "webcore" finished (impl-webcore.md).
  - **Frameworks:** WebCore_UI/WebContent/Network/GPU/Legacy, plus per-binary PAL object targets.
  - **JIT operations:** registered per image via weak `<image>_populateJITOperations()` calls from
    `WebCore::populateJITOperations()`.
  - **Umbrella:** dropped in split mode.
  - **Bundle-class lookups:** AudioBusCocoa and RenderThemeCocoa now look up WebCore by bundle id.
  - **Pins:** WebCoreJITOperations.cpp and SwiftStubInterop.cpp → WebCore.
  - **Open:**
    - dav1d/WebMParser are private static libs linked only into WebCore;
    - PCH debug info lives only in WebCore;
    - no PGO;
    - statics inside inline functions are duplicated per image (not audited).
- 2026-12-06: Agent "webkit" finished (impl-webkit.md).
  - **New files and hooks:** `Source/WebKit/ProcessSplit.cmake` (new), with hooks in `CMakeLists.txt` and
    `PlatformCocoa.cmake`.
  - **Frameworks:** WebKit_Shared/WebContent/Network/GPU/InjectedBundle/Legacy.
  - **Linking:**
    - WebKit re-exports WebKit_Shared and WebKitLegacy.
    - XPC services link their process framework (forced to load at launch).
    - Daemons link their own objects plus WebKit_Shared.
    - libWebKitSwift links WebKit_Shared and weak-imports `_WKTextPreview`.
  - **Pins:** LegacyBundleForClass.mm, WebPageProxy.cpp and WebBackForwardListMessageReceiver.cpp → WebKit.
  - **Coordinator fixes:** FINALIZE now uses file-level LINK_DEPENDS; weak imports use the `-Xlinker` form,
    because swiftc links WebKit.
  - **Known gap:** WebKit's Swift stays in WebKit (hidden symbols), so the Swift paths of IPC testing in
    WebKit_Shared are NULL.
- 2026-12-06: First split build started: `~/Work/build-split`, log `logs/split-build-1.log`.
- 2026-12-06: **The split build succeeds** (`~/Work/build-split`, logs `split-build-1..7`; build 7 has 0 failures).
  - **Fixes on the way:**
    - Three compile errors that only occur in non-unified builds (WebView.mm, WebViewRenderingUpdateScheduler.mm,
      ProcessSwapOnNavigation.mm).
    - WebKit system frameworks were missing from the split frameworks (RunningBoardServices, BrowserEngineKit,
      CoreTelephony).
    - 8 `@package` ivars that are accessed across binaries become `@public` under `WEBKIT_PROCESS_SPLIT`.
    - Missing `typedef` on `NS_ERROR_ENUM` in `WKIdentityDocumentPresentmentError.h`. It defined a global in every
      ObjC++ includer; the duplicates were only merged while hidden.
    - **Weak imports:** a bare `.weak_reference` is ignored. The generated asm must reference each symbol (`.quad`)
      from a `.no_dead_strip` atom. My earlier /tmp/weaktest only "worked" because the source had the `weak_import`
      attribute.
  - **Layering verified with otool:**
    - No shared binary links a process binary.
    - XPC services link only `WebKit_<P>` + WebKit_Shared (+ InjectedBundle for WebContent).
    - Daemons link WebKit_Shared (+WebCore).
    - libWebKitSwift links no WebKit framework.
    - Weak (flat) imports: WebCore 2413, WebKit_Shared 6156, WebKit 51, WebCore_UI 36, WebCore_WebContent 10,
      WebKit_WebContent 3.
  - **Binary sizes (Debug, MB):** WebCore 142, WebCore_WebContent 452, WebCore_Network 13, WebCore_UI 6,
    WebCore_GPU 1, WebCore_Legacy 3, WebKit 109, WebKit_Shared 164, WebKit_WebContent 127, WebKit_Network 38,
    WebKit_GPU 29, WebKit_InjectedBundle 1, WebKit_Legacy 1.
  - **First runtime failure:** TestWebKitAPI aborts at launch.
    - Cause: system DataDetectors.framework links WebKit and has a category on bundle-SPI classes
      (WKWebProcessPlugInBrowserContextController, WKDOMNode, WKDOMTextIterator) that now live in the non-re-exported
      WebKit_InjectedBundle, and objc aborts on a category of a missing class.
    - Fix in progress: every WebKit export that system clients import must stay reachable from WebKit.framework.
      Collecting the list from the shared cache patch table, then pinning those files to WebKit_Shared.
- 2026-12-06: **Runtime findings.**
  - **WebKit re-exports WebKit_InjectedBundle now** (closer to the user's original wish: a subframework that doesn't
    break SPI clients).
    - The shared cache patch table shows 406 WebKit exports used by system images; 76 of them were bundle SPI
      (WKBundle*, WKWebProcessPlugIn*, WKDOM*).
    - DataDetectors' category on such a class made objc abort the UI process.
    - WebKit_InjectedBundle now links only WebKit_Shared (+WebCore); its 226 references into WebContent code are weak
      imports. So the UI process maps only the ~1 MB of SPI glue (the classes exist, the WebContent internals are
      NULL), and WebContent binds them.
    - After the change, all 406 system-used WebKit symbols except one parsing artifact are provided.
  - **Benign dyld warnings:** "missing from root" warnings for the system's cached WebKit/WebKitLegacy images
    (dyld patches every cached image that uses an overridden dylib, even ones replaced by the root).
  - **Pre-existing, not split-related:** the WebContent first-JS-entry RELEASE_ASSERT in `WTF::setExceptionPorts`
    (`Signals.cpp:387`) happens identically in the non-split baseline (build-split-analysis rebuilt with the option
    OFF). Workaround for test runs: `__XPC_JSC_useMachForExceptions=0 JSC_useMachForExceptions=0`.
  - **Environment limits:** Swift Testing suites need an active NSApp, which a background shell doesn't provide
    ("NSApp is not active"). Some tests hit EXC_GUARD on unlink. Both happen on baseline too. Use
    `TestWebKitAPI --filter`, not gtest flags.
  - **Baseline build:** `~/Work/build-split-analysis` was rebuilt with the split OFF (after fixing -Wundef on the
    `@public` ivar guards); it serves as the non-split comparison.
  - **Smoke comparison running:** WKNavigation/GPUProcess/NetworkProcess/EvaluateJavaScript suites on both builds
    (`tools/smoke.sh`, `logs/smoke-*.out`).
- 2026-12-06: Wrote SPLIT-SUMMARY.md (per-binary purpose and file counts). Smoke runs: both builds now fail at the first test in HTTPServer::startListening (HTTPServer.mm:75), an environment issue (same in baseline); earlier a GPUProcess test hung in both for 2.5h (unbounded wait), now skipped.
- 2026-12-06 (correction): my direct `./TestWebKitAPI` and `smoke.sh` runs were SANDBOXED.
  - The memory note background-runs-sandboxed applies: the command line must name run-api-tests, launched with nohup
    from a foreground unsandboxed command.
  - That explains the HTTPServer listen failures. Very likely it also explains the `setExceptionPorts` RELEASE_ASSERT
    and the GPUProcess hang, which I had wrongly labeled pre-existing.
  - Cleanup: killed the runaway TestWebKitAPI processes and their split-build XPC services from those runs.
  - Proper runs started: `run-api-tests --debug --no-build --root=~/Work/<build>` for WKNavigation, GPUProcess,
    NetworkProcess and EvaluateJavaScript, on build-split and build-split-analysis. Logs: `logs/api/`.
- 2026-12-06: First proper run-api-tests comparison (WKNavigation/GPUProcess/NetworkProcess/EvaluateJavaScript;
  132 tests each).
  - **Results:** split 48 pass / 28 fail / 2 crash / 54 timeout; baseline 50 / 28 / 0 / 54.
  - **setExceptionPorts assertion:** shows up unsandboxed in BOTH builds (about 100 times each), so it IS
    pre-existing in this environment. Only the HTTPServer listen failures were caused by the sandbox.
  - **The only differences** were WKNavigation.ListItemAddedRemoved and WillGoToBackForwardListItem crashing in the
    split build: `+[NSURL _web_URLWithWTFString:]` was unrecognized because `Shared/Cocoa/WKNSURLExtras.mm`
    (categories on NSURL) was wrongly "dead".
  - **Analysis fixes:**
    1. Selector edges also use `_objc_msgSend$<sel>` selector-stub symbols. With `-fobjc-msgsend-selector-stubs`,
       the selector is not in the object's methname section.
    2. Selectors used in PCH objects propagate to the objects that use those PCH objects' symbols.
    3. Category-only API files under UIProcess/API (UI) and Shared/API (UI+WC) are roots.
    4. Re-extracted symgraph from the rebuilt analysis build. The stale symgraph didn't know the new WKMain*.mm and
       IPCTestingAPIDecoding.cpp files, and atomgraph re-reads objects from disk.
    5. File splits S1/S2 are no longer modelled; they are real files now.
    6. WKMain*.mm exports aren't UI/WC export roots.
  - **Rename:** WebKit_Legacy → WebKit_Tests (CMake, Tools, generator).
  - **Rebuilt** split build 9: 0 failures. New counts are in SPLIT-SUMMARY.md; dead: 95 with code, 424 empty.
  - **Split rerun:** `logs/api/build-split-2.log`.
- 2026-12-06: Split rerun after the category fixes: 132 tests, 50 pass / 28 fail / 54 timeout, IDENTICAL per-test to baseline (0 differences). Fails/timeouts are pre-existing in this environment (setExceptionPorts assertion etc.).


## 6. Detailed log 2026-12-06..08 (former §0, kept verbatim)

**State:** the prototype is built and working.
- **Build:** the Mac CMake Debug split build (`ENABLE_PROCESS_SPLIT=ON`) builds with 0 failures in
  `~/Work/build-split`.
- **Tests (arm64e, after the open-issue-1 fix):** the 132-test subset (WKNavigation, GPUProcess, NetworkProcess,
  EvaluateJavaScript): baseline 134/2 fail; split 132/2 fail/2 timeout (split-only = known Swift IPC-testing gap).
- **Nothing is committed** (user rule).
- **Summaries for the user:**
  - `SPLIT-SUMMARY.md` (Markdown);
  - `SPLIT-SUMMARY-slack.txt` (Slack-formatted, fixed-width tables in code blocks; widest line 73 columns).

**Where things are:**
- **Source:** worktrees `~/Work/src/split/OpenSource` (detached at d0d07bebdbd4) and `~/Work/src/split/Internal`
  (75de935c4cd4, unmodified). See `git status` in OpenSource for all edits (new files are untracked).
- **Builds:**
  - Split build: `~/Work/build-split`.
  - Baseline: `~/Work/build-split-analysis`. This is the same tree with the option OFF, non-unified, PCH codegen
    ON; it is also the analysis input.
- **Build command:**
  `~/Work/split-notes/tools/cmake_build.sh ~/Work/src/split/OpenSource ~/Work/build-split Debug` (configure flags
  for a fresh dir: `-DENABLE_PROCESS_SPLIT=ON -DENABLE_UNIFIED_BUILDS=OFF -DUSE_PCH_CODEGEN=OFF`). The script
  refuses any other output dir.
- **Analysis pipeline** (in `~/Work/split-notes/tools`), all fast except symgraph (~10 min):
  1. `symgraph.py <build> data/symgraph.json.gz`: nm/otool extraction from build-split-analysis.
  2. `run_atoms.py`: rules in `split_rules.py`; runs the C++ `atomgraph` atom-level reachability; output in
     `data/atoms-out/`.
  3. `gen_split_lists.py`: writes `Source/cmake/ProcessSplit/{WebCore,WebKit}.tsv`, `dead-symbols.txt` and
     `data/atoms-out/dead-files.tsv`. `overrides.tsv` is hand-maintained.

  Re-extract symgraph whenever sources change; atomgraph re-reads the object files from disk.
  `tools/entries.sh N` ranks top-level entry edges into forbidden regions per process. Other atomgraph options:
  `--why=Consumer:objidx` and `--dump=obj:regex`.
- **Tests:** run-api-tests must be launched with nohup from a FOREGROUND unsandboxed command whose text names
  run-api-tests (memory note `background-runs-sandboxed`). Direct `./TestWebKitAPI` or wrapper scripts run
  sandboxed and fail with HTTPServer listen errors. Command used:
  `nohup bash -c "cd ~/Work/src/split/OpenSource && Tools/Scripts/run-api-tests --debug --no-build --root=$HOME/Work/build-split --json-output=... WKNavigation GPUProcess NetworkProcess EvaluateJavaScript > LOG 2>&1" & disown`.
  Logs are in `logs/api/` (build-split-2.log is the latest split run; build-split-analysis.log is the baseline).
  Always bound your waits (one GPUProcess test can hang forever).
- **Notes:**
  - per-agent implementation notes: `impl-{webcore,webkit,source,tools}.md`;
  - studies: `cmake-mechanics.md`, `roots.md` (not in the public version), `safari-imports.md` (not in the public version);
  - contract used by the agents: `IMPL-BRIEF.md`.

**How the split works** (details in sections 2a/3 and the log below):
- **Assignment:** per-process reachability, computed at atom level and placed by whole file. A file goes to the one
  process that reaches it, to *_Shared if several do, to *_Legacy / WebKit_Tests if only WebKitLegacy and/or tests
  do, and is dropped if nothing does.
- **Cut edges:** static paths that never execute in a process are cut for that process. The rules are in
  `split_rules.py` cut_edges C2–C16, plus the WebContent-only region C11 (DOM, HTML, rendering, ...) with
  exemptions for what Network and GPU legitimately use.
- **Upward references** (shared → process code) become weak flat-namespace imports, generated at link time by
  `Source/cmake/process-split-weak-imports.py`. The generated asm must reference each symbol (`.quad`) from a
  `.no_dead_strip` atom. Every split binary links with `-weak_reference_mismatches,weak`.
- **Main CMake pieces:**
  - `Source/cmake/WebKitProcessSplit.cmake` (helper);
  - `Source/WebKit/ProcessSplit.cmake`;
  - the split sections in `Source/WebCore/CMakeLists.txt` / `PlatformCocoa.cmake` and `PAL/pal/CMakeLists.txt`;
  - `Tools/CMakeLists.txt` and the `Tools/*` link lists;
  - `Source/WebKitLegacy/CMakeLists.txt`.
- **Binaries:**
  - WebCore (shared), WebCore_{UI,WebContent,Network,GPU,Legacy};
  - WebKit (UI), WebKit_{Shared,WebContent,Network,GPU,InjectedBundle,Tests};
  - daemon-only code goes into the daemon executables.
  - WebKit re-exports WebKit_Shared, WebKit_InjectedBundle and WebKitLegacy.
  - JavaScriptCore is NOT split (deferred).

**Open issues / next steps (in priority order):**
1. **setExceptionPorts assertion: FIXED and verified 2026-12-07 ~02:00 by building arm64e (user's choice).**
   - Both build dirs were reconfigured in place to arm64e and rebuilt (0 failures each; `cmake_build.sh` now uses
     arm64e, backup `cmake_build.sh.arm64-bak`; both SwiftModuleCaches were deleted first; `tools/diskguard.sh` was
     active). Analysis pipeline rerun on arm64e objects: WebCore.tsv, WebKit.tsv, dead-symbols.txt and
     dead-files.tsv are byte-identical to the arm64 ones (snapshot in `data/arm64-snapshot/`), so no relink needed.
   - **132-test subset, arm64e** (`logs/api/arm64e-{baseline,split}.log`, compare with `tools/api_compare.py`):
     baseline 134 pass / 2 fail; split 132 pass / 2 fail / 2 timeout; 0 Signals.cpp asserts in either; about 5 min
     per run (was 26). Both builds fail GPUProcess.CrashWhilePlayingAudioViaCreateMediaElementSource and
     NetworkProcess.TerminateWhenNetworkProcessIsSuspended.
     **Split-only:** NetworkProcess.BroadcastChannelOriginSpoof and NetworkProcess.WebProcessAuditToken time out.
     The cause is known gap "WebKit's Swift stays in UI": WebContent crashes in `IPCTestingAPI::inject` ->
     `IPCTesterReceiver::init` -> NULL weak Swift type-metadata accessor. On arm64e, a NULL weak-import call shows
     as EXC_ARM_PAC_FAIL, not a null deref. Crash reports: DiagnosticReports `*WebContent.Development-2026-12-07-0142*`.
   - Next: ask the user before a full run-api-tests pass. SPLIT-SUMMARY*.md still show the old arm64 numbers.
   - Root-cause details (kept for the report):
   - **Cause: our build arch.** `tools/cmake_build.sh` (and IMPL-BRIEF / cmake-mechanics) force
     `-DCMAKE_OSX_ARCHITECTURES=arm64`. WebKit's CMake defaults to **arm64e** with the internal SDK on an arm64 host
     (WebKitXcodeSDK.cmake:80), and the Nov 24 string-removal builds were arm64e (DESIGN.md:102).
   - Chain: (a) on non-arm64e WTF passes `secretSigningKey = 0` to `task_register_hardened_exception_handler`
     (Signals.cpp:146); (b) this kernel rejects keys outside the top byte: probes in `scratch/hexc/` give
     KERN_INVALID_ARGUMENT for 0 and 0x1234 and KERN_SUCCESS for 0xa8000000 (arm64 and arm64e alike);
     (c) WTF falls back to `thread_set_exception_ports`; (d) the WebContent sandbox only allows the hardened MIG
     routines when HAVE(HARDENED_MACH_EXCEPTIONS) (com.apple.WebProcess.sb.in `allow-mach-exceptions`), so it returns
     KERN_DENIED (crash regs: x3=0x35) and the RELEASE_ASSERT at Signals.cpp:387 fires.
   - The crashing process is the regular `com.apple.WebKit.WebContent` service . Its executable is named `com.apple.WebKit.WebContent.Development`, hence the .ips names.
     The earlier "Development variant" reading was wrong.
   - Ruled out experimentally (logs in `logs/api/exc/`, baseline, EvaluateJavaScript, 10 tests):
     A: no `verified-jit-mode` (JITCage commit) -> still 19 asserts, 2/10 pass; B: no `hardened-process` -> same;
     C: built sandbox profile temporarily allowing `thread_set_exception_ports` -> **0 asserts, 10/10 pass**.
     OS (unchanged since Aug 27) and SDK (headers Aug 26) unchanged since Nov 24. All experiments reverted
     (signatures and profile restored, `codesign -v` OK).
   - Fix options considered: (1) reconfigure both build dirs for arm64e (drop the forced arch) and rebuild fully: correct,
     but slow, and disk has ~31 GiB free (each dir ~18-33 GB); (2) interim: allow `thread_set_exception_ports` in the
     WebContent sandbox for non-arm64e builds (identical in both builds; deviates from production policy);
     (3) WTF: generate a top-byte key on all ARM64 (upstream-worthy but unverified: PC redirection on non-PAC
     not proven; my redirect probe was inconclusive).
1b. **Swift IPC-testing gap: FIXED 2026-12-07 ~11:30** (the 2 split-only timeouts, BroadcastChannelOriginSpoof and
   WebProcessAuditToken, now pass 5/5).
   - `Source/WebKit/ProcessSplit.cmake`: Swift files that WebKit.tsv assigns to WebKit_Shared (9: IPCTesterReceiver,
     IPCTesterReceiverMessageReceiver, GeneratedSerializers, SwiftCoding, MessageCheck, StdlibExtras,
     Concurrency+Extras, WKMaterialHostingSupport, WKStageModeOrbitSimulator) still compile in WebKit's module, and
     their objects link into WebKit_Shared (rsp + LINK_DEPENDS, `-L<SDK>/usr/lib/swift`).
     `_WebKit_PROCESS_SPLIT_SWIFT_IN_BOTH` (MessageCheck, StdlibExtras, Concurrency+Extras) also stay in WebKit,
     because UI-only Swift uses their hidden (internal) symbols; no classes, so no double ObjC registration.
     The other 6 are taken off WebKit's link by `RULE_LAUNCH_LINK` = `Source/cmake/process-split-filter-link.py`
     (fails on a stale regex or a match inside an rsp). `PROCESS_SPLIT_REGISTER_OBJECTS` got EXCLUDE_REGEX /
     EXTRA_OBJECTS for the weak-import lists.
   - **Pitfall found:** every WebKit Swift object autolinks `-framework WebKit`, so WebKit_Shared started loading
     WebKit (UI) in every process (that broke GPUProcess.TerminatedWhenHungBeforeInitialization 5/5). ld-prime has no
     `-ignore_auto_link_option`; fixed with `-Xfrontend -disable-autolink-framework -Xfrontend WebKit` on WebKit's
     Swift (split mode). `tools/check_layering.sh` now checks every split binary/XPC service's WebKit/WebCore deps.
   - Side effect: WebKit_Shared weak-loads SwiftUI and libswiftSpatial (autolinked by WKMaterialHostingSupport /
     WKStageModeOrbitSimulator, which Shared/WebContent C++ really use), so they now load in every process.
   - Flaky in both builds under --repeat-each: WKNavigation.FrameNavigationWithPrivateTokenPermissionAndAllowOriginsAndWithServiceWorker.
   - Known gap list: the "WebKit's Swift stays in UI" gap is now limited to Swift assigned to process frameworks
     other than WebKit_Shared (none today).
   - 2026-12-07 ~11:05: full run-api-tests on split (13390 tests, `logs/api/full-split.log`) was STOPPED at the
     user's request after ~1400 tests (1356 pass / 51 fail / 4 timeout so far; partial, not compared). Baseline full
     run not started.
   - 2026-12-07 11:31: full split run restarted (`logs/api/full-split.log`, runner PID 53422). (Baseline hold lifted by the user.) The split->baseline chain loop was killed (13:05) so the baseline
     does not start by itself. When resuming, launch baseline with the same nohup command, output `full-baseline.*`.
   - Split full run done 13:45: ran 13198/13390, 12603 successful; Failed 453, Crashed 38, Timedout 101, Skipped 20
     (`logs/api/full-split.{log,json}`). Split-specific crashes seen: webpushd (28, NULL call from WebKit_Shared's
     PushClientConnection receiver into the webpushd exe; likely needs -export_dynamic or receiver -> exe) and
     WebContent API::Object::Object() NULL call (WebExtension created in WebContent). Not fixed yet (would change split
     build under test). Baseline full run started 15:15 (`logs/api/full-baseline.{log,json}`).
   - **Full run comparison (2026-12-07 16:30; `logs/api/full-compare.json`):** baseline 13085/13198 successful
     (Failed 81, Crashed 6, Timedout 23) vs split 12603. **509 split-only** non-passes, 27 baseline-only (mostly
     MacTouchSupport / WebExtension DeclarativeNetRequest: flaky), 83 in both. Split-only, by cause:
     - **240: system WebKit loaded into split WebContent.** WebKit soft-links DataDetectors (and Lookup, delay-init),
       and both link /System/.../WebKit.framework. Baseline WebContent already has our WebKit loaded; split
       WebContent doesn't, so dyld loads the shared-cache (OS) WebKit, which binds 223 WebCore symbols that the split
       moved out of shared WebCore -> 118k "missing from root" dyld lines -> tests fail on the harness's
       "EXCEEDED LOG LINE THRESHOLD OF 250" (DataDetection 156, UnifiedPDF 59, ...). Verified: emitting pid is our
       build-split WebContent; our WebKit references none of the 223 symbols. **Production hole:** with the split
       WebKit installed, loading DataDetectors/Lookup in WebContent would load WebKit (UI) and its re-exports
       (WebKitLegacy -> all WebCore_*) into WebContent.
     - 35: webpushd test daemon (NULL call from WebKit_Shared PushClientConnection receiver into the webpushd exe).
     - 69 timeouts with no output (WebKit 23, WKWebExtensionAPIPermissionsTests 11 = API::Object NULL call in
       WebContent, WebKit2WillLoadTest 10, ...): not yet analyzed.
     - 157 other (ImageAnalysisTests 50, WebKit 25, MacTouchSupport 18, WritingTools 17, ...) + 8 log-threshold
       without dyld lines: not yet analyzed.
   - **Short-term testing strategy (user-approved 2026-12-07):**
     (1) WebContent/GPU/Network sandbox profiles: in relocated (local) builds, allow file-read/file-map-executable of
     the build's WebKit, WebKitLegacy, WebKit_* and WebCore* binaries after launch (next to the libWebKitSwift
     exception), so system frameworks that link WebKit.framework load the build's copy, as an installed split would.
     Cause found: after `webcontent-process-launched`, file-map-executable only covers system paths, so dyld fell back
     to the shared-cache WebKit (that was the 118k-line dyld noise).
     (2) Load monitor in AuxiliaryProcessCocoa.mm (WEBKIT_PROCESS_SPLIT only): dyld add-image callback logs
     "PROCESS SPLIT VIOLATION: <process> loaded <path>" for WebKit-family binaries not allowed in that process.
     Smoke test: ImmediateActionOverText passes; WebContent loads WebKit, WebKitLegacy, WebCore_UI/GPU/Network/Legacy.
     (3) `tools/system_webkit_holes.py` -> `logs/system-webkit-holes.txt`: 13 soft-linked system frameworks reach
     WebKit.framework. Per-process loader reachability (new `atomgraph --why-atom=Consumer:objsubstr:regex`):
     WebContent reaches AVKit, DataDetectors, Reveal (via RVSelection getter), UIKitMacHelper; GPU none; Network reaches DataDetectors only via decoding NavigationActionData -> DDSecureActionContext (CoreIPCDDSecureActionContext::toID).
   - Classification rerun (234 tests, `logs/api/classify*`): only 3 WebContent crash reports (API::Object); most
     failures are silent misbehavior (ImageAnalysis data-detector highlights, WritingTools edits not applied,
     injected-bundle timeouts, `-[NSURL _lp_simplifiedDisplayString]` unrecognized in UI for DragAndDrop).
     `tools/classify_crashes.py <prefix>` maps crash reports to tests via sampled pids.
   - In progress: rerun of all 509 split-only tests on the monitored build (`logs/api/rerun509.*`).
1c. **Fix round 1 (2026-12-07 evening), all uncommitted:**
   - Rerun of the 509 split-only tests on the monitored build: 241 now pass (all the mixed-WebKit group); 268 left.
   - `libWebCoreTestSupport.dylib` links WebCore_UI/GPU/Legacy, so test WebContent processes always log those
     PROCESS SPLIT VIOLATION lines (test-only, accepted per section 2).
   - Fixes:
     (a) `Shared/Cocoa/APIObject.mm` (split only): 62 of 81 API::Object wrapper classes live in WebKit (UI) and are Nil
         elsewhere; newObject() now falls back to the generic WKObject wrapper and logs the type once. Fixes the
         `API::Object::Object()` NULL-write crash (WebExtension objects in WebContent).
     (b) Daemons: `LINKER:-export_dynamic` in WEBKIT_PROCESS_SPLIT_SETUP_DAEMON (WebKit_Shared's PushClientConnection
         receiver binds to webpushd methods by flat lookup; -dead_strip had hidden them). Fixes WebPushD*.
     (c) `page/cocoa/DragControllerCocoa.mm`: call PAL::LinkPresentationLibrary() before -[NSURL
         _lp_simplifiedDisplayString]; overrides.tsv pins LinkPresentationSoftLink.mm -> WebCore. Fixes DragAndDrop.
     (d) overrides.tsv pins VisionKitCoreSoftLink.mm -> WebCore (TextRecognitionResultCocoa.mm calls it from
         WebContent; ImageAnalysisTests) and dom/SecurityContext.cpp -> WebCore (Network parses CSP sandbox
         directives; SharedWorkerProcessPlacement).
     (e) `Tools/TestWebKitAPI/PlatformCocoa.cmake`: both test bundles get the weak-import step (object list
         `ProcessSplit/tools_<bundle>.objlist`, deliberately not *.objects). Their shared test utilities referenced
         UI-only WKContext* API as hard flat lookups (-undefined dynamic_lookup), so dlopen of the bundle failed in
         WebContent -> every C-bundle test timed out and `window.internals` was missing (GetDisplayMedia, ServiceWorker,
         PreferredAudioBufferSize, Accessibility, WillLoad, UserMessageRoundTrip, TextFieldBeginAndEdit, ...).
         Found with lldb (`process attach -n com.apple.WebKit.WebContent.Development -w`) + a dlopen probe.
   - Known gap (not fixed): IPC-testing JS in a non-UI process can't decode messages for UI receivers:
     `jsValueForDecodedMessage<>` specializations are generated into each receiver's MessageReceiver.cpp
     (messages.py:2486) and MessageArgumentDescriptions.cpp (WebKit_Shared) weak-imports them (WKBackForwardList 2).
   - Rerun of the 268 after (a)-(e): 215 pass, 53 left (`logs/api/rerun268.*`). Fix round 2:
     (f) `UIProcess/Cocoa/WebKitSwiftSoftLink.mm` (split only): WebKitSwiftLibrary() looked for libWebKitSwift.dylib
         next to the image containing it, which is now WebKit_Shared.framework -> load failed, WKIntelligence*
         classes Nil, proofreading operations never ran. Now also tries webKitFrameworkBundle()/Versions/A/Frameworks.
         Fixes WritingTools (19) + SiteIsolation proofreading (4).
     (g) `Platform/cocoa/WebPrivacyHelpers.{h,mm}` (split only): ListDataController::sharedSingleton() was inline, so
         -fvisibility-inlines-hidden gave WebKit and WebKit_Shared separate controllers; now defined out of line with
         explicit instantiations (5 controllers). Fixes link-decoration filtering (2) and RLS quirks (3).
     Audit of function-local statics duplicated across split binaries: `data/duplicated-statics.tsv` (55); only the
     ListDataController singletons were stateful bugs (rest: TZone heap specs, soft-link handles, constant caches).
     Verify run after (f)/(g): the 29 WritingTools/SiteIsolation/RLS tests all pass.
   - Remaining (24): MacTouchSupportTests 20 (`NSApplication.waitForActivation()` assertion in TestWebKitAPI:
     environment/activation, also most baseline-only failures), IPC-testing jsValue gap 3, ServiceWorker
     RemovalOfSameRegistrableDomainButDifferentOrigin 1 (Network assert on http origin with secure-context checks
     disabled; baseline never reaches it; cause unknown).
   - build-split-analysis rebuilt incrementally from the same tree (2026-12-07 ~23:00) so both builds share source.
   - **Full rerun 2026-12-08 (`logs/api/full2-*`, compare: `tools/api_compare_json.py`, `full2-compare.json`):**
     split 13093 / baseline 13087 successful of 13198. 37 split-only, 43 baseline-only, 65 both. MacTouchSupport is
     flaky in both (26 split-only, 21 baseline-only). Non-MacTouch split-only (11): IPC-testing gap 3, ServiceWorker
     assert 1, and 7 that pass 3/3 on both builds when rerun (`flaky2-*`), i.e. timeouts under load.
   - **ServiceWorker.RemovalOfSameRegistrableDomainButDifferentOrigin: FIXED; pre-existing WebKit bug, not a split
     regression.** The test disables secure-context checks, registers an http:// worker, and ends 0.5 s after its last
     SW-handled navigation; the soft update scheduled 1 s after that navigation (SWServerRegistration::softUpdateDelay)
     reaches addFetchMetadataHeaders() in SWServer.cpp, which asserted isPotentiallyTrustworthy(). The slower split
     outlives the timer; with the test's wait temporarily raised to 1.5 s the baseline asserts too (2/2). Fix: early
     return for non-trustworthy URLs (Fetch Metadata spec; same as updateRequestFetchMetadataHeaders in
     CachedResourceLoader.cpp). Split 3/3 pass; ServiceWorker+ServiceWorkers suites identical on both builds (72/74;
     the 2 failures also fail in both in the full run). Both builds rebuilt with the fix.
   - **Perf finding:** split tests run ~2-2.5x longer (e.g. 22.5 s vs 11.9 s); full run 2h18m vs 1h02m. Warm dlopen of
     WebContent's frameworks: split ~700 ms vs baseline ~120 ms (scratch/dyldmix/probe), i.e. ~0.6 s extra dyld time
     per process launch, most likely binding thousands of weak flat-namespace imports (WebKit_Shared 6138, WebCore 2413,
     ...). This causes the split-only timeouts. Mitigation = fewer cut edges / upward references; shared-cache
     behavior for flat lookups unknown.
   - **Layout tests pass 1** (17 dirs most exposed to the split, `logs/lt/pass1-dirs.txt`, 3225 tests; compare with
     `tools/lt_compare.py <split-results> <baseline-results> out.json`): split 150 unexpected vs baseline 32
     (`logs/lt/pass1b-*`). 111 split-only, classified:
     - 85 http/wpt/service-workers: the split run had no WPT server (probably a wptserve left from the stopped pass 1
       run, so run-webkit-tests didn't start one); all pass with a server.
     - 10 GPU-process crashes in one stretch of the run: not reproducible alone or in a 111-test rerun (transient).
     - 7 site-isolation/ipc tests using the IPC testing API: FIXED (below). 1 Network crash: FIXED (below).
     - 3 flaky (pass 3/3 on both builds).
   - Fixes: (h) IPC-testing JS gap: WebBackForwardListMessageReceiver.cpp stays in WebKit (Swift dispatch) and held
     the only 13 UI-only jsValueForDecodedMessage<> specializations; `Source/cmake/process-split-extract-ipc-testing.py`
     extracts its IPC_TESTING_API block into DerivedSources/ProcessSplit/WebBackForwardListMessageReceiverIPCTesting.cpp,
     compiled into WebKit_Shared (own custom target WebKitProcessSplitIPCTestingSource to avoid a Ninja cycle through
     WebCore's FINALIZE link deps). Fixes 7 layout + 3 API tests. (i) overrides.tsv pins html/URLDecomposition.cpp ->
     WebCore: URLPatternCanonical.cpp calls URLDecomposition::parsePort in Network (service worker static routes);
     was a C11 cut edge -> NULL call (found with lldb: crash in the parsePort dyld stub). 279/279 SW tests pass.
   - **Pass 1 rerun after (h)/(i)** (`logs/lt/pass1c-*`): split 10 regressions vs baseline 11; 3 split-only, of which
     2 flaky (one also crashes on baseline). **Open split-only bug:**
     http/tests/site-isolation/inspector/page/resources-finish-loading-after-reload.html: the cross-origin frame's main
     resource never gets LoadingDidFinish in the inspector frontend (fails 2/3 with the 5 s wait, 3/3 with a temporary
     20 s wait -> the event is lost, not late); the frame and its stylesheet are listed. Not investigated further
     (inspector event delivery between the frame's WebContent process and the UI process).
   - **Pass 2** (19 more dirs, `logs/lt/pass2-dirs.txt`, 5296 tests; `logs/lt/pass2-*`): split 5288 / baseline 5289 as
     expected; the only regression (fast/events/input-events-paste-rich-datatransfer.html) fails on both; split had one
     extra flaky (spinbutton dark-mode ref mismatch, passed on retry). No split-only failures.
   - Note: crash reports (.ips) are not being written for most crashes right now; use lldb
     `process attach -n <service> -w` and read `$pc`'s stub symbol.
2. **Broader testing:** full run-api-tests (split vs baseline), ideally after item 1. Optionally layout tests via
   run-webkit-tests (same nohup rule).
3. **Final report items:**
   - review list of dead files with code: `data/atoms-out/dead-files.tsv` (95 with code, 424 empty);
   - cut edges as refactoring to-dos (`split_rules.py` notes);
   - weak-import counts and launch-time cost: WebCore 2413, WebKit_Shared 6156, WebKit 51, etc.;
   - binary sizes;
   - known gaps.
4. **Known gaps:**
   - **UI loads every WebCore binary** through the WebKitLegacy re-export (accepted hole; the user said UI precision
     isn't critical).
   - **WebGPU/ANGLE/libwebrtc** load in every process because shared WebCore links them.
   - **WebKit's Swift stays in the UI binary,** so the Swift paths of IPC testing in WebKit_Shared are NULL.
   - **Statics in inline functions** are duplicated per image (`-fvisibility-inlines-hidden`); not audited.
   - **DataDetectors/system frameworks** import bundle SPI from WebKit: fixed by the re-export.
   - **Xcode and other platforms** not done; the new source files aren't in the Xcode project.
   - **Unified builds** are not supported in split mode yet (configure errors out).
   - **No PGO/order files** for the new binaries.
5. **JSC split:** deferred by the user (section 5 and `tools/split_rules_jsc_experiment.py`).

**User decisions to respect:** see sections 2/2a. Key ones:
- no commits;
- WebKitLegacy re-export kept;
- cut edges become weak imports, not source refactors;
- dead files are left out of the build and listed for review;
- one `_Legacy` bucket for WebCore;
- the test-only WebKit bucket is named WebKit_Tests;
- JSC split deferred;
- the boundary inside WebKit matters most.




## 7. JavaScriptCore split (2026-12-08/09)

**Request:** split JSC at least so that GPU doesn't link all of it (OK to skip the Network edge cut), build, test, and
visualize the breakdown.

**Analysis** (`tools/split_rules.py`, checkpoint of the rules before this: `split_rules.checkpoint-3-prejsc.py`):
- JavaScriptCore is now a split family. Its files go to `JavaScriptCore_Shared` if GPU links them, else to
  `JavaScriptCore`; nothing is dropped (`gen_split_lists.py` writes `Source/cmake/ProcessSplit/JavaScriptCore.tsv`,
  listing only the files that move).
- New cut edges, for GPU only (`NON_GPU` owners):
  - J1 (source change): JSC::initialize / populateJITOperations from the init sites.
  - J2: IPC-testing JS conversions.
  - J3: any reference to a JSC symbol defined outside `JSC_GPU_FILES`.
- GPU roots: Options::initialize/finalize and AssertNoGC (what `initializeWithoutJavaScript()` calls).
- Result: 19 JSC files plus the new InitializeWithoutJavaScript.cpp (pinned in overrides.tsv). WebCore/WebKit
  assignments are unchanged. The daemons reach no JSC file at all.
- `symgraph.json.gz` was re-extracted on 2026-12-08. Backups: `data/symgraph.pre-jsc.json.gz`,
  `data/atoms-out.pre-jsc/`, `data/pre-jsc-tsv/`.

**Why GPU needs these JSC files:**
- Yarr's ConcurrentJSLocker uses AssertNoGC in Debug.
- Yarr and ArrayBuffer read Options, which assert that they're finalized. `Options::maxRegExpStackSize()` would be 0
  uninitialized, so regexes would silently fail.
- GPU's `disableJSC()` calls `ExecutableAllocator::disableJIT()` (Lockdown hardening), so ExecutableAllocator.cpp is in
  JavaScriptCore_Shared.
- Options::initialize needs CPU.cpp and JSCConfig.cpp.

**Source changes (all uncommitted):**
- **JSC:**
  - `runtime/InitializeWithoutJavaScript.cpp` (new, in Sources.txt) adds `JSC::initializeWithoutJavaScript()`
    (declared in InitializeThreading.h): WTF::initialize, Options initialize+finalize, AssertNoGC::initialize.
- **WebCore:**
  - `WebCoreJITOperations.h` (split section): `processLoadsJavaScriptEngine()` (false in GPU) and
    `initializeJavaScriptCoreForProcess()`.
  - `populateJITOperations` and `populateDisassemblyLabels` return early in GPU.
  - Call sites: WebKit2InitializeCocoa.mm, WebCoreMainThread.cpp, SharedBufferCocoa.mm.
- **WebKit:**
  - The load monitor (`AuxiliaryProcessCocoa.mm`) flags JavaScriptCore in GPU.
  - Sandbox exceptions for both JSC frameworks in the 3 profiles.

**CMake:**
- **`Source/JavaScriptCore/ProcessSplit.cmake` (new).** `JavaScriptCore_Shared` is defined before
  WEBKIT_FRAMEWORK(JavaScriptCore), so it claims WTF, bmalloc and WebKitAdditions (`_LINKED_INTO`).
- **JavaScriptCore doesn't depend on JavaScriptCore_Shared at the target level.** JSC's codegen order-depends on every
  JSC target dependency, so a target dependency gave a Ninja cycle through the generated headers. Instead:
  - JSC drops the absorbed frameworks from its FRAMEWORKS;
  - it gets their include dirs and definitions through TARGET_PROPERTY genexes;
  - it links and re-exports JavaScriptCore_Shared with `-reexport_library <path>` plus LINK_DEPENDS on the link stamp.
- **`_WEBKIT_TARGET_LINK_FRAMEWORK` (WebKitMacros.cmake):** a target that lists the re-exporter (JavaScriptCore)
  doesn't link WTF objects again (the `<fw>_REEXPORTED_BY` property). Without this, executables would get a second
  copy of WTF.
- **Visibility:** WTF, bmalloc and JSC compile with `-fvisibility=default` in split mode. bmalloc and JSC use
  `PAS_BMALLOC_HIDDEN=0` (JSC calls libpas directly).
- **Weak imports (`PROCESS_SPLIT_ADD_WEAK_IMPORTS`):** new `OBJECT_TARGETS` / `WEAK_REGEX` options.
  - JavaScriptCore_Shared's objects are in an `.objlist`, not registered, so they don't make other binaries'
    references weak.
  - Its engine references are recognized by name (`3JSC|9Inspector|14OpaqueJS|^_JS[A-Z]`); a miss fails the link.
  - JavaScriptCore's objects are registered (JavaScriptCore.objects), so binaries without JavaScriptCore in DEPENDS
    weak-import the engine.
- **Not linking JSC:**
  - WebCore: `PROCESS_SPLIT_DONT_LINK_JAVASCRIPTCORE` (link launcher `process-split-filter-link.py
    --drop-library-regex-file`), because its object libraries need JSC's headers through WebKit::JavaScriptCore.
  - WebCore_GPU, WebKit_Shared, WebKit_GPU: their framework lists (`_WebKit_PROCESS_SPLIT_JSC_*`).
  - WebGPU and WGSLCore link JavaScriptCore_Shared only.
  - WebKit's Swift: `-disable-autolink-framework JavaScriptCore`. Before that, Swift objects in WebKit_Shared autolinked
    JSC.
- **DEPENDS:** JavaScriptCore was added to the DEPENDS of the binaries that link it (fewer weak imports), and to the
  test bundles' weak step.

**Verification:**
- Builds `logs/split-build-jsc1..5.log` (5 = final, 0 failures); `tools/check_layering.sh` now also checks the GPU
  closure.
- **API tests** (`logs/api/jsc1-split.*`, 35 suites in `jsc-suites.txt`): 797 of 803.
  - The 6 failures: 3 fail on full2-baseline too.
  - PreferredAudioBufferSize fails the same on the baseline (rerun 3x, `jsc2-*`).
  - FrameNavigationWithPrivateToken... is known flaky.
- **GPU runtime images** (`jsc3-gpu-images.txt`, vmmap): JavaScriptCore_Shared only, no JavaScriptCore (build or OS).
- **Layout pass 1** (`logs/lt/jsc1-split*`, compared with pass1b-baseline via `tools/lt_compare.py`): split 9 vs
  baseline 11.
  - Split-only: `accessibility/mac/client/absolute-position-iframe.html`, an AXIsolatedObject assertion that also
    crashed in pre-JSC pass1c (its sibling crashes on baseline).
  - Plus the inspector race below.
- **Weak imports:** WebCore 2,653 (was 2,413), WebKit_Shared 6,303, JavaScriptCore_Shared 66.

**Inspector race** (investigated by an agent; `scratch/inspector/README` and `logs/lt/inspector-*`):
- Under Site Isolation the parent's load event fires before the cross-origin iframe has loaded.
- The test attaches the inspector from onload. If the frame is still loading in its new process, the frontend never
  marks its main resource finished (NetworkManager.frameDidNavigate / `_mergeAggregatedFrameTreePayload`).
- The baseline fails identically with a 0.8 s-delayed frame. The split exposes it through its ~0.6 s slower launches.
- Test-only fix: `scratch/inspector/proposed.diff`; it passes 5/5 on both builds. Not applied.
