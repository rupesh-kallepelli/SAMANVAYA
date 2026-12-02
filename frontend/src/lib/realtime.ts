import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { getToken } from './api'

/** Connects to the server's WebSocket and invalidates cached queries when relevant records change. */
export function useRealtime(enabled: boolean) {
  const qc = useQueryClient()
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    if (!enabled) return
    let ws: WebSocket | null = null
    let retry: ReturnType<typeof setTimeout> | undefined
    let ping: ReturnType<typeof setInterval> | undefined
    let closed = false

    const connect = () => {
      const token = getToken()
      if (!token) return
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const base = import.meta.env.VITE_WS_BASE ?? `${proto}://${location.host}`
      ws = new WebSocket(`${base}/api/ws?token=${encodeURIComponent(token)}`)
      ws.onopen = () => {
        setConnected(true)
        ping = setInterval(() => ws?.readyState === 1 && ws.send('ping'), 25000)
      }
      ws.onmessage = (e) => {
        try {
          const { event, data } = JSON.parse(e.data) as { event: string; data: Record<string, unknown> }
          if (event === 'pong') return
          if (event === 'assistant.message') {
            // The assistant is speaking first (status change on the citizen's report).
            qc.invalidateQueries({ queryKey: ['conversation'] })
            qc.invalidateQueries({ queryKey: ['conversations'] })
            window.dispatchEvent(new CustomEvent('samanvaya:assistant', { detail: data }))
            return
          }
          if (event === 'notification.new') qc.invalidateQueries({ queryKey: ['notifications'] })
          if (event === 'incident.updated' || event === 'work_order.updated' || event === 'sensor.event') {
            qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'conversation' })
          }
        } catch {
          /* ignore malformed */
        }
      }
      ws.onclose = () => {
        setConnected(false)
        clearInterval(ping)
        if (!closed) retry = setTimeout(connect, 3000)
      }
    }
    connect()
    return () => {
      closed = true
      clearTimeout(retry)
      clearInterval(ping)
      ws?.close()
    }
  }, [enabled, qc])

  return connected
}
