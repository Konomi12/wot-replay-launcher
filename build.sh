#!/bin/sh
# Buduje dist/WoT_Replays_Aslain_Compatibility_Linux-x86_64.AppImage. Wymaga: go, curl, sha256sum.
# Narzędzia AppImage są pobierane w przypiętych wersjach do .tools/.
set -eu
cd "$(dirname "$0")"
VERSION=${VERSION:-1.2.0}
OUT=dist/WoT_Replays_Aslain_Compatibility_Linux-x86_64.AppImage

fetch() { # plik url sha256
    [ -f ".tools/$1" ] || curl -fL --create-dirs -o ".tools/$1" "$2"
    echo "$3  .tools/$1" | sha256sum -c -
}
GH=https://github.com/AppImage
fetch appimagetool "$GH/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage" \
    ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
fetch runtime "$GH/type2-runtime/releases/download/20251108/runtime-x86_64" \
    2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
chmod +x .tools/appimagetool

rm -rf build dist
mkdir -p build/AppDir/usr/bin dist
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 GOAMD64=v1 \
    go build -trimpath -ldflags='-s -w' -o build/AppDir/usr/bin/wot-replay-launcher .
cp assets/wot-replay-launcher.desktop build/AppDir/
cp assets/icon.png build/AppDir/wot-replay-launcher.png
ln -s wot-replay-launcher.png build/AppDir/.DirIcon
ln -s usr/bin/wot-replay-launcher build/AppDir/AppRun

ARCH=x86_64 VERSION=$VERSION APPIMAGE_EXTRACT_AND_RUN=1 \
    .tools/appimagetool --no-appstream --runtime-file .tools/runtime build/AppDir "$OUT"
sha256sum "$OUT"
