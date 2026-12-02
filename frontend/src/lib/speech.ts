import { useCallback, useEffect, useRef, useState } from 'react'
import { speechLang } from './i18n'

/* Minimal typings for the Web Speech API (not in lib.dom for all browsers). */
interface SpeechRecognitionResultLike {
  isFinal: boolean
  0: { transcript: string }
}
interface SpeechRecognitionLike {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((e: { resultIndex: number; results: ArrayLike<SpeechRecognitionResultLike> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
}

function getRecognition(): (new () => SpeechRecognitionLike) | null {
  const w = window as unknown as Record<string, unknown>
  return (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as (new () => SpeechRecognitionLike) | null
}

export const speechSupported = () => typeof window !== 'undefined' && !!getRecognition()

/** Browser speech-to-text in the citizen's chosen language. */
export function useSpeechInput(language: string, onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false)
  const [interim, setInterim] = useState('')
  const [error, setError] = useState<string | null>(null)
  const rec = useRef<SpeechRecognitionLike | null>(null)
  const finalRef = useRef(onFinal)
  finalRef.current = onFinal

  const stop = useCallback(() => {
    rec.current?.stop()
  }, [])

  const start = useCallback(() => {
    const Ctor = getRecognition()
    if (!Ctor) {
      setError('Voice input is not supported in this browser. Try Chrome or Edge, or type your message.')
      return
    }
    setError(null)
    const r = new Ctor()
    r.lang = speechLang(language)
    r.interimResults = true
    r.continuous = false
    let finalText = ''
    r.onresult = (e) => {
      let live = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]
        if (res.isFinal) finalText += res[0].transcript
        else live += res[0].transcript
      }
      setInterim(finalText + live)
    }
    r.onerror = (e) => {
      if (e.error === 'not-allowed') setError('Microphone permission was denied. You can type instead.')
      else if (e.error !== 'no-speech' && e.error !== 'aborted') setError(`Voice input error: ${e.error}`)
    }
    r.onend = () => {
      setListening(false)
      setInterim('')
      if (finalText.trim()) finalRef.current(finalText.trim())
    }
    rec.current = r
    r.start()
    setListening(true)
  }, [language])

  useEffect(() => () => rec.current?.stop(), [])
  return { listening, interim, error, start, stop }
}

/** Read text aloud with the browser's speech synthesis. */
export function speak(text: string, language: string) {
  if (!('speechSynthesis' in window)) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text.replace(/\*\*/g, '').replace(/[•#]/g, ''))
  u.lang = speechLang(language)
  u.rate = 0.98
  window.speechSynthesis.speak(u)
}
