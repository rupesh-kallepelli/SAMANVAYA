/**
 * Full-screen phone-call view. Uses real-time Gemini Live (native audio, server-side barge-in) when the server
 * supports it, otherwise the basic browser-speech engine (clearly labelled).
 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Mic, MicOff, PhoneOff } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import { languageInfo, t } from '../lib/i18n'
import type { ChatMessage } from '../lib/types'
import { liveVoiceSupported, useLiveVoice, type LiveEvent } from '../lib/useLiveVoice'
import { useVoiceAgent } from '../lib/useVoiceAgent'
import { LocationChip } from './LocationChip'

interface Line { who: 'you' | 'assistant' | 'system'; text: string; interrupted?: boolean; incidentRef?: string; proactive?: boolean }

export function VoiceCall({ convId, lang, onClose, onUpdate }: { convId: number | null; lang: string; onClose: () => void; onUpdate: (id: number) => void }) {
  const qc = useQueryClient()
  const status = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<{ live_voice: boolean }>('/api/assistant/status'), staleTime: 300000 })
  const useLive = !!status.data?.live_voice && liveVoiceSupported()
  const [lines, setLines] = useState<Line[]>([{ who: 'system', text: t(lang, 'callHint') }])
  const [seconds, setSeconds] = useState(0)
  const convRef = useRef<number | null>(convId)
  const endRef = useRef<HTMLDivElement>(null)
  const add = (l: Line) => setLines((s) => [...s, l])

  /** Append streaming caption text to the current line of the same speaker, or start a new line. */
  const stream = (who: 'you' | 'assistant', text: string) => setLines((s) => {
    const last = s[s.length - 1]
    if (last && last.who === who && !last.interrupted && !last.proactive) return [...s.slice(0, -1), { ...last, text: `${last.text} ${text}`.trim() }]
    return [...s, { who, text: text.trim() }]
  })

  const onLive = (ev: LiveEvent) => {
    if (ev.type === 'ready' && typeof ev.conversation_id === 'number') convRef.current = ev.conversation_id
    if (ev.type === 'you') stream('you', String(ev.text))
    if (ev.type === 'assistant') stream('assistant', String(ev.text))
    if (ev.type === 'interrupted') setLines((s) => {
      const last = s[s.length - 1]
      return last?.who === 'assistant' ? [...s.slice(0, -1), { ...last, interrupted: true }] : s
    })
    if (ev.type === 'notice') add({ who: 'assistant', text: String(ev.text), proactive: true })
    if (ev.type === 'tool' && ev.status === 'ok' && (ev.result as { incident_ref?: string } | undefined)?.incident_ref) {
      add({ who: 'system', text: `Report filed: ${(ev.result as { incident_ref: string }).incident_ref}`, incidentRef: (ev.result as { incident_ref: string }).incident_ref })
    }
    if (ev.type === 'turn_complete' || ev.type === 'tool') {
      if (convRef.current) onUpdate(convRef.current)
      qc.invalidateQueries({ queryKey: ['incidents'] })
    }
  }

  const live = useLiveVoice({ lang, conversationId: convId, active: useLive, onEvent: onLive })
  const basic = useVoiceAgent({
    lang,
    active: status.isSuccess && !useLive,
    onInterrupt: () => setLines((s) => {
      const last = s[s.length - 1]
      return last?.who === 'assistant' ? [...s.slice(0, -1), { ...last, interrupted: true }] : s
    }),
    onUtterance: async (text, signal) => {
      add({ who: 'you', text })
      try {
        if (!convRef.current) convRef.current = (await api.post<{ id: number }>('/api/assistant/conversations', { language: lang })).id
        const r = await api.post<{ message: ChatMessage }>(`/api/assistant/conversations/${convRef.current}/messages`, { text, voice_call: true }, signal)
        const speech = r.message.payload.speech || r.message.content
        add({ who: 'assistant', text: speech, incidentRef: r.message.payload.incident_ref })
        onUpdate(convRef.current)
        return speech
      } catch (e) {
        if (signal.aborted) throw e
        add({ who: 'system', text: e instanceof ApiError ? e.message : 'Connection problem — please say that again.' })
        return null
      }
    },
  })

  useEffect(() => {
    if (useLive) return
    const onPush = (e: Event) => {
      const d = (e as CustomEvent<{ speech: string }>).detail
      add({ who: 'assistant', text: d.speech, proactive: true })
      basic.say(d.speech)
    }
    window.addEventListener('samanvaya:assistant', onPush)
    return () => window.removeEventListener('samanvaya:assistant', onPush)
  }, [basic, useLive])

  useEffect(() => {
    const id = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(id)
  }, [])
  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }) }, [lines])

  const phase = useLive ? (live.phase === 'error' ? 'unsupported' : live.phase === 'connecting' ? 'idle' : live.phase) : basic.phase
  const error = useLive ? live.error : basic.error
  const level = useLive ? live.level : 0
  const engine = useLive ? (live.model || 'Gemini Live · connecting…') : 'Basic voice (browser speech) — Live unavailable'
  const hangUp = () => { if (convRef.current) onUpdate(convRef.current); onClose() }
  const label = { idle: '…', connecting: '…', listening: t(lang, 'callListening'), thinking: t(lang, 'callThinking'),
    speaking: t(lang, 'callSpeaking'), muted: t(lang, 'callMuted'), unsupported: '', error: '' }[phase]

  return (
    <div className="fixed inset-0 z-[1200] flex flex-col bg-forest-dark text-ivory" role="dialog" aria-modal="true" aria-label="Voice call with the SAMANVAYA assistant">
      <div className="flex items-center justify-between px-5 pt-5 text-sm text-sage">
        <span>SAMANVAYA · {languageInfo(lang).label}</span>
        <span className="tabular-nums">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
      </div>
      <div className="flex flex-col items-center gap-3 px-6 pt-8">
        <div className={clsx('flex h-32 w-32 items-center justify-center rounded-full transition-all duration-200',
          phase === 'listening' && 'bg-sage/25',
          phase === 'speaking' && 'bg-terracotta/40 ring-[14px] ring-terracotta/25',
          phase === 'thinking' && 'bg-ivory/15 ring-4 ring-ivory/20 motion-safe:animate-pulse',
          (phase === 'muted' || phase === 'idle' || phase === 'unsupported') && 'bg-ivory/10')}
          style={phase === 'listening' ? { boxShadow: `0 0 0 ${Math.min(22, 4 + level * 140)}px rgb(220 232 217 / 0.22)` } : undefined}>
          {phase === 'muted' ? <MicOff size={44} /> : <Mic size={44} />}
        </div>
        <p className="text-lg font-semibold" aria-live="polite">{label}</p>
        <p className="text-[12px] text-sage/80">{engine}</p>
        {useLive && <LocationChip location={live.location} sharing={live.shareLocation} onToggle={live.toggleLocation} />}
        {error && <p className="max-w-md rounded-lg bg-danger/30 px-4 py-2 text-center text-sm">{error}</p>}
        {!useLive && basic.noVoice && <p className="max-w-md text-center text-[13px] text-sage">{t(lang, 'noVoice')}</p>}
      </div>
      <div className="mx-auto mt-6 w-full max-w-2xl flex-1 overflow-y-auto px-5">
        <ul className="space-y-3 pb-4">
          {lines.map((l, i) => (
            <li key={i} dir="auto" className={clsx('text-[15.5px] leading-relaxed', l.who === 'you' ? 'text-right' : l.who === 'system' ? 'text-center text-[13px] text-sage' : '')}>
              {l.who !== 'system' && <span className="mb-0.5 block text-[12px] font-semibold uppercase text-sage/80">{l.who === 'you' ? 'You' : l.proactive ? 'Assistant · update' : 'Assistant'}</span>}
              <span className={clsx(l.who === 'you' && 'inline-block rounded-2xl rounded-br-md bg-ivory/15 px-3.5 py-2', l.interrupted && 'opacity-60')}>{l.text}</span>
              {l.interrupted && <span className="ml-2 text-[12px] text-sage">(interrupted)</span>}
              {l.incidentRef && <Link to="/citizen/reports" onClick={hangUp} className="mt-1 block text-[13px] font-semibold text-sage underline">Open {l.incidentRef}</Link>}
            </li>
          ))}
        </ul>
        <div ref={endRef} />
      </div>
      <div className="flex items-center justify-center gap-6 pb-10 pt-4">
        <button onClick={useLive ? live.toggleMute : basic.toggleMute} disabled={phase === 'unsupported'} aria-label={phase === 'muted' ? t(lang, 'unmute') : t(lang, 'mute')}
          className="flex h-16 w-16 cursor-pointer items-center justify-center rounded-full bg-ivory/15 hover:bg-ivory/25 disabled:opacity-40">
          {phase === 'muted' ? <MicOff size={26} /> : <Mic size={26} />}
        </button>
        <button onClick={hangUp} aria-label={t(lang, 'endCall')} className="flex h-16 w-16 cursor-pointer items-center justify-center rounded-full bg-danger text-white hover:brightness-110">
          <PhoneOff size={28} />
        </button>
      </div>
    </div>
  )
}
