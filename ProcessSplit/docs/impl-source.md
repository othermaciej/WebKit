# impl-source: source changes for the process split

Worktree: ~/Work/src/split/OpenSource. Nothing committed. No `#if WEBKIT_PROCESS_SPLIT` was needed: every change is
correct with ENABLE_PROCESS_SPLIT ON and OFF.

## Requests for other agents / coordinator
1. **coordinator (overrides.tsv), required:** add
   `SRC/Source/WebKit/Shared/Cocoa/WebKitFrameworkBundle.mm<TAB>WebKit_Shared`.
   It is a new file, so WebKit.tsv doesn't list it, and unlisted files go to WebKit (UI). If it lands in the UI binary,
   every non-UI caller gets a null weak import and crashes during sandbox setup. Its fallback logic also uses
   `dladdr` on its own code, so it has to live in WebKit_Shared (or in WebKit itself when the split is OFF).
   The other new files are already in WebKit.tsv: WKMainAdAttributionDaemon.mm -> exe:adattributiond,
   WKMainWebPushDaemon.mm -> exe:webpushd, WKMainWebPushTool.mm -> exe:webpushtool,
   IPCTestingAPIDecoding.cpp -> WebKit_Shared. WebInspectorResourceURL.h is header-only, so it needs no entry.
2. **webkit agent (CMakeLists.txt), optional:** IPCTestingAPI.cpp is in `WebKit_SWIFT_INTEROP_SOURCES`
   (CMakeLists.txt:999-1008) only because it includes WebKit-Swift.h. That header is the only thing
   `WK_COMPILING_SWIFT_INTEROP_SUBTARGET` gates. IPCTestingAPIDecoding.cpp doesn't include it, so it builds as a
   normal WebKit source from Sources.txt with the same `ENABLE(IPC_TESTING_API)` guard. I syntax-checked it with both
   the WebKit_SwiftInterop command and a plain WebKitWebProcess command. If you want exact parity, add
   `WebProcess/WebPage/IPCTestingAPIDecoding.cpp` to that list. It works either way.
3. **webkit agent (PlatformCocoa.cmake), optional, iOS CMake only:** PlatformCocoa.cmake:134 lists
   `Shared/API/Cocoa/WKMain.mm` in WebKit_SOURCES as well. On macOS that duplicates SourcesCMakeCocoa.txt and gets
   deduplicated. For iOS CMake parity, add the three WKMain*.mm files next to it. macOS doesn't need this.
4. **Xcode build (out of scope, but note):** Xcode compiles WKMain.mm straight from WebKit.xcodeproj (it is only in
   the CMake-only SourcesCMakeCocoa.txt). Until the three WKMain*.mm files are added to the pbxproj, Xcode builds
   will be missing WKAdAttributionDaemonMain, WKWebPushDaemonMain and WKWebPushToolMain, which breaks the daemon
   links. The new headers (WebKitFrameworkBundle.h, WebInspectorResourceURL.h) are also not in the pbxproj.
   WebKitFrameworkBundle.mm and IPCTestingAPIDecoding.cpp reach Xcode through the unified Sources*.txt.
5. Sandbox profiles still need map-executable grants for the new dylibs (roots.md §4.2 (not in the public version), last bullet). That is not a
   source change I own. `WEBKIT2_FRAMEWORK_DIR` still points at WebKit.framework (see below).

## Changes

### New: WebKit.framework bundle helper
- `Shared/Cocoa/WebKitFrameworkBundle.h` (new): declares `RetainPtr<NSBundle> WebKit::webKitFrameworkBundle()` and
  `RetainPtr<CFBundleRef> WebKit::webKitFrameworkCFBundle()`. The header is C++-safe, for .cpp callers.
- `Shared/Cocoa/WebKitFrameworkBundle.mm` (new, ARC; `SourcesCocoa.txt:210`): computes the bundle once
  (NeverDestroyed). Lookup order:
  1. `NSClassFromString(@"WKWebView")` is present: `+[NSBundle bundleForClass:]`, exactly as before. This branch is
     taken in the UI process, and in every process when the split is OFF, so OFF behavior is unchanged.
  2. `dladdr` on the helper's own code finds the image path. When the split is ON this is WebKit_Shared:
     - Installed layout: the innermost `WebKit.framework` component of the path
       (`.../WebKit.framework/Versions/A/Frameworks/WebKit_Shared.framework/...`).
     - Build-dir layout: the split frameworks sit next to WebKit.framework, so it uses
       `<dir of the X.framework>/WebKit.framework`.
  3. The main bundle path contains `WebKit.framework`. XPC services live in WebKit.framework/Versions/A/XPCServices,
     also in the CMake build dir.
  4. `+[NSBundle bundleWithIdentifier:@"com.apple.WebKit"]`, then `/System/Library/Frameworks/WebKit.framework`.
  - `webKitFrameworkCFBundle()` calls `CFBundleCreate` on the bundle URL. This returns the existing CFBundle and does
    not load the executable.
  - It is thread-safe (static init), so TextExtractionFilter can call it from its work queue.

### Deliverable 1: XPC bootstrap
- `Shared/EntryPointUtilities/Cocoa/XPCService/XPCServiceMain.mm:36` (`#import <dlfcn.h>`) and `:238-249`. The
  `<Process>ServiceInitializer` lookup now tries `dlsym(RTLD_DEFAULT, name)` first. Only if that fails does it fall
  back to the old CFBundleGetBundleWithIdentifier("com.apple.WebKit") / /System path + CFBundleGetFunctionPointerForName.
  - OFF: the stub links WebKit and the initializer is exported from it (`extern "C" WK_EXPORT`), so dlsym finds the
    same function as before.
  - ON: dlsym finds it in WebKit_WebContent / WebKit_Network / WebKit_GPU, which the stub links. WebKit.framework's
    binary is never loaded.
  - Caveat: the fallback only runs on the failure path. With the split ON it would load WebKit's UI binary through
    CFBundleGetFunctionPointerForName, which can't find the initializer there anyway, and the process exits as before.

### Deliverable 2: WebKit.framework anchors in non-UI code
- `Shared/mac/AuxiliaryProcessMac.mm:37` (import), `:504-509`: `webKit2BundleSingleton()` now returns
  `webKitFrameworkBundle()` (a RetainPtr) instead of `bundleForClass:NSClassFromString(@"WKWebView")`.
  - Callers: `:515` (default sandbox profile path) and `:647,655` (WEBKIT2_FRAMEWORK_DIR and the relocated case), now
    written as `[x bundlePath]`.
  - OFF: same bundle (step 1). ON: WebKit.framework is found through WebKit_Shared's path or the XPC bundle path, so
    the profile lookup and WEBKIT2_FRAMEWORK_DIR still point at WebKit.framework, not at the service's main bundle.
- `Shared/Cocoa/AuxiliaryProcessCocoa.mm:34`: dropped the `WKWebView.h` import and added the helper import.
  `:476-481`: `isSystemWebKit()` now tests `[webKitFrameworkBundle() bundlePath]` against the
  /Library/Apple/System/ and systemDirectoryPath prefixes instead of `class_getImageName([WKWebView class])`.
  - The old code referenced the WKWebView class symbol directly. With the split ON that would become a weak import,
    nil outside the UI, and isSystemWebKit would always be false in Network (NetworkCacheStorage.cpp:312).
  - The bundle path and the image path share the same prefix (shared cache, Cryptex and staged paths alike), so the
    result is unchanged when the split is OFF and in the UI (ProcessLauncherCocoa.mm:437, WebProcessProxyMac.mm:48).
- `WebProcess/cocoa/WebProcessCocoa.mm:50` (import), `:1033` (macOS WebContent sandbox profile), `:1043` (simulator
  sandbox): use `webKitFrameworkBundle()`.
- `NetworkProcess/mac/NetworkProcessMac.mm:38,79`, `GPUProcess/mac/GPUProcessMac.mm:34,85`: sandbox profile
  lookups use `webKitFrameworkBundle()`.
- `webpushd/WebPushDaemonMain.mm:39,111`: daemon sandbox profile uses `webKitFrameworkBundle()`.
  - OFF: helper and caller are both in WebKit (step 1).
  - ON: the caller is in exe:webpushd and the helper in WebKit_Shared (step 2, since webpushd is not in an XPC
    bundle). WebKit_Shared is built with -fvisibility=default, so the call resolves.
- Bundle-identifier lookups:
  - `Platform/classifier/cocoa/ResourceLoadStatisticsClassifierCocoa.cpp:32,68-70` (Network): the
    `CFBundleGetBundleWithIdentifier(CFSTR("com.apple.WebKit"))` line is replaced by `webKitFrameworkCFBundle()`.
    CF only resolves identifiers for bundles whose executable is loaded, and WebKit's UI binary isn't loaded in
    Network with the split ON. The rest of storagePath() is unchanged.
  - `Platform/classifier/cocoa/TextExtractionFilter.mm:32,75`: `bundleWithIdentifier:@"com.apple.WebKit"` becomes
    `webKitFrameworkBundle()`. The file is assigned to WebKit (UI), so this is not strictly needed. I changed it so it
    keeps working if the file moves. Same result in the UI.
  - `WebProcess/Model/WebModelPlayer.mm:230` looks up **com.apple.WebCore**, not WebKit. WebCore keeps its name and
    bundle id and is loaded in every process, so I left it unchanged. The WebCore sites in roots.md §4.2 (not in the public version) are the same
    case.
  - `WebKitSwift/RealityKit/WKRKEntity.swift:618` `Bundle(identifier: "com.apple.WebKit")` would return nil outside
    the UI with the split ON, and its caller then hits `fatalError`. Its only users are ModelProcess (not on macOS)
    and iOS UI code, so it is not a macOS problem. I left it alone (Swift, not in my file list).
  - UI-only sites are unchanged: `_WKWarningView.mm:122`, `WebProcessProxyCocoa.mm:113`, `LegacyBundleForClass.mm:37`,
    `NetworkProcessProxy.cpp:236` (a CFPreferences domain, not a bundle).
  - `NetworkConnectionToWebProcessMac.mm:96` hard-codes `/System/Library/Frameworks/WebKit.framework/XPCServices/...`,
    which is unaffected.

### Deliverable 3: WKMain.mm split
- `Shared/API/Cocoa/WKMain.mm`: now holds only `WKXPCServiceMain` (imports XPCServiceEntryPoint.h).
- New files, each holding its function body moved verbatim with the WEB_PUSH_NOTIFICATIONS guards:
  - `Shared/API/Cocoa/WKMainAdAttributionDaemon.mm` (`WKAdAttributionDaemonMain` -> PCMDaemonMain)
  - `Shared/API/Cocoa/WKMainWebPushDaemon.mm` (`WKWebPushDaemonMain`)
  - `Shared/API/Cocoa/WKMainWebPushTool.mm` (`WKWebPushToolMain`)
- `SourcesCMakeCocoa.txt:52-54`: all three added `@nonARC` next to WKMain.mm. That is the list WKMain.mm is compiled
  from on macOS CMake.
- OFF: all four functions are still in WebKit with the same WK_EXPORT declarations (WKMain.h is unchanged).
- ON: the tsv sends each daemon main into its executable and WKMain.mm into WebKit_Shared.

### Deliverable 4: IPCTestingAPI decoding split
- New `WebProcess/WebPage/IPCTestingAPIDecoding.cpp` (`Sources.txt:914`, right after IPCTestingAPI.cpp): the
  `IPC::jsValueForDecodedArgumentValue<IPC::Semaphore>` and `<WebCore::SharedMemory::Handle>` specializations, moved
  out of IPCTestingAPI.cpp, under `#if ENABLE(IPC_TESTING_API)`.
  - `putJSValueForDecodeArgumentInArray` is not defined in IPCTestingAPI.cpp. It is a template in
    `Platform/IPC/JSIPCBinding.h:147`, so there was nothing to move.
- The specializations used the file-local classes JSIPCSemaphore and JSSharedMemory. I added two small factories,
  declared in `WebProcess/WebPage/IPCTestingAPI.h:30-43,56-60` and defined at the end of IPCTestingAPI.cpp
  (`:3232-3240`):
  - `WebKit::IPCTestingAPI::createJSWrapperForSemaphore(JSContextRef, IPC::Semaphore&&)`
  - `createJSWrapperForSharedMemory(JSContextRef, Ref<WebCore::SharedMemory>&&)`
  - IPCTestingAPI.h now includes `<JavaScriptCore/JSBase.h>` and `<wtf/Forward.h>` and forward-declares
    IPC::Semaphore and WebCore::SharedMemory.
  - Behavior is identical: same create + createJSWrapper call. Both files are in the same binary
    (WebKit_Shared when ON, WebKit when OFF).
- Compilation: see request 2 above. Same guard. No WebKit-Swift.h needed, so it builds in or out of
  WebKit_SwiftInterop.

### Deliverable 5: inspector resource URL helper
- New `Shared/mac/WebInspectorResourceURL.h` (header-only, `PLATFORM(MAC)`): `WebKit::inspectorResourceURLScheme()`
  returns `@"inspector-resource"`, and `WebKit::inspectorResourceURL(NSString *)` returns `RetainPtr<NSURL>`. The URL
  construction is unchanged.
  - I made it header-only on purpose: every caller gets its own copy, whatever binary it is in, so it needs no tsv
    entry and can't land in the wrong binary.
- `WebProcess/Inspector/mac/WebInspectorUIMac.mm:29,61` and `RemoteWebInspectorUIMac.mm:29,61`: import the helper
  instead of WKInspectorViewController.h and call `inspectorResourceURL(@"localizedStrings.js")`. They no longer
  message the UI-only WKInspectorViewController class, which would be nil in WebContent with the split ON and give a
  null localizedStringsURL.
- `UIProcess/Inspector/mac/WKInspectorViewController.mm:41` (import): the file-static `WKInspectorResourceScheme`
  constant is removed and its uses (`:143,148,343`) now call `WebKit::inspectorResourceURLScheme()`.
  `+URLForInspectorResource:` (`:230-233`) is a thin wrapper returning `inspectorResourceURL(resource).autorelease()`.
  WebInspectorUIProxyMac.mm still calls the class method, unchanged.

## Syntax checks (Deliverable 6)
I ran each file's command from ~/Work/build-split-analysis/compile_commands.json, minus -o/-MD/-MT/-MF, plus
`-fsyntax-only`. Script: ~/Work/split-notes/tmp/source-agent/syncheck.py.

All of these passed with no diagnostics:
- **Changed files:** XPCServiceMain.mm, AuxiliaryProcessMac.mm, AuxiliaryProcessCocoa.mm, WebProcessCocoa.mm,
  NetworkProcessMac.mm, GPUProcessMac.mm, WebPushDaemonMain.mm, ResourceLoadStatisticsClassifierCocoa.cpp,
  TextExtractionFilter.mm, WKMain.mm, IPCTestingAPI.cpp, WebLocalFrameLoaderClient.cpp (includes IPCTestingAPI.h),
  WebInspectorUIMac.mm, RemoteWebInspectorUIMac.mm, WKInspectorViewController.mm, WebInspectorUIProxyMac.mm.
- **New files, using an adapted command:**
  - WebKitFrameworkBundle.mm, with both the ARC command (from Shared/Extensions/WebExtensionUtilities.mm) and a
    non-ARC one (from AuxiliaryProcessCocoa.mm).
  - The three WKMain*.mm, with WKMain.mm's command.
  - IPCTestingAPIDecoding.cpp, with IPCTestingAPI.cpp's (WebKit_SwiftInterop) command and with FindController.cpp's
    (WebKitWebProcess) command.

I preprocessed the files to confirm the guarded code really compiles in this configuration (IPC_TESTING_API,
CORE_PREDICTION, TEXT_EXTRACTION_FILTER and the webpushd PLATFORM(MAC) path). The analysis build is split-OFF, but
none of the changes depend on WEBKIT_PROCESS_SPLIT.
