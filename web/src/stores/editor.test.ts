import { describe, expect, it } from 'vitest'
import { closeEditorTab, openEditorTab, type EditorTab } from './editor'

describe('编辑器标签', () => {
  it('打开同一文件只保留一个标签，关闭后切到相邻文件', () => {
    let tabs: EditorTab[] = []
    tabs = openEditorTab(tabs, { path: 'src/a.py', content: 'a' })
    tabs = openEditorTab(tabs, { path: 'src/b.py', content: 'b' })
    tabs = openEditorTab(tabs, { path: 'src/a.py', content: 'a2' })
    expect(tabs.map((t) => t.path)).toEqual(['src/a.py', 'src/b.py'])
    expect(tabs[0].content).toBe('a2')

    const after = closeEditorTab(tabs, 'src/a.py', 'src/a.py')
    expect(after.tabs.map((t) => t.path)).toEqual(['src/b.py'])
    expect(after.activePath).toBe('src/b.py')
  })
})
