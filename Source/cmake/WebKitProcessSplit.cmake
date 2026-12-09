# Process split (prototype, Mac CMake only).
#
# When ENABLE_PROCESS_SPLIT is ON, framework code is split into one binary per process that runs it:
#   WebKit (UI process, public API), WebKit_Shared, WebKit_WebContent, WebKit_Network, WebKit_GPU,
#   WebKit_InjectedBundle (bundle-only SPI, nested in WebKit.framework), WebKit_Tests (test-only code),
#   WebCore (shared), WebCore_UI, WebCore_WebContent, WebCore_Network, WebCore_GPU, WebCore_Legacy
#   (code only WebKitLegacy and tests need),
#   JavaScriptCore (the JavaScript engine and public API) and JavaScriptCore_Shared (WTF, bmalloc and the JSC code that
#   processes without a JavaScript engine run: the GPU process doesn't load JavaScriptCore).
# Code used only by a daemon is compiled into the daemon executable. Files no process reaches are not compiled.
#
# The assignment lives in Source/cmake/ProcessSplit/<Framework>.tsv (generated from an atom-level reachability
# analysis of a non-unified build, see the tools in ~/Work/split-notes/tools). Each line is
# "<normalized source path>\t<binary>"; unlisted sources stay in the framework's home binary.
#
# Layering: a binary links the binaries "below" it (process binaries link the shared ones). References that go
# the other way, from shared code to code of one process, only run in that process (that is what the reachability
# analysis guarantees), so they are linked as weak flat-namespace imports: they bind in that process and stay NULL
# elsewhere. PROCESS_SPLIT_ADD_WEAK_IMPORTS computes them at link time.

set(PROCESS_SPLIT_DIR "${CMAKE_SOURCE_DIR}/Source/cmake/ProcessSplit")
set(PROCESS_SPLIT_OUTPUT_DIR "${CMAKE_BINARY_DIR}/ProcessSplit")
get_filename_component(_process_split_src_root "${CMAKE_SOURCE_DIR}" REALPATH)
get_filename_component(_process_split_internal_root "${CMAKE_SOURCE_DIR}/../Internal" REALPATH)
get_filename_component(_process_split_build_root "${CMAKE_BINARY_DIR}" REALPATH)

# Normalized key for a source path: SRC/<path from the source root>, INTERNAL/<path from Internal>,
# BUILD/<path from the build directory>.
function(PROCESS_SPLIT_KEY _out _path)
    if (NOT IS_ABSOLUTE "${_path}")
        set(_path "${CMAKE_CURRENT_SOURCE_DIR}/${_path}")
    endif ()
    get_filename_component(_real "${_path}" REALPATH)
    foreach (_pair "${_process_split_src_root}|SRC" "${_process_split_internal_root}|INTERNAL" "${_process_split_build_root}|BUILD")
        string(REPLACE "|" ";" _pair "${_pair}")
        list(GET _pair 0 _root)
        list(GET _pair 1 _tag)
        string(LENGTH "${_root}/" _len)
        string(SUBSTRING "${_real}" 0 ${_len} _prefix)
        if (_prefix STREQUAL "${_root}/")
            string(SUBSTRING "${_real}" ${_len} -1 _rest)
            set(${_out} "${_tag}/${_rest}" PARENT_SCOPE)
            return()
        endif ()
    endforeach ()
    set(${_out} "${_real}" PARENT_SCOPE)
endfunction()

# Load <Framework>.tsv, then overrides.tsv, into PROCESS_SPLIT_MAP_<key> variables (in the caller's scope).
macro(PROCESS_SPLIT_LOAD_MAP _framework)
    file(STRINGS "${PROCESS_SPLIT_DIR}/${_framework}.tsv" _process_split_lines REGEX "^[^#]")
    file(STRINGS "${PROCESS_SPLIT_DIR}/overrides.tsv" _process_split_overrides REGEX "^[^#]")
    list(APPEND _process_split_lines ${_process_split_overrides})
    unset(_process_split_overrides)
    foreach (_line IN LISTS _process_split_lines)
        string(REPLACE "\t" ";" _fields "${_line}")
        list(GET _fields 0 _k)
        list(GET _fields 1 _b)
        string(STRIP "${_b}" _b)
        set("PROCESS_SPLIT_MAP_${_k}" "${_b}")
    endforeach ()
    unset(_process_split_lines)
endmacro()

# Partition the source list variable _listvar of framework _framework. Sources assigned to the home binary
# (_home) stay in _listvar; "dead" sources are dropped; every other binary B gets PROCESS_SPLIT_<B>_<suffix>
# (suffix = _suffix, e.g. SOURCES or ARC_SOURCES), and B is added to PROCESS_SPLIT_<_framework>_BINARIES.
macro(PROCESS_SPLIT_PARTITION _framework _home _listvar _suffix)
    if (NOT PROCESS_SPLIT_MAP_LOADED_${_framework})
        PROCESS_SPLIT_LOAD_MAP(${_framework})
        set(PROCESS_SPLIT_MAP_LOADED_${_framework} ON)
    endif ()
    set(_process_split_keep)
    foreach (_src IN LISTS ${_listvar})
        PROCESS_SPLIT_KEY(_k "${_src}")
        set(_b "${_home}")
        if (DEFINED "PROCESS_SPLIT_MAP_${_k}")
            set(_b "${PROCESS_SPLIT_MAP_${_k}}")
        endif ()
        if (_b STREQUAL "${_home}")
            list(APPEND _process_split_keep "${_src}")
        elseif (_b STREQUAL "dead")
            list(APPEND PROCESS_SPLIT_${_framework}_DEAD "${_src}")
        else ()
            list(APPEND PROCESS_SPLIT_${_b}_${_suffix} "${_src}")
            list(APPEND PROCESS_SPLIT_${_framework}_BINARIES "${_b}")
            list(REMOVE_DUPLICATES PROCESS_SPLIT_${_framework}_BINARIES)
        endif ()
    endforeach ()
    set(${_listvar} ${_process_split_keep})
    unset(_process_split_keep)
endmacro()

# Record the object files of a split binary (from OBJECT library targets) so the weak-import step can see every
# binary's definitions. Call once per binary with all its object targets.
#   PROCESS_SPLIT_REGISTER_OBJECTS(<binary> <object targets...> [EXCLUDE_REGEX <regex>] [EXTRA_OBJECTS <objects...>])
# EXCLUDE_REGEX drops objects of those targets that the binary doesn't link; EXTRA_OBJECTS adds objects (or generator
# expressions for them) that it links from elsewhere.
function(PROCESS_SPLIT_REGISTER_OBJECTS _binary)
    cmake_parse_arguments(_arg "" "EXCLUDE_REGEX" "EXTRA_OBJECTS" ${ARGN})
    set(_objs)
    foreach (_t IN LISTS _arg_UNPARSED_ARGUMENTS)
        set(_t_objs "$<FILTER:$<TARGET_OBJECTS:${_t}>,EXCLUDE,\\.(g|p)ch$>")
        if (_arg_EXCLUDE_REGEX)
            set(_t_objs "$<FILTER:${_t_objs},EXCLUDE,${_arg_EXCLUDE_REGEX}>")
        endif ()
        list(APPEND _objs "${_t_objs}")
    endforeach ()
    list(APPEND _objs ${_arg_EXTRA_OBJECTS})
    file(GENERATE OUTPUT "${PROCESS_SPLIT_OUTPUT_DIR}/${_binary}.objects" CONTENT "$<JOIN:${_objs},\n>\n")
    set_property(GLOBAL APPEND PROPERTY PROCESS_SPLIT_ALL_BINARIES ${_binary})
    set_property(GLOBAL APPEND PROPERTY PROCESS_SPLIT_ALL_OBJECT_TARGETS ${_arg_UNPARSED_ARGUMENTS})
endfunction()

# Add the link-time weak-import step to _target (a split binary or an executable that contains split code).
#   PROCESS_SPLIT_ADD_WEAK_IMPORTS(<target> BINARY <name whose .objects lists the target's split objects>
#                                  DEPENDS <split binaries the target links, directly or indirectly>
#                                  [OBJECT_TARGETS <object targets> WEAK_REGEX <regex>])
# Every undefined symbol of the target's objects that is defined by some other split binary that the target does
# not link (or only by a source that is not compiled) becomes "-Wl,-U,<sym>" plus a weak reference, so it is bound
# by flat-namespace lookup when present and NULL otherwise.
# OBJECT_TARGETS: the target's objects, for a target that isn't registered with PROCESS_SPLIT_REGISTER_OBJECTS (its
# definitions then don't make other binaries' references weak: JavaScriptCore_Shared, which every binary links). Such a
# target is a dependency of a registered binary (JavaScriptCore links JavaScriptCore_Shared), so its step can't wait for
# the registered binaries' objects (PROCESS_SPLIT_FINALIZE): instead, its undefined symbols that match WEAK_REGEX become
# weak imports.
function(PROCESS_SPLIT_ADD_WEAK_IMPORTS _target)
    cmake_parse_arguments(_arg "" "BINARY;WEAK_REGEX" "DEPENDS;OBJECT_TARGETS" ${ARGN})
    set(_objects_file "${PROCESS_SPLIT_OUTPUT_DIR}/${_arg_BINARY}.objects")
    if (_arg_OBJECT_TARGETS)
        set(_objects_file "${PROCESS_SPLIT_OUTPUT_DIR}/${_arg_BINARY}.objlist")
        set(_objs)
        foreach (_t IN LISTS _arg_OBJECT_TARGETS)
            list(APPEND _objs "$<FILTER:$<TARGET_OBJECTS:${_t}>,EXCLUDE,\\.(g|p)ch$>")
        endforeach ()
        file(GENERATE OUTPUT "${_objects_file}" CONTENT "$<JOIN:${_objs},\n>\n")
    endif ()
    set(_dir "${PROCESS_SPLIT_OUTPUT_DIR}/${_target}")
    set(_rsp "${_dir}/weak-imports.rsp")
    file(MAKE_DIRECTORY "${_dir}")
    # The rsp must exist at configure/generate time for CMake; the PRE_LINK step overwrites it.
    if (NOT EXISTS "${_rsp}")
        file(WRITE "${_rsp}" "")
    endif ()
    set(_deps)
    foreach (_d IN LISTS _arg_DEPENDS)
        list(APPEND _deps "${PROCESS_SPLIT_OUTPUT_DIR}/${_d}.objects")
    endforeach ()
    string(JOIN "," _deps_csv ${_deps})
    set(_weak_regex_args)
    if (_arg_WEAK_REGEX)
        set(_weak_regex_args --weak-regex "${_arg_WEAK_REGEX}")
    endif ()
    add_custom_command(TARGET ${_target} PRE_LINK
        COMMAND ${Python_EXECUTABLE} "${CMAKE_SOURCE_DIR}/Source/cmake/process-split-weak-imports.py"
            --objects "${_objects_file}"
            --depends "${_deps_csv}"
            --all-dir "${PROCESS_SPLIT_OUTPUT_DIR}"
            --dead-symbols "${PROCESS_SPLIT_DIR}/dead-symbols.txt"
            --cc "${CMAKE_C_COMPILER}" --sysroot "${CMAKE_OSX_SYSROOT}" --arch "${CMAKE_OSX_ARCHITECTURES}"
            --out-dir "${_dir}"
            ${_weak_regex_args}
        VERBATIM)
    # LINKER: and -Xlinker work for both clang and swiftc drivers (WebKit links with swiftc, which rejects -Wl,).
    target_link_options(${_target} PRIVATE "@${_rsp}" "LINKER:-weak_reference_mismatches,weak")
    if (_arg_OBJECT_TARGETS)
        return ()
    endif ()
    # The definitions of every split binary must exist before any of them links (see PROCESS_SPLIT_FINALIZE).
    set_property(GLOBAL APPEND PROPERTY PROCESS_SPLIT_WEAK_IMPORT_TARGETS ${_target})
endfunction()

# Call at the end of the top-level configuration: every target with a weak-import step needs every registered
# binary's objects to exist before it links (the step reads their symbols). This must be a file-level dependency
# (LINK_DEPENDS), not a target-level one: object libraries inherit their framework's link libraries (e.g. WebKit's
# object libraries "depend" on WebCore), so add_dependencies(WebCore <WebKit objects>) would create cycles.
function(PROCESS_SPLIT_FINALIZE)
    get_property(_all GLOBAL PROPERTY PROCESS_SPLIT_ALL_OBJECT_TARGETS)
    get_property(_targets GLOBAL PROPERTY PROCESS_SPLIT_WEAK_IMPORT_TARGETS)
    set(_objects)
    foreach (_t IN LISTS _all)
        list(APPEND _objects "$<FILTER:$<TARGET_OBJECTS:${_t}>,EXCLUDE,\\.(g|p)ch$>")
    endforeach ()
    foreach (_t IN LISTS _targets)
        set_property(TARGET ${_t} APPEND PROPERTY LINK_DEPENDS "${_objects}")
    endforeach ()
endfunction()

# Keeps JavaScriptCore (the JavaScript engine) off _target's link line, for a binary that the GPU process loads and
# that gets JavaScriptCore's headers through its framework list (which would also link it). The target links
# JavaScriptCore_Shared, and its references to the engine are weak imports (PROCESS_SPLIT_ADD_WEAK_IMPORTS without
# JavaScriptCore in DEPENDS). See Source/JavaScriptCore/ProcessSplit.cmake.
function(PROCESS_SPLIT_DONT_LINK_JAVASCRIPTCORE _target)
    set(_regex_file "${PROCESS_SPLIT_OUTPUT_DIR}/drop-JavaScriptCore.regex")
    file(WRITE "${_regex_file}.tmp" "(^|/)JavaScriptCore\\.framework/(Versions/A/)?JavaScriptCore$\n")
    file(COPY_FILE "${_regex_file}.tmp" "${_regex_file}" ONLY_IF_DIFFERENT)
    get_target_property(_launcher ${_target} RULE_LAUNCH_LINK)
    if (_launcher)
        message(FATAL_ERROR "PROCESS_SPLIT_DONT_LINK_JAVASCRIPTCORE: ${_target} already has a link launcher")
    endif ()
    set_property(TARGET ${_target} PROPERTY RULE_LAUNCH_LINK
        "${Python_EXECUTABLE} ${CMAKE_SOURCE_DIR}/Source/cmake/process-split-filter-link.py --drop-library-regex-file ${_regex_file} --")
    set_property(TARGET ${_target} APPEND PROPERTY LINK_DEPENDS "${_regex_file}")
endfunction()
