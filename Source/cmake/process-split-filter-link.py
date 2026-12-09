#!/usr/bin/env python3
# Copyright (C) 2026 Apple Inc. All rights reserved.
#
# Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
# following conditions are met:
# 1. Redistributions of source code must retain the above copyright notice, this list of conditions and the
#    following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the
#    following disclaimer in the documentation and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY APPLE INC. AND ITS CONTRIBUTORS ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES,
# INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL APPLE INC. OR ITS CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
# WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE
# USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

"""Link launcher (RULE_LAUNCH_LINK) for a process-split binary: runs the link command without the object files that
match a regex, because another split binary links them (see Source/WebKit/ProcessSplit.cmake), and without the
libraries that match another regex, because the binary must not load them (see Source/JavaScriptCore/ProcessSplit.cmake).

    process-split-filter-link.py [--exclude-regex-file <file>] [--drop-library-regex-file <file>] -- <link command...>

Fails if a regex matched no argument (it is stale) or if a response file passed to the link lists a matching object
(only direct arguments are filtered).
"""

import argparse
import os
import re
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude-regex-file")
    ap.add_argument("--drop-library-regex-file")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        sys.exit("process-split-filter-link.py: no link command")

    def read_regex(path):
        if not path:
            return None
        with open(path) as f:
            return re.compile(f.read().strip())

    exclude = read_regex(args.exclude_regex_file)
    drop_library = read_regex(args.drop_library_regex_file)
    if not exclude and not drop_library:
        sys.exit("process-split-filter-link.py: nothing to filter")

    kept, dropped, dropped_libraries = [], [], []
    for arg in command:
        if exclude and arg.endswith(".o") and exclude.search(arg):
            dropped.append(arg)
            continue
        if drop_library and drop_library.search(arg):
            dropped_libraries.append(arg)
            continue
        if arg.startswith("@") and os.path.isfile(arg[1:]):
            with open(arg[1:]) as rsp:
                for line in rsp:
                    line = line.strip()
                    if (exclude and exclude.search(line)) or (drop_library and drop_library.search(line)):
                        sys.exit(f"process-split-filter-link.py: {arg[1:]} lists {line}, which this link must not include")
        kept.append(arg)

    if exclude and not dropped:
        sys.exit(f"process-split-filter-link.py: nothing on the link line matches {exclude.pattern} (stale regex?)")
    if drop_library and not dropped_libraries:
        sys.exit(f"process-split-filter-link.py: nothing on the link line matches {drop_library.pattern} (stale regex?)")
    if dropped:
        sys.stderr.write(f"process-split-filter-link.py: not linking {len(dropped)} objects that another split binary links\n")
    os.execvp(kept[0], kept)


if __name__ == "__main__":
    main()
