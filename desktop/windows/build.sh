#!/bin/sh
# Builds desktop/windows/dist/OCRLLM-windows.zip with everything except Python. Needs the
# .NET 10 SDK and Node. Works on a Mac too.
set -e
cd "$(dirname "$0")"
npm --prefix ../../frontend run build
out=dist/OCRLLM
rm -rf dist
mkdir -p "$out/backend"
dotnet publish OCRLLM.csproj -c Release -r win-x64 --self-contained true -p:DebugType=none -p:SatelliteResourceLanguages=en -o "$out/app"
cp -R ../../frontend/dist "$out/app/interface"
cp -R ../../backend/src ../../backend/pyproject.toml "$out/backend/"
find "$out/backend" -name __pycache__ -type d -prune -exec rm -rf {} +
cp setup.ps1 README.md "$out/"
(cd dist && zip -qr OCRLLM-windows.zip OCRLLM)
rm -rf "$out"
echo "Built $(pwd)/dist/OCRLLM-windows.zip"
