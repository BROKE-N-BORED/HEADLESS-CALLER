#!/bin/bash
# Developer test runner (Joshua never needs this): pure-Java core, no SDK.
set -euo pipefail
cd "$(dirname "$0")"
JAVAC="${JAVAC:-javac}"; JAVA="${JAVA:-java}"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
"$JAVAC" -encoding UTF-8 -d "$OUT" app/src/main/java/com/brokenbored/caller/core/*.java tests/CoreTests.java
"$JAVA" -Djava.net.preferIPv4Stack=true -cp "$OUT" CoreTests
