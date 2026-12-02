import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import {
  AlertTriangle, AudioLines, BookOpen, Check, ChevronDown, Camera, GitBranch, Languages, LocateFixed, MapPin, Mic, MicOff, Plus,
  Phone, Send, ShieldCheck, Sparkles, Volume2, Wrench, X,
} from 'lucide-react'
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, fileUrl } from '../lib/api'
import { useAuth } from '../lib/auth'
import { CATEGORY_LABEL, label } from '../lib/format'
import { LANGUAGES, languageInfo, t } from '../lib/i18n'
import { speak, speechSupported, useSpeechInput } from '../lib/speech'
import type { ChatMessage, Conversation, Evidence, PendingAction, ReportDraft } from '../lib/types'
import { MapView } from './MapView'
import { VoiceCall } from './VoiceCall'
import { LocationChip } from './LocationChip'
import { useVoiceAgent, voiceSupported } from '../lib/useVoiceAgent'
import { liveVoiceSupported, useLiveVoice } from '../lib/useLiveVoice'
import { Badge, Button, PriorityBadge, Select, Spinner, useToast } from './ui'

/* Minimal, safe markdown: **bold**, line breaks and bullet lines. No HTML injection. */
function RichText({ text }: { text: string }) {
  return (
    <div className="prose-chat space-y-1 text-[15px] leading-relaxed" dir="auto">
      {text.split(/\n{2,}/).map((para, i) => (
        <p key={i}>
          {para.split('\n').map((line, j, arr) => (
            <Fragment key={j}>
              {line.split(/(\*\*[^*]+\*\*)/g).map((part, k) =>
                part.startsWith('**') && part.endsWith('**') ? <strong key={k}>{part.slice(2, -2)}</strong> : <Fragment key={k}>{part}</Fragment>)}
              {j < arr.length - 1 && <br />}
            </Fragment>
          ))}
        </p>
      ))}
    </div>
  )
}

function ProviderTag({ m }: { m: ChatMessage }) {
  if (!m.payload.provider) return null
  if (m.payload.proactive) return <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-terracotta-dark"><Sparkles size={12} /> Update from SAMANVAYA — I messaged you because your report changed</span>
  return m.payload.live_ai ? (
    <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-forest"><Sparkles size={12} /> {m.payload.provider_label}</span>
  ) : (
    <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#8a5a12]" title={m.payload.provider_label}><Sparkles size={12} /> Demo mode · rules engine, not Gemini</span>
  )
}

function ToolTrace({ m }: { m: ChatMessage }) {
  const [open, setOpen] = useState(false)
  const trace = m.payload.tool_trace ?? []
  if (!trace.length) return null
  return (
    <div className="mt-2">
      <button onClick={() => setOpen(!open)} className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-muted hover:text-forest cursor-pointer" aria-expanded={open}>
        <Wrench size={12} /> {trace.length} system check{trace.length > 1 ? 's' : ''} · how I got this
        <ChevronDown size={13} className={clsx('transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <ul className="mt-1.5 space-y-1 rounded-lg bg-ivory p-2.5 text-[12.5px]">
          {trace.map((tr, i) => (
            <li key={i} className="flex flex-wrap items-baseline gap-x-2">
              <code className="font-semibold text-forest">{tr.tool}</code>
              <span className={clsx('rounded px-1 text-[11px] font-bold', tr.status === 'ok' ? 'bg-sage text-forest-dark' : tr.status === 'pending_confirmation' ? 'bg-[#f6ead2] text-[#8a5a12]' : 'bg-[#f6dcd7] text-danger')}>{tr.status}</span>
              <span className="text-muted">{tr.summary}</span>
              <span className="text-muted/70">{tr.duration_ms} ms</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Sources({ m }: { m: ChatMessage }) {
  const s = m.payload.sources ?? []
  if (!s.length) return null
  return (
    <div className="mt-3 space-y-1.5 border-t border-line pt-2.5">
      <div className="text-[12px] font-bold text-muted">Sources</div>
      {s.map((src) => (
        <Link key={src.document_id} to={`/knowledge?doc=${src.document_id}`} className="flex items-start gap-2 text-[13px] hover:underline">
          <BookOpen size={14} className="mt-0.5 shrink-0 text-forest" />
          <span>
            {src.title}{src.heading ? ` › ${src.heading}` : ''}{' '}
            {src.is_official ? <Badge tone="ok" className="!text-[11px] !py-0">Official document</Badge> : <Badge className="!text-[11px] !py-0">Guidance</Badge>}
            {src.is_demo_data && <span className="ml-1 text-[11px] text-muted">(fictional demo)</span>}
          </span>
        </Link>
      ))}
    </div>
  )
}

function DraftCard({ m, conv, lang, onDone }: { m: ChatMessage; conv: Conversation; lang: string; onDone: () => void }) {
  const draft = m.payload.draft as ReportDraft
  const toast = useToast()
  const [pin, setPin] = useState<[number, number] | null>(draft.lat && draft.lng ? [draft.lat, draft.lng] : null)
  const [editLoc, setEditLoc] = useState(draft.location_source === 'unknown')
  const confirm = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<{ incident_ref: string; incident_id: number; status: string }>(
      `/api/assistant/conversations/${conv.id}/messages/${m.id}/confirm-report`, body),
    onSuccess: (r) => { toast(r.status === 'merged' ? `Added to ${r.incident_ref}` : `Report ${r.incident_ref} submitted`); onDone() },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/assistant/conversations/${conv.id}/messages/${m.id}/cancel-report`),
    onSuccess: onDone,
  })
  const done = draft.status !== 'pending'
  const pinOverride = pin && (pin[0] !== draft.lat || pin[1] !== draft.lng) ? { lat: pin[0], lng: pin[1] } : {}

  return (
    <div className={clsx('mt-3 overflow-hidden rounded-xl border bg-white', done ? 'border-line opacity-90' : 'border-forest/40')}>
      <div className="flex items-center justify-between gap-2 bg-sage/60 px-4 py-2.5">
        <div className="flex items-center gap-2 font-semibold text-forest-dark"><ShieldCheck size={16} /> {t(lang, 'whatWeUnderstood')}</div>
        {done && <Badge tone={draft.status === 'cancelled' || draft.status === 'superseded' ? 'neutral' : 'ok'}>{draft.status === 'superseded' ? 'Updated below' : draft.status === 'cancelled' ? 'Cancelled' : draft.status === 'merged' ? `Linked to ${draft.incident_ref}` : `Submitted · ${draft.incident_ref}`}</Badge>}
      </div>
      <div className="space-y-4 p-4">
        <div>
          <div className="font-semibold">{draft.title}</div>
          <ul className="mt-2 space-y-1.5">
            {draft.issues.map((i, k) => (
              <li key={k} className="flex items-start gap-2 text-[14.5px]">
                <Check size={16} className="mt-0.5 shrink-0 text-ok" />
                <span><b>{label(CATEGORY_LABEL, i.category)}</b> — {i.description}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <div className="text-[12px] font-bold uppercase text-muted">{t(lang, 'urgency')}</div>
            <div className="mt-1"><PriorityBadge priority={draft.priority} /></div>
            <p className="mt-1 text-[13px] text-muted">{draft.priority_reason}</p>
            {draft.safety_hazards.map((h) => (
              <p key={h} className="mt-1 flex items-start gap-1.5 text-[13px] text-danger"><AlertTriangle size={13} className="mt-0.5 shrink-0" />{h}</p>
            ))}
          </div>
          <div>
            <div className="text-[12px] font-bold uppercase text-muted">{t(lang, 'location')}</div>
            <p className="mt-1 flex items-start gap-1.5 text-[14.5px]"><MapPin size={15} className="mt-0.5 shrink-0 text-terracotta" />{draft.location_text || 'Not set'}</p>
            <p className="text-[12.5px] text-muted">
              {draft.location_source === 'profile' && 'From your registered address — change it if the problem is elsewhere.'}
              {draft.location_source === 'device' && 'From your device location.'}
              {draft.location_source === 'landmark' && `Matched to a known landmark${draft.ward ? ` in ${draft.ward}` : ''}.`}
              {draft.location_source === 'unknown' && 'Tap the map to mark where the problem is.'}
            </p>
            {!done && <button onClick={() => setEditLoc(!editLoc)} className="mt-1 text-[13px] font-semibold text-forest underline cursor-pointer">{editLoc ? 'Hide map' : t(lang, 'edit')}</button>}
          </div>
        </div>
        {(editLoc || (!done && !draft.lat)) && (
          <div>
            <MapView height={220} center={pin ?? undefined} zoom={16} picked={pin} onPick={(la, ln) => setPin([la, ln])} showAssets={false} />
            <p className="mt-1 text-[12.5px] text-muted">Tap the map to move the pin.</p>
          </div>
        )}
        <div>
          <div className="text-[12px] font-bold uppercase text-muted">{t(lang, 'teams')}</div>
          <ul className="mt-1.5 space-y-1.5">
            {draft.planned_work_orders.map((p, k) => (
              <li key={k} className={clsx('rounded-lg px-3 py-2 text-[14px]', p.external ? 'border border-dashed border-muted/40 bg-white' : 'bg-ivory')}>
                <div className="font-semibold">{p.department}</div>
                <div className="text-muted">{p.external ? t(lang, 'externalForward') : p.title}</div>
                {p.depends_on_index !== null && (
                  <div className="mt-1 flex items-start gap-1.5 text-[12.5px] text-[#8a5a12]"><GitBranch size={13} className="mt-0.5 shrink-0" />
                    After {draft.planned_work_orders[p.depends_on_index]?.department}: {p.dependency_note}</div>
                )}
              </li>
            ))}
          </ul>
        </div>
        {draft.assets.length > 0 && (
          <div>
            <div className="text-[12px] font-bold uppercase text-muted">{t(lang, 'nearbyAssets')}</div>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {draft.assets.map((a) => (
                <span key={a.id} className="rounded-md border border-line bg-white px-2 py-1 text-[12.5px]">{a.code} · {a.type.replace('_', ' ')} · {a.distance_m} m</span>
              ))}
            </div>
          </div>
        )}
        {draft.sla.length > 0 && (
          <details className="rounded-lg bg-ivory px-3 py-2 text-[13.5px]">
            <summary className="cursor-pointer font-semibold">{t(lang, 'expected')}</summary>
            <p className="mt-1.5 whitespace-pre-line text-muted">{draft.sla[0].text}</p>
            <p className="mt-1 text-[12px] text-muted">Source: {draft.sla[0].title} · fictional demo document</p>
          </details>
        )}
        {!done && draft.duplicates.length > 0 && (
          <div className="rounded-lg border border-warn/40 bg-[#fbf3e3] p-3">
            <div className="font-semibold text-[#8a5a12]">Is this the same problem?</div>
            {draft.duplicates.slice(0, 2).map((d) => (
              <div key={d.ref} className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[14px]">
                <span><b>{d.ref}</b> · {d.title} · {d.distance_m} m away · {d.status.replace('_', ' ')}</span>
                <Button size="sm" variant="secondary" loading={confirm.isPending} onClick={() => confirm.mutate({ duplicate_of: d.ref })}>{t(lang, 'sameIssue')}</Button>
              </div>
            ))}
          </div>
        )}
        {!done && (
          <div className="flex flex-wrap gap-2 pt-1">
            <Button variant="accent" size="lg" loading={confirm.isPending} disabled={!pin} onClick={() => confirm.mutate({ ...pinOverride })}>
              <Send size={17} /> {draft.duplicates.length ? t(lang, 'differentIssue') : t(lang, 'submitReport')}
            </Button>
            <Button variant="ghost" onClick={() => cancel.mutate()} loading={cancel.isPending}>{t(lang, 'cancel')}</Button>
          </div>
        )}
        {draft.status === 'submitted' && draft.incident_id && (
          <Link to={`/citizen/incidents/${draft.incident_id}`} className="inline-flex items-center gap-1 font-semibold text-forest underline">{t(lang, 'track')} {draft.incident_ref}</Link>
        )}
      </div>
    </div>
  )
}

function ActionCards({ m, conv, onDone }: { m: ChatMessage; conv: Conversation; onDone: () => void }) {
  const toast = useToast()
  const decide = useMutation({
    mutationFn: ({ a, approve }: { a: PendingAction; approve: boolean }) =>
      api.post<{ status: string }>(`/api/assistant/conversations/${conv.id}/messages/${m.id}/actions/${a.id}`, { approve }),
    onSuccess: (r) => { toast(r.status === 'done' ? 'Done' : r.status === 'declined' ? 'Cancelled' : 'Could not complete', r.status === 'failed' ? 'error' : 'ok'); onDone() },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  const acts = m.payload.pending_actions ?? []
  if (!acts.length) return null
  return (
    <div className="mt-3 space-y-2">
      {acts.map((a) => (
        <div key={a.id} className="rounded-xl border border-forest/30 bg-white p-3">
          <div className="text-[12px] font-bold uppercase text-muted">Action prepared — needs your confirmation</div>
          <div className="mt-1 font-semibold"><code>{a.tool}</code></div>
          <div className="mt-0.5 text-[13px] text-muted">{Object.entries(a.arguments).filter(([, v]) => v !== '' && v !== 0 && !(Array.isArray(v) && !v.length)).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join(' · ')}</div>
          {a.status === 'pending' ? (
            <div className="mt-2 flex gap-2">
              <Button size="sm" onClick={() => decide.mutate({ a, approve: true })} loading={decide.isPending}><Check size={15} /> Confirm</Button>
              <Button size="sm" variant="ghost" onClick={() => decide.mutate({ a, approve: false })}>Cancel</Button>
            </div>
          ) : <Badge className="mt-2" tone={a.status === 'done' ? 'ok' : a.status === 'failed' ? 'danger' : 'neutral'}>{a.status}</Badge>}
        </div>
      ))}
    </div>
  )
}

export function AssistantChat({ heading }: { heading?: ReactNode }) {
  const { user } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const citizen = user?.role === 'citizen'
  const [convId, setConvId] = useState<number | null>(null)
  const [lang, setLang] = useState(user?.profile?.preferred_language ?? 'en')
  const [text, setText] = useState('')
  const [coords, setCoords] = useState<{ lat: number; lng: number } | null>(null)
  const [photos, setPhotos] = useState<Evidence[]>([])
  const [viaVoice, setViaVoice] = useState(false)
  const [params, setParams] = useSearchParams()
  const [calling, setCalling] = useState(params.get('call') === '1')
  useEffect(() => { if (params.get('call')) setParams({}, { replace: true }) }, [params, setParams])
  const endRef = useRef<HTMLDivElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const list = useQuery({ queryKey: ['conversations'], queryFn: () => api.get<{ id: number; title: string; language: string; updated_at: string }[]>('/api/assistant/conversations') })
  const conv = useQuery({ queryKey: ['conversation', convId], queryFn: () => api.get<Conversation>(`/api/assistant/conversations/${convId}`), enabled: !!convId })

  useEffect(() => {
    if (convId || !list.data) return
    if (list.data.length) setConvId(list.data[0].id)
    else api.post<Conversation>('/api/assistant/conversations', { language: lang }).then((c) => { setConvId(c.id); qc.invalidateQueries({ queryKey: ['conversations'] }) })
  }, [list.data, convId, lang, qc])
  // The language chosen on the home screen / profile wins; older conversations are switched to it.
  const profileLang = user?.profile?.preferred_language ?? 'en'
  useEffect(() => {
    if (!conv.data) return
    if (conv.data.language !== profileLang && conv.data.language !== lang) {
      api.patch(`/api/assistant/conversations/${conv.data.id}`, { language: lang }).catch(() => {})
    } else if (conv.data.language !== lang) setLang(conv.data.language)
  }, [conv.data?.id, conv.data?.language]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [conv.data?.messages.length])

  const send = useMutation({
    mutationFn: async (body: { text: string }) => {
      let id = convId
      if (!id) {
        const c = await api.post<Conversation>('/api/assistant/conversations', { language: lang })
        id = c.id
        setConvId(c.id)
        qc.invalidateQueries({ queryKey: ['conversations'] })
      }
      return api.post<{ message: ChatMessage }>(`/api/assistant/conversations/${id}/messages`, {
      text: body.text, lat: coords?.lat, lng: coords?.lng, photo_ids: photos.map((p) => p.id), via_voice: viaVoice,
      })
    },
    onMutate: ({ text: sent }) => {
      qc.setQueryData<Conversation>(['conversation', convId], (old) => old && ({
        ...old, messages: [...old.messages, { id: -Date.now(), role: 'user', content: sent, created_at: new Date().toISOString(), payload: {} }],
      }))
      setText('')
    },
    onSuccess: (r) => {
      setPhotos([]); setCoords(null); setViaVoice(false)
      qc.invalidateQueries({ queryKey: ['conversation'] })
      qc.invalidateQueries({ queryKey: ['conversations'] })
      if (viaVoice) speak(r.message.content, lang)
    },
    onError: (e: Error) => { toast(e.message, 'error'); qc.invalidateQueries({ queryKey: ['conversation', convId] }) },
  })

  const speech = useSpeechInput(lang, (spoken) => { setViaVoice(true); setText((prev) => (prev ? prev + ' ' : '') + spoken) })

  /* ---- Hands-free two-way voice inside the chat: speak, hear the answer, interrupt any time. ---- */
  const [handsFree, setHandsFree] = useState(false)
  const convIdRef = useRef(convId)
  convIdRef.current = convId
  const aiStatus = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<{ live_voice: boolean; live_voice_model: string }>('/api/assistant/status'), staleTime: 300000 })
  // Real-time Gemini Live voice when the server supports it; the browser-speech mode is only a fallback.
  const useLive = !!aiStatus.data?.live_voice && liveVoiceSupported()
  const live = useLiveVoice({
    lang,
    conversationId: convId,
    active: handsFree && useLive,
    onEvent: (ev) => {
      if (ev.type === 'ready' && typeof ev.conversation_id === 'number' && ev.conversation_id !== convIdRef.current) setConvId(ev.conversation_id)
      if (ev.type === 'turn_complete' || ev.type === 'tool' || ev.type === 'notice') {
        qc.invalidateQueries({ queryKey: ['conversation'] })
        qc.invalidateQueries({ queryKey: ['conversations'] })
        qc.invalidateQueries({ queryKey: ['incidents'] })
      }
    },
  })
  const basic = useVoiceAgent({
    lang,
    active: handsFree && !useLive,
    onUtterance: async (spokenText, signal) => {
      let id = convIdRef.current
      if (!id) {
        id = (await api.post<Conversation>('/api/assistant/conversations', { language: lang })).id
        setConvId(id)
      }
      qc.setQueryData<Conversation>(['conversation', id], (old) => old && ({
        ...old, messages: [...old.messages, { id: -Date.now(), role: 'user', content: spokenText, created_at: new Date().toISOString(), payload: {} }],
      }))
      try {
        const r = await api.post<{ message: ChatMessage }>(`/api/assistant/conversations/${id}/messages`, {
          text: spokenText, voice_call: true, lat: coords?.lat, lng: coords?.lng, photo_ids: photos.map((p) => p.id),
        }, signal)
        setPhotos([]); setCoords(null)
        return r.message.payload.speech || r.message.content
      } finally {
        qc.invalidateQueries({ queryKey: ['conversation'] })
        qc.invalidateQueries({ queryKey: ['conversations'] })
      }
    },
  })

  // The assistant speaks first when something changes on the citizen's report.
  useEffect(() => {
    const onPush = (e: Event) => {
      const d = (e as CustomEvent<{ conversation_id: number; speech: string }>).detail
      if (d.conversation_id !== convIdRef.current) setConvId(d.conversation_id)
      if (handsFree && useLive) return // the live call tells the caller itself (server injects the update)
      if (handsFree && !calling) basic.say(d.speech)
      else toast('New update from the assistant')
    }
    window.addEventListener('samanvaya:assistant', onPush)
    return () => window.removeEventListener('samanvaya:assistant', onPush)
  }, [handsFree, calling, basic, toast, useLive])

  // One view model for the voice bar, whichever engine is running.
  const voice = useLive
    ? { phase: live.phase === 'error' ? 'unsupported' as const : live.phase === 'connecting' ? 'idle' as const : live.phase,
        interim: live.youText, reply: live.assistantText, error: live.error, noVoice: false, level: live.level,
        engine: live.model || 'Gemini Live · connecting…', interrupt: live.interrupt, toggleMute: live.toggleMute }
    : { phase: basic.phase, interim: basic.interim, reply: '', error: basic.error, noVoice: basic.noVoice, level: 0,
        engine: 'Basic voice (browser speech) — Live unavailable', interrupt: basic.interrupt, toggleMute: basic.toggleMute }

  const newConv = async () => {
    const c = await api.post<Conversation>('/api/assistant/conversations', { language: lang })
    setConvId(c.id)
    qc.invalidateQueries({ queryKey: ['conversations'] })
  }
  const changeLang = async (l: string) => {
    setLang(l)
    if (convId) await api.patch(`/api/assistant/conversations/${convId}`, { language: l })
  }
  const locate = () => {
    if (!navigator.geolocation) return toast('Location is not available on this device', 'error')
    navigator.geolocation.getCurrentPosition(
      (p) => { setCoords({ lat: p.coords.latitude, lng: p.coords.longitude }); toast('Location added') },
      () => toast('Could not get your location. You can type a landmark instead.', 'error'), { timeout: 8000 })
  }
  const upload = async (f: File) => {
    const fd = new FormData()
    fd.append('file', f)
    try { setPhotos((p) => [...p]); const ev = await api.upload<Evidence>('/api/assistant/uploads', fd); setPhotos((p) => [...p, ev]) }
    catch (e) { toast((e as Error).message, 'error') }
  }
  const submit = () => { const v = text.trim(); if (v && !send.isPending) send.mutate({ text: v }) }
  const refresh = () => { qc.invalidateQueries({ queryKey: ['conversation', convId] }); qc.invalidateQueries({ queryKey: ['incidents'] }) }

  const messages = conv.data?.messages ?? []
  const suggestions = citizen ? [t(lang, 's1'), t(lang, 's2'), t(lang, 's3')]
    : user?.role === 'field_employee' ? ['Show me the safety rules for working near standing water', 'How do I submit completion evidence?']
    : user?.role === 'command_operator' || user?.role === 'municipal_admin' ? ['What is the status of the Storm Water Drainage department?', 'Who handles streetlight complaints?']
    : ['What does the escalation policy say about blocked work?', 'What is my department workload?']

  return (
    <div className="flex h-[calc(100vh-150px)] min-h-[520px] flex-col lg:h-[calc(100vh-120px)]">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        {heading}
        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="lang">Language</label>
          <div className="relative flex items-center">
            <Languages size={16} className="pointer-events-none absolute left-2.5 text-muted" />
            <Select id="lang" value={lang} onChange={(e) => changeLang(e.target.value)} className="!w-auto !py-1.5 pl-8 text-sm">
              {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}{l.code !== 'en' ? ` · ${l.name}` : ''}</option>)}
            </Select>
          </div>
          {list.data && list.data.length > 1 && (
            <Select aria-label="Conversation history" value={convId ?? ''} onChange={(e) => setConvId(Number(e.target.value))} className="!w-40 !py-1.5 text-sm">
              {list.data.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </Select>
          )}
          <Button size="sm" variant="accent" onClick={() => setCalling(true)}><Phone size={15} /> {t(lang, 'call')}</Button>
          <Button size="sm" variant="secondary" onClick={newConv}><Plus size={15} /> New</Button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto rounded-2xl border border-line bg-sand/40 p-3 sm:p-5" aria-live="polite">
        {!messages.length && (
          <div className="mx-auto max-w-lg py-6 text-center">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-sage text-forest"><Sparkles /></div>
            <h2 className="text-xl font-semibold">{citizen ? `${t(lang, 'hello')}, ${user?.name.split(' ')[0]}` : 'How can I help?'}</h2>
            <p className="mt-1 text-muted">{citizen ? t(lang, 'reportHint') : 'I can look up records, explain procedures from official documents, and prepare actions for you to confirm.'}</p>
            <div className="mt-5 text-left text-[13px] font-semibold text-muted">{t(lang, 'suggestions')}</div>
            <div className="mt-2 space-y-2">
              {suggestions.map((s) => (
                <button key={s} onClick={() => setText(s)} className="block w-full rounded-xl border border-line bg-white px-4 py-3 text-left text-[14.5px] hover:border-forest/50 cursor-pointer">{s}</button>
              ))}
            </div>
          </div>
        )}
        <div className="space-y-4">
          {messages.map((m) => (
            <div key={m.id} className={clsx('flex', m.role === 'user' ? 'justify-end' : 'justify-start')}>
              <div className={clsx('max-w-[92%] sm:max-w-[80%]', m.role === 'user' ? 'rounded-2xl rounded-br-md bg-forest px-4 py-2.5 text-ivory' : 'w-full rounded-2xl rounded-bl-md bg-white px-4 py-3 shadow-sm')}>
                {m.role === 'user' ? <p className="whitespace-pre-wrap text-[15px]" dir="auto">{m.content}</p> : (
                  <>
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <ProviderTag m={m} />
                      <button onClick={() => speak(m.content, lang)} aria-label={t(lang, 'readAloud')} className="rounded p-1 text-muted hover:bg-sand cursor-pointer"><Volume2 size={15} /></button>
                    </div>
                    <RichText text={m.content} />
                    {m.payload.notes?.map((n) => <p key={n} className="mt-2 text-[12.5px] text-[#8a5a12]">{n}</p>)}
                    {m.payload.draft && conv.data && <DraftCard m={m} conv={conv.data} lang={lang} onDone={refresh} />}
                    {conv.data && <ActionCards m={m} conv={conv.data} onDone={refresh} />}
                    {m.payload.incident_id && citizen && (
                      <Link to={`/citizen/incidents/${m.payload.incident_id}`} className="mt-2 inline-block font-semibold text-forest underline">{t(lang, 'track')} {m.payload.incident_ref}</Link>
                    )}
                    <Sources m={m} />
                    <ToolTrace m={m} />
                  </>
                )}
              </div>
            </div>
          ))}
          {send.isPending && (
            <div className="flex items-center gap-2 text-sm text-muted"><Spinner className="h-4 w-4" /> Understanding your message and checking records…</div>
          )}
          <div ref={endRef} />
        </div>
      </div>

      {handsFree && (
        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-2xl bg-forest px-4 py-3 text-ivory" aria-live="polite">
          <span className={clsx('flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition-all',
            voice.phase === 'listening' && 'bg-sage/30 ring-4 ring-sage/25',
            voice.phase === 'speaking' && 'bg-terracotta ring-4 ring-terracotta/30',
            voice.phase === 'thinking' && 'bg-ivory/20 motion-safe:animate-pulse',
            (voice.phase === 'muted' || voice.phase === 'unsupported') && 'bg-ivory/10')}>
            {voice.phase === 'muted' ? <MicOff size={18} /> : <AudioLines size={18} />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 text-[14px] font-semibold">
              {{ idle: '…', listening: t(lang, 'callListening'), thinking: t(lang, 'callThinking'), speaking: t(lang, 'callSpeaking'),
                muted: t(lang, 'callMuted'), unsupported: voice.error ?? '' }[voice.phase]}
              <span className="text-[11.5px] font-normal text-sage/90">{voice.engine}</span>
            </div>
            {voice.interim && <div className="line-clamp-2 text-[13.5px] text-ivory" dir="auto"><span className="text-sage">You: </span>{voice.interim}</div>}
            {voice.reply && <div className="line-clamp-2 text-[13.5px] text-sage" dir="auto">{voice.reply}</div>}
            {useLive && <div className="mt-1"><LocationChip location={live.location} sharing={live.shareLocation} onToggle={live.toggleLocation} /></div>}
            {!voice.interim && !voice.reply && (
              <div className="truncate text-[13px] italic text-sage" dir="auto">{voice.noVoice ? t(lang, 'noVoice') : t(lang, 'callHint')}</div>
            )}
          </div>
          {useLive && voice.phase !== 'muted' && voice.phase !== 'unsupported' && (
            <span className="flex h-6 items-end gap-0.5" aria-hidden title="Microphone level">
              {[0.4, 0.7, 1, 0.7, 0.4].map((k, i) => (
                <span key={i} className="w-1 rounded-full bg-sage" style={{ height: `${Math.max(3, Math.min(24, voice.level * 160 * k))}px` }} />
              ))}
            </span>
          )}
          {voice.phase === 'speaking' && <Button size="sm" variant="secondary" onClick={voice.interrupt}>Stop talking</Button>}
          <button onClick={voice.toggleMute} aria-label={voice.phase === 'muted' ? t(lang, 'unmute') : t(lang, 'mute')} className="rounded-full p-2 hover:bg-ivory/15 cursor-pointer">
            {voice.phase === 'muted' ? <MicOff size={18} /> : <Mic size={18} />}
          </button>
          <button onClick={() => setHandsFree(false)} aria-label="Turn off voice conversation" className="rounded-full p-2 hover:bg-ivory/15 cursor-pointer"><X size={18} /></button>
        </div>
      )}
      <div className="mt-3 rounded-2xl border border-line bg-white p-2.5">
        {(photos.length > 0 || coords) && (
          <div className="mb-2 flex flex-wrap gap-2 px-1">
            {photos.map((p) => (
              <span key={p.id} className="relative">
                <img src={fileUrl(p.url)} alt="Attached" className="h-14 w-14 rounded-lg object-cover" />
                <button aria-label="Remove photo" onClick={() => setPhotos((s) => s.filter((x) => x.id !== p.id))} className="absolute -right-1.5 -top-1.5 rounded-full bg-charcoal p-0.5 text-white cursor-pointer"><X size={12} /></button>
              </span>
            ))}
            {coords && <Badge tone="progress"><LocateFixed size={13} /> Location attached <button aria-label="Remove location" onClick={() => setCoords(null)} className="cursor-pointer"><X size={12} /></button></Badge>}
          </div>
        )}
        {speech.listening && <p className="px-2 pb-1 text-[14px] italic text-forest">{speech.interim || t(lang, 'listening')}</p>}
        {speech.error && <p className="px-2 pb-1 text-[13px] text-danger">{speech.error}</p>}
        <div className="flex items-end gap-1.5">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} placeholder={t(lang, 'placeholder')} aria-label="Message"
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }}
            className="max-h-40 min-h-[48px] flex-1 resize-none rounded-lg px-2 py-2 text-[15.5px] focus:outline-none" dir="auto" />
          <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = '' }} />
          <button onClick={() => fileRef.current?.click()} aria-label={t(lang, 'attachPhoto')} title={t(lang, 'attachPhoto')} className="rounded-lg p-2.5 text-muted hover:bg-sand cursor-pointer"><Camera size={21} /></button>
          {citizen && <button onClick={locate} aria-label={t(lang, 'shareLocation')} title={t(lang, 'shareLocation')} className="rounded-lg p-2.5 text-muted hover:bg-sand cursor-pointer"><LocateFixed size={21} /></button>}
          <button onClick={() => { speech.stop(); setHandsFree((v) => !v) }} disabled={!voiceSupported() && !liveVoiceSupported()} aria-pressed={handsFree}
            aria-label="Voice conversation: talk and hear replies, interrupt any time"
            title={voiceSupported() ? 'Voice conversation — talk and hear replies; interrupt any time' : 'Voice conversation needs Chrome or Edge'}
            className={clsx('rounded-lg p-2.5 cursor-pointer disabled:opacity-40', handsFree ? 'bg-forest text-ivory' : 'text-forest hover:bg-sage/60')}>
            <AudioLines size={21} />
          </button>
          <button onClick={speech.listening ? speech.stop : speech.start} disabled={!speechSupported() || handsFree} aria-label={speech.listening ? 'Stop listening' : 'Dictate a message'}
            title={speechSupported() ? 'Dictate into the text box' : 'Voice input needs Chrome or Edge'}
            className={clsx('rounded-lg p-2.5 cursor-pointer disabled:opacity-40', speech.listening ? 'bg-terracotta text-white' : 'text-muted hover:bg-sand')}>
            {speech.listening ? <MicOff size={21} /> : <Mic size={21} />}
          </button>
          <Button onClick={submit} disabled={!text.trim()} loading={send.isPending} aria-label={t(lang, 'send')} className="!px-3.5"><Send size={18} /></Button>
        </div>
      </div>
      {languageInfo(lang).machineTranslated && <p className="mt-1.5 px-1 text-[12px] text-muted">{t(lang, 'machineNote')}</p>}
      {calling && (
        <VoiceCall convId={convId} lang={lang} onClose={() => setCalling(false)}
          onUpdate={(id) => { if (id !== convId) setConvId(id); qc.invalidateQueries({ queryKey: ['conversation'] }); qc.invalidateQueries({ queryKey: ['conversations'] }) }} />
      )}
      <p className="mt-1.5 px-1 text-[12px] text-muted">The assistant only creates records after you confirm. It can't approve work, release payments or change legal records.</p>
    </div>
  )
}
