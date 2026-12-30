#!/bin/sh
# Builds desktop/mac/dist/OCRLLM.app. Needs Apple's Command Line Tools and Node.
set -e
cd "$(dirname "$0")"
npm --prefix ../../frontend run build
app=dist/OCRLLM.app
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
swiftc -O -swift-version 5 -target arm64-apple-macos14.0 main.swift -o "$app/Contents/MacOS/OCRLLM"
cp icon.icns "$app/Contents/Resources/"
cp -R ../../frontend/dist "$app/Contents/Resources/interface"
root=$(cd ../.. && pwd)
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>OCRLLM</string>
  <key>CFBundleIdentifier</key><string>app.ocrllm.unified</string>
  <key>CFBundleExecutable</key><string>OCRLLM</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>${VERSION:-0.18}</string>
  <key>CFBundleVersion</key><string>${VERSION:-0.18}</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>OCRLLMBackendFolder</key><string>$root/backend</string>
  <key>OCRLLMInterfaceFolder</key><string>$(pwd)/$app/Contents/Resources/interface</string>
  <key>CFBundleDocumentTypes</key><array><dict>
    <key>CFBundleTypeName</key><string>Scan</string>
    <key>CFBundleTypeRole</key><string>Viewer</string>
    <key>LSHandlerRank</key><string>Alternate</string>
    <key>LSItemContentTypes</key><array>
      <string>com.adobe.pdf</string><string>public.png</string><string>public.jpeg</string>
      <string>public.tiff</string><string>org.webmproject.webp</string>
    </array>
  </dict></array>
</dict></plist>
PLIST
codesign --force --sign - "$app"
echo "Built $(pwd)/$app"
