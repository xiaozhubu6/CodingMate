import { describe, expect, it } from 'vitest'
import { filterCommands, groupOrder } from './commands'

const cmds = [
  { id: '1', group: '会话', label: '新建会话', keywords: 'new session 新建' },
  { id: '2', group: '设置', label: '打开 MCP 服务', keywords: 'mcp 服务器' },
  { id: '3', group: '设置', label: '打开技能管理', keywords: 'skill 技能' },
  { id: '4', group: '界面', label: '切换主题', keywords: 'theme 深色 亮色' },
]

describe('filterCommands', () => {
  it('空查询返回全部', () => {
    expect(filterCommands(cmds, '')).toHaveLength(4)
    expect(filterCommands(cmds, '   ')).toHaveLength(4)
  })

  it('按中文 label 匹配', () => {
    expect(filterCommands(cmds, '新建').map((c) => c.id)).toEqual(['1'])
  })

  it('按英文 keywords 匹配且大小写不敏感', () => {
    expect(filterCommands(cmds, 'MCP').map((c) => c.id)).toEqual(['2'])
    expect(filterCommands(cmds, 'theme').map((c) => c.id)).toEqual(['4'])
  })

  it('无匹配返回空数组', () => {
    expect(filterCommands(cmds, '不存在的命令')).toEqual([])
  })
})

describe('groupOrder', () => {
  it('按首次出现顺序去重输出分组', () => {
    expect(groupOrder(cmds)).toEqual(['会话', '设置', '界面'])
  })

  it('空数组安全', () => {
    expect(groupOrder([])).toEqual([])
  })
})
