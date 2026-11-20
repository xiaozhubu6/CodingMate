from __future__ import annotations

import base64
from pathlib import Path

import pytest

from codingagent.app.attachments import AttachmentError, attachment_block, build_attachments
from codingagent.models import Block, Message, ToolCall
from codingagent.providers.anthropic import to_wire_messages as to_anthropic
from codingagent.providers.openai_compat import to_wire_messages as to_openai

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
PDF = b"%PDF-1.4\n" + b"0" * 32


def test_image_attachment(tmp_path: Path) -> None:
    path = tmp_path / "shot.png"
    path.write_bytes(PNG)
    block = attachment_block(path)
    assert block.type == "image"
    assert block.media_type == "image/png"
    assert block.media_path == str(path.resolve())


def test_pdf_attachment(tmp_path: Path) -> None:
    path = tmp_path / "doc.pdf"
    path.write_bytes(PDF)
    block = attachment_block(path)
    assert block.type == "document"
    assert block.media_type == "application/pdf"


def test_unsupported_extension(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hi")
    with pytest.raises(AttachmentError):
        attachment_block(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(AttachmentError):
        attachment_block(tmp_path / "nope.png")


def test_build_collects_errors(tmp_path: Path) -> None:
    good = tmp_path / "a.png"
    good.write_bytes(PNG)
    bad = tmp_path / "b.txt"
    bad.write_text("x")
    blocks, errors = build_attachments([good, bad])
    assert len(blocks) == 1
    assert len(errors) == 1


def test_anthropic_encodes_attachment(tmp_path: Path) -> None:
    path = tmp_path / "a.png"
    path.write_bytes(PNG)
    message = Message(
        role="user",
        blocks=[Block.text_block("look"), attachment_block(path)],
    )
    wire = to_anthropic([message])
    image = wire[0]["content"][1]
    assert image["type"] == "image"
    assert image["source"]["media_type"] == "image/png"
    assert image["source"]["data"] == base64.standard_b64encode(PNG).decode()


def test_openai_encodes_image_data_url(tmp_path: Path) -> None:
    path = tmp_path / "a.png"
    path.write_bytes(PNG)
    message = Message(
        role="user",
        blocks=[Block.text_block("look"), attachment_block(path)],
    )
    wire = to_openai([message], reasoning_content=False)
    content = wire[0]["content"]
    assert content[0] == {"type": "text", "text": "look"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_openai_notes_unsupported_pdf(tmp_path: Path) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(PDF)
    message = Message(role="user", blocks=[Block.text_block("read"), attachment_block(path)])
    wire = to_openai([message], reasoning_content=False)
    assert "不支持 PDF 附件" in wire[0]["content"]


def test_missing_attachment_degrades_to_text(tmp_path: Path) -> None:
    missing = Block(type="image", media_path=str(tmp_path / "gone.png"), media_type="image/png")
    message = Message(role="user", blocks=[Block.text_block("x"), missing])
    wire = to_anthropic([message])
    assert "附件不可用" in wire[0]["content"][1]["text"]
