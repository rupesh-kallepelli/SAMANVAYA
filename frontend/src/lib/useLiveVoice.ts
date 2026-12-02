/**
 * Real-time two-way voice with Gemini Live (native audio), relayed through our backend (/api/voice/live).
 *
 * - Microphone: 16 kHz 16-bit mono PCM in 20 ms frames, with the browser's echo cancellation, noise suppression
 *   and auto gain, streamed continuously while the call is on.
 * - Speaker: 24 kHz PCM from Gemini, scheduled back-to-back for gap-free speech.
 * - Barge-in: Gemini detects the caller talking over it and sends `interrupted`; queued audio is dropped at once.
 * - Live captions for both sides; finished turns are saved into the chat thread by the server.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { getToken } from './api'

export type LivePhase = 'idle' | 'connecting' | 'listening' | 'thinking' | 'speaking' | 'muted' | 'error'

export interface LiveEvent { type: string; [k: string]: unknown }

const CAPTURE_WORKLET = `
class Capture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(320); this.n = 0; this.sum = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      this.sum += s * s;
      if (this.n === 320) {
        this.port.postMessage({ pcm: this.buf.buffer, rms: Math.sqrt(this.sum / 320) }, [this.buf.buffer]);
        this.buf = new Int16Array(320); this.n = 0; this.sum = 0;
      }
    }
    return true;
  }
}
registerProcessor('samanvaya-capture', Capture);
`

export function liveVoiceSupported() {
  return typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && 'AudioWorkletNode' in window
}

export function useLiveVoice({ lang, conversationId, active, onEvent }: {
  lang: string
  conversationId: number | null
  active: boolean
  onEvent?: (e: LiveEvent) => void
}) {
  const [phase, setPhase] = useState<LivePhase>('idle')
  const [youText, setYouText] = useState('')
  const [assistantText, setAssistantText] = useState('')
  const [level, setLevel] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [model, setModel] = useState('')
  const [notice, setNotice] = useState('')
  /** Location shared with the assistant during the call. */
  const [location, setLocation] = useState<{ state: 'off' | 'asking' | 'on' | 'denied' | 'unavailable'; label?: string; inArea?: boolean; km?: number; accuracy?: number }>({ state: 'off' })
  const [shareLocation, setShareLocation] = useState(true)
  const watchRef = useRef<number | null>(null)
  const lastSent = useRef<{ lat: number; lng: number; at: number } | null>(null)

  const wsRef = useRef<WebSocket | null>(null)
  const mutedRef = useRef(false)
  const phaseRef = useRef<LivePhase>('idle')
  const playCtx = useRef<AudioContext | null>(null)
  const nextTime = useRef(0)
  const sources = useRef<Set<AudioBufferSourceNode>>(new Set())
  const eventCb = useRef(onEvent)
  eventCb.current = onEvent
  const convRef = useRef(conversationId)
  convRef.current = conversationId

  const go = (p: LivePhase) => { phaseRef.current = p; setPhase(p) }

  const flushPlayback = useCallback(() => {
    sources.current.forEach((s) => { try { s.stop() } catch { /* already stopped */ } })
    sources.current.clear()
    nextTime.current = 0
  }, [])

  const playChunk = useCallback((buf: ArrayBuffer) => {
    const ctx = playCtx.current
    if (!ctx) return
    const pcm = new Int16Array(buf)
    const audio = ctx.createBuffer(1, pcm.length, 24000)
    const ch = audio.getChannelData(0)
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 0x8000
    const src = ctx.createBufferSource()
    src.buffer = audio
    src.connect(ctx.destination)
    const start = Math.max(ctx.currentTime + 0.02, nextTime.current)
    src.start(start)
    nextTime.current = start + audio.duration
    sources.current.add(src)
    if (!mutedRef.current) go('speaking')
    src.onended = () => {
      sources.current.delete(src)
      if (sources.current.size === 0 && phaseRef.current === 'speaking') go(mutedRef.current ? 'muted' : 'listening')
    }
  }, [])

  useEffect(() => {
    if (!active) return
    let stopped = false
    let stream: MediaStream | null = null
    let capCtx: AudioContext | null = null
    let node: AudioWorkletNode | null = null
    let workletUrl = ''
    setError(null)
    setYouText('')
    setAssistantText('')
    go('connecting')

    const start = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        })
      } catch {
        setError('Microphone permission was denied. Allow the microphone for this site to talk.')
        go('error')
        return
      }
      if (stopped) return
      capCtx = new AudioContext({ sampleRate: 16000 })
      playCtx.current = new AudioContext({ sampleRate: 24000 })
      await Promise.all([capCtx.resume(), playCtx.current.resume()])
      workletUrl = URL.createObjectURL(new Blob([CAPTURE_WORKLET], { type: 'application/javascript' }))
      await capCtx.audioWorklet.addModule(workletUrl)
      if (stopped) return

      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      const base = import.meta.env.VITE_WS_BASE ?? `${proto}://${window.location.host}`
      const params = new URLSearchParams({ token: getToken() ?? '', language: lang })
      if (convRef.current) params.set('conversation_id', String(convRef.current))
      const ws = new WebSocket(`${base}/api/voice/live?${params}`)
      ws.binaryType = 'arraybuffer'
      wsRef.current = ws

      ws.onmessage = (m) => {
        if (m.data instanceof ArrayBuffer) { playChunk(m.data); return }
        const ev = JSON.parse(m.data) as LiveEvent
        switch (ev.type) {
          case 'ready':
            setModel(String(ev.label ?? ev.model))
            go('listening')
            break
          case 'you':
            setYouText((t) => (t + ' ' + String(ev.text)).trim())
            if (phaseRef.current !== 'speaking' && !mutedRef.current) go('listening')
            break
          case 'assistant':
            setAssistantText((t) => (t + ' ' + String(ev.text)).trim())
            break
          case 'interrupted':
            flushPlayback()
            if (!mutedRef.current) go('listening')
            break
          case 'tool':
            if (ev.status === 'running') go('thinking')
            break
          case 'turn_complete':
            setYouText('')
            setAssistantText('')
            break
          case 'notice':
            setNotice(String(ev.text))
            break
          case 'location_ack':
            if (ev.shared) setLocation({ state: 'on', label: String(ev.label), inArea: Boolean(ev.in_service_area), km: Number(ev.km_from_city_centre), accuracy: ev.accuracy_m as number | undefined })
            else setLocation({ state: 'off' })
            break
          case 'error':
            setError(String(ev.message))
            go('error')
            break
        }
        eventCb.current?.(ev)
      }
      ws.onclose = () => {
        if (!stopped && phaseRef.current !== 'error') {
          setError('The voice connection closed. Turn voice on again to continue.')
          go('error')
        }
      }

      const src = capCtx.createMediaStreamSource(stream!)
      node = new AudioWorkletNode(capCtx, 'samanvaya-capture')
      node.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => {
        setLevel(e.data.rms)
        if (!mutedRef.current && ws.readyState === WebSocket.OPEN) ws.send(e.data.pcm)
      }
      src.connect(node)
    }
    start().catch((e) => { setError(`Could not start voice: ${(e as Error).message}`); go('error') })

    return () => {
      stopped = true
      try { wsRef.current?.send(JSON.stringify({ type: 'end' })) } catch { /* closed */ }
      wsRef.current?.close()
      wsRef.current = null
      node?.disconnect()
      stream?.getTracks().forEach((t) => t.stop())
      capCtx?.close()
      flushPlayback()
      playCtx.current?.close()
      playCtx.current = null
      if (workletUrl) URL.revokeObjectURL(workletUrl)
      setLevel(0)
      go('idle')
    }
  }, [active, lang, playChunk, flushPlayback])

  // Share the device location with the assistant while the call is live (and the user hasn't switched it off).
  const connected = phase !== 'idle' && phase !== 'connecting' && phase !== 'error'
  useEffect(() => {
    if (!active || !connected || !shareLocation) return
    if (!navigator.geolocation) { setLocation({ state: 'unavailable' }); return }
    setLocation((l) => (l.state === 'on' ? l : { state: 'asking' }))
    const send = (p: GeolocationPosition) => {
      const { latitude: lat, longitude: lng, accuracy } = p.coords
      const prev = lastSent.current
      const moved = prev ? Math.hypot((lat - prev.lat) * 111320, (lng - prev.lng) * 111320 * Math.cos((lat * Math.PI) / 180)) : Infinity
      if (prev && moved < 25 && Date.now() - prev.at < 20000) return // throttle: only meaningful changes
      lastSent.current = { lat, lng, at: Date.now() }
      if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify({ type: 'location', lat, lng, accuracy }))
    }
    watchRef.current = navigator.geolocation.watchPosition(send, (err) => {
      setLocation({ state: err.code === err.PERMISSION_DENIED ? 'denied' : 'unavailable' })
    }, { enableHighAccuracy: true, maximumAge: 15000, timeout: 20000 })
    return () => {
      if (watchRef.current !== null) navigator.geolocation.clearWatch(watchRef.current)
      watchRef.current = null
      lastSent.current = null
    }
  }, [active, connected, shareLocation])

  const toggleLocation = useCallback(() => {
    setShareLocation((on) => {
      if (on) {
        try { wsRef.current?.send(JSON.stringify({ type: 'location_off' })) } catch { /* closed */ }
        setLocation({ state: 'off' })
      }
      return !on
    })
  }, [])

  const toggleMute = useCallback(() => {
    mutedRef.current = !mutedRef.current
    if (mutedRef.current) {
      try { wsRef.current?.send(JSON.stringify({ type: 'mic_off' })) } catch { /* closed */ }
      go('muted')
    } else go('listening')
  }, [])

  /** Stop the assistant talking right now (also happens automatically when you start speaking). */
  const interrupt = useCallback(() => { flushPlayback(); if (!mutedRef.current) go('listening') }, [flushPlayback])

  const sendText = useCallback((text: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify({ type: 'text', text }))
  }, [])

  return { phase, youText, assistantText, level, error, model, notice, location, shareLocation, toggleLocation, toggleMute, interrupt, sendText }
}
