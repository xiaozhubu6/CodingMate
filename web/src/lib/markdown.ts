import { marked } from 'marked'

marked.setOptions({ breaks: true, gfm: true })

const UNSAFE_HREF = /^(javascript|vbscript|data):/i

/** Strip raw HTML then render markdown; neutralize dangerous link/image URLs. */
export function renderMarkdown(source: string): string {
  const escaped = source
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
  const html = marked.parse(escaped, { async: false }) as string
  return sanitizeRenderedHtml(html)
}

/** Keep http(s)/mailto/relative links; neutralize javascript: and similar. */
export function sanitizeRenderedHtml(html: string): string {
  return html.replace(
    /\s(href|src)\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+))/gi,
    (_match, attr: string, _quoted: string, dq?: string, sq?: string, bare?: string) => {
      const raw = dq ?? sq ?? bare ?? ''
      const value = raw.trim()
      if (!value || UNSAFE_HREF.test(value)) {
        return ` ${attr}="#"`
      }
      const safe = raw.replaceAll('"', '&quot;')
      return ` ${attr}="${safe}"`
    },
  )
}
