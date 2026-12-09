# impl-tools: WebKitLegacy and Tools/ linking for ENABLE_PROCESS_SPLIT (agent "tools")

Worktree: ~/Work/src/split/OpenSource. Everything is behind `ENABLE_PROCESS_SPLIT`. With the option OFF, the link
lines of every target I touched match the pre-split tree (compared build.ninja LINK_LIBRARIES/LINK_FLAGS against
~/Work/build-split-analysis; the only difference, `-dead_strip`, comes from that build's different configuration).

## Changes

### Tools/CMakeLists.txt (defined before the platform file adds subdirectories)
Defines the link lists the Tools subdirectories use (Tools is configured after Source/, so the targets exist):
- `PROCESS_SPLIT_TOOLS_WEBCORE_LIBRARIES` = WebCore_UI WebCore_WebContent WebCore_Network WebCore_GPU WebCore_Legacy
- `PROCESS_SPLIT_TOOLS_WEBKIT_LIBRARIES` = WebKit_Shared WebKit_WebContent WebKit_Network WebKit_GPU
  WebKit_InjectedBundle WebKit_Legacy (only if ENABLE_WEBKIT)
- `PROCESS_SPLIT_TOOLS_ALL_LIBRARIES` = both lists (test executables).
- `PROCESS_SPLIT_TOOLS_BUNDLE_LIBRARIES` = WebKit_InjectedBundle + the WebCore list (injected bundles).

A binary that isn't defined yet is skipped with a CMake warning (so configures work while other agents are
mid-edit). The lists hold the **bare target names**, not `WebKit::<name>`: a `WebKit::<name>` alias (from
WEBKIT_FRAMEWORK) only links what `<name>_INTERFACE_LIBRARIES` lists, and the WebCore_* frameworks currently don't
set it (see issue 1). `-dead_strip_dylibs` (global) drops whatever a binary doesn't reference, so "link everything"
is cheap.

### Source/WebKitLegacy/CMakeLists.txt
Appends WebCore_UI, WebCore_WebContent, WebCore_Network, WebCore_GPU and WebCore_Legacy (bare targets) to
`WebKitLegacy_PRIVATE_LIBRARIES`. WebKitLegacy is configured after WebCore and before WebKit, so only the WebCore
binaries are available there; it needs no WebKit_* binary. WebKit keeps re-exporting WebKitLegacy (webkit agent's
file). PlatformCocoa.cmake is unchanged (its `-framework WebCore` is in the iOS-only branch).

### Test executables (link every split binary)
- TestWebKitAPI (Tools/TestWebKitAPI/CMakeLists.txt): `TestWebKit_LIBRARIES += ALL`; `TestWebCore_LIBRARIES +=
  WEBCORE list` (on Mac TestWebCore is merged into TestWebKit, output name TestWebKitAPI).
- TestIPC: with the option ON it no longer compiles `$<TARGET_OBJECTS:WebKitPlatform>` /
  `$<TARGET_OBJECTS:WebKitPlatformARC>` (those sources are partitioned: 28 to WebKit_Shared, 1 stays in WebKit, 3
  dead), and links WebKit::WebKit (re-exports WebKit_Shared) + ALL instead. It still compiles
  Shared/WebFoundTextRange.cpp itself (that file is in WebKit_WebContent; the local copy wins for TestIPC, harmless).
  TestIPC's references: WebKit_Shared 249, WebCore 32, WebKit_Legacy 3 (CoreIPCPlistDictionary), WebKit_WebContent 1
  (EditingRangeClamping), dead 1 (issue 3).
- WebKitTestRunner (CMakeLists.txt): `WebKitTestRunner_LIBRARIES += ALL`.
- DumpRenderTree (CMakeLists.txt): `DumpRenderTree_LIBRARIES += ALL`.

### Injected bundles (WebContent process: WebKit_InjectedBundle + WebCore binaries, never WebKit (UI))
- TestRunnerInjectedBundle (Tools/WebKitTestRunner/PlatformCocoa.cmake, Mac branch): `WebKit` replaced by
  `PROCESS_SPLIT_TOOLS_BUNDLE_LIBRARIES` + `$<COMPILE_ONLY:WebKit>` (keeps WebKit's compile usage requirements,
  i.e. headers) + `add_dependencies(... WebKit)` (header/generation ordering). Its objects reference only
  WebKit_InjectedBundle (93) and WebKit_Shared (52, via the re-export) symbols, no WebCore or WebKit (UI) ones.
- TestWebKitAPIInjectedBundle (InjectedBundleTestWebKitAPI.bundle; CMakeLists.txt + PlatformCocoa.cmake) and
  TestWebKitAPIWebProcessPlugIn (TestWebKitAPIPlugIn.wkbundle; PlatformCocoa.cmake): same pattern
  (`$<COMPILE_ONLY:WebKit::WebKit>` / `$<COMPILE_ONLY:WebKit>`). The OFF branches keep the original calls verbatim.
  - The plug-in calls `WebCore::MockContentFilterSettings` (testing/MockContentFilterSettings.cpp), which the
    analysis put in **WebCore_Network** (Network + Test roots). It runs in WebContent, so the plug-in must link
    WebCore_Network for it to be loaded there; it does (via the WebCore list).

### Unchanged (checked)
- MiniBrowser: public/SPI API only, links WebKit::WebKit + WebKit::WebKitLegacy. The hard-coded XPC service target
  names (`WebProcess NetworkProcess GPUProcess`, plus `WebProcessEnhancedSecurity WebProcessCaptivePortal`; lines
  97-103) are the stub target names, which the brief keeps; they are only used as LINK_DEPENDS so the services (and
  through them WebKit_WebContent/Network/GPU, WebKit_InjectedBundle and the WebCore_* binaries) get built.
  WebProcessDevelopment isn't in the list, same as before.
- SwiftBrowser (WebKit, _WebKit_SwiftUI), ImageDiff, LayoutTestHelper (system only), lldbWebKitTester, TestWTF (own
  WTF objects), TestWGSL, TestRunnerShared (OBJECT lib; its objects reference no WebCore/WebKit symbols).
- Framework search paths: every executable's baked `DYLD_FRAMEWORK_PATH` and run-minibrowser/run-swiftbrowser's
  `__XPC_DYLD_FRAMEWORK_PATH` point at the flat build dir, where the new frameworks are, so nothing to add. No Tools
  target copies or embeds WebKit frameworks on Mac (TestWebKitAPI only stages Testing.framework).
- Internal has no CMake that touches these Tools targets.

## Validation
Configured in ~/Work/build-split-cfg-tools (deleted afterwards):
- OFF: configure + generate OK; link lines identical to before (see top).
- ON: first attempt failed in generate with a WebCore target cycle (webcore agent, mid-edit); a later run generated
  fine. WebKit_* targets weren't defined yet (6 expected warnings from Tools/CMakeLists.txt). Link lines checked in
  build.ninja: WebKitLegacy, DumpRenderTree, WebKitTestRunner, TestWebKitAPI and TestIPC link all five WebCore_*
  frameworks; TestIPC links WebKit and no longer has WebKitPlatform objects; the three bundles no longer link
  WebKit.framework. No errors from my files.

## Open issues (for the coordinator / other agents)

1. **webcore agent: the `WebKit::WebCore_<X>` aliases link nothing.** `_WEBCORE_DEFINE_PROCESS_SPLIT_FRAMEWORK`
   (Source/WebCore/PlatformCocoa.cmake) doesn't set `<binary>_INTERFACE_LIBRARIES` (WebCore sets
   `WebCore_INTERFACE_LIBRARIES WebCore`), so `WebKit::WebCore_UI` = an empty WebCore_UI_PostBuild interface.
   Effect right now: **libWebCoreTestSupport links only WebCore.framework**, although its `_FRAMEWORKS` lists the
   five WebCore_* binaries. Fix: `set(${_binary}_INTERFACE_LIBRARIES ${_binary})` before `WEBKIT_FRAMEWORK`. The
   webkit agent's new frameworks need the same if anyone links them as `WebKit::<name>`. (My files use bare target
   names, so they work either way.)
2. **WebCoreTestSupport** (Source/WebCore, webcore agent's file) must link the WebCore_* binaries; Internals is
   loaded into WebContent (via the bundles) and into the UI-process test executables. Its objects reference WebCore
   230, WebCore_WebContent 996, WebCore_UI 22, WebCore_Legacy 10, WebCore_GPU 1 symbols (from
   build-split-analysis). Linking WebCore_Legacy loads every WebCore_* binary into the test WebContent process;
   that is test-only and expected. Once issue 1 is fixed the existing `_FRAMEWORKS` line does this.
3. **Analysis bug: `Source/WebKit/Platform/IPC/ArgumentCoders.cpp` is assigned `dead`, but it is the only definer
   of `IPC::ArgumentCoder<WTF::String>::decode<IPC::Decoder>`** (a "weak private external", i.e. hidden weak
   definition). WebKitUIProcess objects (WebProcessProxy.cpp, WebPageProxyTesting.cpp, WebFrameProxy.cpp...),
   WebKit_SwiftInterop (WebPageProxy.cpp, IPCTester.cpp...), WebKitWebProcess (WebCookieJar.cpp, WebFrame.cpp) and
   TestIPC all reference it, so **WebKit (UI), WebKit_WebContent and TestIPC will fail to link**. The analysis
   apparently ignores edges to weak/hidden definitions; files that are the sole definer of a weak symbol need to be
   kept live. Worth checking for other files like it (the other two dead Platform/IPC files: DaemonConnection.cpp,
   SharedFileHandle.cpp).
4. **Test-only use of daemon-assigned files: TestWebKitAPI references 20 symbols from WebCore files assigned to
   `exe:webpushd`**: Modules/push-api/PushDatabase.cpp (17), PushMessageCrypto.cpp (2),
   PushSubscriptionIdentifier.cpp (1) (NotificationJSONParser.cpp is also exe:webpushd). Code compiled into the
   webpushd executable isn't linkable by tests, so **TestWebKitAPI will fail to link**. Suggested fix (rule or
   overrides.tsv): a file reached by a daemon and by Test goes to the shared WebCore binary (daemons link WebCore),
   e.g. pin these four to `WebCore`. Linking the daemon's object library into TestWebKitAPI would also work but
   drags in the daemon's WebKit files.
5. **DumpRenderTree wasn't in the analysis build** (build-split-analysis has no DRT objects), so its references
   weren't Test roots. It mostly uses WebKitLegacy API (Legacy roots) plus ~30 WebCore symbols (MouseButton helpers,
   IOSurface::create, initializeMainThreadIfNeeded, CookieStorageSession, PlatformCALayer...). Any symbol it alone
   needs may be in a dead file; check at link time.
6. **Runtime risk, InjectedBundleTestWebKitAPI.bundle**: it compiles Helpers/PlatformUtilities.cpp, which
   references 5 WebKit (UI) functions (WKContextConfigurationCreate, WKContextConfigurationSetInjectedBundlePath,
   WKContextConfigurationSetShouldConfigureJSCForTesting, WKContextCreateWithConfiguration,
   WKContextSetInitializationUserDataForInjectedBundle) that the bundle never calls. It links with
   `-undefined dynamic_lookup`, so these become flat-namespace imports that won't resolve in WebContent (WebKit (UI)
   isn't loaded there any more). If dyld refuses to load the bundle because of them, either split those helpers out
   of the bundle's copy of PlatformUtilities.cpp or `-Wl,-U` them as weak. The plug-in (TestWebKitAPIPlugIn) has no
   UI references.
7. **Umbrella/allowable clients.** If the webkit agent gives the WebKit_* frameworks `-umbrella,WebKit` (like
   WebCore), these Tools clients link them directly and must be in each one's `-allowable_client` list:
   TestWebKitAPI, TestIPC, WebKitTestRunner, DumpRenderTree, WebKitTestRunnerInjectedBundle,
   InjectedBundleTestWebKitAPI, TestWebKitAPIPlugIn (and TestWebCore/TestWebKitLegacy for non-merged builds). For
   WebCore_*, also WebKitLegacy and WebCoreTestSupport. The webcore agent's WebCore_* frameworks currently use no
   `-umbrella`, so there is no restriction.
8. If WebKit_InjectedBundle is later nested in `WebKit.framework/Versions/A/Frameworks`, the flat-build-dir
   DYLD_FRAMEWORK_PATH still finds it only if a copy/symlink stays at the build-dir top level.
