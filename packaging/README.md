# CodingMate 打包（macOS）

把当前仓库打成可双击安装的 `CodingMate.app` / `.dmg`。仅支持在 macOS 上构建。

## 前置

- macOS 13+
- 仓库根目录已有 `.venv`，并装好项目依赖
- Node.js（用于构建 `web/` 前端）
- `web/node_modules` 已安装（`cd web && npm install`）

## 一键打包

在仓库根目录：

```bash
./scripts/build_dmg.sh
```

脚本会依次：

1. `cd web && npm run build` → 前端产物写入 `src/codingagent/server/web/`
2. 安装打包依赖：`pip install -e ".[packaging]"`（含 PyInstaller）
3. PyInstaller 按 `packaging/CodingMate.spec` 生成 `dist/CodingMate.app`
4. `hdiutil` 打成 DMG

可选环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `CODINGMATE_VERSION` | `0.1.0` | 写入 DMG 文件名 |
| `CODINGMATE_VENV` | `./.venv` | 用于打包的 Python 环境 |

示例：

```bash
CODINGMATE_VERSION=0.1.1 ./scripts/build_dmg.sh
```

## 产物

```
dist/CodingMate.app
dist/CodingMate-<version>-macos-<arch>.dmg   # 如 arm64 / x86_64
```

安装：打开 DMG，把 `CodingMate` 拖到 `Applications`。

首次从非公证渠道打开时，若被 Gatekeeper 拦截：系统设置 → 隐私与安全性 → 仍要打开；或右键 App → 打开。

## 打开打包后的应用

- Finder 双击 `CodingMate.app`，或从「应用程序」启动
- 命令行：

```bash
open dist/CodingMate.app
# 或已安装到 Applications：
open -a CodingMate
```

打包入口固定以原生窗口启动（`packaging/entry.py` 会补上 `--ui desktop`）。

## 相关文件

| 路径 | 作用 |
|---|---|
| `scripts/build_dmg.sh` | 一键构建入口 |
| `packaging/CodingMate.spec` | PyInstaller 规格 |
| `packaging/entry.py` | `.app` 启动入口 |
| `src/codingagent/server/web/` | 需先由前端 build 写入的静态资源 |
