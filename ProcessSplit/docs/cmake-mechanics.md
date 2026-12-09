# Mac CMake (PORT=Cocoa) build mechanics for the process split

Tree: `~/Work/src/split/OpenSource` @ d0d07bebdbd4. Internal: `~/Work/src/split/Internal`.

Paths are relative to OpenSource unless they start with `Internal:`, which means `~/Work/src/split/Internal/WebKit`.

Abbreviations:
- **WKM** = `Source/cmake/WebKitMacros.cmake`
- **OC** = `Source/cmake/OptionsCocoa.cmake`
- **WK-PC** = `Source/WebKit/PlatformCocoa.cmake`
- **WC-PC** = `Source/WebCore/PlatformCocoa.cmake`

This was read-only research: I edited nothing and built nothing. The only build observation (§2.5) comes from the
analysis build that was already running in `~/Work/build-split-analysis`.

---

## 1. Target definitions, and which binary absorbs which

### 1.1 Generic machinery (WKM)

Every framework follows the same pattern.

1. Set the per-target variables:
   - `<T>_SOURCES`
   - `<T>_UNIFIED_SOURCE_LIST_FILES`
   - `<T>_FRAMEWORKS`
   - `<T>_LIBRARIES` and `<T>_PRIVATE_LIBRARIES`
   - `<T>_*INCLUDE_DIRECTORIES`
   - `<T>_DEPENDENCIES`
   - `<T>_INTERFACE_*`
2. `WEBKIT_FRAMEWORK_DECLARE(T)` (WKM:489-493) runs `add_library(T ${T_LIBRARY_TYPE} cmakeconfig.h)`.
   - `WEBKIT_LIBRARY_DECLARE` (495-506) does the same.
   - For OBJECT libraries it also adds `$<TARGET_OBJECTS>` to the interface libraries.
3. `WEBKIT_INCLUDE_CONFIG_FILES_IF_EXISTS()` (269-277) includes `Platform${PORT}.cmake`, i.e. `PlatformCocoa.cmake`.
4. `WEBKIT_COMPUTE_SOURCES(T)` (108-243) does the unified bundling (see §2).
5. Optionally, `WEBKIT_DEFINE_SUBTARGET_WITH_PREFIX` (440-487) and `WEBKIT_ADD_PREFIX_HEADER` (314-324).
6. `WEBKIT_FRAMEWORK(T)` (1079-1113) does the following:
   - `_WEBKIT_FRAMEWORK_LINK_FRAMEWORK` (638-708) resolves `<T>_FRAMEWORKS`.
   - `_WEBKIT_TARGET` / `_WEBKIT_TARGET_SETUP` (513-591) add:
     - the sources;
     - PUBLIC `<T>_INCLUDE_DIRECTORIES` and PRIVATE `<T>_PRIVATE_INCLUDE_DIRECTORIES`;
     - `-DBUILDING_<T>`, `<T>_DEFINITIONS` (PUBLIC) and `<T>_PRIVATE_DEFINITIONS`;
     - `<T>_LIBRARIES` (PUBLIC) and `<T>_PRIVATE_LIBRARIES`;
     - header maps when `USE_HEADER_MAPS`, which defaults to ON on Apple (`Source/cmake/WebKitHeaderMap.cmake:3-7`).
   - On Apple, a SHARED target gets `FRAMEWORK TRUE`, `-F${CMAKE_BINARY_DIR}`, the `Versions/A` structure, a dSYM
     step and code signing.
   - `_WEBKIT_TARGET_INTERFACE` (1050-1077) creates the INTERFACE library `T_PostBuild` with alias `WebKit::T`.
     Consumers link this alias. It carries:
     - `<T>_INTERFACE_LIBRARIES`, include directories and dependencies;
     - `STATICALLY_LINKED_WITH_T` when T is not shared;
     - a link-stamp dependency on code signing.
7. Two variants of `WEBKIT_FRAMEWORK`:
   - `WEBKIT_LIBRARY` (1115-1136) is the same without the framework bundle. It is used for WebCoreTestSupport
     and WebKitSwift.
   - `WEBKIT_EXECUTABLE` (1138-1152) adds `_WEBKIT_ADD_DYLD_FRAMEWORK_PATH` (755-792). That bakes
     `-dyld_env DYLD_FRAMEWORK_PATH=@executable_path/<rel>` into executables that live in the build directory.

**How `<T>_FRAMEWORKS` is resolved** (WKM:623-708):
- A SHARED dependency becomes a public link to `WebKit::<dep>`.
- A non-shared (OBJECT or STATIC) dependency is "private":
  - It is linked into the **first** SHARED target that lists it.
  - That sets the global property `<dep>_LINKED_INTO=<T>`.
  - An OBJECT dependency contributes `$<FILTER:$<TARGET_OBJECTS:dep>,EXCLUDE,\.(g|p)ch$>`.
  - Any later target that lists `<dep>` links the absorbing framework instead.
- Executables and shared libraries go through `_WEBKIT_TARGET_LINK_FRAMEWORK` (710-728). It skips a dependency
  that is already linked into another listed framework.
- **This is first-come by configure order.** A new framework that lists PAL or WTF before WebCore or JSC is
  configured would absorb it.

**Library types** (OC):
- bmalloc and WTF are OBJECT (619-620).
- JavaScriptCore, WebCore, WebKit, WebGPU and WebCoreTestSupport are SHARED (621-625).
- PAL is STATIC, because "OBJECT libraries don't produce .swiftmodule" (261).
- WebKitLegacy uses the default framework path (SHARED).

**Subdirectory order** (`Source/CMakeLists.txt`):
1. WebKitAdditions, if `USE_APPLE_INTERNAL_SDK` (4-6)
2. bmalloc (12), WTF (13), JavaScriptCore (25), WebGPU (28)
3. ANGLE (30-35), dav1d (48-50), libwebrtc (52-55)
4. WebCore (77); PAL is added from `WebCore/CMakeLists.txt:6`
5. WebKitLegacy (84), WebKit (88), WebDriver (92)
6. Internal subdirectories (95-97)

**Global link and compile settings that matter for new binaries** (OC):
- `-fvisibility=hidden` for C, C++, ObjC and ObjC++, and `-fvisibility-inlines-hidden` (444-447).
- `-dead_strip_dylibs` everywhere (515).
- `-dead_strip` unless the build is Debug without `USE_PCH_CODEGEN` (512-514). `USE_PCH_CODEGEN` defaults to ON
  (`WebKitCompilerFlags.cmake:386`), so in practice `-dead_strip` is always on.
- `-compatibility_version 1.0.0` and `-current_version` on every SHARED_LIBRARY (522-525).
- `-not_for_dyld_shared_cache` (658).
- `link_libraries(swiftCore)` globally (529-530).
- `CMAKE_BUILD_WITH_INSTALL_NAME_DIR ON`, with a `*_INSTALL_NAME_DIR` per framework (638-653):
  - JSC and WebKit: `/System/Library/Frameworks`.
  - WebGPU: `/System/Library/PrivateFrameworks`.
  - WebCore and WebKitLegacy on Mac: `/System/Library/Frameworks/WebKit.framework/Versions/A/Frameworks`.
- All products go into the flat build directory: `CMAKE_{RUNTIME,LIBRARY,ARCHIVE}_OUTPUT_DIRECTORY` =
  `CMAKE_BINARY_DIR` (239-241).
  - Only the XPC services and libWebKitSwift are nested inside WebKit.framework.
  - dyld finds the build copies through the baked `DYLD_FRAMEWORK_PATH`, which matches on the leaf
    `X.framework/Versions/A/X`. New frameworks placed in the build directory resolve the same way.
- `WEBKIT_MAX_BUNDLE_SIZE 128` on Mac (630-632).

### 1.2 Per framework

| Target | Defined | Type / output | Absorbs | Notable link settings |
|---|---|---|---|---|
| **bmalloc** (+libpas) | `Source/bmalloc/CMakeLists.txt:713-730`; `PlatformCocoa.cmake:1-14` | OBJECT | — | `PAS_BMALLOC_HIDDEN=1`, so the libpas `__PAS_API` is hidden (`libpas/pas_utils_prefix.h:74-87`). `BEXPORT` is default visibility. `-fno-threadsafe-statics`. |
| **WTF** | `Source/WTF/wtf/CMakeLists.txt:814-931`; `wtf/PlatformCocoa.cmake` | OBJECT. `WTF_FRAMEWORKS bmalloc` (814). Swift module `wtf`, `-enable-library-evolution` (884-904). | — | No `WTF_INSTALL_NAME_DIR` exists. Uses JSC's PGO profile (934-936). |
| **JavaScriptCore** | `Source/JavaScriptCore/CMakeLists.txt:169-175, 1836-1942`; `PlatformCocoa.cmake` | SHARED `JavaScriptCore.framework` | **WTF + bmalloc objects** (via `_FRAMEWORKS`); LowLevelInterpreterLib (1923-1927) | `-unexported_symbols_list unexported-libc++.txt` (PC:16-18). INSTALL_NAME_DIR (PC:179-183). Info.plist id `com.apple.JavaScriptCore` (PC:185-191). Subtarget JavaScriptCoreJIT (1931-1934). `-force_load WTF` only on iOS when WTF is STATIC (PC:198-202). |
| **PAL** | `Source/WebCore/PAL/pal/CMakeLists.txt:64-137` | STATIC `libPAL.a` plus Swift; OBJECT subtarget PAL_SwiftInterop (131-135) | — | `-force_load libPAL.a` into WebCore (WC-PC:207 → `WebCore/CMakeLists.txt:3467-3469`). |
| **WebCore** | `Source/WebCore/CMakeLists.txt:2301-2309` (FRAMEWORKS JSC, PAL, WTF, bmalloc, +WebKitAdditions), 2958, 3339-3433; WC-PC (adds WebGPU, 203-205) | SHARED `WebCore.framework`, `FRAMEWORK_VERSION A` (3554-3562) | **PAL** (force_load) | See the list after this table. |
| **WebCoreTestSupport** | `WebCore/CMakeLists.txt:2350, 2959-2974, 3526-3552`; WC-PC:1583-1609 | SHARED `libWebCoreTestSupport.dylib` | — | Lists WebCore in `_FRAMEWORKS` so PAL is not linked twice (WC-PC:1583-1585). Weak-links libwebrtc. |
| **WebGPU** | `Source/WebGPU/WebGPU/CMakeLists.txt:1-139`; WGSLCore STATIC (`WGSL/CMakeLists.txt:168`) | SHARED `WebGPU.framework`, PrivateFrameworks install name | WGSLCore | Don't split. |
| **WebKitLegacy** | `Source/WebKitLegacy/CMakeLists.txt:28-49`; `PlatformCocoa.cmake` | SHARED framework, `com.apple.WebKitLegacy` (PC:153-161) | — | FRAMEWORKS JSC, PAL, WTF, WebCore, bmalloc. The `.exp` lists are iOS only (PC:173-182). XIBs are compiled into its Resources (PC:1202-1220). |
| **WebKit** | `Source/WebKit/CMakeLists.txt:812-824` (FRAMEWORKS JSC, PAL, WTF, WebCore, bmalloc, WebKitLegacy, +WebKitAdditions), 924, 1615-1752; WK-PC | SHARED `WebKit.framework`, `com.apple.WebKit` (WK-PC:61-68) | WebKitPlatform objects (1702-1712), WebKit_SwiftInterop, WebKitARC | See the list after this table. |
| **WebKitSwift** | WK-PC:840-1075 | SHARED `libWebKitSwift.dylib` in `WebKit.framework/Versions/A/Frameworks` (885-896) | — | dlopened (`UIProcess/Cocoa/WebKitSwiftSoftLink.mm:37-59`). Already contains GPU Model Swift (WK-PC:880-886). |
| **ANGLE** | `Source/ThirdParty/ANGLE/CMakeLists.txt:44-60, 245-300` | OBJECT pieces combined into SHARED **`libANGLE-shared.dylib`** | — | Install name is `…/PrivateFrameworks/WebCore.framework/…/Frameworks`, with a FIXME (274-282). WebCore weak-links it (`WebCore/CMakeLists.txt:3483-3487`). |
| **libwebrtc** | `Source/ThirdParty/libwebrtc/CMakeLists.txt:2607` | SHARED `libwebrtc.dylib` | — | `-weak_library` from WebCore (3477-3480), WebKit (`WebKit/CMakeLists.txt:1650-1654`) and WebCoreTestSupport. |
| **WebKitAdditions** | `Internal:WebKitAdditions/CMakeLists.txt:268-330` | INTERFACE | — | Symlinks headers and sources into `build/WebKitAdditions/Headers/WebKitAdditions/` (§2.3). |

**WebCore link settings:**
- `-umbrella,WebKit`.
- `-allowable_client` for WebCoreTestSupport, WebKit2, WebKitLegacy, WKTR*, DumpRenderTree,
  InjectedBundleTestWebKitAPI, TestIPC, TestWebCore, TestWebKitAPI(+PlugIn) and TestWebKitLegacy
  (`WebCore/CMakeLists.txt:3489-3508`).
- `-sub_library,libobjc` and `-weak-lxslt`.
- `-unexported_symbols_list Configurations/WebCore.unexp` (WC-PC:21-23; a 73-line libc++ list).
- `-weak_framework BrowserEngineKit` (WC-PC:17-19).
- `LINKER_LANGUAGE CXX` (3474).
- `MACOSX_FRAMEWORK_IDENTIFIER com.apple.WebCore` (WC-PC:1) and an Info.plist (WC-PC:1672-1678).
- Resources, localized strings and modulemaps go into `WebCore.framework/Versions/A/{Resources,Modules}`
  (WC-PC:1680-1926).

**WebKit link settings:**
- **Re-exports WebKitLegacy** via `LINK_LIBRARY_OVERRIDE_WebKitLegacy REEXPORT_FRAMEWORK`
  (`WebKit/CMakeLists.txt:1751-1752`) and `-reexport_library` (WK-PC:2090-2092).
- `-dead_strip` even in Debug, because "PCH objects keep references to inline functions that call hidden WebCore
  and WTF symbols" (WK-PC:808-812).
- An `-unexported_symbol` list (WK-PC:790-807).
- `-lsandbox` (2086), `-framework AuthKit` (787), and weak frameworks (2066-2073).

**Who absorbs what:**
- WTF and bmalloc go into JavaScriptCore.
- PAL goes into WebCore.
- WebCore is a separate framework, an umbrella sub-framework of WebKit, and WebKit links it.
- WebKitLegacy is separate and re-exported by WebKit.
- WebKitPlatform's objects go into WebKit. TestIPC compiles the same objects into itself
  (`Tools/TestWebKitAPI/CMakeLists.txt:694-705`), which is a precedent for linking one target's objects into
  another binary.

### 1.3 The existing per-directory OBJECT subtargets (best hook for the split)

`WEBKIT_DEFINE_SUBTARGET_WITH_PREFIX(T S PREFIX … PREFIX_LANGUAGES … DIRS …)` (WKM:440-487) works like this:
1. Filters the post-bundling `<T>_SOURCES` by the regex `(^|[-/])(dir…)[-/]`. That matches both
   `UnifiedSource-<dir>-N.cpp` bundles and plain paths. The first subtarget to match a file wins.
2. Removes the matching files from T.
3. Builds them in an **OBJECT library S** via `WEBKIT_DEFINE_SUBTARGET` (427-438). S copies T's properties
   through generator expressions:
   - `INCLUDE_DIRECTORIES`;
   - `COMPILE_DEFINITIONS`, plus `T_EXPORTS`;
   - `COMPILE_OPTIONS` and `LINK_LIBRARIES`;
   - T's system include dirs and `T_DEPENDENCIES`.
4. Gives S its own chained PCH.
5. Links S's objects into T through a response file: `target_link_options(T "@…/objects.rsp")` plus
   `LINK_DEPENDS` (470-475).
6. Must be called before `WEBKIT_FRAMEWORK(T)` (444-446).

Existing uses:
- **WebKit** (`WebKit/CMakeLists.txt:1623-1642`):
  - **WebKitUIProcess**, **WebKitWebProcess**, **WebKitGPUProcess** and **WebKitNetworkProcess**, each with its
    own prefix header.
  - WebKitShared, with DIRS DerivedSources.
  - Everything else (Shared/, Platform/, ModelProcess/, webpushd/, …) stays in WebKit.
- **WebCore** (`WebCore/CMakeLists.txt:3341-3366`):
  - WebCoreJSBindings
  - WebCoreStyle (css, cssjit, layout, rendering, style; CXX)
  - WebCoreDOMAndRendering
  - WebCoreInspector
  - WebCoreAVFoundation
  - The rest (platform/, Modules/, loader is in DOMAndRendering, names not otherwise matched) stays in WebCore
    with WebCorePrefix.h.
- **JSC**: JavaScriptCoreJIT.
- **Swift interop subtargets** use the same response-file link: `WebCore_SwiftInterop`, `WebKit_SwiftInterop` and
  `PAL_SwiftInterop` (`WebCore/CMakeLists.txt:3435-3446`; `WebKit/CMakeLists.txt:1678-1693`).

---

## 2. Source lists

### 2.1 Inputs

**WebCore:**
- `Sources.txt` (CMakeLists:8-10; 5577 lines).
- `platform/SourcesLibWebRTC.txt` (2643-2645).
- `SourcesCocoa.txt`. All 459 `.mm` files in it are `@nonARC`.
- `SourcesCMakeCocoa.txt`, Mac only. These are files that Xcode compiles individually.
- `SourcesCocoaInternalSDK.txt`, which contains JSGestureEvent/JSTouch*.cpp and `dom/mac/GestureEvents.cpp`
  (WC-PC:79-92).

**WebKit:**
- `Sources.txt` (149-151), `SourcesCocoa.txt` and `SourcesCMakeCocoa.txt` (WK-PC:97-105).
- `SourcesMessageReceivers.txt`, which is generated (1156).
- `Platform/Sources*.txt` belong to the separate logical target **WebKitPlatform** (CMakeLists:153-162;
  WK-PC:107-111). It shares WebKit's DerivedSources and uses `UNIFIED_SOURCE_BUNDLE_PREFIX Platform`.

**JSC:** `Sources.txt`, `SourcesCocoa.txt` and `inspector/remote/SourcesCocoa.txt` (JSC PC:20-24).

**WebKitLegacy:** `Sources.txt` plus the Cocoa lists.

**WTF and bmalloc:** plain `WTF_SOURCES` / `bmalloc_SOURCES` lists, one object per file.

**Explicit `<T>_SOURCES` entries:**
- A file that is also in a source list is compiled through its bundle. The explicit entry is marked
  `HEADER_FILE_ONLY` (WKM:179-184).
- A file that is only in `<T>_SOURCES` is compiled standalone, e.g. HTMLNames.cpp and the other
  `GENERATE_DOM_NAMES` outputs (`WebCore/CMakeLists.txt:3286-3337`).

**List syntax:**
- No `#if` lines; feature gating is inside the files.
- Supported: `//` comments, `@no-unify`, `@no-unify-when(bundle<=N)`, `@nonARC`, `@header:<group>` and `@cost:N`
  (`generate-unified-source-bundles.py:72-99`).
- A duplicate line is an error (337-340).

### 2.2 The bundler

The bundler is `Source/WTF/Scripts/generate-unified-source-bundles.py`; CMake does not use the `.rb` version. It is
copied to `${WTF_SCRIPTS_DIR}` (`WTF/wtf/CMakeLists.txt:953-958`).

`WEBKIT_COMPUTE_SOURCES(T)` (WKM:108-243) runs in these steps:
1. **Copies each list** to `${T_DERIVED_SOURCES_DIR}/<listname>`.
   - If `<T>_UNIFIED_SOURCE_EXCLUDES` regexes are set, it writes a line-filtered copy instead (113-142).
   - WebKit uses this to drop `*MessageReceiver.cpp` (CMakeLists:1157).
2. **Runs the script at configure time** with `execute_process`. Arguments:
   - `--derived-sources-path`, `--source-tree-path`, `--ignore-header-groups`
   - `--bundle-filename-prefix ${T_UNIFIED_SOURCE_BUNDLE_PREFIX}`
   - `--max-bundle-size 128 --enforce-cost`
   - for WebCore only: `--dense-bundle-filter JS*=JSBindings,bindings/*=JSBindings`
3. **Reads the script's output** (the files to compile). In unified mode the script also writes:
   - `<T>BundledSources.txt`, the bundle members, which CMake marks `HEADER_FILE_ONLY`;
   - `<T>ARCSources.txt` (178-209).
4. **Splits the output** into `<T>_SOURCES`, `<T>_C_SOURCES` and `<T>_ARC_SOURCES`.
   - WebKit compiles its ARC sources in the OBJECT subtarget `WebKitARC` with `-fobjc-arc` (`WebKit/CMakeLists.txt:1695-1700`).
   - WebCore's ARC list is empty and `WebCore_ARC_SOURCES` is never used.

**How bundles are named and grouped** (script:46-55, 165-169):
- Names are `<prefix>UnifiedSource-<top-level-dir>-<N>.{cpp,-ARC.mm,-nonARC.mm,-c.c}`, under `${DERIVED}/unified-sources/`.
- Grouping is by **top-level directory only**. A single bundle can mix `platform/graphics/…` with
  `platform/network/…`, so it can mix code from different processes.
- Derived sources, i.e. names that are not in the source tree, resolve under `--derived-sources-path` (115-136).

### 2.3 WebKitAdditions sources

*(Apple-internal details omitted from the public version.)*

### 2.4 Generated sources

**WebCore:**
- `GENERATE_BINDINGS` (`WebCore/WebCoreMacros.cmake:60+`) produces the JS*.cpp files.
  - Sources.txt lists them by bare name (1614 `JS*` lines, e.g. Sources.txt:3946).
  - They are bundled densely as `UnifiedSource-JSBindings-N.cpp`, which the WebCoreJSBindings subtarget claims.
- Other generated files are appended directly to `WebCore_SOURCES` (3275-3337).

**WebKit message receivers:**
- `GENERATE_MESSAGE_SOURCES` (1071-1155) runs `generate-message-receiver.py --preserve-subdirs`.
- Receivers land at `DerivedSources/WebKit/<dir>/<Name>MessageReceiver.cpp`, so the process subtargets claim them by directory.
- At configure time it writes `SourcesMessageReceivers.txt`.
- `MessageNames.cpp` goes into WebKitPlatform. `MessageArgumentDescriptions.cpp` is shared.

**WebKit serializers:**
- `generate-serializers.py --split-by-directory` (1305-1356) emits:
  - `GeneratedSerializers{Shared,SharedWebGPU,SharedWebCoreArgumentCoders*,WebProcess,GPUProcess,NetworkProcess,ModelProcess,UIProcess,Platform,Common}.cpp`
  - `SerializedTypeInfo.cpp`, which references every type
  - `WebKitPlatformGeneratedSerializers.cpp`
- These are added to `WebKit_DERIVED_SOURCES` (1281-1303) and land in WebKitShared.
- "Split by directory" does not mean "used by only that process", so assign them by reachability.

**WebKit Swift:**
- WebKit's Swift files are 94 in UIProcess, 13 in Shared, 10 in Platform, 6 in GPUProcess and 1 in ModelProcess
  (`WebKit/CMakeLists.txt` ~1560-1605 and WK-PC).
- They form one module, so splitting them across binaries means one Swift module per binary.

### 2.5 Compiling disjoint subsets into different binaries

**Option A (recommended for the prototype): non-unified build, partitioned at link time.**

`-DENABLE_UNIFIED_BUILDS=OFF` is an ordinary option (`WebKitFeatures.cmake:146-151, 328`).
- With it, `WEBKIT_COMPUTE_SOURCES` uses `--print-all-sources` (WKM:215-242), so every file is its own compile.
  ARC routing is kept.
- **It works for Cocoa CMake.** `~/Work/build-split-analysis` is configured from this tree with
  `ENABLE_UNIFIED_BUILDS:BOOL=OFF`. When I last checked it was at about 10.1k of 16.8k ninja steps with
  **0 FAILED** (log: `~/Work/split-notes/logs/analysis-build-1.log`).
- Objects are at `Source/<Fw>/CMakeFiles/<Target>.dir/<relpath>.o`. The subtarget a file lands in follows the
  DIRS regexes, e.g. `WebCoreStyle.dir/layout/...`.

Recipe:
1. Keep all **compilation** in the OBJECT targets. The flags stay identical, so the PCHs stay valid.
2. Turn the parent's leftover sources into one more catch-all OBJECT subtarget, so *every* object comes from an
   OBJECT library.
3. Make each binary a **link-only** SHARED framework. It takes a per-binary object list through a response file:
   - Generate the rsp with `file(GENERATE)` from a configure-time mapping (source → binary), or use
     `$<FILTER:$<TARGET_OBJECTS:S>,INCLUDE,regex>`.
   - This mirrors WKM:470-475, and TestIPC with WebKitPlatform.
4. **PCH codegen:** with `USE_PCH_CODEGEN` ON, inline functions from a prefix header are emitted only in
   `<T>_pch_obj.{cpp,mm}.o` (WKM:338-367). Subtarget PCHs are `PREFIX_NO_CODEGEN` (421). Either:
   - link the parent's PCH object(s) into every binary that receives its objects (the symbols are
     inlines-hidden, so private copies are OK), or
   - use `-DUSE_PCH_CODEGEN=OFF`.
5. Keep `-dead_strip` on (WK-PC:808-812).

**Option B: unified build, bundled separately per binary.**

You must partition before bundling (§2.2). Mirror the WebKitPlatform pattern (`WebKit/CMakeLists.txt:153-162, 1619-1621, 1702-1712`):
- Define a logical name per binary, e.g. `WebCoreUI`.
- Set `<X>_DERIVED_SOURCES_DIR = ${WebCore_DERIVED_SOURCES_DIR}` and `<X>_UNIFIED_SOURCE_BUNDLE_PREFIX UI`.
- Give it its own `<X>_UNIFIED_SOURCE_LIST_FILES`, call `WEBKIT_COMPUTE_SOURCES(<X>)`, then build `<X>_SOURCES`
  in an OBJECT library or a SHARED analogue.

Pitfalls:
- **(a) Name collisions in DerivedSources.** The list copy and the filtered copy are written to
  `${DERIVED}/<listname>` (WKM:135-137). Two logical targets that share WebCore's DerivedSources and both filter
  `Sources.txt` through EXCLUDES will clobber each other. Generate per-binary lists with distinct names
  (e.g. `Sources-UI.txt`).
- **(b) `HEADER_FILE_ONLY` marking is directory-wide.** This is fine as long as the lists are disjoint.
- **(c) No cross-binary duplicate check.** The script rejects duplicates only within one invocation, so add a
  disjointness check.
- **(d) The DIRS regex still matches prefixed bundles** such as `UIUnifiedSource-platform-3.cpp`.
- **(e) New unified-build breakage** is likely: missing includes and static name collisions.

`WEBKIT_ADD_UNIFIED_SOURCE_LIST` (WKM:246-267) is unused. It can turn an explicit `<T>_SOURCES` list into a
bundler input.

---

## 3. XPC service stubs (Mac, `USE_EXTENSIONKIT` OFF)

**Targets:**
- `WebProcess`, `NetworkProcess` and `GPUProcess` (`WebKit/CMakeLists.txt:883-888, 1722-1736`).
- Variants from `WEBKIT_WEBCONTENT_VARIANT` (WK-PC:1265-1296): `WebProcessEnhancedSecurity`,
  `WebProcessCaptivePortal`, and on Mac `WebProcessDevelopment` (`NO_RESTRICTED_ENTITLEMENTS`).
- No Model or WebAuthn service is built, although ModelProcess code is compiled.
- iOS `.appex` targets exist only with ExtensionKit (WK-PC:2259-2368).

**Main file and link:**
- All services compile `Shared/EntryPointUtilities/Cocoa/AuxiliaryProcessMain.cpp` (`main` → `WKXPCServiceMain`;
  WK-PC:326-329).
- Each links only `WebKit` (CMakeLists:827-829; variants at WK-PC:1272).
- Executable names are `com.apple.WebKit.{WebContent,Networking,GPU}.Development` (`WK_XPC_SERVICE_SUFFIX`,
  WK-PC:313-324).
- `WebKit_INTERFACE_LINK_DEPENDS` makes WebKit's consumers relink when a service changes (CMakeLists:878-888).

**Bootstrap:**
1. `WKXPCServiceMain` (`Shared/API/Cocoa/WKMain.mm:34-37`) calls `WebKit::XPCServiceMain`, which calls `xpc_main`.
2. When the `bootstrap` message arrives, `service-name` picks the initializer (XPCServiceMain.mm:200-234):
   - prefix `com.apple.WebKit.WebContent` → `WebContentServiceInitializer`;
   - exact Networking / GPU / Model → `NetworkServiceInitializer` / `GPUServiceInitializer` / `ModelServiceInitializer`.
   - Names come from `XPCServiceEntryPoint.h:50-53`, ids from `WebKitServiceNames.h:30-33`.
3. **The initializer is resolved with `CFBundleGetFunctionPointerForName`** on
   `CFBundleGetBundleWithIdentifier("com.apple.WebKit")`, falling back to `/System/Library/Frameworks/WebKit.framework`
   (XPCServiceMain.mm:236-249). If that fails, the process exits.
4. The initializers are `extern "C" WK_EXPORT` in `*ServiceEntryPoint.mm`: WebContent :42-44, Network :43-45,
   GPU :50-52, Model :55-57.
5. Version handshake: the UI process's `WebKitBundleVersion` must equal the service's (XPCServiceMain.mm:113-122).

**Layout:**
- `WebKit.framework/Versions/A/XPCServices/<bundle-id>.xpc/Contents/MacOS/<exe>`, plus the symlink
  `WebKit.framework/XPCServices` (WK-PC:1146-1179).
- Info.plist comes from `WEBKIT_PROCESS_INFO_PLIST(<entry>/Info-OSX.plist … PREPROCESS)` (WK-PC:1192-1194;
  `WebKitInfoPlist.cmake:23+`, configure time). It has no entry-point key.
- The WebContent nib goes into the service's Resources (2669-2676).

**DYLD, entitlements, signing:**
- No rpath. `-dyld_env DYLD_{FRAMEWORK,LIBRARY}_PATH=@executable_path/<rel-to-build-dir>` (WK-PC:1217-1229).
- Entitlements: `webkit_generate_entitlements` (WK-PC:82-95, 1276-1281; `WebKitEntitlements.cmake:14-81`) runs
  `process-entitlements.sh`, which dispatches on `PRODUCT_NAME` (699-707). The Internal script
  `process-additional-entitlements.sh:51-116` matches names too.
- Signing:
  - POST_BUILD signing of the `.xpc` via `CODE_SIGN_BUNDLE` (WKM:918-948).
  - Ad hoc when there are no restricted entitlements (WK-PC:1186-1191).
  - `WebKit_CodeSign` depends on each service's signing, and each service binary is a signing input of WebKit
    (1239-1244).
- Sandbox `.sb` files go into `WebKit.framework/Versions/A/Resources` (WK-PC:2617-2665).

**What the split needs here:**
- Keep `XPCServiceMain` in WebKit_Shared.
- Change the initializer lookup: either call the initializer directly from a stub that links `WebKit_<Process>`,
  or look it up in the right bundle.
- Variants inherit `WebProcess_SOURCES` / `WebProcess_LIBRARIES` automatically.
- `Tools/MiniBrowser/mac/CMakeLists.txt:97-103` hard-codes the service target names.

---

## 4. Other executables that use WebKit code (Mac CMake)

| Target | Defined | Links | Notes |
|---|---|---|---|
| webpushd | WK-PC:1336-1343 (`WEBKIT_DAEMON` 1302-1330) | WebKit | `WKWebPushDaemonMain`. Sandbox profile is found via `bundleForClass:WKWebView` (`WebPushDaemonMain.mm:110-118`). `-rpath @executable_path/.` in DEVELOPER_MODE. |
| adattributiond | WK-PC:1349-1351 | WebKit | `WKAdAttributionDaemonMain` |
| webpushtool | WK-PC:1353-1364 | WebKit | `WKWebPushToolMain` |
| WebKitTestRunner + `WebKitTestRunnerInjectedBundle.bundle` | `Tools/WebKitTestRunner/CMakeLists.txt:19-141`; `PlatformCocoa.cmake:27-213` | JSC, PAL, WTF, **WebCore**, WebKit, bmalloc, WebKitLegacy, TestRunnerShared, WebCoreTestSupport. The bundle links JSC, WebCoreTestSupport and WebKit (PC:164-169). | Direct WebCore link (allowable_client). Service exe names are hard-coded in `TestController.cpp:2110-2152`. |
| DumpRenderTree | `Tools/DumpRenderTree/CMakeLists.txt:19-63`; `PlatformCocoa.cmake` | JSC, PAL, WTF, **WebCore**, WebKitLegacy, WebKit, TestRunnerShared, WebCoreTestSupport | — |
| MiniBrowser.app | `Tools/MiniBrowser/mac/CMakeLists.txt:35-129` | `WebKit::WebKit`, `WebKit::WebKitLegacy` | Not a `WEBKIT_EXECUTABLE`. `run-minibrowser` sets `__XPC_DYLD_FRAMEWORK_PATH`. |
| SwiftBrowser.app | `Tools/SwiftBrowser/CMakeLists.txt:41-138` | WebKit, _WebKit_SwiftUI | — |
| TestWebKitAPI (target `TestWebKit`) | `Tools/TestWebKitAPI/CMakeLists.txt:556-869`; `PlatformCocoa.cmake:564-662` | WebKit, WebKitLegacy, _WebKit_SwiftUI, JSC, PAL, WTF, **WebCore**, bmalloc, WebCoreTestSupport, gtest | TestWebCore and TestJSC are merged into it. |
| InjectedBundleTestWebKitAPI.bundle, TestWebKitAPIPlugIn.wkbundle | `PlatformCocoa.cmake:995-1146` | JSC, WebCoreTestSupport, WebKit (+gtest) | `-undefined dynamic_lookup`. Injected bundles, so they need WebContent-side symbols. |
| TestIPC | `TestWebKitAPI/CMakeLists.txt:686-772` | `WebKit::JavaScriptCore`, `WebKit::WebCore`, plus `$<TARGET_OBJECTS:WebKitPlatform>` compiled in | — |
| TestWTF, lldbWebKitTester, minidriver (WebDriver) | `TestWebKitAPI/CMakeLists.txt:215-224`; `Tools/lldb/lldbWebKitTester/CMakeLists.txt:13-25`; `Source/WebDriver/CMakeLists.txt:43-102` | **WTF and bmalloc objects directly** | Each has its own embedded WTF copy. |
| jsc, testapi, testmasm, … | `Source/JavaScriptCore/shell/CMakeLists.txt` | JSC | — |
| TestWGSL | `TestWebKitAPI/CMakeLists.txt:779-806` | WGSLCore, JSC, WTF, bmalloc, WebGPU | — |
| ImageDiff, LayoutTestHelper | — | System frameworks only | — |
| Apple-internal clients | *(Apple-internal details omitted from the public version.)* | | |
| Internal: libWebKitIOSurfaceContext | `Internal:IOSurfaceContext/CMakeLists.txt` | — | dlopened from WebCore code via `@loader_path` (§7). |

---

## 5. Exports, install names, headers, system libraries; adding a framework

### 5.1 Exports and visibility

How symbols are exported today:
- Everything is compiled with `-fvisibility=hidden` (OC:444-447).
- On Darwin, `WTF_EXPORT_DECLARATION` and `WTF_IMPORT_DECLARATION` are **both** `visibility("default")`
  (`WTF/wtf/ExportMacros.h:50-60`).
- So `WEBCORE_EXPORT`, `PAL_EXPORT`, `JS_EXPORT_PRIVATE`, `WTF_EXPORT_PRIVATE`, `BEXPORT` and `WK_EXPORT`
  (`WKDeclarationSpecifiers.h:44`) export from **whichever binary defines the symbol**. `BUILDING_<T>` doesn't matter.
  - `BUILDING_WebCore` is read only in `PlatformExportMacros.h`.
  - `BUILDING_WebKit` is read only in `WKDeclarationSpecifiers.h`.
- The linker only gets unexport lists:
  - `WebCore.unexp`
  - JSC's `unexported-libc++.txt`
  - WebKit's `-unexported_symbol …`
  - There is no Mac `-exported_symbols_list`.

**Consequence:** every hidden symbol that is used across a new internal boundary becomes a link error.
- WebCore has `WEBCORE_EXPORT` on what WebKit and WebKitLegacy use, but not on its internal edges.
- **WebKit has almost no export annotations on its internal C++.**

Prototype options:
- (a) Compile the split frameworks' objects with `-fvisibility=default` per OBJECT target, after the global
  option. Keep `-fvisibility-inlines-hidden` (see the comment at OC:439-443).
- (b) Generate per-binary `-exported_symbols_list` files from the analysis graph.

### 5.2 Install names, umbrella, re-export, rpath

- **Install names:** `<T>_INSTALL_NAME_DIR` is set in OC:638-653 and applied in each PlatformCocoa
  (WC-PC:2-6; JSC PC:179-183; WK-PC:815-818). Put the new frameworks in
  `/System/Library/Frameworks/WebKit.framework/Versions/A/Frameworks`, like WebCore.
- **Umbrella:**
  - Give each new WebCore_* / WebKit_* framework `-umbrella,WebKit`, so they can link each other as siblings.
  - Add non-umbrella clients (tests, WKTR, DRT, injected bundles, WebCoreTestSupport) to the `-allowable_client`
    list of each sub-framework they link directly.
- **Re-export:** WebKit re-exports WebKitLegacy. Re-exporting a process framework from WebKit would load it in
  the UI process.
- **Rpaths:** none on Mac. Executables use the baked `DYLD_FRAMEWORK_PATH` (WKM:755-792; WK-PC:1217-1229).

### 5.3 Headers

How includes resolve today:
- `<WebCore/X.h>` is found through `-F${CMAKE_BINARY_DIR}` (OC:729-730; WKM:1105) in
  `WebCore.framework/Versions/A/PrivateHeaders`.
- That directory is populated by `WEBKIT_SYMLINK_FILES(WebCore_CopyPrivateHeaders … FLATTENED)`
  (`WebCore/CMakeLists.txt:3398-3408`; dirs at `WebKitFS.cmake:104-128`).
- Project headers come through header maps.
- PAL headers are in `build/PAL/Headers/pal`, WTF in `build/WTF/Headers/wtf`, bmalloc in `build/bmalloc/Headers`
  (`WebKitFS.cmake:55-91`).

Recommendation:
- **Keep the target name `WebCore` and `WebCore.framework` as the WebCore_Shared binary.** It then keeps owning
  the headers, Resources, modulemaps and Swift `WebCore` / `WebCore_Private` modules (WC-PC:1899-1907), its
  Info.plist and `com.apple.WebCore`.
- Likewise, WebKit.framework keeps the headers, resources, sandbox profiles and XPC services.

### 5.4 System libraries

- Set with `find_library` plus `list(APPEND <T>_LIBRARIES …)` (e.g. WC-PC:25-67, 94-216).
- Extra `-weak_framework` / `-framework` flags are in WK-PC:717-725, 787 and 2066-2086.
- `-dead_strip_dylibs` (OC:515) drops unused ones. So for a first cut, copy the parent's list to each new
  binary, then verify with `otool -L`.

### 5.5 Adding a framework that compiles a subset of WebCore with WebCore's flags and PCH

1. In `Source/WebCore/CMakeLists.txt`, after `WEBKIT_COMPUTE_SOURCES(WebCore)`, take the subset out of
   `WebCore_SOURCES` and call `WEBKIT_DEFINE_SUBTARGET(WebCoreUIObjs WebCore <files>)` (WKM:427-438).
   - That inherits the include dirs, definitions (including `BUILDING_WebCore`), options and link libraries.
   - Add a PCH with `WEBKIT_ADD_PREFIX_HEADER(… WebCorePrefix.h PREFIX_NO_CODEGEN PREFIX_LANGUAGES CXX OBJCXX)`.
     Use `WEBKIT_REUSE_PREFIX_HEADER` only if the flags are identical (WKM:326-336).
   - Do **not** use `WEBKIT_DEFINE_SUBTARGET_WITH_PREFIX`: it links the objects into WebCore.
2. Define the framework:
   - `set(WebCore_UI_LIBRARY_TYPE SHARED)` and `WEBKIT_FRAMEWORK_DECLARE(WebCore_UI)`.
   - `WebCore_UI_FRAMEWORKS`: JavaScriptCore, WebCore, …
   - `WebCore_UI_LIBRARIES`: copied from WebCore.
   - Objects via `target_sources(WebCore_UI PRIVATE $<TARGET_OBJECTS:WebCoreUIObjs>)` (the WebKitPlatform pattern,
     `WebKit/CMakeLists.txt:1702-1707`) or an rsp.
   - Then `WEBKIT_FRAMEWORK(WebCore_UI)`.
3. Set the per-binary properties:
   - `INSTALL_NAME_DIR`, `FRAMEWORK_VERSION A`, `LINKER_LANGUAGE CXX`;
   - `-umbrella,WebKit` and the `-allowable_client` entries;
   - target property `MACOSX_FRAMEWORK_IDENTIFIER`;
   - `WEBKIT_PROCESS_INFO_PLIST`, with `PRODUCT_NAME` / `PRODUCT_BUNDLE_IDENTIFIER` set just before the call
     (they are read from scope; WC-PC:1672-1678).
4. Add `add_dependencies(WebCore_UI WebCoreGeneratedSources)`.
5. Have WebKit_* list `WebCore_UI` etc. in `_FRAMEWORKS`.

Caveats:
- `$<TARGET_PROPERTY:WebCore,…>` works after `WEBKIT_FRAMEWORK(WebCore)`. There is precedent at
  `WebCore/CMakeLists.txt:3436`.
- The header-map `include_directories(BEFORE …)` is directory-scoped (WKM:514-534), so new targets in
  `Source/WebCore` inherit it.
- Only the binary that owns the `WebCore` Swift module may compile `SwiftStub.swift` (3418-3430) and the interop subtarget.
- With `USE_PCH_CODEGEN`, link `WebCore_pch_obj.*.o` into the new binary too, or turn codegen off.

---

## 6. How the build is driven

**`build-webkit`:**
- Run `Tools/Scripts/build-webkit --cmake --debug` (option at :128; CMake path at 310-406).
- It calls `generateBuildSystemFromCMakeProject` (`webkitdirs.pm` ~3260-3300), which passes `-DPORT=Cocoa`,
  `-DCMAKE_OSX_SYSROOT` and the architecture.
- The build tree is `WebKitBuild/cmake-mac/<Config>` (`webkitdirs.pm:1317-1324, 3784-3787`).

**Presets** (`CMakePresets.json`, `mac-debug` / `mac-dev-debug`):
- Generator Ninja with `CMAKE_MAKE_PROGRAM=Source/cmake/ninja-wrapper`.
- `CMAKE_OSX_SYSROOT="macosx.internal;macosx"`.
- dev adds `DEVELOPER_MODE` and `CMAKE_EXPORT_COMPILE_COMMANDS`.
- binaryDir is `WebKitBuild/cmake-mac/Debug`.

**Direct script:** `~/Work/split-notes/tools/cmake_build.sh SRC OUT CONFIG [-D…] -- [targets]`.
- It configures with `xcrun --sdk macosx.internal cmake -DPORT=Cocoa -DCMAKE_OSX_SYSROOT=macosx.internal -DCMAKE_OSX_ARCHITECTURES=arm64 -G Ninja -DCMAKE_MAKE_PROGRAM=…/ninja-wrapper -DDEVELOPER_MODE=ON -DCMAKE_EXPORT_COMPILE_COMMANDS=ON`.
- It builds with `ninja-wrapper -k 0`.
- It only allows `~/Work/build-split{,-analysis}`.
- `~/Work/string-removal/tools/cmake_build.sh` is equivalent but takes SDK and ARCH arguments.

**Internal SDK and WebKitAdditions:**
- `WebKitXcodeSDK.cmake:49-53` sets `USE_APPLE_INTERNAL_SDK=ON` when the SDK path ends in `.Internal.sdk`.
- When it is ON:
  - `WebKitCommon.cmake:351-354` adds `${CMAKE_SOURCE_DIR}/../Internal/WebKit/WebKitAdditions/CMake` to the
    module path and includes `WebKitAdditions.cmake`.
  - `Source/CMakeLists.txt:4-6` does `add_subdirectory(../../Internal/WebKit/WebKitAdditions)`.
  - OC:561-563 includes `OptionsPGO`.
  - OC:785-788 optionally includes `WebKitAdditions/CMake/OptionsCocoa.cmake`.
- **Internal must be the sibling `../Internal`.** For the split tree that is `~/Work/src/split/Internal`, which is populated.

---

## 7. Risks / things that assume one binary

Ordered roughly by how soon they will bite.

1. **XPC bootstrap looks up initializers by name in the WebKit.framework bundle** (XPCServiceMain.mm:236-249).
   - If `*ServiceInitializer` moves into WebKit_<Process>, every service exits.
   - Fix: link each stub to its process framework and call the initializer directly.
2. **JIT operation registration is per image, and Debug has it enabled.**
   - `ENABLE_JIT_OPERATION_VALIDATION` is on for Darwin 64-bit with asserts (`WTF/wtf/PlatformEnable.h:1030-1033`).
   - WebCore's `populateJITOperations` walks the `section$start/end$__DATA_CONST$__jsc_ops` of **its own image** only
     (`WebCoreJITOperations.cpp:35-47`).
   - Any `JSC_DEFINE_JIT_OPERATION` in domjit or bindings that lands in another binary is never registered, so
     validation fails.
   - Each such binary needs its own populate call, made before `WTF::Config` freezes. Current callers:
     WebKit2Initialize.cpp:50, WebKit2InitializeCocoa.mm:72, WKString.cpp:145, WebCoreMainThread.cpp:53,
     SharedBufferCocoa.mm:55, WebScriptObject.mm:176.
3. **Hidden-visibility boundaries** (§5.1).
   - Static data members declared in headers (`Document.h:2517`, `NavigationDisabler.h:66`, …) fail to link.
   - libpas is hidden (`PAS_BMALLOC_HIDDEN=1`), and JSC calls it directly (ExecutableAllocator.cpp,
     FastMallocAlignedMemoryAllocator.cpp, InitializeThreading.cpp). **A WTF+bmalloc framework separate from JSC
     breaks JSC's link** unless bmalloc stays with JSC or the libpas API is exported.
4. **Header-inline statics fork per image.** Function-local statics in inline functions and `inline static`
   members are inlines-hidden, so each dylib gets its own copy. Examples:
   - `UserAgentStyle::sheets()` (`UserAgentStyle.h:69-73`)
   - `disabledSubtreeRoots()` (`HTMLFrameOwnerElement.h:102-106`)
   - `NavigatorUAData::m_brands` (`:61`)
   - SVG property registries (`SVGPropertyOwnerRegistry.h:230/290/410`)
   - `StreamClientConnection::s_signpostState` (`:168`)
   - `TimingFunction` singletons (`:91, 152`), which are bad if compared by address
   - `CaretRectComputation.h:50-51`

   There are about 138 candidates in WebCore/WebKit, so this needs an audit. This is new for WebCore/WebKit
   headers; WTF/JSC already cross an image boundary.
5. **State that must exist exactly once per process.**
   - Includes:
     - `WebConfig::g_config` (`__DATA,__wtf_config`, WTFConfig.cpp:84-89), shared by WTF, libpas, Gigacage and JSC::Config;
     - WTF's RuntimeApplicationChecks statics;
     - PAL's soft-link state and the `WebPanel` ObjC class.
   - Never link WTF, bmalloc or PAL into two frameworks that the same process loads.
   - A separate WTF framework needs an install name (none exists today), an Info.plist, and the `_LINKED_INTO`
     ordering fix.
   - The JSC bytecode cache key is the image UUID of `computeJSCBytecodeCacheVersion`
     (JSCBytecodeCacheVersion.cpp:58-66). It stops covering WTF changes.
6. **Resource and string lookups by WebCore bundle id or by class.**
   - `CFBundleGetBundleWithIdentifier("com.apple.WebCore")` is used by:
     - **every `WEB_UI_STRING`** (`LocalizedStrings.cpp:96-118`), in WebCore and in about 40 WebKit files in every
       process. WebKit has no string table of its own;
     - QuirkTable.json (`QuirkTableCocoa.mm:44`), ContentFilterBlockedPage, missingImage, and model data
       (`WebModelPlayer.mm:230`).
   - `bundleForClass:` marker classes: `WebCoreBundleFinder` (`PlatformResourceCocoa.mm:32-43`),
     `WebCoreAudioBundleClass` (`AudioBusCocoa.mm:33-46`) and `WebCoreRenderThemeBundle` (`RenderThemeCocoa.mm:1296-1319`).
   - So `com.apple.WebCore` must be loaded in every process and must contain these marker classes.
   - Keeping the target name `WebCore` for Shared handles this, because the identifier derives from `PRODUCT_NAME`.
7. **WebKit identity is anchored on WKWebView.**
   - Child processes and webpushd use `bundleForClass:NSClassFromString(@"WKWebView")` to find sandbox profiles and
     to set `WEBKIT2_FRAMEWORK_DIR`:
     - `AuxiliaryProcessMac.mm:503-514, 645-656`
     - `WebProcessCocoa.mm:1032-1043`
     - `NetworkProcessMac.mm:78-80`
     - `GPUProcessMac.mm:84-86`
     - `WebPushDaemonMain.mm:110-118`
   - With a UI-only WebKit.framework, `WKWebView` is nil in those processes, which is a fatal sandbox failure.
   - `isSystemWebKit()` uses `class_getImageName([WKWebView class])` (`AuxiliaryProcessCocoa.mm:473-486`). That is a
     hard reference from Shared to UI, and it decides whether the `.Development` service is used.
   - `WebProcessProxyCocoa.mm:112-113` grants read access only to the WebCore and WebKit resource paths.
   - Fix: anchor on a class in WebKit_Shared, or look up the bundle by identifier or path.
8. **Paths relative to a specific image.**
   - `WebKitSwiftSoftLink.mm:37-53` finds `Frameworks/libWebKitSwift.dylib` relative to its own image via
     `dladdr`. The sandbox profiles hard-code the same path (`com.apple.WebProcess.sb.in:68-70`, `GPUProcess.sb.in:72-74`).
   - `Internal:…/IOSurfaceAdditionsBefore.mm:52-60` dlopens `@loader_path/Frameworks/libWebKitIOSurfaceContext.dylib`,
     assuming `@loader_path` is WebCore.
   - `NetworkConnectionToWebProcessMac.mm:96` hard-codes the WebContent `.xpc` path.
9. **The sandbox limits executable mapping after launch.** WebContent and GPU allow broad `file-map-executable`
   only until the `webcontent-process-launched` flag is set, then only system framework paths plus libWebKitSwift
   (`com.apple.WebProcess.sb.in:67-83, 111-117`; `GPUProcess.sb.in:72-76`). New frameworks must be linked, not
   dlopened later, and covered by the path rules.
10. **Injected-bundle SPI is exported from WebKit.framework but implemented in WebContent code.**
    - About 20 C headers in `WebProcess/InjectedBundle/API/c`, plus WKWebProcessPlugIn* and WKDOM*.
    - Bundles are loaded by `InjectedBundleCocoa.mm:134-157`. Examples: WKTR, the TestWebKitAPI bundles
      (`-undefined dynamic_lookup`), Safari.
11. **Hubs that mix processes:**
    - `APIObject.mm:171+` (`API::Object::newObject`, 92 cases of UI wrapper classes).
    - `SerializedTypeInfo.cpp` and the serializers.
    - The Additions aggregator TUs.
    - WebKit's single Swift module.
    - `NSURL (WKExtras)`, defined in both `Shared/Cocoa/WKNSURLExtras.mm` and `UIProcess/API/Cocoa/_WKNSURLExtras.mm`.
12. **Build-system assumptions:**
    - `_LINKED_INTO` absorption is first-come (WKM:623-708).
    - The allowable_client list (`WebCore/CMakeLists.txt:3489-3508`).
    - `WebKit_INTERFACE_LINK_DEPENDS` and MiniBrowser's `LINK_DEPENDS` on service names.
    - WebKit_CodeSign ordering (WK-PC:1142, 1239-1244).
    - Info.plist variables are read from scope.
    - `WEBKIT_COMPUTE_SOURCES` writes list copies by file name into a shared DerivedSources directory (§2.5).
    - `MACOSX_FRAMEWORK_IDENTIFIER` is a directory variable (WC-PC:1; WK-PC:61).
    - ANGLE's install name points into WebCore.framework (`ANGLE/CMakeLists.txt:274-282`).
    - PGO profiles are keyed by framework name.
    - Order files exist only for WebCore and JSC (Xcode, in Internal).
    - The `BUNDLE_VERSION` handshake (XPCServiceMain.mm:113-122) requires the same version on every binary.
13. **Hard-coded names in tools and tests.** These stay valid if the bundle ids stay the same:
    - `TestController.cpp:2110-2152`
    - `webkitpy/common/system/crashlogs.py:51`
    - `Internals.cpp:8602-8635`
    - The code-signing identifier prefix checks in `WebProcessProxyCocoa.mm:317` and `XPCEndpoint.mm:61`
    - `ProcessLauncherCocoa.mm:157-186, 415`
