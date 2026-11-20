"""Attachment helpers for the UI layer.

Images and PDFs are referenced by path and encoded only when a request is
built, so session files stay small.
"""

from __future__ import annotations

from pathlib import Path

from codingagent.models import Block

MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

MAX_BYTES = 20 * 1024 * 1024


class AttachmentError(ValueError):
    pass


def media_type_for(path: Path) -> str | None:
    return MEDIA_TYPES.get(path.suffix.lower())


def attachment_block(raw: str | Path) -> Block:
    path = Path(raw).expanduser()
    if not path.exists():
        raise AttachmentError(f"文件不存在：{path}")
    if not path.is_file():
        raise AttachmentError(f"不是文件：{path}")
    media_type = media_type_for(path)
    if media_type is None:
        supported = ", ".join(sorted(MEDIA_TYPES))
        raise AttachmentError(f"不支持的附件类型 {path.suffix}（支持 {supported}）")
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise AttachmentError(f"附件超过 {MAX_BYTES // (1024 * 1024)}MB：{path.name}")
    return Block(
        type="document" if media_type == "application/pdf" else "image",
        media_path=str(path.resolve()),
        media_type=media_type,
    )


def build_attachments(paths: list[str | Path]) -> tuple[list[Block], list[str]]:
    blocks: list[Block] = []
    errors: list[str] = []
    for raw in paths:
        try:
            blocks.append(attachment_block(raw))
        except AttachmentError as exc:
            errors.append(str(exc))
    return blocks, errors
