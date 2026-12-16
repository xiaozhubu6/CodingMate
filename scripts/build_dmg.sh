#!/usr/bin/env bash
# 构建 CodingMate.app 并打成 .dmg（macOS）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

APP_NAME="CodingMate"
VERSION="${CODINGMATE_VERSION:-0.1.0}"
DIST="$ROOT/dist"
DMG_ROOT="$ROOT/packaging/dmg-root"
DMG_PATH="$DIST/${APP_NAME}-${VERSION}-macos-$(uname -m).dmg"
VENV="${CODINGMATE_VENV:-$ROOT/.venv}"
PYTHON="${VENV}/bin/python"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "只支持在 macOS 上构建 .dmg" >&2
  exit 1
fi

if [[ ! -x "$PYTHON" ]]; then
  echo "找不到 $PYTHON，请先创建 .venv 并安装依赖" >&2
  exit 1
fi

echo "==> 1/4 构建前端"
(cd "$ROOT/web" && npm run build)

echo "==> 2/4 安装打包依赖"
"$PYTHON" -m pip install -q -e ".[packaging]"

echo "==> 3/4 PyInstaller → ${APP_NAME}.app"
rm -rf "$DIST/$APP_NAME" "$DIST/$APP_NAME.app" "$ROOT/build"
"$PYTHON" -m PyInstaller \
  --noconfirm \
  --clean \
  --distpath "$DIST" \
  --workpath "$ROOT/build" \
  "$ROOT/packaging/CodingMate.spec"

APP_BUNDLE="$DIST/$APP_NAME.app"
if [[ ! -d "$APP_BUNDLE" ]]; then
  echo "未生成 $APP_BUNDLE" >&2
  exit 1
fi

echo "==> 4/4 生成 DMG：$DMG_PATH"
rm -rf "$DMG_ROOT"
mkdir -p "$DMG_ROOT"
cp -R "$APP_BUNDLE" "$DMG_ROOT/"
ln -s /Applications "$DMG_ROOT/Applications"

rm -f "$DMG_PATH"
hdiutil create \
  -volname "$APP_NAME" \
  -srcfolder "$DMG_ROOT" \
  -ov \
  -format UDZO \
  "$DMG_PATH"

rm -rf "$DMG_ROOT"

echo
echo "完成："
echo "  App : $APP_BUNDLE"
echo "  DMG : $DMG_PATH"
ls -lh "$DMG_PATH"
