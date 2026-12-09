#!/bin/bash
# smoke.sh BUILD_DIR OUT_PREFIX : run a fixed set of TestWebKitAPI suites (run-api-tests-style smoke subset)
B=$1; O=$2
cd "$B" || exit 1
export __XPC_JSC_useMachForExceptions=0 JSC_useMachForExceptions=0
perl -e 'alarm 1800; exec @ARGV' ./TestWebKitAPI --skip 'GPUProcess.DoNotLeakConnectionAfterClosingWebPage' --filter 'WKNavigation.*' --filter 'GPUProcess.*' --filter 'NetworkProcess.*' --filter 'EvaluateJavaScript.*' > "$O.out" 2> "$O.err"
echo "exit=$?" >> "$O.out"
