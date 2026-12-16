# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for CodingMate.app — generated/maintained for macOS arm64/x86_64.

from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
WEB = SRC / "codingagent" / "server" / "web"

if not (WEB / "index.html").is_file():
    raise SystemExit(
        f"缺少前端产物：{WEB}/index.html\n请先运行：cd web && npm run build"
    )

datas = [
    (str(WEB), "codingagent/server/web"),
]
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "certifi",
    "webview",
    "webview.platforms.cocoa",
]

for pkg in ("webview", "certifi"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

datas += collect_data_files("codingagent", includes=["server/web/**"])

block_cipher = None

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CodingMate",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=True,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CodingMate",
)

app = BUNDLE(
    coll,
    name="CodingMate.app",
    icon=None,
    bundle_identifier="com.codingmate.app",
    info_plist={
        "CFBundleName": "CodingMate",
        "CFBundleDisplayName": "CodingMate",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleVersion": "0.1.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "13.0",
        "NSAppleEventsUsageDescription": "CodingMate 需要控制本机自动化以打开工作区与辅助工具。",
    },
)
