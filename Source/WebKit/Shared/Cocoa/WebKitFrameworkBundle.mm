/*
 * Copyright (C) 2026 Apple Inc. All rights reserved.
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

#import "config.h"
#import "WebKitFrameworkBundle.h"

#import <Foundation/Foundation.h>
#import <dlfcn.h>
#import <wtf/NeverDestroyed.h>
#import <wtf/cocoa/TypeCastsCocoa.h>

namespace WebKit {

static NSString * const webKitFrameworkDirectoryName = @"WebKit.framework";

static RetainPtr<NSBundle> bundleAtPath(NSString *path)
{
    if (!path.length)
        return nil;
    // Returns nil unless path is an accessible bundle directory.
    return [NSBundle bundleWithPath:path];
}

// The innermost WebKit.framework directory that contains path, or nil.
static RetainPtr<NSString> webKitFrameworkPathContainingPath(NSString *path)
{
    RetainPtr<NSArray<NSString *>> components = path.pathComponents;
    for (NSUInteger i = [components count]; i > 0; --i) {
        if ([[components objectAtIndex:i - 1] isEqualToString:webKitFrameworkDirectoryName])
            return [NSString pathWithComponents:[components subarrayWithRange:NSMakeRange(0, i)]];
    }
    return nil;
}

// Finds WebKit.framework from the image that contains this code: WebKit.framework's own binary when the frameworks
// are not split, WebKit_Shared otherwise.
static RetainPtr<NSBundle> webKitFrameworkBundleFromImageContainingThisCode()
{
    Dl_info info { };
    if (!dladdr(reinterpret_cast<const void*>(&webKitFrameworkBundleFromImageContainingThisCode), &info) || !info.dli_fname)
        return nil;

    RetainPtr<NSString> imagePath = [NSString stringWithUTF8String:info.dli_fname];
    if (!imagePath)
        return nil;

    // Installed layout: .../WebKit.framework/Versions/A/WebKit, or a split framework nested inside it, e.g.
    // .../WebKit.framework/Versions/A/Frameworks/WebKit_Shared.framework/Versions/A/WebKit_Shared.
    if (RetainPtr bundle = bundleAtPath(webKitFrameworkPathContainingPath(imagePath.get()).get()))
        return bundle;

    // Build directory layout: the split frameworks sit next to WebKit.framework, e.g.
    // <build>/WebKit_Shared.framework/Versions/A/WebKit_Shared and <build>/WebKit.framework.
    RetainPtr<NSArray<NSString *>> components = [imagePath pathComponents];
    for (NSUInteger i = [components count]; i > 0; --i) {
        if (![[components objectAtIndex:i - 1] hasSuffix:@".framework"])
            continue;
        RetainPtr<NSString> frameworksDirectory = [NSString pathWithComponents:[components subarrayWithRange:NSMakeRange(0, i - 1)]];
        return bundleAtPath([frameworksDirectory stringByAppendingPathComponent:webKitFrameworkDirectoryName]);
    }
    return nil;
}

static RetainPtr<NSBundle> computeWebKitFrameworkBundle()
{
    // WKWebView lives in WebKit.framework's own binary, which is loaded in the UI process, and in every process when
    // the frameworks are not split. Keep the historical lookup there.
    if (Class webViewClass = NSClassFromString(@"WKWebView"))
        return [NSBundle bundleForClass:webViewClass];

    if (RetainPtr bundle = webKitFrameworkBundleFromImageContainingThisCode())
        return bundle;

    // XPC services live inside WebKit.framework (Versions/A/XPCServices/ on macOS, XPCServices/ elsewhere).
    if (RetainPtr bundle = bundleAtPath(webKitFrameworkPathContainingPath([[NSBundle mainBundle] bundlePath]).get()))
        return bundle;

    if (RetainPtr bundle = [NSBundle bundleWithIdentifier:@"com.apple.WebKit"])
        return bundle;

    return [NSBundle bundleWithPath:@"/System/Library/Frameworks/WebKit.framework"];
}

RetainPtr<NSBundle> webKitFrameworkBundle()
{
    static NeverDestroyed<RetainPtr<NSBundle>> bundle = computeWebKitFrameworkBundle();
    return bundle.get();
}

RetainPtr<CFBundleRef> webKitFrameworkCFBundle()
{
    RetainPtr<NSURL> bundleURL = [webKitFrameworkBundle() bundleURL];
    if (!bundleURL)
        return nullptr;
    // CFBundleCreate returns the existing CFBundle for this URL if there is one.
    return adoptCF(CFBundleCreate(kCFAllocatorDefault, bridge_cast(bundleURL.get())));
}

} // namespace WebKit
