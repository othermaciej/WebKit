# impl-webkit: WebKit side of the process split (agent "webkit")

Worktree: ~/Work/src/split/OpenSource. Nothing committed. Everything is behind `ENABLE_PROCESS_SPLIT`. With it OFF,
the WebKit, WebProcess, webpushd and libWebKitSwift link lines match the old ones: same libraries, and the same 17
`-unexported_symbol` options on WebKit. I checked this in an OFF configure.

## Files changed
- **Source/WebKit/ProcessSplit.cmake** (new). Holds all the split logic, as macros and functions. It is included from
  CMakeLists.txt only when the option is ON.
- **Source/WebKit/CMakeLists.txt**. Hooks only:
  - includes ProcessSplit.cmake, and leaves `WebProcess/NetworkProcess/GPUProcess_LIBRARIES` empty when ON;
  - calls `WEBKIT_PROCESS_SPLIT_PARTITION_SOURCES()` right after `WEBKIT_COMPUTE_SOURCES(WebKit/WebKitPlatform)`;
  - calls `WEBKIT_PROCESS_SPLIT_DEFINE_BINARIES()` before `WEBKIT_DEFINE_AUXILIARY_PROCESSES()`;
  - calls `WEBKIT_PROCESS_SPLIT_SETUP_SERVICE()` after each XPC service's `WEBKIT_EXECUTABLE`;
  - when ON, gives WebKit_SwiftInterop its own PCH (`PREFIX_NO_CODEGEN`) instead of `REUSE_FROM WebKit`.
- **Source/WebKit/PlatformCocoa.cmake**:
  - WebKit's `-unexported_symbol` list is now the variable `WebKit_UNEXPORTED_SYMBOL_LINK_OPTIONS`, so the split
    frameworks can use it too;
  - libWebKitSwift link (split: `WEBKIT_PROCESS_SPLIT_SETUP_WEBKITSWIFT()`);
  - `WEBKIT_WEBCONTENT_VARIANT` (split: no `WebKit` link, then `SETUP_SERVICE(... WebContent)`);
  - `WEBKIT_DAEMON` (split: no `WebKit` link, then `WEBKIT_PROCESS_SPLIT_SETUP_DAEMON()`).
- **Source/cmake/ProcessSplit/overrides.tsv** (appended):
  - `UIProcess/API/Cocoa/LegacyBundleForClass.mm -> WebKit`. ObjC categories on WebKitLegacy classes
    (`+bundleForClass`) are attached at load time and have no symbol references, so the analysis put them in
    WebKit_Legacy. They are UI-process API behavior.
  - `UIProcess/WebPageProxy.cpp -> WebKit` and `DerivedSources/UIProcess/WebBackForwardListMessageReceiver.cpp ->
    WebKit`. These are Swift C++-interop callers (WebBackForwardList.swift). WebKit's Swift stays in WebKit, and
    every defined symbol in its Swift objects is hidden (`private external`; checked with `nm -m` on
    WebBackForwardList.swift.o). A caller in WebKit_Shared would get a NULL weak import even in the UI process, and
    back/forward would crash.

## Targets
- **Frameworks** (flat build dir; install name dir `${WebCore_INSTALL_NAME_DIR}` =
  /System/Library/Frameworks/WebKit.framework/Versions/A/Frameworks): `WebKit_Shared`, `WebKit_WebContent`,
  `WebKit_Network`, `WebKit_GPU`, `WebKit_InjectedBundle`, `WebKit_Legacy`.
  - Each is built through `WEBKIT_FRAMEWORK`, so it gets signing, a dSYM and the `WebKit::<name>` alias, with
    `<name>_INTERFACE_LIBRARIES=<name>`.
  - Also set: `FRAMEWORK_VERSION A`, `LINKER_LANGUAGE CXX`, `MACOSX_FRAMEWORK_IDENTIFIER com.apple.WebKit-<X>`, and an
    Info.plist from WebKit's template with the same bundle id.
  - No `-umbrella` or `-allowable_client`. ld derives the client name only up to the first `_`, so `WebKit_*` counts
    as the umbrella "WebKit" and may link WebCore. Verified with ld-27037.
- **Object libraries.** Every split binary B compiles in `B_<Group>Objs`, made with `WEBKIT_DEFINE_SUBTARGET`, so it
  inherits all of WebKit's includes, definitions and options.
  - Groups are UIProcess, WebProcess, GPUProcess, NetworkProcess, DerivedSources and the rest (`B_Objs`), in the same
    order as the existing WebKitUIProcess/... subtargets. Each file keeps the prefix header it had before (a
    standalone, `PREFIX_NO_CODEGEN` PCH).
  - Also `B_ARCObjs` (-fobjc-arc), `B_PlatformObjs` and `B_PlatformARCObjs` (the WebKitPlatform part).
  - `B_SwiftInteropObjs` (`WK_COMPILING_SWIFT_INTEROP_SUBTARGET`) is linked through an rsp plus LINK_DEPENDS, like
    WebKit_SwiftInterop, so that there is no target dependency on WebKit's Swift module.
  - The Platform object libraries are listed in the global property `WebKit_PROCESS_SPLIT_PLATFORM_OBJECT_TARGETS`.
  - Daemons get `exe_<daemon>_<Group>Objs`, registered as `exe_<daemon>`.
- **Link layering:**

  | Binary | Links (NEEDED = kept even with no referenced symbol) | Weak-import DEPENDS |
  |---|---|---|
  | WebKit (UI) | WebKit_Shared (`-reexport_library`, a link option, see below), WebCore_UI (NEEDED), WebCore, JSC, WebKitLegacy (re-exported, unchanged) | WebKit_Shared WebKitLegacy WebCore_UI WebCore |
  | WebKit_Shared | WebCore, JSC | WebCore |
  | WebKit_\<P\> | WebKit_Shared, WebCore_\<P\> (NEEDED), WebCore, JSC | WebKit_Shared WebCore_\<P\> WebCore |
  | WebKit_InjectedBundle | WebKit_WebContent, WebKit_Shared (re-exported), WebCore_WebContent, WebCore, JSC | the same |
  | WebKit_Legacy | WebKit and every WebKit_* and WebCore_* binary | all of them + WebKitLegacy |
  | XPC WebContent (+ EnhancedSecurity, CaptivePortal, Development) | WebKit_WebContent, WebKit_InjectedBundle (both NEEDED), WebKit_Shared | (none: no split objects) |
  | XPC Networking / GPU | WebKit_Network / WebKit_GPU (NEEDED), WebKit_Shared | (none) |
  | adattributiond, webpushd, webpushtool | own objects (+ WebCore's from `WEBCORE_PROCESS_SPLIT_OBJECT_TARGETS_exe:<d>`), WebKit_Shared, WebCore, JSC, WebKit's system libraries | WebKit_Shared WebCore |
  | libWebKitSwift | WebKit_Shared; weak `_OBJC_CLASS_$__WKTextPreview` | (manual) |

  - NEEDED uses the CMake `LINK_LIBRARY_OVERRIDE_<lib> NEEDED_FRAMEWORK` feature. The XPC stubs reference no symbol of
    their process framework (XPCServiceMain finds the initializer with `dlsym`). Without NEEDED,
    `-dead_strip_dylibs` would drop it, and the process code would not be loaded at launch, before the sandbox is
    applied. Likewise WebCore_\<P\> has to be loaded for WebCore's weak imports to bind.
  - WebKit links WebKit_Shared through `-reexport_library` + `add_dependencies` + LINK_DEPENDS on the link stamp, not
    `target_link_libraries`. Every WebKit subtarget copies WebKit's LINK_LIBRARIES, so WebKit_Shared's own object
    libraries would otherwise depend on WebKit_Shared (a cycle).
  - WebCore_* binaries are linked by bare name (the real link) plus the `WebKit::` alias (orders the link after code
    signing).
- **Flags.** WebKit gets `-fvisibility=default` and `WEBKIT_PROCESS_SPLIT=1`, both for C-family languages only, and
    every subtarget inherits them. The XPC stubs and daemons get `WEBKIT_PROCESS_SPLIT=1` plus
    `$<COMPILE_ONLY:WebKit>`, which keeps WebKit's compile usage requirements without linking WebKit.
- **Split framework link options:**
  - `-F<build>`, Debug `-dead_strip`, AuthKit, `-lsandbox`;
  - weak PowerLog/CoreML/NaturalLanguage/CorePrediction;
  - weak libAccessibility/libnetworkextension/libbsm, and weak libwebrtc;
  - WebKit's unexported list;
  - WebKit's system libraries.
  - `-dead_strip_dylibs` drops what a binary doesn't use.
- **Registration:**
  - `PROCESS_SPLIT_REGISTER_OBJECTS` covers every split binary, `exe_<daemon>`, and WebKit itself. WebKit's list is
    the WebKit target (its own C++ and the Swift objects) plus WebKitUIProcess/WebProcess/GPUProcess/NetworkProcess/
    Shared, WebKit_SwiftInterop, WebKitARC and WebKitPlatform(ARC), whichever of them exist.
  - Registering the WebKit SHARED target needs the file-level FINALIZE, which the coordinator has applied.
- **libWebKitSwift:**
  - Links `WebKit::WebKit_Shared` + `$<COMPILE_ONLY:WebKit>`.
  - Swift `-disable-autolink-framework` for WebKit and _WebKit_SwiftUI. Its `import WebKit` and
    `import _WebKit_SwiftUI` would otherwise autolink WebKit (UI) and bind _WKTextPreview two-level.
  - A generated `WebKitSwiftWeakImports.c` with `.weak_reference`, plus `LINKER:-U` and
    `LINKER:-weak_reference_mismatches,weak` (swiftc link).
  - Its only WebKit import, checked with nm on the analysis build's objects, is `_OBJC_CLASS_$__WKTextPreview`. Nothing
    uses _WebKit_SwiftUI symbols.
  - _WebKit_SwiftUI is UI-only API and keeps linking WebKit (it gets the Both API through the re-export). Unchanged.

## Checks (deliverable 7)
- **WebKit_INTERFACE_LINK_DEPENDS** (the service binaries): unchanged and still valid. Consumers of WebKit::WebKit,
  including WebKit_Legacy, relink when a service changes.
- **Signing:** each service signs POST_BUILD, and `WebKit_CodeSign` still depends on every `<service>_CodeSign` and on
  WebKitSwift_CodeSign. Services, daemons and the frameworks link through `WebKit::<name>` aliases, whose link stamp
  orders each link after the dependency is signed. WebKit uses LINK_DEPENDS on WebKit_Shared's stamp. The new
  frameworks are outside WebKit.framework, so WebKit_CodeSign doesn't wait for them.
- **XPCServices layout, Info.plist, entitlements, nib, sandbox profile install:** untouched. The `-dyld_env
  DYLD_FRAMEWORK_PATH=@executable_path/<to build dir>` of services and daemons finds the new frameworks, because they
  are in the build dir.
- **Sandbox profiles (no edits needed for build-dir runs):**
  - On Mac, every split framework is a load-time dependency of the stub (NEEDED), so it is mapped before the sandbox
    is applied.
  - Only post-sandbox dlopens need `file-map-executable` grants. libWebKitSwift is the precedent:
    `(literal (string-append (param "WEBKIT2_FRAMEWORK_DIR") "/WebKit.framework/Versions/A/Frameworks/libWebKitSwift.dylib"))`,
    when `WK_FRAMEWORKS_ARE_RELOCATED`.
  - libWebKitSwift must not drag in WebKit (UI). Mapping WebKit.framework's binary after the sandbox is applied would
    be denied in the relocated/build-dir case, which is one more reason for the relink.
  - Reads of the split frameworks' bundles (Info.plist, NSBundle) in the build dir are covered: WebContent and GPU
    have `allow-read-directory-and-issue-read-extensions (param "WEBKIT2_FRAMEWORK_DIR")`, and Network and webpushd
    have `(subpath (param "WEBKIT2_FRAMEWORK_DIR"))`. That param is the build dir when relocated.
  - Installed under WebKit.framework/Versions/A/Frameworks, the frameworks fall under the `/System/Library/Frameworks`
    grants.
  - What would need changing: any split binary that gets loaded lazily, e.g. if WebKit_InjectedBundle stopped being
    NEEDED and were loaded by a client bundle after sandboxing, would need a grant like
    `(subpath (string-append (param "WEBKIT2_FRAMEWORK_DIR") "/WebKit_InjectedBundle.framework"))` in
    com.apple.WebProcess.sb.in, next to the libWebKitSwift rule. A Cryptex install path would need its own grant.
- **TestIPC** used `$<TARGET_OBJECTS:WebKitPlatform>`. After the partition WebKitPlatform holds only the UI part. The
  tools agent switched TestIPC to linking the binaries.

## Validation (scratch dirs ~/Work/build-split-cfg-webkit{,-off}, deleted afterwards)
- ON (brief's flags), with the coordinator's file-level FINALIZE and -Xlinker weak imports: configure and generate
  succeed. `ninja -n all` on the generated graph (16.4k edges) reports no dependency cycle.
  - I checked these in build.ninja: WebKit_Shared (454 objects + interop rsp, JSC + WebCore); WebKit_WebContent
    (`-needed_framework WebCore_WebContent`); WebKit_InjectedBundle (`-reexport_framework WebKit_Shared`); WebKit
    (`-reexport_library WebKit_Shared`, `-needed_framework WebCore_UI`, still `-reexport_framework WebKitLegacy`);
    WebProcess and variants, Networking, GPU (NEEDED process frameworks + WebKit_Shared, no WebKit); webpushd (its
    objects + WebCore_exe_webpushd_Objects, WebKit_Shared, WebCore, JSC); libWebKitSwift (WebKit_Shared, `-U`, no
    WebKit).
  - Compile commands of split objects have `-fvisibility=default`, `WEBKIT_PROCESS_SPLIT=1` and their own PCH.
- OFF (default unified build): configure and generate succeed, and the link lines are unchanged.
- Not built (per the brief).

## Open issues / known gaps
1. **Swift stays in WebKit (UI).** 9 Swift files are assigned to WebKit_Shared (WebKit.tsv) but compiled into WebKit:
   GeneratedSerializers.swift, IPCTesterReceiverMessageReceiver.swift, Platform/IPC/MessageCheck.swift,
   Platform/IPC/SwiftCoding.swift, Platform/cocoa/WKMaterialHostingSupport.swift, Shared/Concurrency+Extras.swift,
   Shared/IPCTesterReceiver.swift, Shared/Model/WKStageModeOrbitSimulator.swift, UIProcess/StdlibExtras.swift.
   Configure reports 11 because two of them are listed twice.
   - Runtime risk: their code only exists where WebKit (UI) is loaded.
   - Worse, WebKit's Swift symbols are hidden, so C++ interop callers outside WebKit can't bind them in any process.
   - The interop sources still in WebKit_Shared are IPCTester.cpp, IPCTesterReceiverMessageReceiver.cpp and
     IPCTestingAPI.cpp. Their Swift paths (the IPC-testing Swift receiver/serializers) are NULL weak imports
     everywhere; the rest of those files works. These are testing features.
   - Real fixes: export Swift internal symbols, or give Swift its own module per binary.
2. **WebPageProxy.cpp was Shared in the analysis** (reached by "UI, WebContent, Test"). I pinned it to WebKit for the
   Swift reason above. Whatever WebContent-side code references WebPageProxy symbols now gets NULL weak imports there.
   That is fail-closed and presumably never runs, but the analysis edge that reaches it should be reviewed (a likely
   cut-edge or over-inclusion).
3. **The libWebKitSwift weak import is hand-maintained** (`_WKTextPreview` only). If libWebKitSwift starts using
   another UI-only symbol, its link fails visibly (undefined symbol), which is safe.
4. **WebKit_InjectedBundle in client bundles:** WebKit doesn't re-export it, so client bundles that link WebKit
   won't resolve bundle SPI. That is the known HANDOFF item; in-tree bundles were switched by the tools agent.
5. **Duplicate PCHs:** each split object library builds its own standalone PCH (up to 6 groups x 2 languages per
   binary). That costs compile time. They can't REUSE_FROM WebKit's subtargets: those may not exist in split mode,
   and REUSE adds target dependencies.
6. **No PGO profile** for the split frameworks (WebKit keeps `WEBKIT_TARGET_USE_PGO`).
7. **Installed layout:** the frameworks sit only in the flat build dir, not nested in WebKit.framework.
8. **Unified builds** are rejected (FATAL_ERROR) in split mode, because the assignment is per file.
9. **IPCTestingAPIDecoding.cpp** (new, from the source agent) is not added to WebKit_SWIFT_INTEROP_SOURCES. It doesn't
   include WebKit-Swift.h, so this is optional.
