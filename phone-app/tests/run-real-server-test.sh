#!/bin/bash
# Developer only: prove the phone core against the real PC server.
set -u
cd "$(dirname "$0")/.."
JAVAC="${JAVAC:-javac}"; JAVA="${JAVA:-java}"
OUT="$(mktemp -d)"; trap 'kill ${SRV:-} 2>/dev/null; rm -rf "$OUT"' EXIT
"$JAVAC" -encoding UTF-8 -d "$OUT" app/src/main/java/com/brokenbored/caller/core/*.java tests/RealServerTest.java || exit 1
python3 tests/real_server.py "$OUT/data" > "$OUT/port.txt" 2>"$OUT/server.log" &
SRV=$!
sleep 2
timeout 40 "$JAVA" -Djava.net.preferIPv4Stack=true -cp "$OUT" RealServerTest "$(cat "$OUT/port.txt")"
