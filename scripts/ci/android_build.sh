#!/usr/bin/env bash
# Build dell'APK Android di prova (W-ARC-004, CA-ARC-004-01): app standalone, senza Expo Go.
# Uso: scripts/ci/android_build.sh   (da eseguire dopo npm ci in mobile/)
# Uscita: mobile/android/app/build/outputs/apk/release/app-release.apk
set -euo pipefail
cd "$(dirname "$0")/../../mobile"

# 1. Progetto nativo dal modello fissato nel lockfile (nessun modello scaricato).
npm run prebuild

# 2. Gradle verificato: wrapper JAR e distribuzione con SHA-256 pubblicati da gradle.org/release-checksums.
WRAPPER_JAR_SHA256="b3a875ddc1f044746e1b1a55f645584505f4a10438c1afea9f15e92a7c42ec13"   # wrapper ufficiale Gradle 9.3.1
GRADLE_VERSION="9.4.1"
GRADLE_BIN_SHA256="2ab2958f2a1e51120c326cad6f385153bb11ee93b3c216c5fccebfdfbb7ec6cb"
echo "${WRAPPER_JAR_SHA256}  android/gradle/wrapper/gradle-wrapper.jar" | sha256sum -c --quiet -
proprieta=android/gradle/wrapper/gradle-wrapper.properties
grep -q "gradle-${GRADLE_VERSION}-bin.zip" "$proprieta" || { echo "Gradle diverso da ${GRADLE_VERSION}: aggiornare il checksum"; exit 1; }
echo "distributionSha256Sum=${GRADLE_BIN_SHA256}" >> "$proprieta"

# 3. Controlli sulla configurazione generata: DB cifrato e niente backup dei dati dell'app.
grep -qx "expo.sqlite.useSQLCipher=true" android/gradle.properties || { echo "SQLCipher non attivo"; exit 1; }
grep -q 'android:allowBackup="false"' android/app/src/main/AndroidManifest.xml || { echo "allowBackup non disattivato"; exit 1; }

# 4. APK release (JS incorporato, nessun server Metro) per telefoni ed emulatori arm64 (Mac Apple Silicon)
#    e x86_64 (emulatore della CI). Firmato con la chiave
#    di debug del modello: solo per prove interne; la chiave di firma vera resta del titolare (DEC-19).
cd android
./gradlew --no-daemon --console=plain assembleRelease -PreactNativeArchitectures=arm64-v8a,x86_64
ls -l app/build/outputs/apk/release/
sha256sum app/build/outputs/apk/release/app-release.apk
