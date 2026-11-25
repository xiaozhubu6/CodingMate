#!/usr/bin/env python3
"""Buck 位图资产包：把 ImageGen 主图抠底、裁切、降档，导出 UI 直接可用的 PNG。

源图（奶油底 · 未抠底）放在 source/，出图结果放在本目录各子目录。
改形象 = 换 source/ 里的主图，重跑本脚本。

    python3 assets/mascot/buck/bitmap/build.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
SRC = HERE / "source"
WEB = HERE.parents[3] / "src" / "codingagent" / "server" / "web" / "assets" / "mascot" / "buck"
DEPLOY = ["states", "favicon"]  # 界面直接引用的子集，同步到 web 静态目录

STATES = ["idle", "working", "waiting", "approval", "done", "error"]
MASTER = 1024  # 主图方形画布边长
TIERS = [14, 20, 24, 38, 88]  # 挂载点档位：状态栏 / 面板头像 / 消息头像 / 欢迎页 / 空态
ICON_SIZES = [16, 32, 48, 64, 128, 256, 512, 1024]
HEAD_RATIO = 0.47  # 头部档裁切高度占全身 bbox 的比例
HEAD_BAND = (0.20, 0.32)  # 用脸颊这一横带的最大连通宽度定头部左右边界
MICRO_RATIO = 0.55  # 微缩 favicon 只取头部，≤32px 时门牙和方巾糊成一团
PAD = 0.06  # 方形画布四周留白


def load(name: str) -> Image.Image:
    p = SRC / f"{name}.png"
    if not p.exists():
        sys.exit(f"缺少源图 {p}")
    return Image.open(p).convert("RGBA")


def emit(path: Path, img: Image.Image) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def flood_background(img: Image.Image, tol: int = 46) -> Image.Image:
    """抠掉与画布边缘连通的底色；肚皮等同色内部区域保持不透明。"""
    a = np.array(img)
    rgb = a[..., :3].astype(np.int16)
    corners = np.concatenate(
        [rgb[:40, :40].reshape(-1, 3), rgb[:40, -40:].reshape(-1, 3),
         rgb[-40:, :40].reshape(-1, 3), rgb[-40:, -40:].reshape(-1, 3)]
    )
    bg = np.median(corners, axis=0)
    near_bg = (np.abs(rgb - bg).max(axis=2) <= tol)

    reach = np.zeros_like(near_bg)
    reach[0, :] = near_bg[0, :]
    reach[-1, :] = near_bg[-1, :]
    reach[:, 0] = near_bg[:, 0]
    reach[:, -1] = near_bg[:, -1]
    prev = None
    while prev is None or not np.array_equal(reach, prev):
        prev = reach.copy()
        grown = reach.copy()
        grown[1:, :] |= reach[:-1, :]
        grown[:-1, :] |= reach[1:, :]
        grown[:, 1:] |= reach[:, :-1]
        grown[:, :-1] |= reach[:, 1:]
        reach = grown & near_bg

    alpha = np.where(reach, 0, 255).astype(np.uint8)
    out = a.copy()
    out[..., 3] = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(0.6))
    return Image.fromarray(out)


def trim(img: Image.Image) -> Image.Image:
    bbox = img.getbbox()
    return img.crop(bbox) if bbox else img


def square_pad(img: Image.Image, size: int = MASTER, pad: float = PAD) -> Image.Image:
    img = trim(img)
    inner = int(size * (1 - 2 * pad))
    img.thumbnail((inner, inner), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2), img)
    return canvas


def head_crop(char: Image.Image) -> Image.Image:
    """按头部宽度裁上半身：左右取脸颊横带里最宽的连通段，上下取 HEAD_RATIO。"""
    mask = np.array(char)[..., 3] > 8
    h, w = mask.shape
    band = mask[int(h * HEAD_BAND[0]):int(h * HEAD_BAND[1]), :].any(axis=0)
    runs, start = [], None
    for x, on in enumerate(band):
        if on and start is None:
            start = x
        elif not on and start is not None:
            runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, w))
    if not runs:
        return char.crop((0, 0, w, int(h * HEAD_RATIO)))
    x0, x1 = max(runs, key=lambda r: r[1] - r[0])
    margin = int(w * 0.01)
    return char.crop((max(0, x0 - margin), 0, min(w, x1 + margin), int(h * HEAD_RATIO)))


def sprite_pack() -> None:
    for st in STATES:
        char = trim(flood_background(load(st)))
        full = square_pad(char)
        head = square_pad(head_crop(char))
        emit(HERE / "master" / f"{st}.png", full)
        emit(HERE / "master" / f"{st}--head.png", head)
        for tier in TIERS:
            src = head if tier < 88 else full
            emit(HERE / "states" / str(tier) / f"{st}.png", src.resize((tier, tier), Image.LANCZOS))
            emit(HERE / "states" / str(tier) / f"{st}@2x.png",
                 src.resize((tier * 2, tier * 2), Image.LANCZOS))


def mark_pack() -> None:
    mark = square_pad(flood_background(load("mark")))
    emit(HERE / "mark" / "mark.png", mark)
    emit(HERE / "mark" / "mark@2x.png", mark.resize((MASTER * 2, MASTER * 2), Image.LANCZOS))

    bust = trim(flood_background(load("mark")))
    micro = square_pad(bust.crop((0, 0, bust.width, int(bust.height * MICRO_RATIO))))
    emit(HERE / "mark" / "mark--micro.png", micro)

    for s in (16, 32, 48, 64, 128, 256):
        src = micro if s <= 32 else mark
        emit(HERE / "favicon" / f"favicon-{s}.png", src.resize((s, s), Image.LANCZOS))


def icon_pack() -> None:
    tile = flood_background(load("icon-tile"))
    if tile.size != (MASTER, MASTER):
        tile = tile.resize((MASTER, MASTER), Image.LANCZOS)
    emit(HERE / "icon" / "icon-master.png", tile)
    for s in ICON_SIZES:
        emit(HERE / "icon" / f"icon-{s}.png", tile.resize((s, s), Image.LANCZOS))


def lockup_pack() -> None:
    """字标用真实字体排版，不吃 AI 生成的文字。"""
    mark = square_pad(flood_background(load("mark")), size=440, pad=0.0)
    font = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 232)
    tag = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 72)
    name, slogan = "CodeMate", "Code Together. Build Brighter."

    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    text_w = int(max(probe.textlength(name, font=font), probe.textlength(slogan, font=tag)))
    gap, left, pad, height = 92, 520, 96, 700

    for variant, ink, soft in (("dark", (23, 25, 31, 255), (23, 25, 31, 140)),
                               ("light", (241, 232, 217, 255), (241, 232, 217, 140))):
        canvas = Image.new("RGBA", (left + gap + text_w + pad, height), (0, 0, 0, 0))
        canvas.paste(mark, (pad, (height - mark.height) // 2), mark)
        d = ImageDraw.Draw(canvas)
        d.text((left + gap, 120), name, font=font, fill=ink)
        d.text((left + gap, 410), slogan, font=tag, fill=soft)
        emit(HERE / "lockup" / f"lockup-{variant}.png", canvas)


def preview() -> None:
    cell, cols = 260, 6
    sheet = Image.new("RGBA", (cols * cell, 3 * cell), (23, 25, 31, 255))
    for c, st in enumerate(STATES):
        im = Image.open(HERE / "master" / f"{st}.png").resize((cell - 28, cell - 28), Image.LANCZOS)
        sheet.paste(im, (c * cell + 14, 14), im)
    cream = Image.new("RGBA", (cols * cell, cell), (241, 232, 217, 255))
    for c, st in enumerate(STATES):
        im = Image.open(HERE / "master" / f"{st}.png").resize((cell - 28, cell - 28), Image.LANCZOS)
        cream.paste(im, (c * cell + 14, 14), im)
    sheet.paste(cream, (0, cell))
    for c, st in enumerate(STATES):
        im = Image.open(HERE / "master" / f"{st}--head.png").resize((cell - 28, cell - 28), Image.LANCZOS)
        sheet.paste(im, (c * cell + 14, 2 * cell + 14), im)
    emit(HERE / "preview.png", sheet)

    zoom, cell = 3, 300
    grid = Image.new("RGBA", (cell * len(TIERS), 260 * len(STATES)), (23, 25, 31, 255))
    for r, st in enumerate(STATES):
        for c, tier in enumerate(TIERS):
            im = Image.open(HERE / "states" / str(tier) / f"{st}.png")
            im = im.resize((im.width * zoom, im.height * zoom), Image.NEAREST)
            x, y = c * cell + (cell - im.width) // 2, r * 260 + (260 - im.height) // 2
            grid.paste(im, (x, y), im)
    emit(HERE / "preview-tiers.png", grid)


def preview_ui() -> None:
    """按四个挂载点的真实尺寸拼一张界面示意图，用来判断小尺寸下还剩不剩辨识度。"""
    dark, cream, panel, line = (23, 25, 31, 255), (241, 232, 217, 255), (30, 33, 41, 255), (58, 63, 76, 255)
    cn = "/System/Library/Fonts/Hiragino Sans GB.ttc"
    f24, f13, f12 = (ImageFont.truetype(cn, s, index=0) for s in (24, 13, 12))
    W, H = 1560, 900
    sheet = Image.new("RGBA", (W, H), dark)
    d = ImageDraw.Draw(sheet)

    def sprite(tier, st, scale=1):
        return Image.open(HERE / "states" / str(tier) / f"{st}.png").resize(
            (tier * scale, tier * scale), Image.LANCZOS if scale > 1 else Image.NEAREST
        )

    def panel_rect(x, y, w, h, label):
        d.rounded_rectangle([x, y, x + w, y + h], 14, fill=panel, outline=line)
        d.text((x + 16, y - 26), label, font=f13, fill=(241, 232, 217, 120))

    # 欢迎页 38px
    x, y = 40, 70
    panel_rect(x, y, 720, 250, "欢迎页 logo · 38px")
    sheet.alpha_composite(sprite(38, "idle", 2), (x + 34, y + 40))
    d.text((x + 122, y + 46), "欢迎使用 CodeMate", font=f24, fill=cream)
    d.text((x + 122, y + 92), "Code Together. Build Brighter. · 三步开始委托", font=f13, fill=(241, 232, 217, 150))
    d.rounded_rectangle([x + 122, y + 132, x + 640, y + 196], 10, fill=(40, 44, 54, 255), outline=line)
    d.text((x + 140, y + 150), "描述一个任务开始委托", font=f13, fill=(241, 232, 217, 90))

    # 会话头像 20px
    x, y = 800, 70
    panel_rect(x, y, 720, 250, "会话头像 · 20px")
    for i, st in enumerate(STATES):
        ry = y + 26 + i * 34
        sheet.alpha_composite(sprite(20, st, 1), (x + 26, ry))
        d.rounded_rectangle([x + 58, ry, x + 660, ry + 26], 8, fill=(40, 44, 54, 255))
        d.text((x + 72, ry + 5), f"{st} · 已完成 3 个文件的改动", font=f12, fill=(241, 232, 217, 200))

    # 状态栏 14px
    x, y = 40, 430
    panel_rect(x, y, 720, 120, "状态栏 agent · 14px")
    for i, st in enumerate(STATES):
        cx = x + 30 + i * 116
        sheet.alpha_composite(sprite(14, st, 1), (cx, y + 46))
        d.text((cx + 20, y + 44), st, font=f12, fill=(241, 232, 217, 170))

    # 空态插画 88px
    x, y = 800, 430
    panel_rect(x, y, 720, 250, "空态插画 · 88px")
    for i, st in enumerate(["idle", "working", "waiting"]):
        sheet.alpha_composite(sprite(88, st), (x + 60 + i * 220, y + 40))
        d.text((x + 60 + i * 220 + 22, y + 140), st, font=f12, fill=(241, 232, 217, 120))

    # favicon / 应用图标
    x, y = 40, 640
    panel_rect(x, y, 720, 200, "favicon 16px · 应用图标")
    d.rounded_rectangle([x + 26, y + 40, x + 300, y + 82], 8, fill=(48, 52, 62, 255))
    sheet.alpha_composite(Image.open(HERE / "favicon" / "favicon-16.png"), (x + 40, y + 51))
    d.text((x + 66, y + 52), "CodeMate — 会话", font=f12, fill=(241, 232, 217, 200))
    for i, s in enumerate((16, 32, 64, 128)):
        sheet.alpha_composite(Image.open(HERE / "icon" / f"icon-{s}.png"), (x + 340 + i * 96, y + 92 - s // 2))

    panel_rect(800, 700, 720, 160, "字标组合 lockup")
    lk = Image.open(HERE / "lockup" / "lockup-light.png")
    lk.thumbnail((680, 130), Image.LANCZOS)
    sheet.alpha_composite(lk, (820, 715 + (130 - lk.height) // 2))
    emit(HERE / "preview-ui.png", sheet)


def deploy() -> None:
    for sub in DEPLOY:
        dst = WEB / sub
        if dst.is_symlink() or dst.is_file():
            sys.exit(f"{dst} 不是本脚本生成的目录，先手工确认再删")
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(HERE / sub, dst)


if __name__ == "__main__":
    sprite_pack()
    mark_pack()
    icon_pack()
    lockup_pack()
    preview()
    preview_ui()
    deploy()
    print("done ->", HERE, "+", WEB)
