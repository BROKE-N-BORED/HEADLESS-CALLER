#!/bin/bash
# Developer build without Gradle (the Gradle daemon is broken in the dev VM;
# GitHub Actions builds the same source with Gradle). Joshua never runs this.
# Needs: ANDROID_HOME with platforms/android-34 + build-tools/34.0.0, a JDK.
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-$HOME/workspace/android-sdk}"
JDK="${JAVA_HOME:-$HOME/workspace/jdk}"
BT="$SDK/build-tools/34.0.0"
JAR="$SDK/platforms/android-34/android.jar"
export JAVA_HOME="$JDK" PATH="$JDK/bin:$PATH"
OUT="build/manual"; rm -rf "$OUT"; mkdir -p "$OUT/classes" "$OUT/dex"

# aapt2 wants the package in the manifest; Gradle injects it from namespace
sed 's|<manifest |<manifest package="com.brokenbored.caller" |' \
  app/src/main/AndroidManifest.xml > "$OUT/AndroidManifest.xml"
"$BT/aapt2" compile --dir app/src/main/res -o "$OUT/res.zip"
"$BT/aapt2" link -o "$OUT/unsigned.apk" -I "$JAR" --manifest "$OUT/AndroidManifest.xml" \
  --min-sdk-version 26 --target-sdk-version 34 --version-code 1 --version-name 1.0.0 "$OUT/res.zip"

"$JDK/bin/javac" -encoding UTF-8 -source 8 -target 8 -cp "$JAR" -d "$OUT/classes" \
  $(find app/src/main/java -name '*.java') 2>/dev/null
"$BT/d8" --lib "$JAR" --min-api 26 --output "$OUT/dex" $(find "$OUT/classes" -name '*.class')
python3 -c "
import zipfile, sys
z = zipfile.ZipFile(sys.argv[1], 'a', zipfile.ZIP_DEFLATED)
z.write(sys.argv[2], 'classes.dex'); z.close()" "$OUT/unsigned.apk" "$OUT/dex/classes.dex"
"$BT/zipalign" -f 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"

if [ ! -f build/debug.keystore ]; then
  "$JDK/bin/keytool" -genkeypair -keystore build/debug.keystore -alias debug \
    -storepass android -keypass android -keyalg RSA -keysize 2048 -validity 3650 \
    -dname "CN=Headless Caller Debug" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks build/debug.keystore --ks-pass pass:android --key-pass pass:android \
  --out build/headless-caller-phone-debug.apk "$OUT/aligned.apk"
"$BT/apksigner" verify build/headless-caller-phone-debug.apk
echo "APK: build/headless-caller-phone-debug.apk"
