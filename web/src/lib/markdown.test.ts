import { describe, expect, it } from 'vitest'
import { renderMarkdown, sanitizeRenderedHtml } from './markdown'

describe('markdown 渲染', () => {
  it('裸 * 被解析为强调/列表，不再原样显示', () => {
    const html = renderMarkdown('这是 **重点** 和 *斜体*')
    expect(html).toContain('<strong>重点</strong>')
    expect(html).toContain('<em>斜体</em>')
    expect(html).not.toContain('**重点**')
  })

  it('列表正确渲染', () => {
    const html = renderMarkdown('- 第一项\n- 第二项')
    expect(html).toContain('<li>第一项</li>')
    expect(html).toContain('<ul>')
    expect(html).not.toContain('- 第一项')
  })

  it('代码块保留且不被当 HTML 注入', () => {
    const html = renderMarkdown('```\nSELECT * FROM t\n```')
    expect(html).toContain('<pre>')
    expect(html).toContain('SELECT * FROM t')
  })

  it('模型输出里的 HTML 被转义，不会注入脚本', () => {
    const html = renderMarkdown('<script>alert(1)</script>')
    expect(html).toContain('&lt;script&gt;')
    expect(html).not.toContain('<script>')
  })

  it('表格渲染为 table', () => {
    const html = renderMarkdown('| a | b |\n|---|---|\n| 1 | 2 |')
    expect(html).toContain('<table>')
    expect(html).toContain('<th>a</th>')
  })

  it('javascript: 链接被中和', () => {
    const html = renderMarkdown('[点我](javascript:alert(1))')
    expect(html).toContain('href="#"')
    expect(html).not.toMatch(/href=["']javascript:/i)
  })

  it('编码或夹杂空白的危险链接也会被中和', () => {
    expect(sanitizeRenderedHtml('<a href="javascript&colon;alert(1)">x</a>')).toContain('href="#"')
    expect(sanitizeRenderedHtml('<a href="java script:alert(1)">x</a>')).toContain('href="#"')
    expect(sanitizeRenderedHtml('<a href="%6Aavascript:alert(1)">x</a>')).toContain('href="#"')
  })

  it('正常 https 链接保留', () => {
    const html = renderMarkdown('[文档](https://example.com/a)')
    expect(html).toContain('href="https://example.com/a"')
  })
})

describe('sanitizeRenderedHtml', () => {
  it('拦截 data: 与 vbscript:', () => {
    expect(sanitizeRenderedHtml('<a href="data:text/html,x">x</a>')).toContain('href="#"')
    expect(sanitizeRenderedHtml('<a href="vbscript:msgbox(1)">x</a>')).toContain('href="#"')
  })
})
