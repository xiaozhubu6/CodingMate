import { describe, expect, it } from 'vitest'
import { marked } from 'marked'

marked.setOptions({ breaks: true, gfm: true })

function render(source: string): string {
  const escaped = source
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
  return marked.parse(escaped, { async: false }) as string
}

describe('markdown 渲染', () => {
  it('裸 * 被解析为强调/列表，不再原样显示', () => {
    const html = render('这是 **重点** 和 *斜体*')
    expect(html).toContain('<strong>重点</strong>')
    expect(html).toContain('<em>斜体</em>')
    expect(html).not.toContain('**重点**')
  })

  it('列表正确渲染', () => {
    const html = render('- 第一项\n- 第二项')
    expect(html).toContain('<li>第一项</li>')
    expect(html).toContain('<ul>')
    expect(html).not.toContain('- 第一项')
  })

  it('代码块保留且不被当 HTML 注入', () => {
    const html = render('```\nSELECT * FROM t\n```')
    expect(html).toContain('<pre>')
    expect(html).toContain('SELECT * FROM t')
  })

  it('模型输出里的 HTML 被转义，不会注入脚本', () => {
    const html = render('<script>alert(1)</script>')
    expect(html).toContain('&lt;script&gt;')
    expect(html).not.toContain('<script>')
  })

  it('表格渲染为 table', () => {
    const html = render('| a | b |\n|---|---|\n| 1 | 2 |')
    expect(html).toContain('<table>')
    expect(html).toContain('<th>a</th>')
  })
})
