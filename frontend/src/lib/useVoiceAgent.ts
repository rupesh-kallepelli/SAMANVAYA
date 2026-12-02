/**
 * Two-way voice engine shared by the chat's hands-free mode and the full-screen call.
 *
 * - The microphone stays open (continuous speech recognition in the chosen language, auto-restarted).
 * - A finished phrase followed by a short pause ends the caller's turn and is handed to `onUtterance`.
 * - The reply is spoken with the device's voice for that language.
 * - Barge-in: as soon as the caller speaks while the assistant is thinking or talking, speech stops and the
 *   in-flight request is aborted. Echo of the assistant's own voice is ignored.
 * - `say()` lets the app speak unprompted (proactive updates).
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { languageInfo } from './i18n'

export type VoicePhase = 'idle' | 'listening' | 'thinking' | 'speaking' | 'muted' | 'unsupported'

interface RecognitionLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

function recognitionCtor(): (new () => RecognitionLike) | null {
  const w = window as unknown as Record<string, unknown>
  return (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as (new () => RecognitionLike) | null
}

export const voiceSupported = () => typeof window !== 'undefined' && !!recognitionCtor()

const words = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean)

/** True when the microphone is mostly hearing the assistant's own voice through the speakers. */
export function isEcho(heard: string, speaking: string) {
  const h = words(heard)
  if (!h.length || !speaking) return false
  const s = new Set(words(speaking))
  return h.filter((w) => s.has(w)).length / h.length >= 0.6
}

function pickVoice(lang: string): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis?.getVoices() ?? []
  const tag = languageInfo(lang).speech.toLowerCase()
  const base = tag.split('-')[0]
  return voices.find((v) => v.lang.toLowerCase() === tag)
    ?? voices.find((v) => v.lang.toLowerCase().startsWith(base + '-') || v.lang.toLowerCase() === base) ?? null
}

export function useVoiceAgent({ lang, active, onUtterance, onInterrupt }: {
  lang: string
  active: boolean
  /** Handle the caller's turn; return the text to speak back (or null). Must honour the abort signal. */
  onUtterance: (text: string, signal: AbortSignal) => Promise<string | null>
  onInterrupt?: () => void
}) {
  const [phase, setPhase] = useState<VoicePhase>('idle')
  const [interim, setInterim] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [noVoice, setNoVoice] = useState(false)
  const phaseRef = useRef<VoicePhase>('idle')
  const recRef = useRef<RecognitionLike | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const speakingRef = useRef('')
  const bufferRef = useRef('')
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const activeRef = useRef(active)
  const handler = useRef(onUtterance)
  const interruptCb = useRef(onInterrupt)
  handler.current = onUtterance
  interruptCb.current = onInterrupt
  activeRef.current = active

  const go = (p: VoicePhase) => { phaseRef.current = p; setPhase(p) }

  const interrupt = useCallback(() => {
    const was = phaseRef.current
    if (was !== 'speaking' && was !== 'thinking') return
    window.speechSynthesis?.cancel()
    abortRef.current?.abort()
    abortRef.current = null
    speakingRef.current = ''
    interruptCb.current?.()
    go('listening')
  }, [])

  const say = useCallback((text: string) => {
    if (!activeRef.current || !text) return
    const synth = window.speechSynthesis
    const voice = pickVoice(lang)
    if (!synth || (!voice && lang !== 'en')) { setNoVoice(true); if (phaseRef.current !== 'muted') go('listening'); return }
    synth.cancel()
    const u = new SpeechSynthesisUtterance(text.replace(/\*\*/g, ''))
    u.lang = languageInfo(lang).speech
    if (voice) u.voice = voice
    u.rate = 1.02
    speakingRef.current = text
    const done = () => { if (phaseRef.current === 'speaking') { speakingRef.current = ''; go('listening') } }
    u.onend = done
    u.onerror = done
    if (phaseRef.current !== 'muted') go('speaking')
    synth.speak(u)
  }, [lang])

  const finishTurn = useCallback(async (text: string) => {
    go('thinking')
    const ctrl = new AbortController()
    abortRef.current = ctrl
    try {
      const reply = await handler.current(text, ctrl.signal)
      if (ctrl.signal.aborted || !activeRef.current) return
      abortRef.current = null
      if (reply) say(reply)
      else go('listening')
    } catch {
      if (!ctrl.signal.aborted && activeRef.current) go('listening')
    }
  }, [say])

  useEffect(() => {
    if (!active) return
    const Ctor = recognitionCtor()
    if (!Ctor) {
      setError('Two-way voice needs speech recognition, available in Chrome or Edge. You can still type.')
      go('unsupported')
      return
    }
    setError(null)
    window.speechSynthesis?.getVoices()
    const rec = new Ctor()
    rec.lang = languageInfo(lang).speech
    rec.continuous = true
    rec.interimResults = true
    rec.onresult = (e) => {
      let live = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]
        const said = res[0].transcript.trim()
        if (!said) continue
        if (phaseRef.current === 'speaking' && isEcho(said, speakingRef.current)) continue
        if (phaseRef.current === 'speaking' || phaseRef.current === 'thinking') interrupt()
        if (res.isFinal) bufferRef.current = (bufferRef.current + ' ' + said).trim()
        else live += said + ' '
      }
      setInterim(live.trim())
      clearTimeout(timer.current)
      if (bufferRef.current) {
        timer.current = setTimeout(() => {
          const text = bufferRef.current
          bufferRef.current = ''
          setInterim('')
          finishTurn(text)
        }, 650)
      }
    }
    rec.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        setError('Microphone permission was denied. Allow the microphone for this site to talk.')
        go('unsupported')
      }
    }
    rec.onend = () => {
      if (activeRef.current && phaseRef.current !== 'muted' && phaseRef.current !== 'unsupported') {
        try { rec.start() } catch { /* already running */ }
      }
    }
    recRef.current = rec
    try { rec.start() } catch { /* ignore */ }
    go('listening')
    return () => {
      clearTimeout(timer.current)
      abortRef.current?.abort()
      window.speechSynthesis?.cancel()
      rec.onend = null
      rec.abort()
      recRef.current = null
      go('idle')
      setInterim('')
    }
  }, [active, lang, interrupt, finishTurn])

  const toggleMute = useCallback(() => {
    if (phaseRef.current === 'muted') {
      go('listening')
      try { recRef.current?.start() } catch { /* ignore */ }
    } else {
      interrupt()
      go('muted')
      recRef.current?.stop()
    }
  }, [interrupt])

  return { phase, interim, error, noVoice, say, interrupt, toggleMute }
}
