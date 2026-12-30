#!/bin/bash
# Builds the Mac app and a .dmg. Run on a Mac:  bash installer/build-mac.sh 0.5
# Result: release/Nous-Mac-AppleSilicon.dmg (or Nous-Mac-Intel.dmg on an Intel Mac)
set -euo pipefail
VERSION="${1:-0.0}"
cd "$(dirname "$0")/.."
ARCH_NAME="AppleSilicon"; [ "$(uname -m)" = "x86_64" ] && ARCH_NAME="Intel"
python3 -m pip install -r requirements.txt pyinstaller --quiet

# app icon from the 256 px picture
rm -rf build/icon.iconset && mkdir -p build/icon.iconset release
cp ui/icon.png build/icon.iconset/icon_256x256.png
cp ui/icon.png build/icon.iconset/icon_128x128@2x.png
sips -z 128 128 ui/icon.png --out build/icon.iconset/icon_128x128.png >/dev/null
sips -z 64 64 ui/icon.png --out build/icon.iconset/icon_32x32@2x.png >/dev/null
sips -z 32 32 ui/icon.png --out build/icon.iconset/icon_32x32.png >/dev/null
sips -z 32 32 ui/icon.png --out build/icon.iconset/icon_16x16@2x.png >/dev/null
sips -z 16 16 ui/icon.png --out build/icon.iconset/icon_16x16.png >/dev/null
iconutil -c icns build/icon.iconset -o build/Nous.icns

EXTRA=()
[ -f server_url.txt ] && EXTRA=(--add-data "server_url.txt:.")
pyinstaller --noconfirm --clean --windowed --name Nous --icon build/Nous.icns \
  --osx-bundle-identifier com.openfsai.nous --add-data "ui:ui" "${EXTRA[@]}" \
  --hidden-import pynput.keyboard._darwin --hidden-import pynput.mouse._darwin \
  --hidden-import Quartz --hidden-import AppKit --hidden-import Foundation --hidden-import objc \
  --collect-all pyautogui --collect-all keyring --collect-all certifi --collect-all webview --hidden-import WebKit --collect-submodules anthropic nous_app.py

PLIST="dist/Nous.app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string $VERSION" "$PLIST" 2>/dev/null || /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$PLIST"
/usr/libexec/PlistBuddy -c "Add :NSAppleEventsUsageDescription string Nous uses this to move and resize its own small window while it works." "$PLIST" 2>/dev/null || true
# Without a paid Apple developer account the app cannot be notarized, but it must still be signed (ad hoc) to start on Apple Silicon.
codesign --force --deep --sign - dist/Nous.app

rm -rf build/dmgroot && mkdir -p build/dmgroot
cp -R dist/Nous.app build/dmgroot/
ln -s /Applications build/dmgroot/Applications
cat > "build/dmgroot/How to open Nous.txt" <<'TXT'
1. Drag Nous into Applications.
2. The first time, right-click (or Control-click) Nous in Applications and choose Open, then click Open again.
   If your Mac only offers "Done": open System Settings > Privacy & Security, scroll down, and click "Open Anyway" next to Nous.
3. When Nous asks, allow Accessibility and Screen Recording in System Settings > Privacy & Security, then quit and reopen Nous.
TXT
rm -f "release/Nous-Mac-$ARCH_NAME.dmg"
hdiutil create -volname "Nous" -srcfolder build/dmgroot -ov -format UDZO "release/Nous-Mac-$ARCH_NAME.dmg"
echo "Built release/Nous-Mac-$ARCH_NAME.dmg"
