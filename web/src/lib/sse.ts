import { getToken } from './api'
import type { StreamEvent } from './types'

// SSE 客户端：EventSource 原生自动重连，但重连后服务端不补历史事件，
// 因此 onReconnect 由调用方重拉 /api/state、/api/runtime 校准状态。
export function connectEvents(
  onEvent: (e: StreamEvent) => void,
  onStatusChange: (connected: boolean) => void,
  onReconnect: () => void,
): () => void {
  let es: EventSource | null = null
  let closed = false
  let wasConnected = false
  let reconnectTimer: number | undefined

  const open = () => {
    if (closed) return
    es = new EventSource(`/api/events?token=${encodeURIComponent(getToken())}`)
    es.onopen = () => {
      onStatusChange(true)
      if (wasConnected) onReconnect()
      wasConnected = true
    }
    es.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data) as StreamEvent)
      } catch {
        /* 跳过无法解析的帧 */
      }
    }
    es.onerror = () => {
      onStatusChange(false)
      es?.close()
      // EventSource 自身也会重连；显式兜底一次，避免浏览器实现差异。
      reconnectTimer = window.setTimeout(open, 3000)
    }
  }

  open()
  return () => {
    closed = true
    window.clearTimeout(reconnectTimer)
    es?.close()
  }
}
