# Process split: what each framework was split into (Mac CMake Debug, ~/Work/build-split)

Regenerated 2026-12-09, after the JavaScriptCore split. **Interactive version, with every file:**
`~/Work/split-notes/viz/split-breakdown.html`, rendered by `tools/split_viz_render.py` from the data file
`viz/split-data.json`, which `tools/split_viz_data.py` regenerates from the build and source tree. Rerun both after any
rebuild.

**How the counts are made:**
- Files are the compiled translation units (.cpp/.mm/.c/.swift) linked into each binary, read from the binary's
  debug map (the object files the linker used).
- Lines are non-blank lines that aren't only comments.
- "Generated" means built from DerivedSources: JS bindings, IPC receivers and serializers, and so on.
- "The Mac build" is every file the regular Mac build compiles into WebKit's products (frameworks, dylibs, XPC
  services, daemons; not test tools): 13,466 files, 4.13M lines. That is the files of the split build plus the 519
  that the split leaves out.

## WebCore.framework (+ PAL, linked into the WebCore binaries)
| Binary | Purpose | Files | Generated | Lines |
|---|---|---:|---:|---:|
| WebCore | Shared: WebCore code that more than one process runs (graphics, network types, CSS values, crypto, scrolling, IPC-transported types). Keeps the WebCore name, bundle id, resources and headers. | 1,179 | 28 | 299,136 |
| WebCore_WebContent | Code only the WebContent process runs: DOM, HTML, rendering, layout, style, SVG, editing, JS bindings, loader core. | 4,821 | 1,617 | 1,253,517 |
| WebCore_UI | Code only the UI process runs (WebAuthn, gamepad, content-rule-list compilation, ...). | 102 | 1 | 10,296 |
| WebCore_Network | Code only the Network process runs (IndexedDB server, service/shared worker servers, ...). | 45 | 1 | 14,463 |
| WebCore_GPU | Code only the GPU process runs (some graphics, video codecs, shape detection). | 24 | 1 | 2,701 |
| WebCore_Legacy | Code only WebKitLegacy and/or tests need. | 44 | 2 | 3,882 |
| (compiled into webpushd) | WebCore code only webpushd uses. | 1 | 0 | 167 |
| Not built | No process reaches it on macOS. | 298 | 99 | 39,078 |

## WebKit.framework
| Binary | Purpose | Files | Generated | Lines |
|---|---|---:|---:|---:|
| WebKit | UI process: public API and everything only the UI process runs. Keeps the WebKit name, bundle id, headers, resources and XPC services. Re-exports WebKit_Shared, WebKit_InjectedBundle and WebKitLegacy. | 760 | 8 | 188,039 |
| WebKit_Shared | Code more than one process runs: IPC infrastructure, shared types and serializers, the "Both" C/ObjC API, XPC service main. | 454 | 158 | 295,141 |
| WebKit_WebContent | Code only the WebContent process runs (WebPage, WebFrame, WebContent-side IPC receivers, ...). | 441 | 76 | 157,198 |
| WebKit_InjectedBundle | Bundle-only SPI (WKBundle*, WKWebProcessPlugIn*, WKDOM*). Re-exported by WebKit. It links only WebKit_Shared and reaches WebContent code through weak imports, so the UI process maps only this glue. | 34 | 0 | 3,250 |
| WebKit_Network | Code only the Network process runs. | 122 | 0 | 39,047 |
| WebKit_GPU | Code only the GPU process runs. | 98 | 0 | 20,667 |
| WebKit_Tests | WebKit code only tests need. | 7 | 0 | 388 |
| (compiled into adattributiond / webpushd / webpushtool) | Daemon- and tool-only code. | 6 / 10 / 4 | 0 | 3,795 |
| (XPC service stubs) | One small main file each. | 1 each | 0 | 6 each |
| Not built | No process reaches it on macOS (mostly iOS-only sources). | 221 | 7 | 66,985 |

Not split (existing binaries that hold WebKit sources): libWebKitSwift.dylib (25 files) and _WebKit_SwiftUI (13).

## JavaScriptCore.framework (new, 2026-12-09)
| Binary | Purpose | Files | Lines |
|---|---|---:|---:|
| JavaScriptCore | The JavaScript engine and JSC's public API, as before. Links and re-exports JavaScriptCore_Shared, so its clients (Safari imports WTF through it, system frameworks) see no difference. Loaded by UI, WebContent and Network. | 1,232 | 408,718 |
| JavaScriptCore_Shared | WTF and bmalloc/libpas (346 files, 55,891 lines, moved out of JavaScriptCore), plus the 20 JSC files that a process without a JavaScript engine runs: ArrayBuffer/ArrayBufferView/DataView, Yarr (interpreter, pattern, syntax checker, Unicode tables, RegularExpression), Options/JSCConfig/CPU, ExecutableAllocator (for `disableJIT` under Lockdown Mode), AssertNoGC, SuperSampler, and the new `JSC::initializeWithoutJavaScript()`. Loaded everywhere. | 366 | 66,301 |

## Which code each process loads
The process executable plus the transitive closure of its load commands (regular, weak and re-exported dylibs) over
the build's products, plus libWebKitSwift where WebKit dlopens it. Percentages are of the Mac build.

| Process | Binaries | Files | Lines | % of files | % of lines |
|---|---:|---:|---:|---:|---:|
| UI (everything WebKit.framework loads) | 17 | 12,080 | 3,727,618 | 90% | 90% |
| WebContent | 12 | 11,270 | 3,605,281 | 84% | 87% |
| Network | 10 | 6,116 | 2,237,401 | 45% | 54% |
| GPU | 10 | 4,864 | 1,805,966 | 36% | 44% |
| adattributiond | 7 | 4,722 | 1,775,698 | 35% | 43% |
| webpushd | 7 | 4,727 | 1,778,198 | 35% | 43% |

- **The JSC split takes about 409k lines (the engine) out of the GPU process,** which would otherwise load 54% of
  the build's lines. The daemons lose the engine too: nothing they reach uses it, so `-dead_strip_dylibs` drops
  JavaScriptCore from their link.
- **The biggest remaining shared load is unsplit third-party code:** libwebrtc (760k lines in the dylib, including
  its copy of dav1d), ANGLE (306k), WebGPU (48k) and dav1d in WebCore (61k). These load in every process because
  shared WebCore links them. In GPU they are about 60% of what the process loads.
- **The UI process loads 90% of the build,** because WebKit re-exports WebKitLegacy, which links every WebCore binary
  (accepted hole).

## Not split (by decision)
- WebGPU, ANGLE, libwebrtc, dav1d and the rest of ThirdParty: contents unchanged. WebGPU and WGSL now link
  JavaScriptCore_Shared instead of JavaScriptCore, since they use only WTF.
- WebKitLegacy: contents unchanged. It links all WebCore binaries and is still re-exported by WebKit.
- Network still loads the whole engine. It reaches most of JSC (1,158 files) through content extensions, which run a
  regex-substitution redirect in a JSContext (`ContentExtensionActions.cpp:455`), the inspector, and JS conversions.
  Cutting it would follow the GPU recipe, but that redirect would first need rewriting on Yarr.

## Status and findings
- **Builds:** both build dirs, arm64e, 0 failures. Baseline: ~/Work/build-split-analysis (same tree, option OFF).
- **Tests before the JSC split:** full API run, split 13,093 vs baseline 13,087 successful of 13,198. Layout pass 1
  (17 dirs, 3,225 tests) and pass 2 (19 dirs, 5,296 tests): on par.
- **Tests after the JSC split:**
  - 803 API tests in 35 suites (GPU, WebGPU, WebGL, graphics, media, content extensions, JSC API, IPC testing,
    navigation, archives): 797 pass. Of the 6 failures, 3 also fail on the baseline, the audio-buffer ones fail the same
    way on the baseline when rerun 3x, and one is a known flaky test.
  - Layout pass 1: split 9 vs baseline 11 unexpected. The only split-only results are an accessibility isolated-tree
    assertion, already seen before the JSC split, and the inspector timing race below.
  - Runtime check: GPU processes map JavaScriptCore_Shared and no JavaScriptCore, neither the build's nor the OS's.
  - The load monitor reports no new violations.
- **Launch cost:** split processes spend about 0.6 s more in dyld (thousands of weak flat-namespace imports), so tests
  run 2-2.5x slower. The JSC split adds about 400 weak imports: WebCore 2,413 → 2,653, WebKit_Shared about 6,150 →
  6,303, and 66 in JavaScriptCore_Shared.
- **The one open split-only layout failure is a pre-existing race, not a split bug:**
  `http/tests/site-isolation/inspector/page/resources-finish-loading-after-reload.html`. Under Site Isolation the
  parent's load event fires before the cross-origin iframe has loaded. If the inspector attaches while that frame is
  still loading, its main resource is never marked finished. The baseline fails the same way when the frame is delayed
  by 0.8 s; the split's slower process launches expose it. A test-only fix is in `scratch/inspector/proposed.diff`
  (not applied); the inspector bug itself should be filed.
- **Holes:**
  - System frameworks that link WebKit (DataDetectors, AVKit, Reveal, UIKitMacHelper) pull WebKit (UI) into
    WebContent, and DataDetectors also into Network (`logs/system-webkit-holes.txt`).
  - WebKitLegacy pulls every WebCore binary into UI.
  - libwebrtc, ANGLE and WebGPU load everywhere.
- **Gaps:**
  - Function-local statics in inline functions are duplicated per image; audited, only stateful case fixed.
  - Xcode and other platforms are not done.
  - Unified builds are not supported in split mode.
  - No PGO or order files for the new binaries.

## Not compiled at all
Files no process, WebKitLegacy or test reaches on macOS: 519 (95 with code, 424 that compile to nothing on macOS,
mostly iOS-only sources). List: ~/Work/split-notes/data/atoms-out/dead-files.tsv.
