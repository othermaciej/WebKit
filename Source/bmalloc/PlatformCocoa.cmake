list(APPEND bmalloc_PUBLIC_HEADERS
    Configurations/module.modulemap
)

if (ENABLE_PROCESS_SPLIT)
    # libpas is linked into JavaScriptCore_Shared, and JavaScriptCore calls it directly, so its API must be exported.
    list(APPEND bmalloc_PRIVATE_DEFINITIONS PAS_BMALLOC_HIDDEN=0)
else ()
    list(APPEND bmalloc_PRIVATE_DEFINITIONS PAS_BMALLOC_HIDDEN=1)
endif ()

list(APPEND bmalloc_SOURCES
    bmalloc/ProcessCheck.mm
)

find_library(FOUNDATION_LIBRARY Foundation)
list(APPEND bmalloc_LIBRARIES ${FOUNDATION_LIBRARY})

target_compile_options(bmalloc PRIVATE -fno-threadsafe-statics)
