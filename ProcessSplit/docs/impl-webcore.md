# impl-webcore: WebCore/PAL side of the process split (agent "webcore")

Everything is behind `ENABLE_PROCESS_SPLIT`. When the option is OFF, the build should be unchanged.
- The two refactors listed below generate the same targets with the same flags.
- The two bundle-lookup source fixes are correct in both modes.

## Files changed

- `Source/WebCore/PAL/pal/CMakeLists.txt`: partitions PAL, defines the PAL_<binary> object libraries, and sets
  visibility and the define.
- `Source/WebCore/CMakeLists.txt`:
  - checks and settings for split mode;
  - partitions WebCore;
  - the table of subtarget groups;
  - per-binary object libraries;
  - generated JIT stubs;
  - daemon objects;
  - registration and weak imports for WebCore;
  - `WebCoreGeneratedSources` from the full source list;
  - no umbrella or allowable_client in split mode.
- `Source/WebCore/PlatformCocoa.cmake`:
  - `_WEBCORE_DEFINE_PROCESS_SPLIT_FRAMEWORK` / `WEBCORE_DEFINE_PROCESS_SPLIT_FRAMEWORKS`;
  - WebCoreTestSupport links all `WebCore_*`;
  - a comment on the force_load of PAL.
- `Source/WebCore/bindings/js/WebCoreJITOperations.{h,cpp}`: per-image JIT operation registration.
- `Source/WebCore/rendering/cocoa/RenderThemeCocoa.mm` and `Source/WebCore/platform/audio/cocoa/AudioBusCocoa.mm`:
  resources are now found with `[NSBundle bundleWithIdentifier:@"com.apple.WebCore"]` instead of
  `bundleForClass:` on a marker class in the file. The unused marker classes were removed.
- `Source/cmake/ProcessSplit/overrides.tsv`: appended pins for `WebCoreJITOperations.cpp` and `SwiftStubInterop.cpp`
  (both go to WebCore).

## Targets

| Target | Kind | Notes |
|---|---|---|
| `WebCore` | SHARED, unchanged name | The shared binary. Keeps headers, Resources, bundle id, Swift module, PCH base, Swift objects and its own `__jsc_ops` registration. |
| `WebCore_UI`, `WebCore_WebContent`, `WebCore_Network`, `WebCore_GPU`, `WebCore_Legacy` | SHARED frameworks | See the per-framework settings below. |
| Aliases `WebKit::WebCore_UI` etc. | INTERFACE (`<T>_PostBuild`) | `<T>_INTERFACE_LIBRARIES = <T>`, so linking the alias links the framework. Listing `WebCore_UI` in a consumer's `_FRAMEWORKS` also works: `<T>_LINKED_INTO` is a global property, and `<T>_LIBRARY_TYPE=SHARED` is set with PARENT_SCOPE (visible in Source/WebKitLegacy, Source/WebKit and Tools). |
| `WebCoreObjects` | OBJECT | The shared binary's sources that no per-directory subtarget claims. Owns a WebCorePrefix.h PCH (CXX and OBJCXX, no codegen). |
| `WebCoreJSBindings`, `WebCoreStyle`, `WebCoreDOMAndRendering`, `WebCoreInspector`, `WebCoreAVFoundation` | OBJECT (existing) | Now hold only files assigned to WebCore. |
| `<B>_<Group>`, `<B>_Objects` | OBJECT | The objects of split binary B, grouped like WebCore's subtargets. Each one reuses the PCH of the matching WebCore subtarget, or of `WebCoreObjects`. |
| `PAL_WebCore_UI`, `PAL_WebCore_WebContent`, `PAL_WebCore_GPU`, `PAL_WebCore_Legacy` | OBJECT | PAL objects of each binary, reusing PAL's PCH. There is no `PAL_WebCore_Network`: Network has no PAL files. |
| `WebCore_exe_webpushd_Objects` | OBJECT | The 4 WebCore files assigned to `exe:webpushd`. |

Per-framework settings of the five new frameworks:
- Install name dir: `/System/Library/Frameworks/WebKit.framework/Versions/A/Frameworks`. FRAMEWORK_VERSION A.
- Info.plist from `WebCore/Info.plist`, with bundle id `com.apple.WebCore-UI` etc.
- Code signing and dSYM through `WEBKIT_FRAMEWORK`.
- Link options: `WebCore.unexp`, `-weak-lxslt`, `-weak_framework BrowserEngineKit`, weak libwebrtc, and the ANGLE
  WEAK_LIBRARY override.
- Link: `WebCore_FRAMEWORKS` (JavaScriptCore, WebGPU, and PAL, which resolves to WebCore) plus WebCore.
  WebCore_Legacy also links the four process frameworks.
- System libraries: a copy of `WebCore_LIBRARIES`; `-dead_strip_dylibs` drops unused ones.

Configured counts (objects per binary, from `ProcessSplit/*.objects`):

| Binary | Objects | Includes |
|---|---|---|
| WebCore | 1181 | PAL and PAL_SwiftInterop |
| WebCore_WebContent | 4776 | |
| WebCore_UI | 102 | |
| WebCore_Legacy | 47 | |
| WebCore_Network | 45 | |
| WebCore_GPU | 24 | |

- Each count includes the generated JIT stub and the PAL objects of that binary.
- No object is in two binaries.
- Compared with the analysis build, every non-dead object is accounted for. The only difference is the webpushd
  objects, which are intentionally not registered by me (see below).

## How it works

- **Partitioning:**
  - `PROCESS_SPLIT_PARTITION(WebCore WebCore WebCore_SOURCES SOURCES)` runs right after `WEBKIT_COMPUTE_SOURCES`.
  - PAL calls it in its own directory, on `PAL_SOURCES` and `PAL_SWIFT_INTEROP_SOURCES`. PAL's assignments live in
    WebCore.tsv.
  - `WebCore_SWIFT_INTEROP_SOURCES` is partitioned too. Configure fails if an interop file is assigned outside
    WebCore, because the Swift module stays in WebCore.
  - The WebCore and PAL ARC/C lists are empty in non-unified Cocoa builds (they are not compiled in either mode).
    Configure fails if they are ever non-empty.
- **Split mode requires** `ENABLE_UNIFIED_BUILDS=OFF` and `USE_PCH_CODEGEN=OFF`. Configure fails otherwise, because
  the split objects reuse PCHs whose codegen objects are linked only into WebCore.
- **Visibility and define:** WebCore and PAL get `-fvisibility=default` (after the global hidden flag) and the
  define `WEBKIT_PROCESS_SPLIT`. Subtargets inherit both through `$<TARGET_PROPERTY:WebCore,...>`, so every WebCore
  and PAL object, in every binary, has identical flags and the PCHs stay valid.
- **No target reuses the PCH of the `WebCore` SHARED target.** REUSE_FROM adds a target dependency, and
  `PROCESS_SPLIT_FINALIZE` makes WebCore depend on every registered object target, so that would be a cycle.
  - This is why `WebCoreObjects` has its own PCH.
  - In split mode, `WebCore_SwiftInterop` reuses the PCH of `WebCoreObjects` instead of WebCore's.
  - The chained subtarget PCHs still chain from WebCore's PCH file. That is a file dependency, which is fine.
- **PAL singleton:**
  - libPAL.a now contains only the PAL objects assigned to WebCore, and WebCore still force-loads it. Force-loading
    is needed because shared PAL code may be referenced only by the split binaries.
  - Every other PAL object is compiled once, in `PAL_<B>`, and linked only into B.
  - So each PAL object is in exactly one binary.
  - The split frameworks have libPAL.a only as an order-only dependency (from FINALIZE), not as a link input. I
    verified this in build.ninja.
- **Umbrella:** in split mode WebCore no longer gets `-umbrella,WebKit` or the `-allowable_client` list. Those
  options restrict who may link WebCore, and the new WebKit_* and WebCore_* frameworks all need to. Today's WebKit
  does not re-export WebCore (checked in ~/Work/build/Debug), so nothing depends on the umbrella. The new
  frameworks have no client restriction either.
- **Registration:**
  - `PROCESS_SPLIT_REGISTER_OBJECTS(WebCore <WebCore subtargets> WebCoreObjects WebCore_SwiftInterop PAL PAL_SwiftInterop)`.
  - Each B registers `<B>_*` and `PAL_<B>`.
  - Weak imports:
    - `PROCESS_SPLIT_ADD_WEAK_IMPORTS(WebCore BINARY WebCore DEPENDS)` (DEPENDS is empty);
    - `WebCore_<P>` uses DEPENDS WebCore;
    - `WebCore_Legacy` uses DEPENDS WebCore WebCore_UI WebCore_WebContent WebCore_Network WebCore_GPU.
  - Objects that are compiled into the WebCore target itself, not into an OBJECT library, are not registered:
    `SwiftStub.swift`, the Swift rebuild trigger and `WebCore_pch_obj.*`. Nothing references them across binaries.
- **Daemon objects:** `WebCore_exe_webpushd_Objects` is listed in the global property
  `WEBCORE_PROCESS_SPLIT_OBJECT_TARGETS_exe:webpushd`. **The WebKit side must:**
  - add `$<TARGET_OBJECTS:...>` of every target in that property to exe:webpushd;
  - include those targets in its `PROCESS_SPLIT_REGISTER_OBJECTS(exe_webpushd ...)` call;
  - read the property after Source/WebCore has been configured (it always is).
- **WebCoreTestSupport:** links WebCore and all five `WebCore_*` (tests may use code of any process). The tools
  agent's bug report about the `WebKit::<binary>` aliases linking nothing is fixed: `<T>_INTERFACE_LIBRARIES` is now
  set.

## JIT operations (deliverable 4)

- **How the section is found today:** `section$start/end$__DATA_CONST$__jsc_ops` are linker-synthesized symbols, so
  they resolve to the section of whichever image is being linked.
- **Which objects have `__jsc_ops`:** in the analysis build, only SelectorCompiler.cpp, domjit/JSDocumentDOMJIT.cpp,
  domjit/JSImageDataDOMJIT.cpp and the generated JSDocument / JSDocumentFragment / JSElement.cpp. All of them are
  assigned to WebCore_WebContent. Host functions are not annotated in this tree.
- **What changed:**
  - **Per-image function:** `WebCoreJITOperations.h` defines, under `WEBKIT_PROCESS_SPLIT`:
    - `WEBCORE_FOR_EACH_PROCESS_SPLIT_IMAGE` (the five images);
    - `WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_JIT_OPERATIONS(image)`, which defines exported `extern "C"`
      `<image>_populateJITOperations()` and `<image>_populateDisassemblyLabels()` (each under its ENABLE) on that
      image's own section symbols.
  - **Generated stubs:** CMake generates `DerivedSources/ProcessSplit/<image>JITOperations.cpp`, a three-line stub
    that invokes the macro. It is compiled into every split framework, including those that have no JIT operations
    today: ld synthesizes an empty section, so they stay correct if the assignment changes.
  - **WebCore's side:** `WebCore::populateJITOperations()` and `populateDisassemblyLabels()` (in WebCore) declare those
    functions with `__attribute__((weak_import))` and call each non-null one inside their existing `call_once`.
    PROCESS_SPLIT_ADD_WEAK_IMPORTS turns the references into flat weak imports. They bind in processes that load the
    image (WebContent, WebKitLegacy clients, tests) and are NULL elsewhere.
- **Timing:** unchanged. Every existing caller of `WebCore::populateJITOperations()` already runs after
  `JSC::initialize()` and before Config freezes. All images are linked, not dlopened, so they are bound by then.
- **No static initializers.**
- **Verified:** `-fsyntax-only` passes in both modes for WebCoreJITOperations.cpp, the stub, RenderThemeCocoa.mm and
  AudioBusCocoa.mm, using the analysis compile commands (the split mode adds `-DWEBKIT_PROCESS_SPLIT`). I also
  compiled to /tmp objects:
  - WebCoreJITOperations.o has `(undefined) weak external _WebCore_*_populateJITOperations`;
  - the stub defines `_WebCore_WebContent_populateJITOperations` on `section$start/end`.
  - The analysis build has JIT_OPERATION_DISASSEMBLY off, so only the validation path was exercised.
- WebCoreTestSupport keeps its own registration, unchanged.

## Single-image assumptions (deliverable 5)

- `bundleForClass:` on a WebCore class:
  - PlatformResourceCocoa.mm: the coordinator's pin to WebCore stays.
  - AudioBusCocoa.mm and RenderThemeCocoa.mm (both WebContent): fixed in the source with the bundle-id lookup,
    which is the same thing LocalizedStrings, WebCoreTextAttachment.mm and ContentFilter.cpp already do.
  - Internals.mm uses `NSClassFromString(@"WebCoreBundleFinder")`, which works because that class is pinned.
- `class_getImageName`, dladdr, `RTLD_SELF`, other `__attribute__((section))` uses, `_dyld_*` and `getsectiondata`:
  none in WebCore or PAL.
- `section$start`: only the JIT operation code above, plus WebCoreTestSupport (not split).
- Internal `IOSurfaceAdditionsBefore.mm` dlopens `@loader_path/...libWebKitIOSurfaceContext.dylib`. Its three
  includers (GraphicsContextCG.cpp, ImageBufferIOSurfaceBackend.cpp, IOSurface.mm) are all assigned to WebCore, so
  nothing changes. If any of them moves:
  - from the flat build dir it still resolves through `../../../`;
  - the installed layout would break.

## Open issues

1. **Configure is currently blocked by WebKit-side files**, not mine.
   - Earlier, `WEBKIT_PROCESS_SPLIT_SETUP_WEBKITSWIFT` was undefined.
   - Now there is a target cycle: WebCore -> (FINALIZE) WebKit_SwiftInterop / WebKit_Shared objects -> WebKit -> WebCore.
   - Cause: a registered WebKit object target uses REUSE_FROM on the WebKit SHARED target. This is the same issue I
     fixed for WebCore. I reported it to the coordinator.
   - My part configured and generated cleanly in ~/Work/build-split-cfg-webcore before those edits; I inspected
     build.ninja there.
   - I could not regenerate after the last change (`<T>_INTERFACE_LIBRARIES`), so WebCoreTestSupport's link line with
     all `WebCore_*` is unverified in build.ninja. The fix is the same pattern WebCore uses.
2. **Private static libraries are not linked into the split frameworks.** WebCore links dav1d (and WebMParser when
   libwebrtc is off) privately, and those are not given to the split frameworks. Today the only dav1d user,
   LibWebRTCDav1dDecoder.cpp, is in WebCore. If a user moves, its link fails visibly; fix by adding the library to
   that binary.
3. **Debug info:** the reused subtarget PCHs are built with `-fpch-debuginfo`. Their `*_pch_obj` objects (debug
   info only, since codegen is off) are linked only into the binary that owns the PCH (WebCore, or WebCoreObjects ->
   WebCore). So the split binaries may lack some type debug info in lldb. This does not affect correctness.
4. **No PGO or order file** for the split frameworks (profiles are keyed by name, and the objects differ anyway).
5. **Installed layout:** the new frameworks are only placed in the flat build dir, like the brief says. Nothing
   nests them inside WebKit.framework/Versions/A/Frameworks yet.
6. **Header-inline statics fork per image** (cmake-mechanics §7.4). Not audited here. It now applies to every WebCore
   image boundary, e.g. `UserAgentStyle::sheets()`, the SVG property registries, and the `TimingFunction` singletons.
7. `WebCore_PROCESS_SPLIT_BINARIES` and `WEBCORE_FOR_EACH_PROCESS_SPLIT_IMAGE` both hard-code the five names. A new
   binary in WebCore.tsv makes configure fail ("unknown WebCore binary") until both are updated.
