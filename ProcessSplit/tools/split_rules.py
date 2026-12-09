"""Rules for reach.py: families, processes, roots, cut edges, binary names."""
import csv, os, re

PROCESSES = ["UI", "WebContent", "Network", "GPU", "adattributiond", "webpushd", "webpushtool"]

WEBKIT_T = {"WebKit", "WebKitUIProcess", "WebKitWebProcess", "WebKitNetworkProcess", "WebKitGPUProcess", "WebKitShared",
            "WebKitARC", "WebKitPlatform", "WebKitPlatformARC", "WebKit_SwiftInterop"}
WEBCORE_T = {"WebCore", "WebCoreDOMAndRendering", "WebCoreStyle", "WebCoreJSBindings", "WebCoreInspector",
             "WebCoreAVFoundation", "PAL", "WebCore_SwiftInterop", "PAL_SwiftInterop"}
JSC_T = {"JavaScriptCore", "JavaScriptCoreJIT"}
STUB_T = {"WebProcess": "WebContent", "WebProcessDevelopment": "WebContent", "WebProcessCaptivePortal": "WebContent",
          "WebProcessEnhancedSecurity": "WebContent", "NetworkProcess": "Network", "GPUProcess": "GPU",
          "adattributiond": "adattributiond", "webpushd": "webpushd", "webpushtool": "webpushtool"}
UI_CLIENT_T = {"WebInspector", "WebInspectorNonARC"} | set(filter(None, os.environ.get("SPLIT_UI_CLIENT_TARGETS", "").split(",")))  # plus Apple-internal UI clients
LIB_T = {"ANGLE": "ANGLE", "GLESv2": "ANGLE", "WebGPU": "WebGPU", "WebGPU_SwiftInterop": "WebGPU", "WGSLCore": "WebGPU",
         "IOSurfaceContextCore": "IOSurfaceContextCore", "WebKitSwift": "libWebKitSwift", "bmalloc": "bmalloc",
         "WebKitLegacy": "WebKitLegacy", "WebInspectorUIFramework": "WebInspectorUI"}
WEBRTC_T = {"webrtc", "vpx", "aom", "opus", "webm", "yuv", "libsrtp", "sframe", "webrtc_objc_categories"}

SPLIT_FAMILIES = {"WebKit", "WebCore", "JavaScriptCore"}
LIB_FAMILIES = {"WTF", "ANGLE", "WebGPU", "IOSurfaceContextCore", "libWebKitSwift", "bmalloc", "WebKitLegacy", "WebInspectorUI",
                "libwebrtc", "dav1d"}
TOOL_FAMILIES = {"tool"}
IGNORE_FAMILIES = {"ignore"}


def kind_of(fam):
    if fam in SPLIT_FAMILIES:
        return "split"
    if fam == "WebKitLegacy":
        return "free"
    if fam in LIB_FAMILIES:
        return "lib"
    if fam == "ignore":
        return "ignore"
    return "free"


def family_of(target, obj):
    if target in WEBKIT_T:
        return "WebKit"
    if target in WEBCORE_T:
        return "WebCore"
    if target in JSC_T:
        return "JavaScriptCore"
    if target == "WTF":
        return "WTF"
    if target in STUB_T:
        return "stub"
    if target in UI_CLIENT_T:
        return "uiclient"
    if target in LIB_T:
        return LIB_T[target]
    if target in WEBRTC_T:
        return "libwebrtc"
    if target and target.startswith("dav1d"):
        return "dav1d"
    if target and target.startswith("SwiftPrewarm"):
        return "ignore"
    return "tool"


def binary_name(fam, bucket):
    if bucket == "Dead":
        return f"{fam}(dead)"
    if fam == "WebKit":
        return {"UI": "WebKit", "Shared": "WebKit_Shared"}.get(bucket, f"WebKit_{bucket}")
    if fam == "WebCore":
        return {"Shared": "WebCore"}.get(bucket, f"WebCore_{bucket}")
    return f"{fam}_{bucket}"


UI_T = r"/Source/WebKit/UIProcess/"
WP_T = r"/Source/WebKit/WebProcess/"
NP_T = r"/Source/WebKit/NetworkProcess/"
GP_T = r"/Source/WebKit/GPUProcess/"


# Code that by WebKit's architecture only runs in WebContent (and WebKitLegacy, whose edges are never cut).
WC_ONLY_EXEMPT = (r"/Source/WebCore/(dom/messageports/|dom/QualifiedName\.cpp|dom/DOMException\.cpp|"
                  r"html/LinkRelAttribute\.cpp|html/parser/(HTMLMetaCharsetParser|HTMLTokenizer|HTMLToken|HTMLParserIdioms|"
                  r"HTMLEntityParser|HTMLEntitySearch|HTMLEntityTable|InputStreamPreprocessor|HTMLSrcsetParser)|"
                  r"editing/EditorCommand\.cpp|"
                  # GPU process: filter rendering, CDM text decoding, gradient color spaces, font sizes.
                  r"rendering/CSSFilterRenderer\.cpp|svg/graphics/filters/SVGFilterRenderer\.cpp|dom/TextDecoder\.cpp|"
                  r"html/canvas/PredefinedColorSpace\.cpp|style/StyleFontSizeFunctions\.cpp|"
                  # every process: populateJITOperations() runs in InitializeWebKit2.
                  r"bindings/js/WebCoreJITOperations\.cpp)")
WC_ONLY_BODY = (r"/Source/WebCore/(dom|html|rendering|layout|style|svg|animation|accessibility|editing)/"
                r"|/Source/WebCore/bindings/js/(?!SerializedScriptValue)"
                r"|/WebCore/DerivedSources/JS[A-Z]"
                r"|/Source/WebCore/page/(Page|LocalFrame|LocalFrameView|LocalDOMWindow|DOMWindow|Frame|FrameView|"
                r"EventHandler|DragController|FocusController|Chrome|ContextMenuController|PrintContext|FrameTree)\.cpp$"
                r"|/Source/WebCore/loader/(FrameLoader|DocumentLoader|DocumentWriter|HistoryController|PolicyChecker|"
                r"NavigationScheduler|SubframeLoader)\.cpp$"
                r"|/Source/WebCore/history/(BackForwardCache|CachedFrame|CachedPage)\.cpp$")
WC_ONLY_REGION = r"^(?!.*" + WC_ONLY_EXEMPT + r").*(?:" + WC_ONLY_BODY + r")"
# Symbols in WC_ONLY_REGION files that other processes legitimately use: transferable Detached* forms and
# generated enum <-> string helpers.
WC_ONLY_SYM = (r"(?!.*(Detached|convertEnumerationToString|parseEnumeration|expectedEnumerationValues|"
               r"ScriptDisallowedScope)).*")  # ScriptDisallowedScope::s_count is read by assertions everywhere


NON_GPU = [p for p in PROCESSES if p != "GPU"]
JSC_INIT_CALLERS = (r"/(Shared/Cocoa/WebKit2InitializeCocoa\.mm|Shared/WebKit2Initialize\.cpp|platform/WebCoreMainThread\.cpp|"
                    r"platform/cocoa/SharedBufferCocoa\.mm)$")
# The JSC files the GPU process runs (JavaScriptCore_Shared), see cut J3.
JSC_GPU_FILES = (r"runtime/(ArrayBuffer|ArrayBufferView|DataView|TypedArrayType|ArrayBufferSharingMode|Options|OptionsList|"
                 r"JSCConfig)\.cpp|assembler/CPU\.cpp|jit/ExecutableAllocator\.cpp|yarr/|DerivedSources/yarr/|"
                 r"heap/DeferGC\.cpp|bytecode/SuperSampler\.cpp")
JSC_ENGINE_REGION = r"/JavaScriptCore/(?!(.*/)?(" + JSC_GPU_FILES + r"))"


def W(src, sym, owners, definer=None, how="weak", note=""):
    """A cut edge: references from objects matching `src` to symbols matching `sym` (optionally only symbols
    defined in sources matching `definer`) stay live for `owners` and are cut for every other process.
    how="weak": realized as a weak flat-namespace import in the referencing binary (no source change).
    how="source": needs a source change (the referencing code must stop referencing the symbol)."""
    return {"src": src, "sym": sym, "owners": owners, "definer": definer, "how": how, "note": note}


def cut_edges():
    return [
        W(r"/Shared/Cocoa/AuxiliaryProcessCocoa\.mm$", r"_OBJC_CLASS_\$_WKWebView", [], how="source",
          note="C2: aux processes use [WKWebView class] as a WebKit.framework image anchor; use a Shared anchor"),
        W(r"/Shared/Cocoa/APIObject\.mm$", r"_OBJC_CLASS_\$_.*", ["UI"], definer=UI_T,
          note="C3: API::Object::newObject allocates UI wrapper classes"),
        W(r"/Shared/Cocoa/APIObject\.mm$", r"_OBJC_CLASS_\$_.*", ["WebContent"], definer=WP_T,
          note="C3: API::Object::newObject allocates bundle wrapper classes"),
        W(r"/Shared/Cocoa/APIObject\.mm$", r"_OBJC_CLASS_\$__WKHitTestResult", ["UI"],
          note="C3: _WKHitTestResult subclasses the UI class WKHitTestResult"),
        W(r"/Shared/WebPreferencesDefaultValues\.cpp$", r"__ZN6WebKit10WebProcess9singletonEv", ["WebContent"],
          note="C4: preference defaults call WebProcess::singleton() behind isInWebProcess()"),
        W(r"/Platform/cocoa/WebPrivacyHelpers\.mm$", r"_OBJC_CLASS_\$_WKContentRuleListStore", ["UI"],
          note="C5: WebPrivacyHelpers compiles content rule lists with the UI class WKContentRuleListStore"),
        W(r"/Shared/API/Cocoa/_WKRemoteObjectRegistry\.mm$", r".*UIRemoteObjectRegistry.*", ["UI"],
          note="C6: _WKRemoteObjectRegistry constructs UIRemoteObjectRegistry"),
        W(r"/Shared/API/Cocoa/_WKRemoteObjectRegistry\.mm$", r".*WebRemoteObjectRegistry.*", ["WebContent"],
          note="C6: _WKRemoteObjectRegistry constructs WebRemoteObjectRegistry"),
        W(r"/Shared/Cocoa/WebKit2InitializeCocoa\.mm$", r".*SecurityFlagsController.*", ["UI"],
          note="C7: WebKit2InitializeCocoa initializes the UI-only SecurityFlagsController"),
        W(r"/WebProcess/Inspector/mac/(Remote)?WebInspectorUIMac\.mm$", r"_OBJC_CLASS_\$_WKInspectorViewController", [],
          how="source", note="C8: WebContent inspector asks UI class WKInspectorViewController for a resource URL; "
          "move +URLForInspectorResource: to a shared helper"),
        W(r"/bindings/js/SerializedScriptValue\.cpp$", r"__ZN?K?7WebCore(?!21SerializedScriptValue)(?!.*Detached).*(D[012]Ev|5derefEv)",
          ["WebContent"], note="C9: in-memory transfer members of SerializedScriptValueInternals destroyed by ~SSV"),
        W(r"/GeneratedSerializers[A-Za-z]*\.mm$",
          r"__ZN?K?7WebCore[0-9]+(OffscreenCanvas|MessagePort|WebCodecs[A-Za-z]*Storage|RTCRtpTransformableFrame|"
          r"MediaStreamTrack|ImageBitmap|FileSystemHandle[A-Za-z]*)(D[012]Ev|5derefEv)", ["WebContent"],
          note="C9: generated decoders destroy SerializedScriptValueInternals in-memory members"),
        W(r".*", r"__ZN7WebCore4Node14removedLastRefEv", ["WebContent"],
          note="C10: Node::removedLastRef (last deref of any DOM node, incl. Document via ScriptExecutionContext::deref) "
          "only runs in WebContent"),
        W(r"/page/QuirkTable\.cpp$", r".*(CSSPropertyParser|CSSParserContext).*", ["WebContent"],
          note="C12: QuirkTable parses CSS for style quirks; other processes only use URL matching"),
        W(r"/contentextensions/ContentExtension\.cpp$", r".*StyleSheetContents.*", ["WebContent"],
          note="C13: ContentExtension builds its display:none stylesheet only in WebContent"),
        W(r"/editing/EditorCommand\.cpp$", r"__ZN?K?7WebCore.*", ["WebContent"],
          note="C14: UI only looks up command names (Editor::commandIsSupportedFromMenuOrKeyBinding); the command "
          "executors in the same table only run in WebContent"),
        W(r".*", r"__ZN7WebCore16LegacyWebArchive.*(SimpleRange|Node|LocalFrame|Document|Frame).*", ["WebContent"],
          note="C15: LegacyWebArchive creation from DOM nodes/ranges/frames only runs in WebContent"),
        W(r".*", r"__ZN7WebCore18StyleSheetContentsD[012]Ev", ["WebContent"],
          note="C16: StyleSheetContents only exist in WebContent (see C13)"),
        # JSC split: the GPU process loads JavaScriptCore_Shared (WTF, bmalloc and the few JSC files GPU runs), not the
        # JavaScript engine. Every other process keeps the whole engine.
        W(JSC_INIT_CALLERS, r"__ZN3JSC10initializeEv|__ZN7WebCore21populateJITOperationsEv", NON_GPU, how="source",
          note="J1: process initialization skips JSC::initialize() and JIT operation registration in the GPU process"),
        W(r".*", r"__ZN3IPC\d+(jsValueForDecodedArgumentValue|putJSValueForDecodeArgumentInArray|jsValueForArguments|"
          r"jsValueForDecodedMessage).*", NON_GPU,
          note="J2: IPC testing JS conversions only run in the process that runs the IPC testing API (JS)"),
        W(r"(MessageReceiver\.cpp|JSIPCBinding\.cpp|IPCTestingAPI[A-Za-z]*\.cpp|MessageArgumentDescriptions\.cpp)$",
          r"(__ZN?K?3JSC|_JS|__ZN14OpaqueJS).*", NON_GPU,
          note="J2: JS conversions in generated receivers / IPC testing only run with the IPC testing API"),
        W(r".*", r".*", NON_GPU, definer=JSC_ENGINE_REGION,
          note="J3: the GPU process runs no JavaScript: it only uses JSC's data types (ArrayBuffer, DataView), Yarr "
          "regular expressions and the Options/AssertNoGC state those read (JSC_GPU_FILES); references to the rest of "
          "JSC (heap, VM, wrappers) are on paths that need a VM"),
        W(r".*", WC_ONLY_SYM, ["WebContent"], definer=WC_ONLY_REGION,
          note="C11: DOM/HTML/rendering/layout/style/SVG/animation/accessibility/JS bindings/core page classes only "
          "run in WebContent"),
    ]


def file_splits():
    """(source-path regex, atom-name regex, new file name). File-split exceptions modelled before the source split
    existed. S1 (WKMain.mm -> WKMain*.mm per daemon) and S2 (IPCTestingAPIDecoding.cpp) are now real files in the
    tree, so nothing to model."""
    return []


def selector_edge_ok(sel):
    return True


def _webkit_rel(path):
    m = re.search(r"/Source/WebKit/(.*)$", path)
    return m.group(1) if m else None


def export_consumers(path):
    rel = _webkit_rel(path)
    if rel is None:
        if "/DerivedSources/WebKit/" in path:
            return ["UI"]
        return []
    if rel.startswith("UIProcess/"):
        return ["UI"]
    if rel.startswith("WebProcess/"):
        return ["WebContent"]
    if rel.startswith("NetworkProcess/"):
        return ["Network"]
    if rel.startswith("GPUProcess/"):
        return ["GPU"]
    if rel.startswith("webpushd/"):
        return ["webpushd"]
    if rel.startswith(("Shared/", "Platform/")):
        return ["UI", "WebContent"]
    return ["UI"]


ENTRY_SYMBOLS = {
    "WebContent": ["_WebContentServiceInitializer"],
    "Network": ["_NetworkServiceInitializer"],
    "GPU": ["_GPUServiceInitializer",
            # JSC split: the GPU process initializes the JSC state its data types and Yarr use instead of calling
            # JSC::initialize() (J1).
            "__ZN3JSC7Options34initializeWithOptionsCustomizationERKN3WTF12ScopedLambdaIFvvEEE",
            "__ZN3JSC7Options8finalizeEv", "__ZN3JSC10AssertNoGC19s_scopeReentryCountE"],
}


def roots(objs, names, fam, src, defs, notes):
    """Yield (consumer, 'sym'|'obj', value)."""
    out = []
    for i, n in enumerate(names):
        o = objs[n]
        f = fam[i]
        if f == "WebKit":
            if re.search(r"/Shared/API/Cocoa/WKMain[A-Za-z]*\.mm$", src[i]):
                continue  # service/daemon entry points, routed below
            strong = set(o["def"])
            for sym in o["exp"]:
                if sym in strong:
                    for c in export_consumers(src[i]):
                        out.append((c, "sym", sym))
        elif f == "uiclient":
            out.append(("UI", "obj", i))
        elif f == "WebKitLegacy":
            out.append(("Legacy", "obj", i))
        elif f == "tool":
            out.append(("Test", "obj", i))
    # API/SPI implemented as ObjC categories on system classes (e.g. _WKNSURLExtras): clients reach them only by
    # selector, so the files have no symbol edges. UIProcess/API -> UI; Shared/API -> UI and WebContent.
    for i, n in enumerate(names):
        if fam[i] != "WebKit" or not any(m[2] for m in objs[n].get("meth", [])):
            continue
        if "/Source/WebKit/UIProcess/API/" in src[i]:
            out.append(("UI", "obj", i))
        elif "/Source/WebKit/Shared/API/" in src[i]:
            out.append(("UI", "obj", i))
            out.append(("WebContent", "obj", i))
    for c, syms in ENTRY_SYMBOLS.items():
        for sym in syms:
            out.append((c, "sym", sym))
    for c in ("WebContent", "Network", "GPU"):
        out.append((c, "sym", "_WKXPCServiceMain"))
    out.append(("adattributiond", "sym", "_WKAdAttributionDaemonMain"))
    out.append(("webpushd", "sym", "_WKWebPushDaemonMain"))
    out.append(("webpushtool", "sym", "_WKWebPushToolMain"))
    pmap = {"UI": "UI", "WebContent": "WebContent", "Network": "Network", "GPU": "GPU", "webpushd": "webpushd"}
    recv = {}
    with open(os.path.join(notes, "data/message-receivers.tsv")) as f:
        for row in csv.DictReader(f, delimiter="\t"):
            recv[row["receiver_class"]] = [pmap[p] for p in row["receiving_process"].split("|") if p in pmap]
    for i in range(len(names)):
        m = re.match(r"(.*)MessageReceiver\.(cpp|mm|swift)$", os.path.basename(src[i]))
        if m and m.group(1) in recv:
            for c in recv[m.group(1)]:
                out.append((c, "obj", i))
    for fn, c in (("safari-imports-ui.tsv", "UI"), ("safari-imports-webcontent.tsv", "WebContent")):
        if not os.path.exists(os.path.join(notes, "data", fn)):
            continue  # Safari's imports (Apple-internal data, not in the public version)
        with open(os.path.join(notes, "data", fn)) as f:
            for row in csv.DictReader(f, delimiter="\t"):
                if c == "WebContent" and row.get("webcontent_role") not in ("wc-code", "wc-shared-value-wrapper"):
                    continue
                out.append((c, "safari", row["symbol"]))
    return out


def safari_root_ok(consumer, definer_src):
    """Safari frameworks load in both UI and WebContent; keep only roots that can run in that process.
    Safari's WebKitLegacy imports (WebView class methods, WebPreferences, ...) count as Legacy roots: referencing
    the WebView class makes all of WebView.mm live, and WebKitLegacy is re-exported anyway (accepted hole)."""
    if "/Source/WebKitLegacy/" in definer_src:
        return False
    if consumer == "UI":
        return "/Source/WebKit/WebProcess/" not in definer_src
    if consumer == "WebContent":
        return "/Source/WebKit/UIProcess/" not in definer_src
    return True
