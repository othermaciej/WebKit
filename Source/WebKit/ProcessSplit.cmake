# Process split prototype (Mac CMake only), WebKit side. See Source/cmake/WebKitProcessSplit.cmake for the design.
# Included from Source/WebKit/CMakeLists.txt only when ENABLE_PROCESS_SPLIT is ON.
#
# WebKit's sources are partitioned by Source/cmake/ProcessSplit/WebKit.tsv (+ overrides.tsv) into:
#   WebKit                 UI process; the public framework. Keeps its name, headers, resources, XPC services and Swift
#                          module. Re-exports WebKit_Shared (the "Both" C/ObjC API lives there) and WebKitLegacy.
#   WebKit_Shared          code more than one process runs.
#   WebKit_WebContent, WebKit_Network, WebKit_GPU
#                          code only that process runs.
#   WebKit_InjectedBundle  bundle-only SPI. Re-exported by WebKit (system frameworks and bundles link WebKit.framework
#                          and import bundle SPI from it; objc aborts on a category of a missing class), so it links
#                          only WebKit_Shared: its references to WebContent code are weak imports, which keeps the
#                          WebContent binaries out of the UI process. Re-exports WebKit_Shared.
#   WebKit_Tests           code only tests need (not to be confused with WebKitLegacy).
#   exe:<daemon>           code only that daemon runs; compiled into the daemon executable.
#
# Every split binary compiles its files in OBJECT libraries that inherit WebKit's flags (WEBKIT_DEFINE_SUBTARGET), with
# the same prefix header each file had before (the per-directory WebKitUIProcess/WebKitWebProcess/... grouping). The
# binaries themselves are link-only.

if (ENABLE_UNIFIED_BUILDS)
    message(FATAL_ERROR "ENABLE_PROCESS_SPLIT needs -DENABLE_UNIFIED_BUILDS=OFF: the assignment is per source file, so unified bundles would all stay in WebKit.")
endif ()

set(WebKit_PROCESS_SPLIT_FRAMEWORKS
    WebKit_Shared
    WebKit_WebContent
    WebKit_Network
    WebKit_GPU
    WebKit_InjectedBundle
    WebKit_Tests
)
set(WebKit_PROCESS_SPLIT_DAEMONS adattributiond webpushd webpushtool)

# Link layering. _LINKS: WebKit frameworks linked (through WEBKIT_FRAMEWORK's <T>_FRAMEWORKS, next to JavaScriptCore and
# WebCore). _WEBCORE: WebCore split binaries linked. _NEEDED: linked even when no symbol is referenced directly, because
# that process's code must be loaded for the weak imports of the shared binaries to bind (-dead_strip_dylibs would
# drop it otherwise). _DEPENDS: split binaries whose exports this binary sees at link time (direct links and their
# re-exports); everything else defined by a split binary becomes a weak import.
# _JSC: the JavaScriptCore framework linked: JavaScriptCore (the engine, which re-exports JavaScriptCore_Shared), or
# only JavaScriptCore_Shared (through WTF) for the binaries the GPU process loads (see
# Source/JavaScriptCore/ProcessSplit.cmake).
set(_WebKit_PROCESS_SPLIT_LINKS_WebKit_Shared "")
set(_WebKit_PROCESS_SPLIT_WEBCORE_WebKit_Shared "")
set(_WebKit_PROCESS_SPLIT_JSC_WebKit_Shared WTF)
set(_WebKit_PROCESS_SPLIT_DEPENDS_WebKit_Shared WebCore)

foreach (_process WebContent Network GPU)
    set(_WebKit_PROCESS_SPLIT_LINKS_WebKit_${_process} WebKit_Shared)
    set(_WebKit_PROCESS_SPLIT_WEBCORE_WebKit_${_process} WebCore_${_process})
    set(_WebKit_PROCESS_SPLIT_NEEDED_WebKit_${_process} WebCore_${_process})
    set(_WebKit_PROCESS_SPLIT_JSC_WebKit_${_process} JavaScriptCore)
    set(_WebKit_PROCESS_SPLIT_DEPENDS_WebKit_${_process} WebKit_Shared WebCore_${_process} WebCore JavaScriptCore)
endforeach ()
set(_WebKit_PROCESS_SPLIT_JSC_WebKit_GPU WTF)
set(_WebKit_PROCESS_SPLIT_DEPENDS_WebKit_GPU WebKit_Shared WebCore_GPU WebCore)

set(_WebKit_PROCESS_SPLIT_LINKS_WebKit_InjectedBundle WebKit_Shared)
set(_WebKit_PROCESS_SPLIT_REEXPORT_WebKit_InjectedBundle WebKit_Shared)
set(_WebKit_PROCESS_SPLIT_WEBCORE_WebKit_InjectedBundle)
set(_WebKit_PROCESS_SPLIT_JSC_WebKit_InjectedBundle JavaScriptCore)
set(_WebKit_PROCESS_SPLIT_DEPENDS_WebKit_InjectedBundle WebKit_Shared WebCore JavaScriptCore)

set(_WebKit_PROCESS_SPLIT_LINKS_WebKit_Tests WebKit WebKit_Shared WebKit_WebContent WebKit_Network WebKit_GPU WebKit_InjectedBundle)
set(_WebKit_PROCESS_SPLIT_WEBCORE_WebKit_Tests WebCore_UI WebCore_WebContent WebCore_Network WebCore_GPU WebCore_Legacy)
set(_WebKit_PROCESS_SPLIT_JSC_WebKit_Tests JavaScriptCore)
set(_WebKit_PROCESS_SPLIT_DEPENDS_WebKit_Tests
    WebKit WebKitLegacy WebKit_Shared WebKit_WebContent WebKit_Network WebKit_GPU WebKit_InjectedBundle
    WebCore WebCore_UI WebCore_WebContent WebCore_Network WebCore_GPU WebCore_Legacy JavaScriptCore)

# WebKit (UI) links WebKit_Shared (re-exported), WebCore_UI, WebCore, JavaScriptCore, WebKitLegacy (re-exported).
set(_WebKit_PROCESS_SPLIT_DEPENDS_WebKit WebKit_Shared WebKitLegacy WebCore_UI WebCore JavaScriptCore)
# Daemons link WebKit_Shared, WebCore and JavaScriptCore.
set(_WebKit_PROCESS_SPLIT_DEPENDS_DAEMON WebKit_Shared WebCore JavaScriptCore)

# Same grouping and order as the WebKitUIProcess/WebKitWebProcess/WebKitGPUProcess/WebKitNetworkProcess/WebKitShared
# subtargets in CMakeLists.txt, so every file keeps the prefix header it compiles with today.
set(_WebKit_PROCESS_SPLIT_GROUPS UIProcess WebProcess GPUProcess NetworkProcess DerivedSources)
set(_WebKit_PROCESS_SPLIT_PREFIX_UIProcess WebKitUIProcessPrefix.h)
set(_WebKit_PROCESS_SPLIT_PREFIX_WebProcess WebKitWebProcessPrefix.h)
set(_WebKit_PROCESS_SPLIT_PREFIX_GPUProcess WebKitGPUProcessPrefix.h)
set(_WebKit_PROCESS_SPLIT_PREFIX_NetworkProcess WebKitNetworkProcessPrefix.h)
set(_WebKit_PROCESS_SPLIT_PREFIX_DerivedSources WebKitSharedPrefix.h)

# Splits WebKit's source lists. Call right after WEBKIT_COMPUTE_SOURCES(WebKit) / (WebKitPlatform), before the
# WebKit subtargets are defined, so that those only see the files that stay in WebKit (UI).
macro(WEBKIT_PROCESS_SPLIT_PARTITION_SOURCES)
    # WebBackForwardListMessageReceiver.cpp stays in WebKit (UI) (its dispatch calls the Swift WebBackForwardList), but
    # the IPC testing API's decoders for those messages are needed in every process: give WebKit_Shared a copy of
    # just that part (see process-split-extract-ipc-testing.py).
    if (ENABLE_BACK_FORWARD_LIST_SWIFT)
        set(_ipc_testing_source "${WebKit_DERIVED_SOURCES_DIR}/ProcessSplit/WebBackForwardListMessageReceiverIPCTesting.cpp")
        add_custom_command(
            OUTPUT "${_ipc_testing_source}"
            DEPENDS "${WebKit_DERIVED_SOURCES_DIR}/UIProcess/WebBackForwardListMessageReceiver.cpp"
                "${CMAKE_SOURCE_DIR}/Source/cmake/process-split-extract-ipc-testing.py"
            COMMAND ${CMAKE_COMMAND} -E make_directory "${WebKit_DERIVED_SOURCES_DIR}/ProcessSplit"
            COMMAND ${Python_EXECUTABLE} "${CMAKE_SOURCE_DIR}/Source/cmake/process-split-extract-ipc-testing.py"
                "${WebKit_DERIVED_SOURCES_DIR}/UIProcess/WebBackForwardListMessageReceiver.cpp" "${_ipc_testing_source}"
            VERBATIM)
        # Attach the command to its own target: if the object library that compiles the output owned it, the command
        # would be ordered after that library's dependencies, which include WebCore, whose link waits for this object.
        add_custom_target(WebKitProcessSplitIPCTestingSource DEPENDS "${_ipc_testing_source}")
        list(APPEND WebKit_SOURCES "${_ipc_testing_source}")
        unset(_ipc_testing_source)
    endif ()
    PROCESS_SPLIT_PARTITION(WebKit WebKit WebKit_SOURCES SOURCES)
    if (WebKit_C_SOURCES)
        PROCESS_SPLIT_PARTITION(WebKit WebKit WebKit_C_SOURCES SOURCES)
    endif ()
    if (WebKit_ARC_SOURCES)
        PROCESS_SPLIT_PARTITION(WebKit WebKit WebKit_ARC_SOURCES ARC_SOURCES)
    endif ()
    if (WebKit_SWIFT_INTEROP_SOURCES)
        PROCESS_SPLIT_PARTITION(WebKit WebKit WebKit_SWIFT_INTEROP_SOURCES SWIFT_INTEROP_SOURCES)
        if (NOT DEFINED WebKit_SWIFT_INTEROP_SOURCES)
            # Keep WebKit_SwiftInterop defined (empty): WEBKIT_SETUP_SWIFT_AND_GENERATE_SWIFT_CPP_INTEROP_HEADER's deferred
            # code adds dependencies to it.
            set(WebKit_SWIFT_INTEROP_SOURCES "")
        endif ()
    endif ()
    if (WebKit_USE_PLATFORM_SUBTARGET)
        PROCESS_SPLIT_PARTITION(WebKit WebKit WebKitPlatform_SOURCES PLATFORM_SOURCES)
        if (WebKitPlatform_C_SOURCES)
            PROCESS_SPLIT_PARTITION(WebKit WebKit WebKitPlatform_C_SOURCES PLATFORM_SOURCES)
        endif ()
        if (WebKitPlatform_ARC_SOURCES)
            PROCESS_SPLIT_PARTITION(WebKit WebKit WebKitPlatform_ARC_SOURCES PLATFORM_ARC_SOURCES)
        endif ()
    endif ()

    foreach (_binary IN LISTS PROCESS_SPLIT_WebKit_BINARIES)
        if (NOT _binary IN_LIST WebKit_PROCESS_SPLIT_FRAMEWORKS AND NOT _binary MATCHES "^exe:")
            message(FATAL_ERROR "ProcessSplit/WebKit.tsv assigns sources to ${_binary}, which Source/WebKit/ProcessSplit.cmake does not build")
        endif ()
        if (_binary MATCHES "^exe:(.*)$" AND NOT CMAKE_MATCH_1 IN_LIST WebKit_PROCESS_SPLIT_DAEMONS)
            message(FATAL_ERROR "ProcessSplit/WebKit.tsv assigns sources to ${_binary}, which is not a WebKit daemon")
        endif ()
        # WebKit's Swift is one module, so every Swift file still compiles in the WebKit target. Files assigned to
        # WebKit_Shared are then linked into WebKit_Shared instead of WebKit (see _WEBKIT_PROCESS_SPLIT_SWIFT_OBJECTS).
        # Known gap for any other binary: its Swift stays in WebKit (UI), and C++ elsewhere that calls it gets weak
        # imports that are NULL outside the UI process.
        foreach (_suffix SOURCES PLATFORM_SOURCES)
            set(_swift ${PROCESS_SPLIT_${_binary}_${_suffix}})
            list(FILTER _swift INCLUDE REGEX "\\.swift$")
            if (_swift)
                list(REMOVE_ITEM PROCESS_SPLIT_${_binary}_${_suffix} ${_swift})
                list(APPEND WebKit_SOURCES ${_swift})
                foreach (_file IN LISTS _swift)
                    if (_binary STREQUAL "WebKit_Shared")
                        cmake_path(GET _file FILENAME _name)
                        list(APPEND WebKit_PROCESS_SPLIT_SWIFT_SHARED "${_name}")
                    else ()
                        list(APPEND WebKit_PROCESS_SPLIT_SWIFT_GAP "${_file} (${_binary})")
                    endif ()
                endforeach ()
            endif ()
        endforeach ()
    endforeach ()
    if (WebKit_PROCESS_SPLIT_SWIFT_GAP)
        list(LENGTH WebKit_PROCESS_SPLIT_SWIFT_GAP _count)
        message(STATUS "Process split: ${_count} Swift files assigned outside WebKit and WebKit_Shared stay in WebKit (UI)")
    endif ()
    if (WebKit_PROCESS_SPLIT_SWIFT_SHARED)
        list(REMOVE_DUPLICATES WebKit_PROCESS_SPLIT_SWIFT_SHARED)
        list(LENGTH WebKit_PROCESS_SPLIT_SWIFT_SHARED _count)
        message(STATUS "Process split: ${_count} Swift files compile in WebKit's module and link into WebKit_Shared")
    endif ()
    unset(_name)
    unset(_binary)
    unset(_suffix)
    unset(_swift)
    unset(_file)
    unset(_count)
endmacro()

# Defines one OBJECT library compiled exactly like a WebKit subtarget, with a standalone prefix header. Standalone and
# PREFIX_NO_CODEGEN, because a PCH chained to WebKit's (codegen) PCH would leave inline functions to WebKit's PCH object,
# which only WebKit links.
function(_WEBKIT_PROCESS_SPLIT_OBJECT_LIBRARY _target _prefix_header)
    WEBKIT_DEFINE_SUBTARGET(${_target} WebKit ${ARGN})
    WEBKIT_ADD_PREFIX_HEADER(${_target} ${_prefix_header} PREFIX_NO_CODEGEN PREFIX_LANGUAGES CXX OBJCXX)
endfunction()

# Defines the OBJECT libraries for split binary _binary (key in the .tsv) under target-name prefix _prefix, and sets
# _out_targets to the object libraries linked directly and _out_rsp_targets to the ones that have to be linked through
# a response file (see the Swift interop note below).
function(_WEBKIT_PROCESS_SPLIT_DEFINE_OBJECTS _binary _prefix _out_targets _out_rsp_targets)
    set(_targets)
    set(_rsp_targets)

    set(_rest ${PROCESS_SPLIT_${_binary}_SOURCES})
    foreach (_group IN LISTS _WebKit_PROCESS_SPLIT_GROUPS)
        set(_files ${_rest})
        list(FILTER _files INCLUDE REGEX "(^|[-/])${_group}[-/]")
        if (_files)
            list(REMOVE_ITEM _rest ${_files})
            _WEBKIT_PROCESS_SPLIT_OBJECT_LIBRARY(${_prefix}_${_group}Objs ${_WebKit_PROCESS_SPLIT_PREFIX_${_group}} ${_files})
            list(APPEND _targets ${_prefix}_${_group}Objs)
        endif ()
    endforeach ()
    if (_rest)
        _WEBKIT_PROCESS_SPLIT_OBJECT_LIBRARY(${_prefix}_Objs WebKitPrefix.h ${_rest})
        list(APPEND _targets ${_prefix}_Objs)
    endif ()

    if (PROCESS_SPLIT_${_binary}_ARC_SOURCES)
        WEBKIT_DEFINE_SUBTARGET(${_prefix}_ARCObjs WebKit ${PROCESS_SPLIT_${_binary}_ARC_SOURCES})
        target_compile_options(${_prefix}_ARCObjs PRIVATE -fobjc-arc)
        WEBKIT_ADD_PREFIX_HEADER(${_prefix}_ARCObjs WebKitPrefix.h PREFIX_NO_CODEGEN PREFIX_LANGUAGES OBJCXX)
        list(APPEND _targets ${_prefix}_ARCObjs)
    endif ()

    # Like WebKitPlatform / WebKitPlatformARC.
    if (PROCESS_SPLIT_${_binary}_PLATFORM_SOURCES)
        _WEBKIT_PROCESS_SPLIT_OBJECT_LIBRARY(${_prefix}_PlatformObjs WebKitPrefix.h ${PROCESS_SPLIT_${_binary}_PLATFORM_SOURCES})
        list(APPEND _targets ${_prefix}_PlatformObjs)
        set_property(GLOBAL APPEND PROPERTY WebKit_PROCESS_SPLIT_PLATFORM_OBJECT_TARGETS ${_prefix}_PlatformObjs)
    endif ()
    if (PROCESS_SPLIT_${_binary}_PLATFORM_ARC_SOURCES)
        WEBKIT_DEFINE_SUBTARGET(${_prefix}_PlatformARCObjs WebKit ${PROCESS_SPLIT_${_binary}_PLATFORM_ARC_SOURCES})
        target_compile_options(${_prefix}_PlatformARCObjs PRIVATE -fobjc-arc)
        WEBKIT_ADD_PREFIX_HEADER(${_prefix}_PlatformARCObjs WebKitPrefix.h PREFIX_NO_CODEGEN PREFIX_LANGUAGES OBJCXX)
        list(APPEND _targets ${_prefix}_PlatformARCObjs)
        set_property(GLOBAL APPEND PROPERTY WebKit_PROCESS_SPLIT_PLATFORM_OBJECT_TARGETS ${_prefix}_PlatformARCObjs)
    endif ()

    # Like WebKit_SwiftInterop: these include WebKit-Swift-Generated.h, which WebKit's Swift compile writes. Their objects
    # must not become a target dependency of the binary that links them, or the binary's object-order dependencies would
    # wait for WebKit's Swift module, which waits for WebKit's dependencies (a Ninja cycle). So they are linked through a
    # response file plus LINK_DEPENDS, exactly like WebKit_SwiftInterop is linked into WebKit.
    if (PROCESS_SPLIT_${_binary}_SWIFT_INTEROP_SOURCES)
        set(_interop ${_prefix}_SwiftInteropObjs)
        WEBKIT_DEFINE_SUBTARGET(${_interop} WebKit ${PROCESS_SPLIT_${_binary}_SWIFT_INTEROP_SOURCES})
        WEBKIT_ADD_PREFIX_HEADER(${_interop} WebKitPrefix.h PREFIX_NO_CODEGEN PREFIX_LANGUAGES CXX OBJCXX)
        target_compile_definitions(${_interop} PRIVATE WK_COMPILING_SWIFT_INTEROP_SUBTARGET)
        add_dependencies(${_interop} WebKit_DerivedHeadersForSwift)
        # WebKit_SwiftCxxHeader is created in a deferred call; bake the target name into the deferred call now.
        cmake_language(EVAL CODE "cmake_language(DEFER CALL add_dependencies ${_interop} WebKit_SwiftCxxHeader)")
        list(APPEND _rsp_targets ${_interop})
    endif ()

    set(${_out_targets} ${_targets} PARENT_SCOPE)
    set(${_out_rsp_targets} ${_rsp_targets} PARENT_SCOPE)
endfunction()

# Links the objects of _objects_targets into _target through a response file and LINK_DEPENDS, without a target
# dependency (see the Swift interop note above).
function(_WEBKIT_PROCESS_SPLIT_LINK_OBJECTS_WITH_RSP _target)
    foreach (_objects_target IN LISTS ARGN)
        set(_objects "$<FILTER:$<TARGET_OBJECTS:${_objects_target}>,EXCLUDE,\\.(g|p)ch$>")
        set(_rsp "${CMAKE_CURRENT_BINARY_DIR}/CMakeFiles/${_objects_target}.dir/$<CONFIG>/objects.rsp")
        file(GENERATE OUTPUT "${_rsp}" CONTENT "$<JOIN:${_objects},\n>")
        target_link_options(${_target} PRIVATE "@${_rsp}")
        set_property(TARGET ${_target} APPEND PROPERTY LINK_DEPENDS "${_objects};${_rsp}")
    endforeach ()
endfunction()

# Links WebKit's Swift objects that match _regex into _target, the same way (no target dependency: the Swift objects
# are WebKit's, and WebKit links after the split frameworks).
function(_WEBKIT_PROCESS_SPLIT_LINK_WEBKIT_SWIFT_OBJECTS _target _regex)
    set(_objects "$<FILTER:$<TARGET_OBJECTS:WebKit>,INCLUDE,${_regex}>")
    set(_rsp "${CMAKE_CURRENT_BINARY_DIR}/CMakeFiles/${_target}.dir/$<CONFIG>/webkit-swift-objects.rsp")
    file(GENERATE OUTPUT "${_rsp}" CONTENT "$<JOIN:${_objects},\n>")
    target_link_options(${_target} PRIVATE "@${_rsp}" "-L${CMAKE_OSX_SYSROOT}/usr/lib/swift")
    set_property(TARGET ${_target} APPEND PROPERTY LINK_DEPENDS "${_objects};${_rsp}")
endfunction()

# Swift files linked into WebKit_Shared that WebKit (UI) links too. Swift's internal declarations are hidden symbols, so
# a file whose internals the Swift left in WebKit uses can't be taken out of WebKit; it is linked into both binaries,
# and each binary uses its own copy. Keep this list to helpers without classes (no __objc_classlist entries): a class in
# both images would be registered twice with the Objective-C runtime in the UI process. A missing entry shows up as
# undefined hidden symbols when WebKit links.
set(_WebKit_PROCESS_SPLIT_SWIFT_IN_BOTH
    Concurrency+Extras.swift
    MessageCheck.swift
    StdlibExtras.swift
)

# Sets _out_shared_regex to a regex matching the objects of all of WebKit's Swift files assigned to WebKit_Shared, and
# _out_moved_regex to the ones of those that WebKit (UI) doesn't link. Swift needs file names to be unique in a module,
# so the file name identifies the object.
function(_WEBKIT_PROCESS_SPLIT_SWIFT_REGEXES _out_shared_regex _out_moved_regex)
    set(_shared)
    set(_moved)
    foreach (_name IN LISTS WebKit_PROCESS_SPLIT_SWIFT_SHARED)
        string(REGEX REPLACE "([][+.*()^$?|\\\\])" "\\\\\\1" _escaped "${_name}")
        list(APPEND _shared "${_escaped}")
        if (NOT _name IN_LIST _WebKit_PROCESS_SPLIT_SWIFT_IN_BOTH)
            list(APPEND _moved "${_escaped}")
        endif ()
    endforeach ()
    foreach (_name IN LISTS _WebKit_PROCESS_SPLIT_SWIFT_IN_BOTH)
        if (NOT _name IN_LIST WebKit_PROCESS_SPLIT_SWIFT_SHARED)
            message(FATAL_ERROR "Process split: ${_name} is in _WebKit_PROCESS_SPLIT_SWIFT_IN_BOTH but not assigned to WebKit_Shared")
        endif ()
    endforeach ()
    set(_shared_regex "")
    set(_moved_regex "")
    if (_shared)
        string(JOIN "|" _shared_regex ${_shared})
        set(_shared_regex "/(${_shared_regex})\\.o$")
    endif ()
    if (_moved)
        string(JOIN "|" _moved_regex ${_moved})
        set(_moved_regex "/(${_moved_regex})\\.o$")
    endif ()
    set(${_out_shared_regex} "${_shared_regex}" PARENT_SCOPE)
    set(${_out_moved_regex} "${_moved_regex}" PARENT_SCOPE)
endfunction()

# Link options every split WebKit framework shares with WebKit (Mac). -dead_strip_dylibs drops what a binary doesn't use.
macro(_WEBKIT_PROCESS_SPLIT_SET_LINK_OPTIONS)
    set(WebKit_PROCESS_SPLIT_LINK_OPTIONS
        -F${CMAKE_BINARY_DIR}
        # See WebKit's: the precompiled headers' objects keep references to inline functions otherwise.
        "$<$<CONFIG:Debug>:LINKER:-dead_strip>"
        "SHELL:-framework AuthKit"
        -lsandbox
        "LINKER:-weak_framework,PowerLog"
        "LINKER:-weak_framework,CoreML"
        "LINKER:-weak_framework,NaturalLanguage"
        "LINKER:-weak_framework,CorePrediction"
        "LINKER:-weak_framework,BrowserEngineKit"
        # WK_RUNNINGBOARD_SERVICES_LDFLAGS (see WebKit's link options in PlatformCocoa.cmake).
        "LINKER:-framework,RunningBoardServices"
        "LINKER:-delay_framework,CoreTelephony"
        "SHELL:-Xlinker -weak_library -Xlinker ${CMAKE_OSX_SYSROOT}/usr/lib/libAccessibility.tbd"
        "SHELL:-Xlinker -weak_library -Xlinker ${CMAKE_OSX_SYSROOT}/usr/lib/libnetworkextension.tbd"
        "SHELL:-Xlinker -weak_library -Xlinker ${CMAKE_OSX_SYSROOT}/usr/lib/libbsm.tbd"
        ${WebKit_UNEXPORTED_SYMBOL_LINK_OPTIONS}
    )
    if (USE_LIBWEBRTC)
        list(APPEND WebKit_PROCESS_SPLIT_LINK_OPTIONS "LINKER:-weak_library,$<TARGET_FILE:webrtc>")
    endif ()
endmacro()

# Defines split framework _binary.
function(_WEBKIT_PROCESS_SPLIT_FRAMEWORK _binary)
    # The framework compiles nothing itself, and its headers stay in WebKit.framework: no header maps (they would also
    # be added to the include path of every later target in this directory).
    set(USE_HEADER_MAPS OFF)

    _WEBKIT_PROCESS_SPLIT_DEFINE_OBJECTS(${_binary} ${_binary} _objects _rsp_objects)

    set(${_binary}_LIBRARY_TYPE SHARED)
    WEBKIT_FRAMEWORK_DECLARE(${_binary})
    set(${_binary}_OUTPUT_NAME ${_binary})
    set(${_binary}_FRAMEWORKS ${_WebKit_PROCESS_SPLIT_JSC_${_binary}} WebCore ${_WebKit_PROCESS_SPLIT_LINKS_${_binary}})
    set(${_binary}_PRIVATE_LIBRARIES ${_WebKit_PROCESS_SPLIT_SYSTEM_LIBRARIES})
    foreach (_webcore_binary IN LISTS _WebKit_PROCESS_SPLIT_WEBCORE_${_binary})
        if (TARGET ${_webcore_binary})
            # The bare target links the binary; the alias orders the link after its code signing (link stamp).
            list(APPEND ${_binary}_PRIVATE_LIBRARIES ${_webcore_binary} WebKit::${_webcore_binary})
        else ()
            message(WARNING "Process split: ${_binary} should link ${_webcore_binary}, which is not defined (yet)")
        endif ()
    endforeach ()
    set(${_binary}_INTERFACE_LIBRARIES ${_binary})
    foreach (_objects_target IN LISTS _objects)
        target_sources(${_binary} PRIVATE "$<FILTER:$<TARGET_OBJECTS:${_objects_target}>,EXCLUDE,\\.(g|p)ch$>")
    endforeach ()

    # Read by the code signing step that WEBKIT_FRAMEWORK adds, so set it first.
    string(REPLACE "_" "-" _bundle_name ${_binary})
    set(PRODUCT_NAME ${_binary})
    set(PRODUCT_BUNDLE_IDENTIFIER com.apple.${_bundle_name})
    WEBKIT_PROCESS_INFO_PLIST(${WEBKIT_DIR}/Info.plist ${CMAKE_CURRENT_BINARY_DIR}/${_binary}-Info.plist TARGET ${_binary})

    WEBKIT_FRAMEWORK(${_binary})

    set_target_properties(${_binary} PROPERTIES
        FRAMEWORK_VERSION A
        LINKER_LANGUAGE CXX
        MACOSX_FRAMEWORK_IDENTIFIER com.apple.${_bundle_name}
        INSTALL_NAME_DIR "${WebCore_INSTALL_NAME_DIR}"
    )
    target_link_options(${_binary} PRIVATE ${WebKit_PROCESS_SPLIT_LINK_OPTIONS})
    if (USE_LIBWEBRTC)
        add_dependencies(${_binary} webrtc)
    endif ()
    _WEBKIT_PROCESS_SPLIT_LINK_OBJECTS_WITH_RSP(${_binary} ${_rsp_objects})
    set(_extra_objects)
    if (_binary STREQUAL "WebKit_Shared")
        _WEBKIT_PROCESS_SPLIT_SWIFT_REGEXES(_swift_shared_regex _swift_moved_regex)
        if (_swift_shared_regex)
            _WEBKIT_PROCESS_SPLIT_LINK_WEBKIT_SWIFT_OBJECTS(${_binary} "${_swift_shared_regex}")
            set(_extra_objects EXTRA_OBJECTS "$<FILTER:$<TARGET_OBJECTS:WebKit>,INCLUDE,${_swift_shared_regex}>")
        endif ()
    endif ()

    foreach (_needed IN LISTS _WebKit_PROCESS_SPLIT_NEEDED_${_binary})
        if (TARGET ${_needed})
            set_property(TARGET ${_binary} PROPERTY LINK_LIBRARY_OVERRIDE_${_needed} NEEDED_FRAMEWORK)
        endif ()
    endforeach ()
    foreach (_reexported IN LISTS _WebKit_PROCESS_SPLIT_REEXPORT_${_binary})
        set_property(TARGET ${_binary} PROPERTY LINK_LIBRARY_OVERRIDE_${_reexported} REEXPORT_FRAMEWORK)
    endforeach ()

    PROCESS_SPLIT_REGISTER_OBJECTS(${_binary} ${_objects} ${_rsp_objects} ${_extra_objects})
    PROCESS_SPLIT_ADD_WEAK_IMPORTS(${_binary} BINARY ${_binary} DEPENDS ${_WebKit_PROCESS_SPLIT_DEPENDS_${_binary}})
endfunction()

# Defines every split binary and links WebKit (UI) against them. Call after WEBKIT_FRAMEWORK(WebKit) and WebKit's own
# subtargets, and before WEBKIT_DEFINE_AUXILIARY_PROCESSES() (the daemons use the objects defined here).
macro(WEBKIT_PROCESS_SPLIT_DEFINE_BINARIES)
    # System libraries for the split frameworks: WebKit's, without the frameworks WEBKIT_FRAMEWORK(WebKit) added.
    set(_WebKit_PROCESS_SPLIT_SYSTEM_LIBRARIES ${WebKit_LIBRARIES} ${WebKit_PRIVATE_LIBRARIES})
    list(FILTER _WebKit_PROCESS_SPLIT_SYSTEM_LIBRARIES EXCLUDE REGEX "^WebKit::")
    _WEBKIT_PROCESS_SPLIT_SET_LINK_OPTIONS()

    # All WebKit and WebCore code is compiled with default visibility: hidden symbols can't cross the new binary
    # boundaries. The subtargets copy WebKit's options. Inline functions stay hidden (-fvisibility-inlines-hidden).
    target_compile_options(WebKit PRIVATE "$<$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>:-fvisibility=default>")
    target_compile_definitions(WebKit PRIVATE "$<$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>:WEBKIT_PROCESS_SPLIT=1>")
    # WebKit's Swift imports WebKit's own Clang module, so every Swift object would autolink WebKit. That is a no-op in
    # WebKit, but WebKit_Shared links some of these objects and must not load WebKit (UI). ld-prime has no
    # -ignore_auto_link_option, so drop the autolink entry at compile time (libWebKitSwift does the same). Likewise for
    # JavaScriptCore, which the GPU process doesn't load (WebKit_Shared links JavaScriptCore_Shared; WebKit links
    # JavaScriptCore explicitly).
    webkit_target_add_swift_options(WebKit "-Xfrontend -disable-autolink-framework -Xfrontend WebKit"
        "-Xfrontend -disable-autolink-framework -Xfrontend JavaScriptCore")

    foreach (_binary IN LISTS WebKit_PROCESS_SPLIT_FRAMEWORKS)
        if (_binary STREQUAL "WebKit_Tests")
            # Links WebKit (UI), so WebKit has to be linked against the others first.
            continue ()
        endif ()
        _WEBKIT_PROCESS_SPLIT_FRAMEWORK(${_binary})
    endforeach ()
    if (TARGET WebKitProcessSplitIPCTestingSource)
        foreach (_objects_target WebKit_Shared_DerivedSourcesObjs WebKit_Shared_Objs)
            if (TARGET ${_objects_target})
                add_dependencies(${_objects_target} WebKitProcessSplitIPCTestingSource)
            endif ()
        endforeach ()
    endif ()

    # WebKit (UI). WebKit_Shared is linked and re-exported through a link option, not target_link_libraries(): every
    # WebKit subtarget (including the split binaries' object libraries) copies WebKit's LINK_LIBRARIES, so listing
    # WebKit_Shared there would make WebKit_Shared's own objects depend on WebKit_Shared. Same approach as the iOS
    # WebKitLegacy re-export.
    add_dependencies(WebKit WebKit_Shared)
    target_link_options(WebKit PRIVATE "LINKER:-reexport_library,$<TARGET_LINKER_FILE:WebKit_Shared>")
    get_target_property(_link_stamp WebKit_Shared LINK_STAMP)
    if (_link_stamp)
        # Link after WebKit_Shared is signed (codesign rewrites the binary).
        set_property(TARGET WebKit APPEND PROPERTY LINK_DEPENDS ${_link_stamp})
    endif ()
    # Bundle SPI stays reachable through WebKit.framework (see the WebKit_InjectedBundle comment above).
    add_dependencies(WebKit WebKit_InjectedBundle)
    target_link_options(WebKit PRIVATE "LINKER:-reexport_library,$<TARGET_LINKER_FILE:WebKit_InjectedBundle>")
    get_target_property(_link_stamp WebKit_InjectedBundle LINK_STAMP)
    if (_link_stamp)
        set_property(TARGET WebKit APPEND PROPERTY LINK_DEPENDS ${_link_stamp})
    endif ()
    if (TARGET WebCore_UI)
        target_link_libraries(WebKit PRIVATE WebCore_UI WebKit::WebCore_UI)
        set_property(TARGET WebKit PROPERTY LINK_LIBRARY_OVERRIDE_WebCore_UI NEEDED_FRAMEWORK)
    else ()
        message(WARNING "Process split: WebKit should link WebCore_UI, which is not defined (yet)")
    endif ()

    set(_webkit_objects WebKit)
    foreach (_subtarget WebKitUIProcess WebKitWebProcess WebKitGPUProcess WebKitNetworkProcess WebKitShared
                        WebKit_SwiftInterop WebKitARC WebKitPlatform WebKitPlatformARC)
        if (TARGET ${_subtarget})
            list(APPEND _webkit_objects ${_subtarget})
        endif ()
    endforeach ()
    # WebKit's Swift objects that are linked into WebKit_Shared instead (see _WEBKIT_PROCESS_SPLIT_SWIFT_IN_BOTH) are
    # compiled by WebKit, so CMake puts them on WebKit's link line; a link launcher takes them off it again.
    _WEBKIT_PROCESS_SPLIT_SWIFT_REGEXES(_swift_shared_regex _swift_moved_regex)
    set(_webkit_exclude)
    if (_swift_moved_regex)
        set(_webkit_exclude EXCLUDE_REGEX "${_swift_moved_regex}")
        set(_filter_regex_file "${PROCESS_SPLIT_OUTPUT_DIR}/WebKit-link-exclude.regex")
        file(WRITE "${_filter_regex_file}.tmp" "${_swift_moved_regex}\n")
        file(COPY_FILE "${_filter_regex_file}.tmp" "${_filter_regex_file}" ONLY_IF_DIFFERENT)
        set_property(TARGET WebKit PROPERTY RULE_LAUNCH_LINK
            "${Python_EXECUTABLE} ${CMAKE_SOURCE_DIR}/Source/cmake/process-split-filter-link.py --exclude-regex-file ${_filter_regex_file} --")
        set_property(TARGET WebKit APPEND PROPERTY LINK_DEPENDS "${_filter_regex_file}")
    endif ()
    PROCESS_SPLIT_REGISTER_OBJECTS(WebKit ${_webkit_objects} ${_webkit_exclude})
    PROCESS_SPLIT_ADD_WEAK_IMPORTS(WebKit BINARY WebKit DEPENDS ${_WebKit_PROCESS_SPLIT_DEPENDS_WebKit})

    _WEBKIT_PROCESS_SPLIT_FRAMEWORK(WebKit_Tests)

    # Daemon-only code: compiled into the daemon (see WEBKIT_PROCESS_SPLIT_SETUP_DAEMON).
    foreach (_daemon IN LISTS WebKit_PROCESS_SPLIT_DAEMONS)
        _WEBKIT_PROCESS_SPLIT_DEFINE_OBJECTS(exe:${_daemon} exe_${_daemon}
            WebKit_PROCESS_SPLIT_OBJECTS_exe_${_daemon} WebKit_PROCESS_SPLIT_RSP_OBJECTS_exe_${_daemon})
    endforeach ()

    unset(_binary)
    unset(_daemon)
    unset(_link_stamp)
    unset(_subtarget)
    unset(_webkit_objects)
endmacro()

# XPC service _target for process _process (WebContent, Network or GPU): links its process framework(s) and
# WebKit_Shared (for WKXPCServiceMain) instead of WebKit. The process frameworks are NEEDED: the stub references none
# of their symbols (XPCServiceMain finds the initializer with dlsym), but they must be loaded at launch, before the
# sandbox is applied.
function(WEBKIT_PROCESS_SPLIT_SETUP_SERVICE _target _process)
    set(_frameworks WebKit_${_process})
    if (_process STREQUAL "WebContent")
        list(APPEND _frameworks WebKit_InjectedBundle)
    endif ()
    foreach (_framework IN LISTS _frameworks)
        target_link_libraries(${_target} PRIVATE WebKit::${_framework})
        set_property(TARGET ${_target} PROPERTY LINK_LIBRARY_OVERRIDE_${_framework} NEEDED_FRAMEWORK)
    endforeach ()
    target_link_libraries(${_target} PRIVATE
        WebKit::WebKit_Shared
        # The stub includes <WebKit/WKMain.h> and reuses WebKit's PCH: keep WebKit's compile usage requirements.
        $<COMPILE_ONLY:WebKit>
    )
    target_compile_definitions(${_target} PRIVATE WEBKIT_PROCESS_SPLIT=1)
    target_link_options(${_target} PRIVATE -F${CMAKE_BINARY_DIR})
endfunction()

# Daemon _target (adattributiond, webpushd, webpushtool): its own split objects (WebKit's, and WebCore's from the global
# property WEBCORE_PROCESS_SPLIT_OBJECT_TARGETS_exe:<daemon> that Source/WebCore sets), plus WebKit_Shared, WebCore and
# JavaScriptCore instead of WebKit. (In split mode WebCore has no -umbrella/-allowable_client restriction.)
function(WEBKIT_PROCESS_SPLIT_SETUP_DAEMON _target)
    get_property(_webcore_objects GLOBAL PROPERTY WEBCORE_PROCESS_SPLIT_OBJECT_TARGETS_exe:${_target})
    set(_objects ${WebKit_PROCESS_SPLIT_OBJECTS_exe_${_target}} ${_webcore_objects})
    set(_rsp_objects ${WebKit_PROCESS_SPLIT_RSP_OBJECTS_exe_${_target}})
    foreach (_objects_target IN LISTS _objects)
        target_sources(${_target} PRIVATE "$<FILTER:$<TARGET_OBJECTS:${_objects_target}>,EXCLUDE,\\.(g|p)ch$>")
    endforeach ()
    _WEBKIT_PROCESS_SPLIT_LINK_OBJECTS_WITH_RSP(${_target} ${_rsp_objects})
    target_link_libraries(${_target} PRIVATE
        WebKit::WebKit_Shared
        WebKit::WebCore
        WebKit::JavaScriptCore
        ${_WebKit_PROCESS_SPLIT_SYSTEM_LIBRARIES}
        $<COMPILE_ONLY:WebKit>
    )
    target_compile_definitions(${_target} PRIVATE WEBKIT_PROCESS_SPLIT=1)
    target_link_options(${_target} PRIVATE ${WebKit_PROCESS_SPLIT_LINK_OPTIONS})
    # WebKit_Shared reaches daemon-only code (e.g. the PushClientConnection message receiver calling PushClientConnection
    # methods) through weak flat-namespace imports, which bind only to exported symbols. -dead_strip removes or hides
    # main-executable symbols that nothing at link time references, so export them all.
    target_link_options(${_target} PRIVATE "LINKER:-export_dynamic")
    if (_objects OR _rsp_objects)
        PROCESS_SPLIT_REGISTER_OBJECTS(exe_${_target} ${_objects} ${_rsp_objects})
        PROCESS_SPLIT_ADD_WEAK_IMPORTS(${_target} BINARY exe_${_target} DEPENDS ${_WebKit_PROCESS_SPLIT_DEPENDS_DAEMON})
    endif ()
endfunction()

# libWebKitSwift.dylib is dlopened in the GPU and WebContent processes too, so it must not load WebKit (UI). It links
# WebKit_Shared, and weak-imports the one UI-only symbol it uses (_WKTextPreview, WritingTools), which stays NULL outside
# the UI process. Swift auto-linking of WebKit and _WebKit_SwiftUI (which links WebKit) is disabled.
function(WEBKIT_PROCESS_SPLIT_SETUP_WEBKITSWIFT)
    target_link_libraries(WebKitSwift PRIVATE WebKit::WebKit_Shared $<COMPILE_ONLY:WebKit>)
    webkit_target_add_swift_options(WebKitSwift
        "-Xfrontend -disable-autolink-framework -Xfrontend WebKit"
        "-Xfrontend -disable-autolink-framework -Xfrontend _WebKit_SwiftUI"
    )
    set(_weak_symbols "_OBJC_CLASS_$__WKTextPreview")
    set(_weak_source "${CMAKE_CURRENT_BINARY_DIR}/WebKitSwiftWeakImports.c")
    set(_content "// Generated by Source/WebKit/ProcessSplit.cmake: weak imports of libWebKitSwift.dylib.\n")
    foreach (_symbol IN LISTS _weak_symbols)
        string(APPEND _content "__asm__(\".weak_reference ${_symbol}\");\n")
        # libWebKitSwift links with swiftc, which only accepts linker flags through -Xlinker (LINKER: below).
        target_link_options(WebKitSwift PRIVATE "LINKER:-U,${_symbol}")
    endforeach ()
    file(CONFIGURE OUTPUT "${_weak_source}" CONTENT "${_content}" @ONLY)
    target_sources(WebKitSwift PRIVATE "${_weak_source}")
    target_link_options(WebKitSwift PRIVATE "LINKER:-weak_reference_mismatches,weak")
endfunction()
