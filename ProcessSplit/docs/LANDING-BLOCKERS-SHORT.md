# Process split prototype: why it can't land as-is

The prototype splits WebKit, WebCore and JavaScriptCore into per-process frameworks (Mac CMake Debug only). It builds and passes tests on par with the unsplit build, but these issues block landing it as it is.

## Runtime cost
- **Slower process launch.** Each split process spends about 0.6 s more in dyld at launch, mostly binding thousands of weak flat-namespace imports. 
- **No performance validation.** Nothing has been measured beyond test run times yet.

## Linking model
- **Heavy use of weak linking.** Where code for one process statically reaches another process's code on a path that never runs there, the reference became a weak import. Mistakes here would crash at runtime. The real fix is layering changes to remove these references.
- **Everything is exported.** Everything compiled with default symbol visibility so internals can cross the new boundaries. This bloats the export tables and makes internals effectively ABI.
- **Duplicated singletons.** A static variable inside an inline header function now gets one copy per framework. Only one stateful case has been found and fixed; others would silently split state.
- **Hidden dependencies are pinned by hand.** The split is computed by static analysis of symbol references. Dependencies it can't see (soft linking, ObjC categories, Swift, `dlsym`) are patched in a hand-maintained list, and a miss shows up as silently wrong behavior.

## Clients and the OS
- **Injected-bundle clients must change.** Bundle SPI moved to a new framework, `WebKit_InjectedBundle`. A bundle that still links WebKit.framework keeps working, but it loads the UI-process code into the WebContent process. Safari's bundle would hit this.
- **System frameworks that link WebKit.** DataDetectors, AVKit, Reveal and others link WebKit.framework, so loading them in the WebContent (or Network) process pulls in the UI-process code, but uses the builds thinner WebCore. That is worked around for now with dev-only sandbox changes that can't land.
- **The UI process isn't really split.** WebKit still re-exports WebKitLegacy, which links every WebCore framework, so the UI process loads about 90% of the code, including WebContent-only code.
- **Packaging isn't done.** The 12 new frameworks need install locations, Xcode/B&I projects, shared-cache inclusion and SDK decisions. WebCore's linking restrictions (umbrella and allowable clients) are also turned off.

## Build system
- **Mac CMake Debug only.** No Xcode, Release, iOS family, or other platforms yet.
- **The assignment of files to frameworks is a generated snapshot.** It comes from an offline analysis with tools that aren't in the tree. Nothing keeps it correct as sources change, and new files silently go to the default framework.
- **Slow builds.** Split mode requires unified builds and precompiled-header codegen to be off.
- **Build hacks.** Several steps rewrite link lines, extract code from generated files, or make assumptions specific to this prototype.

## Coverage and confidence
- **Partial testing.** Haven't run full layout tests
- **Hard-to-diagnose crashes.** A call through a missing weak import crashes inside a dyld stub as a pointer-authentication failure, often without a crash report.
- **Files left out of the build.** 519 files that no process reaches are no longer compiled, 95 of them with real code. Each needs review before it is dropped for good.
- **Unrelated fixes ride along.** One pre-existing WebKit bug fix and several small source changes the split needed should land separately first. 
