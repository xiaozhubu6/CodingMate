import type { ChatItem, HistoryMessage } from './types'

// 把持久化的消息历史还原成聊天条目：assistant 的 tool_use 先生成工具卡，
// 后续 user 消息里的 tool_result 按 id 回填；未配对的工具卡（如压缩后）标为完成。
export function hydrateHistory(messages: HistoryMessage[]): ChatItem[] {
  const items: ChatItem[] = []
  const toolIndex = new Map<string, number>()
  let seq = 0
  const key = () => `h${++seq}`

  for (const msg of messages) {
    if (msg.role === 'user') {
      const textParts: string[] = []
      for (const b of msg.blocks ?? []) {
        if (b.type === 'tool_result') {
          const idx = b.id ? toolIndex.get(b.id) : undefined
          if (idx !== undefined) {
            const tool = items[idx]
            tool.output = b.content ?? ''
            tool.isError = !!b.is_error
            tool.done = true
          }
        } else if (b.type === 'text' && b.text) {
          textParts.push(b.text)
        } else if (b.type === 'image' || b.type === 'document') {
          textParts.push(`[附件：${b.media_type ?? b.type}]`)
        }
      }
      if (textParts.length) items.push({ key: key(), kind: 'user', text: textParts.join('\n\n') })
    } else {
      for (const b of msg.blocks ?? []) {
        if (b.type === 'text' && b.text) {
          items.push({ key: key(), kind: 'text', text: b.text })
        } else if (b.type === 'thinking' && b.thinking) {
          items.push({ key: key(), kind: 'thinking', text: b.thinking })
        } else if (b.type === 'tool_use') {
          const item: ChatItem = {
            key: key(),
            kind: 'tool',
            toolId: b.id,
            name: b.name,
            args: b.input ?? {},
            done: false,
          }
          if (b.id) toolIndex.set(b.id, items.length)
          items.push(item)
        }
      }
    }
  }
  for (const it of items) {
    if (it.kind === 'tool' && !it.done) it.done = true
  }
  return items
}
