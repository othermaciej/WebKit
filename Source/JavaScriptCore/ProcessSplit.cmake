# Process split prototype (Mac CMake only), JavaScriptCore side. See Source/cmake/WebKitProcessSplit.cmake for the
# design. Included from Source/JavaScriptCore/CMakeLists.txt only when ENABLE_PROCESS_SPLIT is ON.
#
# JavaScriptCore's code is linked into two binaries:
#   JavaScriptCore         the JavaScript engine and JSC's public API, as before. Links and re-exports
#                          JavaScriptCore_Shared, so its clients (which import WTF symbols from it) see no difference.
#   JavaScriptCore_Shared  WTF and bmalloc (linked into it instead of into JavaScriptCore), plus the JSC files that a
#                          process without a JavaScript engine runs: the data types (ArrayBuffer, DataView), Yarr
#                          regular expressions, and the Options/Config state they read. The GPU process loads only this.
# The JSC files of JavaScriptCore_Shared are listed in Source/cmake/ProcessSplit/JavaScriptCore.tsv (plus
# overrides.tsv); every other JSC source stays in JavaScriptCore. Nothing is dropped: JavaScriptCore's exports are API.
#
# Frameworks that list WTF or bmalloc in their _FRAMEWORKS now link JavaScriptCore_Shared (WTF_LINKED_INTO). The split
# binaries the GPU process loads (WebCore, WebCore_GPU, WebKit_Shared, WebKit_GPU) and WebGPU don't link JavaScriptCore;
# their references to the engine are weak imports (PROCESS_SPLIT_ADD_WEAK_IMPORTS), bound in the processes that load
# JavaScriptCore and NULL in the GPU process, which never calls them. JavaScriptCore_Shared's own references to the
# engine (e.g. ArrayBuffer's garbage-collection retry, which needs a VM) are weak imports too.

# Splits JavaScriptCore's source list. Call right after WEBKIT_COMPUTE_SOURCES(JavaScriptCore), before its subtargets
# are defined, so that those only see the files that stay in JavaScriptCore.
macro(JAVASCRIPTCORE_PROCESS_SPLIT_PARTITION_SOURCES)
    PROCESS_SPLIT_PARTITION(JavaScriptCore JavaScriptCore JavaScriptCore_SOURCES SOURCES)
    foreach (_binary IN LISTS PROCESS_SPLIT_JavaScriptCore_BINARIES)
        if (NOT _binary STREQUAL "JavaScriptCore_Shared")
            message(FATAL_ERROR "ENABLE_PROCESS_SPLIT: unknown JavaScriptCore binary ${_binary} in the assignment")
        endif ()
    endforeach ()
    if (PROCESS_SPLIT_JavaScriptCore_DEAD)
        message(FATAL_ERROR "ENABLE_PROCESS_SPLIT: JavaScriptCore sources can't be dropped: ${PROCESS_SPLIT_JavaScriptCore_DEAD}")
    endif ()
endmacro()

# Defines JavaScriptCore_Shared. Call before WEBKIT_FRAMEWORK(JavaScriptCore): WEBKIT_FRAMEWORK(JavaScriptCore_Shared)
# claims WTF and bmalloc (the first framework that lists an OBJECT framework links it in).
function(JAVASCRIPTCORE_PROCESS_SPLIT_DEFINE_SHARED)
    # JavaScriptCore, WTF and bmalloc code calls across the new image boundary without export annotations (e.g. JSC
    # internals between the engine and JavaScriptCore_Shared's JSC files, libpas from the engine), so export everything.
    # The JSC subtargets copy JavaScriptCore's options. Inline functions stay hidden (-fvisibility-inlines-hidden).
    foreach (_target JavaScriptCore WTF bmalloc)
        target_compile_options(${_target} PRIVATE "$<$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>:-fvisibility=default>")
    endforeach ()
    target_compile_definitions(JavaScriptCore PRIVATE PAS_BMALLOC_HIDDEN=0)

    # JavaScriptCore_Shared compiles nothing itself and has no headers of its own: no header maps (they would also be
    # added to the include path of every later target in this directory).
    set(USE_HEADER_MAPS OFF)

    # Its JSC files compile with JavaScriptCore's flags. Not WEBKIT_DEFINE_SUBTARGET(): that copies JavaScriptCore's
    # LINK_LIBRARIES, which include JavaScriptCore_Shared (a dependency cycle); WTF and bmalloc give the same headers.
    # JavaScriptCore_HEADERS lists the generated headers, so that the build knows these files need them.
    add_library(JavaScriptCore_Shared_Objects OBJECT ${JavaScriptCore_HEADERS} ${PROCESS_SPLIT_JavaScriptCore_Shared_SOURCES})
    target_include_directories(JavaScriptCore_Shared_Objects PRIVATE $<TARGET_PROPERTY:JavaScriptCore,INCLUDE_DIRECTORIES>)
    target_include_directories(JavaScriptCore_Shared_Objects SYSTEM PRIVATE ${JavaScriptCore_SYSTEM_INCLUDE_DIRECTORIES})
    target_compile_definitions(JavaScriptCore_Shared_Objects PRIVATE JavaScriptCore_EXPORTS
        $<TARGET_PROPERTY:JavaScriptCore,COMPILE_DEFINITIONS>)
    target_compile_options(JavaScriptCore_Shared_Objects PRIVATE $<TARGET_PROPERTY:JavaScriptCore,COMPILE_OPTIONS>)
    target_link_libraries(JavaScriptCore_Shared_Objects PRIVATE WebKit::WTF WebKit::bmalloc)
    if (USE_APPLE_INTERNAL_SDK)
        target_link_libraries(JavaScriptCore_Shared_Objects PRIVATE WebKit::WebKitAdditions)
    endif ()
    # The generated headers JavaScriptCore's sources include (JavaScriptCore's own target dependencies).
    add_dependencies(JavaScriptCore_Shared_Objects Bytecodes JSCBuiltins JSCWebPreferenceOptions
        JavaScriptCore_CopyHeaders JavaScriptCore_CopyPrivateHeaders)
    if (TARGET WTF_CopyHeaders)
        add_dependencies(JavaScriptCore_Shared_Objects WTF_CopyHeaders)
    endif ()
    WEBKIT_ADD_PREFIX_HEADER(JavaScriptCore_Shared_Objects JavaScriptCorePrefix.h PREFIX_NO_CODEGEN PREFIX_LANGUAGES CXX)

    WEBKIT_FRAMEWORK_DECLARE(JavaScriptCore_Shared)
    set(JavaScriptCore_Shared_FRAMEWORKS WTF bmalloc)
    set(JavaScriptCore_Shared_LIBRARIES ${JavaScriptCore_LIBRARIES})
    set(JavaScriptCore_Shared_INTERFACE_LIBRARIES JavaScriptCore_Shared)
    target_sources(JavaScriptCore_Shared PRIVATE "$<FILTER:$<TARGET_OBJECTS:JavaScriptCore_Shared_Objects>,EXCLUDE,\\.(g|p)ch$>")

    # Read by the code signing step that WEBKIT_FRAMEWORK adds, so set it first.
    set(BUNDLE_VERSION "${MACOSX_FRAMEWORK_BUNDLE_VERSION}")
    set(SHORT_VERSION_STRING "${MACOSX_FRAMEWORK_SHORT_VERSION_STRING}")
    set(PRODUCT_NAME JavaScriptCore_Shared)
    set(PRODUCT_BUNDLE_IDENTIFIER com.apple.JavaScriptCore-Shared)
    WEBKIT_PROCESS_INFO_PLIST(${JAVASCRIPTCORE_DIR}/Info.plist ${CMAKE_CURRENT_BINARY_DIR}/JavaScriptCore_Shared-Info.plist
        TARGET JavaScriptCore_Shared)

    WEBKIT_FRAMEWORK(JavaScriptCore_Shared)

    set_target_properties(JavaScriptCore_Shared PROPERTIES
        FRAMEWORK_VERSION A
        LINKER_LANGUAGE CXX
        MACOSX_FRAMEWORK_IDENTIFIER com.apple.JavaScriptCore-Shared
        INSTALL_NAME_DIR "${JavaScriptCore_Shared_INSTALL_NAME_DIR}"
    )
    target_link_options(JavaScriptCore_Shared PRIVATE
        "LINKER:-unexported_symbols_list,${JAVASCRIPTCORE_DIR}/unexported-libc++.txt")

    # References to the engine become weak imports. The objects aren't registered as a split binary: every binary links
    # JavaScriptCore_Shared, so its definitions never need weak imports. JavaScriptCore links JavaScriptCore_Shared, so
    # the engine's objects don't exist yet when it links (JavaScriptCore's generated sources wait for its dependencies):
    # engine symbols are recognized by name (JSC and Inspector namespaces, the JS* C API) instead. An engine symbol the
    # regex misses makes the link fail.
    set(_object_targets JavaScriptCore_Shared_Objects WTF bmalloc)
    if (TARGET WTF_c)
        list(APPEND _object_targets WTF_c)
    endif ()
    PROCESS_SPLIT_ADD_WEAK_IMPORTS(JavaScriptCore_Shared BINARY JavaScriptCore_Shared DEPENDS
        OBJECT_TARGETS ${_object_targets}
        WEAK_REGEX "3JSC|9Inspector|14OpaqueJS|^_JS[A-Z]")

    # JavaScriptCore must not depend on JavaScriptCore_Shared at the target level: JavaScriptCore's generated headers,
    # which JavaScriptCore_Shared's JSC files include, would then wait for JavaScriptCore_Shared (a dependency cycle).
    # So JavaScriptCore doesn't list WTF and bmalloc (which would link JavaScriptCore_Shared); it gets their headers and
    # system libraries directly, and links JavaScriptCore_Shared through a link option (JAVASCRIPTCORE_PROCESS_SPLIT_FINISH).
    # Same for anything else linked into JavaScriptCore_Shared through them (WebKitAdditions' headers).
    set(_frameworks)
    set(_absorbed)
    foreach (_framework IN LISTS JavaScriptCore_FRAMEWORKS)
        get_property(_linked_into GLOBAL PROPERTY ${_framework}_LINKED_INTO)
        if (_linked_into STREQUAL "JavaScriptCore_Shared")
            list(APPEND _absorbed ${_framework})
        else ()
            list(APPEND _frameworks ${_framework})
        endif ()
    endforeach ()
    set(JavaScriptCore_FRAMEWORKS ${_frameworks} PARENT_SCOPE)
    set(_libraries ${JavaScriptCore_LIBRARIES})
    foreach (_framework IN LISTS _absorbed)
        get_property(_framework_libraries GLOBAL PROPERTY ${_framework}_PUBLIC_LIBRARIES)
        list(APPEND _libraries ${_framework_libraries})
    endforeach ()
    set(JavaScriptCore_LIBRARIES ${_libraries} PARENT_SCOPE)
    # WTF's and bmalloc's usage requirements, as properties (JavaScriptCore's subtargets copy them).
    foreach (_framework IN LISTS _absorbed)
        foreach (_target ${_framework} ${_framework}_PostBuild)
            if (TARGET ${_target})
                target_include_directories(JavaScriptCore PRIVATE $<TARGET_PROPERTY:${_target},INTERFACE_INCLUDE_DIRECTORIES>)
                target_compile_definitions(JavaScriptCore PRIVATE $<TARGET_PROPERTY:${_target},INTERFACE_COMPILE_DEFINITIONS>)
            endif ()
        endforeach ()
        add_dependencies(JavaScriptCore ${_framework})
    endforeach ()
endfunction()

# Call after WEBKIT_FRAMEWORK(JavaScriptCore) and its subtargets.
macro(JAVASCRIPTCORE_PROCESS_SPLIT_FINISH)
    # Clients link JavaScriptCore and import WTF (and the other JavaScriptCore_Shared symbols) from it. A file-level
    # dependency, not a target-level one (see JAVASCRIPTCORE_PROCESS_SPLIT_DEFINE_SHARED).
    target_link_options(JavaScriptCore PRIVATE
        "LINKER:-reexport_library,${CMAKE_BINARY_DIR}/JavaScriptCore_Shared.framework/Versions/A/JavaScriptCore_Shared")
    get_target_property(_link_stamp JavaScriptCore_Shared LINK_STAMP)
    if (_link_stamp)
        # Link after JavaScriptCore_Shared is signed (codesign rewrites the binary).
        set_property(TARGET JavaScriptCore APPEND PROPERTY LINK_DEPENDS ${_link_stamp})
    else ()
        set_property(TARGET JavaScriptCore APPEND PROPERTY LINK_DEPENDS
            "${CMAKE_BINARY_DIR}/JavaScriptCore_Shared.framework/Versions/A/JavaScriptCore_Shared")
    endif ()
    unset(_link_stamp)
    target_link_libraries(JavaScriptCore_PostBuild INTERFACE WebKit::JavaScriptCore_Shared)
    # A target that links JavaScriptCore gets WTF and bmalloc through the re-export (see _WEBKIT_TARGET_LINK_FRAMEWORK).
    set_property(GLOBAL PROPERTY JavaScriptCore_Shared_REEXPORTED_BY JavaScriptCore)

    # Other split binaries' references to the engine are weak imports unless they link JavaScriptCore.
    set(_jsc_object_targets JavaScriptCore)
    foreach (_subtarget JavaScriptCoreJIT LowLevelInterpreterLib)
        if (TARGET ${_subtarget})
            list(APPEND _jsc_object_targets ${_subtarget})
        endif ()
    endforeach ()
    PROCESS_SPLIT_REGISTER_OBJECTS(JavaScriptCore ${_jsc_object_targets})
    unset(_jsc_object_targets)
    unset(_subtarget)
endmacro()
