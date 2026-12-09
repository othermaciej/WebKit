set_property(DIRECTORY . PROPERTY FOLDER "Tools")

set(TestRunnerShared_LIBRARY_TYPE OBJECT)

# Process split (prototype, Mac CMake only; see Source/cmake/WebKitProcessSplit.cmake): WebCore and WebKit are
# split into one binary per process. Link lists for the subdirectories:
# - PROCESS_SPLIT_TOOLS_ALL_LIBRARIES: every split binary besides WebCore and WebKit themselves, for test
#   executables that unit-test framework internals or host WebKitLegacy (TestWebKitAPI, TestIPC,
#   WebKitTestRunner, DumpRenderTree). -dead_strip_dylibs drops the ones a binary doesn't use.
# - PROCESS_SPLIT_TOOLS_BUNDLE_LIBRARIES: for injected bundles. They run in the WebContent process, so they must
#   not link WebKit (UI): they link the bundle SPI binary (which re-exports WebKit_Shared) and the WebCore binaries.
# The lists hold the targets themselves; the WebKit::<name> aliases link only what <name>_INTERFACE_LIBRARIES lists.
if (ENABLE_PROCESS_SPLIT)
    set(PROCESS_SPLIT_TOOLS_WEBCORE_LIBRARIES)
    set(PROCESS_SPLIT_TOOLS_WEBKIT_LIBRARIES)
    set(_process_split_binaries WebCore_UI WebCore_WebContent WebCore_Network WebCore_GPU WebCore_Legacy)
    if (ENABLE_WEBKIT)
        list(APPEND _process_split_binaries WebKit_Shared WebKit_WebContent WebKit_Network WebKit_GPU WebKit_InjectedBundle WebKit_Tests)
    endif ()
    foreach (_binary IN LISTS _process_split_binaries)
        if (NOT TARGET ${_binary})
            message(WARNING "ENABLE_PROCESS_SPLIT: split binary ${_binary} is not defined; Tools will not link it")
        elseif (_binary MATCHES "^WebCore_")
            list(APPEND PROCESS_SPLIT_TOOLS_WEBCORE_LIBRARIES ${_binary})
        else ()
            list(APPEND PROCESS_SPLIT_TOOLS_WEBKIT_LIBRARIES ${_binary})
        endif ()
    endforeach ()
    unset(_process_split_binaries)
    set(PROCESS_SPLIT_TOOLS_ALL_LIBRARIES ${PROCESS_SPLIT_TOOLS_WEBCORE_LIBRARIES} ${PROCESS_SPLIT_TOOLS_WEBKIT_LIBRARIES})
    set(PROCESS_SPLIT_TOOLS_BUNDLE_LIBRARIES ${PROCESS_SPLIT_TOOLS_WEBCORE_LIBRARIES})
    if (TARGET WebKit_InjectedBundle)
        list(PREPEND PROCESS_SPLIT_TOOLS_BUNDLE_LIBRARIES WebKit_InjectedBundle)
    endif ()
endif ()

# Individual subdirectories are added in the port's cmake file
WEBKIT_INCLUDE_CONFIG_FILES_IF_EXISTS()

if (ENABLE_LAYOUT_TESTS)
    add_subdirectory(TestRunnerShared)

    if (ENABLE_IMAGE_DIFF)
        add_subdirectory(ImageDiff)
    endif ()

    if (ENABLE_WEBKIT_LEGACY AND NOT WEBKIT_SDK_IS_IOS_FAMILY)
        add_subdirectory(DumpRenderTree)
    endif ()

    if (ENABLE_WEBKIT)
        add_subdirectory(WebKitTestRunner)
    endif ()
endif ()

if (ENABLE_API_TESTS)
    add_subdirectory(TestWebKitAPI)
endif ()
