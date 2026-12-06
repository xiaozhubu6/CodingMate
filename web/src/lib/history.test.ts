import { describe, expect, it } from 'vitest'
import { hydrateHistory } from './history'
import type { HistoryMessage } from './types'

describe('hydrateHistory', () => {
  it('还原用户与助手文本，保持顺序', () => {
    const msgs: HistoryMessage[] = [
      { role: 'user', blocks: [{ type: 'text', text: '排查慢查询' }] },
      { role: 'assistant', blocks: [{ type: 'text', text: '开始排查' }] },
    ]
    const items = hydrateHistory(msgs)
    expect(items.map((i) => i.kind)).toEqual(['user', 'text'])
    expect(items[0].text).toBe('排查慢查询')
    expect(items[1].text).toBe('开始排查')
  })

  it('tool_use 与后续 tool_result 按 id 配对回填', () => {
    const msgs: HistoryMessage[] = [
      {
        role: 'assistant',
        blocks: [
          { type: 'text', text: '查一下' },
          { type: 'tool_use', id: 't1', name: 'OpsSql', input: { sql: 'SELECT 1' } },
        ],
      },
      {
        role: 'user',
        blocks: [{ type: 'tool_result', id: 't1', content: '1 行', is_error: false }],
      },
    ]
    const items = hydrateHistory(msgs)
    const tool = items.find((i) => i.kind === 'tool')!
    expect(tool.name).toBe('OpsSql')
    expect(tool.output).toBe('1 行')
    expect(tool.isError).toBe(false)
    expect(tool.done).toBe(true)
  })

  it('工具错误结果被正确标记', () => {
    const msgs: HistoryMessage[] = [
      { role: 'assistant', blocks: [{ type: 'tool_use', id: 't2', name: 'Bash', input: {} }] },
      { role: 'user', blocks: [{ type: 'tool_result', id: 't2', content: 'boom', is_error: true }] },
    ]
    const tool = hydrateHistory(msgs).find((i) => i.kind === 'tool')!
    expect(tool.isError).toBe(true)
    expect(tool.output).toBe('boom')
  })

  it('压缩后丢失 result 的工具卡兜底为已完成，不残留运行态', () => {
    const msgs: HistoryMessage[] = [
      { role: 'assistant', blocks: [{ type: 'tool_use', id: 'orphan', name: 'Grep', input: {} }] },
    ]
    const tool = hydrateHistory(msgs).find((i) => i.kind === 'tool')!
    expect(tool.done).toBe(true)
    expect(tool.output).toBeUndefined()
  })

  it('thinking 与附件块有对应呈现', () => {
    const msgs: HistoryMessage[] = [
      { role: 'assistant', blocks: [{ type: 'thinking', thinking: '先看索引' }] },
      { role: 'user', blocks: [{ type: 'image', media_type: 'image/png' }] },
    ]
    const items = hydrateHistory(msgs)
    expect(items[0].kind).toBe('thinking')
    expect(items[0].text).toBe('先看索引')
    expect(items[1].kind).toBe('user')
    expect(items[1].text).toContain('附件')
  })

  it('空历史返回空数组', () => {
    expect(hydrateHistory([])).toEqual([])
  })
})
