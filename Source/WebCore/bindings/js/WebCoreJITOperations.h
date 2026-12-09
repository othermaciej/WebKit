/*
 * Copyright (C) 2020-2022 Apple Inc. All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions
 * are met:
 * 1. Redistributions of source code must retain the above copyright
 *    notice, this list of conditions and the following disclaimer.
 * 2. Redistributions in binary form must reproduce the above copyright
 *    notice, this list of conditions and the following disclaimer in the
 *    documentation and/or other materials provided with the distribution.
 *
 * THIS SOFTWARE IS PROVIDED BY APPLE INC. AND ITS CONTRIBUTORS ``AS IS''
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
 * THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
 * PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL APPLE INC. OR ITS CONTRIBUTORS
 * BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
 * CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF
 * THE POSSIBILITY OF SUCH DAMAGE.
 */

#pragma once

namespace WebCore {

#if ENABLE(JIT_OPERATION_VALIDATION) || ENABLE(JIT_OPERATION_DISASSEMBLY)

#if ENABLE(JIT_OPERATION_DISASSEMBLY)
WEBCORE_EXPORT void populateDisassemblyLabels();
#else
inline void populateDisassemblyLabels() { }
#endif

#if ENABLE(JIT_OPERATION_VALIDATION)
WEBCORE_EXPORT void populateJITOperations();
#else
inline void populateJITOperations() { populateDisassemblyLabels(); }
#endif

#else
inline void populateJITOperations() { }
#endif // ENABLE(JIT_OPERATION_VALIDATION) || ENABLE(JIT_OPERATION_DISASSEMBLY)

}

#if defined(WEBKIT_PROCESS_SPLIT)

#include <JavaScriptCore/InitializeThreading.h>
#include <wtf/RuntimeApplicationChecks.h>

namespace WebCore {

// The GPU process doesn't load the JavaScript engine (JavaScriptCore), only JavaScriptCore_Shared: WTF and the JSC data
// types and regular expressions it uses. It can't call JSC::initialize(), and has no JIT operations to register.
inline bool processLoadsJavaScriptEngine()
{
    return !isInGPUProcess();
}

// JSC::initialize(), or in a process without the JavaScript engine the initialization its JSC code needs.
inline void initializeJavaScriptCoreForProcess()
{
    if (!processLoadsJavaScriptEngine()) {
        JSC::initializeWithoutJavaScript();
        return;
    }
    JSC::initialize();
}

}

// The process split prototype links WebCore's code into several images: WebCore and the images below. The JIT
// operation annotations are in the __jsc_ops section of the image that defines the operation, so every image
// registers its own section: the build compiles WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_JIT_OPERATIONS(<image>) into
// each one, and WebCore::populateJITOperations() and WebCore::populateDisassemblyLabels() call the functions of
// the images that are loaded (WebCore references them weakly, since it doesn't link those images).
#define WEBCORE_FOR_EACH_PROCESS_SPLIT_IMAGE(macro) \
    macro(WebCore_UI) \
    macro(WebCore_WebContent) \
    macro(WebCore_Network) \
    macro(WebCore_GPU) \
    macro(WebCore_Legacy)

#if ENABLE(JIT_OPERATION_VALIDATION) || ENABLE(JIT_OPERATION_DISASSEMBLY)

#include <JavaScriptCore/JITOperationList.h>

#if ENABLE(JIT_OPERATION_VALIDATION)
#define WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_POPULATE_JIT_OPERATIONS(image) \
    extern "C" WEBCORE_EXPORT void image##_populateJITOperations(); \
    void image##_populateJITOperations() \
    { \
        JSC::JITOperationList::populatePointersInEmbedder(&startOfJITOperationsIn##image, &endOfJITOperationsIn##image); \
    }
#else
#define WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_POPULATE_JIT_OPERATIONS(image)
#endif

#if ENABLE(JIT_OPERATION_DISASSEMBLY)
#define WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_POPULATE_DISASSEMBLY_LABELS(image) \
    extern "C" WEBCORE_EXPORT void image##_populateDisassemblyLabels(); \
    void image##_populateDisassemblyLabels() \
    { \
        JSC::JITOperationList::populateDisassemblyLabelsInEmbedder(&startOfJITOperationsIn##image, &endOfJITOperationsIn##image); \
    }
#else
#define WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_POPULATE_DISASSEMBLY_LABELS(image)
#endif

// The section$start/section$end symbols resolve to the section of the image being linked.
#define WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_JIT_OPERATIONS(image) \
    extern const JSC::JITOperationAnnotation startOfJITOperationsIn##image __asm__("section$start$__DATA_CONST$__jsc_ops"); \
    extern const JSC::JITOperationAnnotation endOfJITOperationsIn##image __asm__("section$end$__DATA_CONST$__jsc_ops"); \
    WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_POPULATE_JIT_OPERATIONS(image) \
    WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_POPULATE_DISASSEMBLY_LABELS(image)

#else
#define WEBCORE_DEFINE_PROCESS_SPLIT_IMAGE_JIT_OPERATIONS(image)
#endif // ENABLE(JIT_OPERATION_VALIDATION) || ENABLE(JIT_OPERATION_DISASSEMBLY)

#endif // defined(WEBKIT_PROCESS_SPLIT)
