"""聊天右抽屉：历史渲染、流式输出（EventSink）、单条/清空删除。

删除同步策略：历史模式下每行持有对应的 ``Message`` 对象，删除时从
``session.messages`` 移除并保存；直播轮次结束后整体重渲染一次，保证行与
消息一一对应。系统提示行（notice）不落盘，删除只影响界面。
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import flet as ft

from codingagent.app.attachments import AttachmentError, attachment_block
from codingagent.app.context import strip_reference_context
from codingagent.engine.events import EventSink
from codingagent.models import Block, Message, ToolCall, Usage
from codingagent.ui.theme import ACCENT, BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import (
    HoverRow,
    ToolCard,
    empty_hint,
    markdown,
    notice_text,
    pill,
    thinking_text,
    user_bubble,
)

if TYPE_CHECKING:  # pragma: no cover
    from codingagent.ui.app import CodingAgentUI

FLUSH_INTERVAL = 0.06
DRAWER_WIDTH = 430
COLLAPSED_WIDTH = 34


class ChatDrawer(EventSink):
    def __init__(self, app: "CodingAgentUI"):
        self.app = app
        self.rows: list[HoverRow] = []

        self.title = ft.Text("对话", size=13, weight=ft.FontWeight.W_600)
        self.collapse_btn = ft.IconButton(
            icon=ft.Icons.CHEVRON_RIGHT,
            icon_size=16,
            icon_color=MUTED,
            tooltip="收起聊天",
            on_click=self._toggle_collapse,
        )
        self.clear_btn = ft.IconButton(
            icon=ft.Icons.CLEANING_SERVICES,
            icon_size=14,
            icon_color=MUTED,
            tooltip="清空记录",
            on_click=self._on_clear,
        )

        self.list = ft.ListView(
            expand=True, spacing=2, auto_scroll=True, padding=ft.Padding(6, 8, 6, 8)
        )
        self.empty_state = empty_hint("暂无消息")

        self.input = ft.TextField(
            hint_text="输入消息，或输入 / 查看命令…",
            multiline=True,
            min_lines=1,
            max_lines=5,
            expand=True,
            dense=True,
            on_submit=self._on_send,
        )
        self.send_btn = ft.FilledButton("发送", on_click=self._on_send)
        self.stop_btn = ft.OutlinedButton("停止", on_click=self._on_stop, disabled=True)
        self.usage_label = ft.Text("", size=11, color=FAINT)
        self.attach_label = ft.Text("", size=11, color=FAINT, no_wrap=True,
                                    overflow=ft.TextOverflow.ELLIPSIS)
        self.file_picker = ft.FilePicker()
        self._attachments: list[Block] = []
        self.attach_btn = ft.IconButton(
            icon=ft.Icons.ATTACH_FILE,
            icon_size=16,
            icon_color=MUTED,
            tooltip="添加图片或 PDF",
            on_click=self._on_attach,
        )

        self.composer = ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [self.attach_btn, self.input, self.send_btn, self.stop_btn],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                    ),
                    self.attach_label,
                    self.usage_label,
                ],
                spacing=2,
            ),
            padding=ft.Padding.symmetric(horizontal=8, vertical=8),
            border=ft.Border.only(top=ft.BorderSide(1, BORDER)),
        )

        self._collapsed = False
        self.container = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Row(
                            [self.title, self.clear_btn, self.collapse_btn],
                            spacing=0,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.Padding.only(left=12, right=6, top=8, bottom=4),
                    ),
                    self.list,
                    self.composer,
                ],
                spacing=0,
                expand=True,
            ),
            width=DRAWER_WIDTH,
            border=ft.Border.only(left=ft.BorderSide(1, BORDER)),
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
        )

        # 流式缓冲
        self._text_buf = ""
        self._thinking_buf = ""
        self._active_md: ft.Markdown | None = None
        self._active_thinking: ft.Text | None = None
        self._live_row: HoverRow | None = None
        self._live_col: ft.Column | None = None
        self._cards: dict[str, ToolCard] = {}
        self._awaiting_message = True
        self._last_flush = 0.0

    # -- 布局状态 ----------------------------------------------------------

    def _toggle_collapse(self, _event: Any) -> None:
        self._collapsed = not self._collapsed
        if self._collapsed:
            self.container.width = COLLAPSED_WIDTH
            self.collapse_btn.icon = ft.Icons.CHEVRON_LEFT
            self.collapse_btn.tooltip = "展开聊天"
            for control in (self.title, self.clear_btn, self.list, self.composer):
                control.visible = False
        else:
            self.container.width = DRAWER_WIDTH
            self.collapse_btn.icon = ft.Icons.CHEVRON_RIGHT
            self.collapse_btn.tooltip = "收起聊天"
            for control in (self.title, self.clear_btn, self.list, self.composer):
                control.visible = True
        self.app.refresh()

    # -- 渲染 --------------------------------------------------------------

    def _refresh(self) -> None:
        try:
            self.list.page.update() if self.list.page else None
        except Exception:
            pass

    def _set_empty_state(self) -> None:
        self.list.controls.clear()
        self.list.controls.append(self.empty_state)
        self.rows.clear()

    def render_history(self) -> None:
        self.list.controls.clear()
        self.rows.clear()
        self._cards.clear()
        messages = list(self.app.controller.session.messages)
        if not messages:
            self.list.controls.append(self.empty_state)
            self._refresh()
            return
        for message in messages:
            row = self._render_message(message)
            self.list.controls.append(row.container)
            self.rows.append(row)
        self._refresh()

    def _render_message(self, message: Message) -> HoverRow:
        blocks: list[ft.Control] = []
        if message.role == "user":
            texts = [
                strip_reference_context(b.text)
                for b in message.blocks
                if b.type == "text"
            ]
            if texts and any(t.strip() for t in texts):
                blocks.append(user_bubble("\n".join(texts)))
            for block in message.blocks:
                if block.type in ("image", "document"):
                    blocks.append(
                        pill(
                            Path(block.media_path).name or block.media_type,
                            color=ACCENT,
                            bg="#eef2ff",
                        )
                    )
                if block.type == "tool_result":
                    card = self._cards.get(block.id)
                    if card is not None:
                        card.set_result(block.content, block.is_error)
                        blocks.append(card.container)
                    else:
                        blocks.append(
                            notice_text(
                                f"[工具结果] {block.content[:400]}",
                                error=block.is_error,
                            )
                        )
        else:
            for block in message.blocks:
                if block.type == "thinking" and block.thinking:
                    blocks.append(thinking_text(block.thinking))
                elif block.type == "text" and block.text:
                    blocks.append(markdown(block.text))
                elif block.type == "tool_use":
                    card = ToolCard(
                        ToolCall(id=block.id, name=block.name, arguments=block.input)
                    )
                    self._cards[block.id] = card
                    blocks.append(card.container)
        body: ft.Control = ft.Column(blocks, spacing=6, expand=True)
        return HoverRow(body, on_delete=self._delete_row, payload=message)

    def append_notice(self, text: str, error: bool = False) -> None:
        self._ensure_list_ready()
        row = HoverRow(
            notice_text(text, error=error), on_delete=self._delete_row, payload="notice"
        )
        self.list.controls.append(row.container)
        self.rows.append(row)
        self._refresh()

    def _ensure_list_ready(self) -> None:
        if self.list.controls and self.list.controls[0] is self.empty_state:
            self.list.controls.clear()
            self.rows.clear()

    def _delete_row(self, row: HoverRow) -> None:
        if row.container in self.list.controls:
            self.list.controls.remove(row.container)
        if row in self.rows:
            self.rows.remove(row)
        payload = row.payload
        messages = self.app.controller.session.messages
        if isinstance(payload, Message):
            if payload in messages:
                messages.remove(payload)
            self.app.controller.save()
        elif payload == "live":
            # 直播行按序号映射：其前面的消息行与 session.messages 一一对应
            index = sum(
                1
                for r in self.rows
                if isinstance(r.payload, Message) or r.payload == "live"
            )
            if 0 <= index < len(messages):
                messages.pop(index)
            self.app.controller.save()
        if not self.rows and not self.list.controls:
            self.list.controls.append(self.empty_state)
        self._refresh()

    def _on_clear(self, _event: Any) -> None:
        self.app.controller.session.messages.clear()
        self.app.controller.save()
        self._cards.clear()
        self._set_empty_state()
        self._refresh()

    # -- 发送 --------------------------------------------------------------

    def _on_send(self, _event: Any) -> None:
        self.app.on_send(self.input.value or "")

    def _on_stop(self, _event: Any) -> None:
        self.app.on_stop()

    def set_running(self, running: bool) -> None:
        self.send_btn.disabled = running
        self.stop_btn.disabled = not running
        self._refresh()

    # -- EventSink（直播轮次） ---------------------------------------------

    def begin_turn(self) -> None:
        self._ensure_list_ready()
        self._text_buf = ""
        self._thinking_buf = ""
        self._active_md = None
        self._active_thinking = None
        self._live_row = None
        self._live_col = None
        self._awaiting_message = True
        self._last_flush = 0.0

    def append_user_message(
        self, text: str, attachments: list[Block] | None = None
    ) -> None:
        self._ensure_list_ready()
        body: list[ft.Control] = [user_bubble(text)]
        for block in attachments or []:
            body.append(
                pill(
                    Path(block.media_path).name or block.media_type,
                    color=ACCENT,
                    bg="#eef2ff",
                )
            )
        row = HoverRow(
            ft.Column(body, spacing=4), on_delete=self._delete_row, payload="live"
        )
        self.list.controls.append(row.container)
        self.rows.append(row)
        self._refresh()

    # -- 附件 --------------------------------------------------------------

    def _on_attach(self, _event: Any) -> None:
        self.app.page.run_task(self._attach_task)

    async def _attach_task(self) -> None:
        try:
            files = await asyncio.wait_for(
                self.file_picker.pick_files(
                    dialog_title="选择图片或 PDF",
                    allow_multiple=True,
                    allowed_extensions=["png", "jpg", "jpeg", "gif", "webp", "pdf"],
                ),
                timeout=60,
            )
        except asyncio.TimeoutError:
            self.app.notice("文件选择器无响应", error=True)
            return
        except Exception as exc:  # noqa: BLE001 - picker is an external boundary
            self.app.notice(f"选择文件失败：{exc}", error=True)
            return
        for picked in files or []:
            if not picked.path:
                continue
            try:
                self._attachments.append(attachment_block(picked.path))
            except AttachmentError as exc:
                self.app.notice(str(exc), error=True)
        self._sync_attach_label()

    def _sync_attach_label(self) -> None:
        if not self._attachments:
            self.attach_label.value = ""
        else:
            names = ", ".join(
                Path(block.media_path).name for block in self._attachments
            )
            self.attach_label.value = f"附件 {len(self._attachments)} 个：{names}（发送后清空）"
        if self.attach_label.page:
            self.attach_label.page.update()

    def take_attachments(self) -> list[Block]:
        attachments = self._attachments
        self._attachments = []
        self._sync_attach_label()
        return attachments

    def end_turn(self) -> None:
        self._flush(force=True)
        self._live_row = None
        self._live_col = None
        self.usage_label.value = self._usage_text()
        self.render_history()

    def _ensure_live_row(self) -> None:
        if self._live_row is not None:
            return
        self._live_col = ft.Column(spacing=6, expand=True)
        self._live_row = HoverRow(
            self._live_col, on_delete=self._delete_row, payload="live"
        )
        self.list.controls.append(self._live_row.container)
        self.rows.append(self._live_row)

    def text(self, chunk: str) -> None:
        self._ensure_live_row()
        if self._active_md is None:
            self._active_md = markdown("")
            self._live_col.controls.append(self._active_md)
        self._text_buf += chunk
        self._flush()

    def thinking(self, chunk: str) -> None:
        self._ensure_live_row()
        if self._active_thinking is None:
            self._active_thinking = thinking_text("")
            self._live_col.controls.append(self._active_thinking)
        self._thinking_buf += chunk
        self._flush()

    def tool_start(self, call: ToolCall) -> None:
        self._ensure_live_row()
        self._flush(force=True)
        card = ToolCard(call)
        card.set_status("执行中", "#2563eb")
        self._cards[call.id] = card
        self._live_col.controls.append(card.container)
        self._refresh()

    def tool_result(self, call: ToolCall, output: str, is_error: bool) -> None:
        card = self._cards.get(call.id)
        if card is None:
            card = ToolCard(call)
            self._cards[call.id] = card
            self._ensure_live_row()
            self._live_col.controls.append(card.container)
        card.set_result(output, is_error)
        self._refresh()

    def usage(self, usage: Usage) -> None:
        # 每次 usage 之后开始新一轮 assistant 消息
        self._flush(force=True)
        self._live_row = None
        self._live_col = None
        self._active_md = None
        self._active_thinking = None
        self.usage_label.value = self._usage_text()
        self._refresh()

    def notice(self, text: str) -> None:
        self._flush(force=True)
        self.append_notice(text, error="失败" in text or "拒绝" in text)

    def turn_end(self, summary: object) -> None:
        interrupted = getattr(summary, "interrupted", False)
        if interrupted:
            self.append_notice("已中断本轮")

    def _usage_text(self) -> str:
        usage = self.app.controller.session.usage
        return (
            f"会话累计 · 输入 {usage.input_tokens} · 输出 {usage.output_tokens} · "
            f"缓存读 {usage.cache_read_input_tokens}"
        )

    def _flush(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_flush < FLUSH_INTERVAL:
            return
        self._last_flush = now
        if self._active_md is not None and self._text_buf:
            self._active_md.value = (self._active_md.value or "") + self._text_buf
            self._text_buf = ""
        if self._active_thinking is not None and self._thinking_buf:
            self._active_thinking.value = (
                self._active_thinking.value or ""
            ) + self._thinking_buf
            self._thinking_buf = ""
        self._refresh()
