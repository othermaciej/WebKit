# Process split: implementation brief (shared by all implementation agents)

Read ~/Work/split-notes/HANDOFF.md (sections 1-3b) for the goal and the user's decisions, and
~/Work/split-notes/cmake-mechanics.md for how the Mac CMake build works. This brief is the contract between the
agents working in parallel on disjoint files in the SAME worktree: ~/Work/src/split/OpenSource (Internal at
~/Work/src/split/Internal).

## Ground rules
- Do not commit. Do not touch ~/Work/build, ~/Work/src/Safari, any sr-* tree, or ~/Work/build-split (the
  coordinator runs the real build there). Treat ~/Work/build-split-analysis as read-only (you may read its
  compile_commands.json and run compile commands from it with `-fsyntax-only` for syntax checks).
- Only edit the files your task owns (listed in your prompt). If you need a change in another agent's file, write
  it in your notes file and tell the coordinator.
- Everything new is behind `ENABLE_PROCESS_SPLIT` (CMake option, default OFF) so the normal build is unchanged.
  Source (C++/ObjC) changes must keep working with the option OFF too (prefer changes that are correct in both
  modes; otherwise use the compile definition `WEBKIT_PROCESS_SPLIT`, which the WebKit/WebCore CMake agents add when
  the option is ON).
- Keep notes of what you changed, why, and anything unresolved in ~/Work/split-notes/impl-<your-name>.md.
- To validate CMake, configure in your own scratch dir (never a shared one):
  `mkdir -p ~/Work/build-split-cfg-<you> && cd ~/Work/build-split-cfg-<you> && xcrun --sdk macosx.internal cmake
  -DPORT=Cocoa -DCMAKE_OSX_SYSROOT=macosx.internal -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Debug -G Ninja
  -DCMAKE_MAKE_PROGRAM=$HOME/Work/src/split/OpenSource/Source/cmake/ninja-wrapper -DDEVELOPER_MODE=ON
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DENABLE_PROCESS_SPLIT=ON -DENABLE_UNIFIED_BUILDS=OFF -DUSE_PCH_CODEGEN=OFF
  ~/Work/src/split/OpenSource` (configure only; do not run ninja builds, disk space is tight). Delete the scratch dir
  when done. Configures by other agents may fail because of in-progress edits in files you don't own; report, don't fix.

## The design
Binaries (all frameworks are built into the flat build dir like today; install-name dir for every new framework:
`/System/Library/Frameworks/WebKit.framework/Versions/A/Frameworks`, like WebCore's):
- `WebCore` = WebCore's shared binary (keeps the name, bundle id com.apple.WebCore, Resources, modulemaps, Swift
  module, `<WebCore/...>` headers). Contains PAL objects assigned to it.
- `WebCore_UI`, `WebCore_WebContent`, `WebCore_Network`, `WebCore_GPU`: WebCore (+PAL) code only that process runs.
- `WebCore_Legacy`: WebCore code only WebKitLegacy and/or tests need.
- `WebKit` = UI process binary (public API, keeps everything that makes it WebKit.framework: name, bundle id,
  headers, Resources incl. sandbox profiles, XPCServices dir, Swift module, re-export of WebKitLegacy).
- `WebKit_Shared`, `WebKit_WebContent`, `WebKit_Network`, `WebKit_GPU`.
- `WebKit_InjectedBundle`: bundle-only SPI (WebProcess/InjectedBundle/API/**, WKWebProcessPlugIn*, WKBundle*).
  Headers stay in WebKit.framework. NOT re-exported by WebKit (dyld would load it into the UI process). Placed in
  the build dir like the others (nesting inside WebKit.framework/Versions/A/Frameworks can come later).
- `WebKit_Legacy`: WebKit code only tests need.
- Daemon-only code (`exe:adattributiond`, `exe:webpushd`, `exe:webpushtool`) is compiled into that executable.
- JavaScriptCore.framework (with WTF, bmalloc) is NOT split (deferred). WebGPU, ANGLE, libwebrtc, dav1d unchanged.
- Dead files (binary `dead`) are not compiled at all.

Link layering (a binary links only these; everything else it needs comes as weak imports, see below):
- WebCore: JavaScriptCore (+ what WebCore links today: WebGPU, ANGLE/libwebrtc weak, system frameworks).
- WebCore_<P>: WebCore, JavaScriptCore. WebCore_Legacy: WebCore + all WebCore_<P>.
- WebKit_Shared: WebCore, JavaScriptCore.
- WebKit_<P>: WebKit_Shared, WebCore_<P>, WebCore, JavaScriptCore.
- WebKit (UI): WebKit_Shared, WebCore_UI, WebCore, JavaScriptCore; re-exports WebKit_Shared (clients use the
  "Both" C/ObjC API that lives there: WKString, WKArray, WKNS*...) and WebKitLegacy (accepted hole).
- WebKit_InjectedBundle: WebKit_WebContent, WebKit_Shared (re-exported, for the Both API), WebCore_WebContent,
  WebCore, JavaScriptCore.
- WebKit_Legacy: everything above.
- XPC stubs: WebContent (+variants) -> WebKit_WebContent and WebKit_InjectedBundle; Networking -> WebKit_Network;
  GPU -> WebKit_GPU. None links WebKit (UI).
- Daemons: their own split objects + WebKit_Shared, WebCore, JavaScriptCore.
- WebKitLegacy: WebCore + all WebCore_* binaries (it is single-process; it may use anything).
- Tools/tests: link whatever they need, including all split binaries. Injected bundles (WebKitTestRunner's
  TestRunnerInjectedBundle, TestWebKitAPI's bundles) link WebKit_InjectedBundle (+WebKit_Shared via re-export)
  instead of WebKit.
- Use `-dead_strip_dylibs` (already global) so unused system frameworks drop out per binary.

Upward references (shared code -> one process's code) are fine by construction: the analysis guarantees they only
run in that process. They become weak flat-namespace imports, computed at link time by
`PROCESS_SPLIT_ADD_WEAK_IMPORTS` (Source/cmake/WebKitProcessSplit.cmake, script
Source/cmake/process-split-weak-imports.py). Verified working with ld-prime (/tmp/weaktest).

Visibility: when ENABLE_PROCESS_SPLIT is ON, WebCore, PAL and WebKit objects (and all their subtargets) must be
compiled with `-fvisibility=default` (append to the target's compile options so it overrides the global
`-fvisibility=hidden`); keep `-fvisibility-inlines-hidden`. Keep existing `-unexported_symbols_list` files.

## The assignment data and helper API (already written by the coordinator)
- `Source/cmake/ProcessSplit/WebCore.tsv`, `WebKit.tsv`: `<key>\t<binary>`; key = SRC/<path from OpenSource>,
  BUILD/<path from build dir> (generated sources, e.g. BUILD/WebCore/DerivedSources/JSNode.cpp), INTERNAL/<...>.
  Unlisted sources go to the home binary (WebCore / WebKit). `overrides.tsv` is applied last (put pins there,
  e.g. a file whose `+[NSBundle bundleForClass:]` must find a particular framework).
- `Source/cmake/ProcessSplit/dead-symbols.txt`: symbols defined only in dead files (weak-import candidates).
- `Source/cmake/WebKitProcessSplit.cmake` (included from OptionsCocoa.cmake when the option is ON):
  - `PROCESS_SPLIT_PARTITION(<Framework> <home> <listvar> <suffix>)`: call after the source list is final
    (e.g. after WEBKIT_COMPUTE_SOURCES; with ENABLE_UNIFIED_BUILDS=OFF the lists hold individual files). Keeps the
    home binary's files in <listvar>, drops dead ones, and fills `PROCESS_SPLIT_<Binary>_<suffix>` and
    `PROCESS_SPLIT_<Framework>_BINARIES`. Call it for every list that holds compiled sources (SOURCES,
    ARC_SOURCES, C_SOURCES, SWIFT_INTEROP_SOURCES, WebKitPlatform_SOURCES, PAL's sources, ...), each with its own
    suffix, so you can build per-binary subtargets with the right flags.
  - `PROCESS_SPLIT_REGISTER_OBJECTS(<binary> <object targets...>)`: once per binary (incl. the home binaries and
    daemon `exe_<name>` object libraries), with ALL object library targets whose objects go into it.
  - `PROCESS_SPLIT_ADD_WEAK_IMPORTS(<target> BINARY <binary> DEPENDS <split binaries it links, transitively>)`:
    on every split framework and on daemon executables that contain split objects.
  - Implementation pattern for a split binary B of framework F: `WEBKIT_DEFINE_SUBTARGET(<B>Objs F <files>)`
    (inherits F's includes/defines/options), a prefix header via `WEBKIT_ADD_PREFIX_HEADER(...)` if useful (no
    codegen), then a SHARED framework target B (WEBKIT_FRAMEWORK_DECLARE / WEBKIT_FRAMEWORK, or a hand-written
    add_library(... SHARED) with FRAMEWORK properties) whose sources are `$<TARGET_OBJECTS:<B>Objs>` (the
    WebKitPlatform pattern) plus the right link libraries, install name, Info.plist (bundle id
    com.apple.<B with _ replaced by ->, e.g. com.apple.WebCore-UI) and code signing like its parent.
  - Do NOT keep the existing per-directory subtargets (WebCoreStyle, WebKitUIProcess, ...) linking into the home
    binary for files assigned elsewhere: partition first, then either keep per-directory subtargets for the home
    binary's remaining files or replace them; whatever is simplest and correct.
- Swift: a Swift module must stay in one binary. Keep all of WebKit's Swift in the WebKit (UI) target and all of
  WebCore's/PAL's Swift where it is today unless you find a clean way; list Swift files assigned elsewhere
  (WebKit.tsv has ~9 with WebKit_Shared) in your notes as a known gap with their runtime risk.

## Known runtime/semantic issues and who handles them
- Source changes (agent "source"): XPC service initializer lookup, aux-process WebKit.framework anchors and
  `com.apple.WebKit` bundle-identifier lookups in non-UI code, WKMain.mm split, IPCTestingAPI decoding split,
  WKInspectorViewController resource URL helper.
- WebCore JIT operation registration is per image (Debug): agent "webcore" makes every WebCore binary that defines
  JIT operations (domjit/*, bindings) register its own `__jsc_ops` section.
- libWebKitSwift links WebKit (UI) but is dlopened in GPU/WebContent: agent "webkit" relinks it against
  WebKit_Shared (weak-import the UI-only `_WKTextPreview` class).
