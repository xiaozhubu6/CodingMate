import { marked } from 'marked'

marked.setOptions({ breaks: true, gfm: true })

const UNSAFE_SCHEME = /^(javascript|vbscript|data):/i

function decodeHref(raw: string): string {
  let value = raw.trim()
  for (let i = 0; i < 3; i += 1) {
    try {
      const next = decodeURIComponent(value.replace(/\+/g, '%20'))
      if (next === value) break
      value = next
    } catch {
      break
    }
  }
  return value
    .replace(/&colon;/gi, ':')
    .replace(/&#0*58;|&#x0*3a;/gi, ':')
    .replace(/[\u0000-\u001f\u007f\s]+/g, '')
}

function isSafeHref(raw: string): boolean {
  const value = decodeHref(raw)
  if (!value) return false
  return !UNSAFE_SCHEME.test(value)
}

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
      if (!isSafeHref(raw)) {
        return ` ${attr}="#"`
      }
      const safe = raw.replaceAll('"', '&quot;')
      return ` ${attr}="${safe}"`
    },
  )
}
