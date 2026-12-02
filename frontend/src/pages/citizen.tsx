import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, CheckCircle2, ClipboardList, MessageCircle, Mic, Phone, Star } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AssistantChat } from '../components/Assistant'
import { CommunityIllustration } from '../components/Logo'
import { MapView } from '../components/MapView'
import { CategoryChips, EvidenceGallery, IncidentRow, MoreLink, Timeline } from '../components/shared'
import {
  Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Field, Input, Loading, PageHeader, PriorityBadge, Select,
  StatusBadge, Textarea, useToast,
} from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { CATEGORY_GROUPS, CATEGORY_LABEL, dateTime, label, timeAgo } from '../lib/format'
import { LANGUAGES, QUICK_LANGUAGES, t } from '../lib/i18n'
import type { IncidentBrief, IncidentDetail } from '../lib/types'

function useLang() {
  const { user } = useAuth()
  return user?.profile?.preferred_language ?? 'en'
}

export function CitizenHome() {
  const { user, refresh } = useAuth()
  const lang = useLang()
  const nav = useNavigate()
  const { data } = useQuery({ queryKey: ['incidents', 'mine'], queryFn: () => api.get<{ items: IncidentBrief[] }>('/api/incidents?mine=true&limit=5') })
  const setLang = async (l: string) => { await api.patch('/api/auth/me/profile', { preferred_language: l }); refresh() }
  const open = data?.items.filter((i) => !['closed', 'rejected', 'duplicate'].includes(i.status)) ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-terracotta-dark">{t(lang, 'hello')}, {user?.name.split(' ')[0]}</p>
          <h1 className="text-3xl font-semibold">{t(lang, 'homeLead')}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 rounded-lg bg-sand p-1" role="group" aria-label={t(lang, 'language')}>
            {LANGUAGES.filter((l) => QUICK_LANGUAGES.includes(l.code)).map((l) => (
              <button key={l.code} onClick={() => setLang(l.code)} aria-pressed={lang === l.code}
                className={`rounded-md px-3 py-1.5 text-sm font-semibold cursor-pointer ${lang === l.code ? 'bg-white text-forest shadow-sm' : 'text-muted'}`}>{l.label}</button>
            ))}
          </div>
          <Select aria-label={t(lang, 'language')} value={lang} onChange={(e) => setLang(e.target.value)} className="!w-auto !py-1.5 text-sm">
            {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}{l.code !== 'en' ? ` · ${l.name}` : ''}</option>)}
          </Select>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
        <Card className="overflow-hidden">
          <div className="grid items-center gap-4 p-6 2xl:grid-cols-[1fr_auto]">
            <div>
              <h2 className="text-2xl font-semibold">{t(lang, 'reportCta')}</h2>
              <p className="mt-1.5 text-muted">{t(lang, 'reportHint')}</p>
              <div className="mt-5 flex flex-wrap gap-2">
                <Button variant="accent" size="lg" onClick={() => nav('/citizen/assistant?call=1')}><Phone size={18} /> {t(lang, 'call')}</Button>
                <Button variant="secondary" size="lg" onClick={() => nav('/citizen/assistant')}><Mic size={18} /> {t(lang, 'speak')} / type</Button>
                <Button variant="secondary" size="lg" onClick={() => nav('/citizen/report')}><Camera size={18} /> Form with photo</Button>
              </div>
            </div>
            <CommunityIllustration className="hidden w-56 2xl:block" />
          </div>
        </Card>
        <Card className="p-6">
          <h2 className="text-xl font-semibold">{t(lang, 'askCta')}</h2>
          <p className="mt-1 text-muted">Rules, timelines and the status of your complaints — answered from official documents.</p>
          <div className="mt-4 space-y-2">
            {[t(lang, 's2'), t(lang, 's3')].map((s) => (
              <Link key={s} to="/citizen/assistant" className="flex items-center gap-2 rounded-lg border border-line bg-ivory px-3 py-2.5 text-[14.5px] hover:border-forest/50">
                <MessageCircle size={16} className="text-forest" /> {s}
              </Link>
            ))}
          </div>
        </Card>
      </div>

      <Card className="p-5">
        <h2 className="text-xl font-semibold">{t(lang, 'canReport')}</h2>
        <p className="mt-1 text-sm text-muted">{t(lang, 'canReportHint')}</p>
        <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {CATEGORY_GROUPS.map((g) => (
            <Link key={g.key} to="/citizen/assistant" className="rounded-lg border border-line bg-ivory px-3 py-2.5 hover:border-forest/50">
              <div className="font-semibold">{t(lang, g.key)}</div>
              <div className="mt-0.5 text-[12.5px] text-muted">{g.categories.map((c) => CATEGORY_LABEL[c]).join(' · ')}</div>
            </Link>
          ))}
        </div>
      </Card>

      <Card>
        <CardHeader title={t(lang, 'myReports')} icon={<ClipboardList size={20} />} action={<MoreLink to="/citizen/reports">All</MoreLink>} />
        <div className="space-y-3 p-4">
          {open.length === 0 && <EmptyState title={t(lang, 'noReports')} />}
          {open.map((i) => <IncidentRow key={i.id} i={i} to={`/citizen/incidents/${i.id}`} />)}
        </div>
      </Card>
    </div>
  )
}

export function CitizenAssistant() {
  return <AssistantChat heading={<h1 className="text-2xl font-semibold">SAMANVAYA assistant</h1>} />
}

export function CitizenReports() {
  const { data, isLoading } = useQuery({ queryKey: ['incidents', 'mine', 'all'], queryFn: () => api.get<{ items: IncidentBrief[] }>('/api/incidents?mine=true&limit=100') })
  const lang = useLang()
  return (
    <div>
      <PageHeader title={t(lang, 'myReports')} action={<Link to="/citizen/assistant"><Button variant="accent">{t(lang, 'reportCta')}</Button></Link>} />
      {isLoading ? <Loading /> : (
        <div className="space-y-3">
          {data?.items.length === 0 && <EmptyState title={t(lang, 'noReports')} />}
          {data?.items.map((i) => <IncidentRow key={i.id} i={i} to={`/citizen/incidents/${i.id}`} />)}
        </div>
      )}
    </div>
  )
}

const STEPS = ['reported', 'triaged', 'in_progress', 'resolved', 'closed']

export function CitizenIncident() {
  const { id } = useParams()
  const qc = useQueryClient()
  const toast = useToast()
  const lang = useLang()
  const { data: inc, isLoading, error } = useQuery({ queryKey: ['incident', id], queryFn: () => api.get<IncidentDetail>(`/api/incidents/${id}`) })
  const [rating, setRating] = useState(0)
  const [feedback, setFeedback] = useState('')
  const [msg, setMsg] = useState('')
  const rate = useMutation({
    mutationFn: (still: boolean) => api.post(`/api/incidents/${id}/feedback`, { rating: rating || 1, feedback, still_unresolved: still }),
    onSuccess: () => { toast('Thank you for your feedback'); qc.invalidateQueries({ queryKey: ['incident', id] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  const comment = useMutation({
    mutationFn: () => api.post(`/api/incidents/${id}/comments`, { body: msg, visibility: 'public' }),
    onSuccess: () => { setMsg(''); qc.invalidateQueries({ queryKey: ['incident', id] }) },
  })
  if (isLoading) return <Loading />
  if (error || !inc) return <ErrorNote error={error ?? 'Not found'} />
  const step = Math.max(0, STEPS.indexOf(inc.status))

  return (
    <div className="space-y-5">
      <PageHeader eyebrow={<span className="font-mono">{inc.ref}</span>} title={inc.title}
        subtitle={<span>{inc.location_text} · reported {timeAgo(inc.created_at)}</span>}
        action={<><StatusBadge status={inc.status} /><PriorityBadge priority={inc.priority} /></>} />
      <Card className="p-5">
        <ol className="grid grid-cols-5 gap-1" aria-label="Progress">
          {['Received', 'Sent to teams', 'Work under way', 'Resolved', 'Closed'].map((s, i) => (
            <li key={s} className="text-center">
              <div className={`mx-auto h-2 rounded-full ${i <= step ? 'bg-forest' : 'bg-sand'}`} />
              <div className={`mt-2 text-[12.5px] font-semibold ${i <= step ? 'text-forest' : 'text-muted'}`}>{s}</div>
            </li>
          ))}
        </ol>
      </Card>
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <div className="space-y-5">
          <Card>
            <CardHeader title="Teams working on this" subtitle="Each team handles its part; your report closes when all are done and verified." />
            <ul className="divide-y divide-line">
              {inc.work_orders.map((w) => (
                <li key={w.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5">
                  <div>
                    <div className="font-semibold" style={{ color: w.department.color }}>{w.department.name}</div>
                    <div className="text-sm text-muted">{w.title}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    {w.status === 'completed' && <CheckCircle2 className="text-ok" size={18} />}
                    <StatusBadge status={w.status} />
                  </div>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <CardHeader title="Updates" />
            <div className="p-5"><Timeline events={inc.timeline} /></div>
          </Card>
          {inc.evidence.length > 0 && (
            <Card><CardHeader title="Photos" /><div className="p-5"><EvidenceGallery items={inc.evidence} /></div></Card>
          )}
        </div>
        <div className="space-y-5">
          {inc.can_rate && (
            <Card className="border-forest/40 p-5">
              <h2 className="text-lg font-semibold">{t(lang, 'rate')}</h2>
              <div className="mt-3 flex gap-1" role="radiogroup" aria-label="Rating">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button key={n} role="radio" aria-checked={rating === n} aria-label={`${n} stars`} onClick={() => setRating(n)} className="cursor-pointer">
                    <Star size={30} className={n <= rating ? 'fill-terracotta text-terracotta' : 'text-sand-dark'} />
                  </button>
                ))}
              </div>
              <Textarea className="mt-3" placeholder="Anything we should know? (optional)" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
              <div className="mt-3 flex flex-wrap gap-2">
                <Button disabled={!rating} loading={rate.isPending} onClick={() => rate.mutate(false)}>Submit and close</Button>
                <Button variant="danger" onClick={() => rate.mutate(true)}>Problem not fixed</Button>
              </div>
            </Card>
          )}
          {inc.citizen_rating && (
            <Card className="p-5"><div className="font-semibold">Your rating: {inc.citizen_rating}/5</div><p className="text-sm text-muted">{inc.citizen_feedback}</p></Card>
          )}
          <Card className="p-5">
            <h2 className="font-semibold">What you reported</h2>
            <p className="mt-2 rounded-lg bg-ivory p-3 text-[14.5px] italic">“{inc.original_report}”</p>
            <div className="mt-3"><CategoryChips categories={inc.categories} /></div>
            {inc.lat && inc.lng && <div className="mt-3"><MapView height={200} center={[inc.lat, inc.lng]} zoom={16} incidents={[inc]} linkBase="/citizen/incidents" showAssets={false} /></div>}
          </Card>
          <Card className="p-5">
            <h2 className="font-semibold">Messages</h2>
            <div className="mt-2 space-y-2">
              {inc.comments.map((c) => (
                <div key={c.id} className="rounded-lg bg-ivory p-2.5 text-sm"><b>{c.author.name}</b>: {c.body}<div className="text-[12px] text-muted">{dateTime(c.created_at)}</div></div>
              ))}
            </div>
            <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (msg.trim()) comment.mutate() }}>
              <Input value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Add a message for the team" aria-label="Message" />
              <Button type="submit" loading={comment.isPending}>Send</Button>
            </form>
          </Card>
        </div>
      </div>
    </div>
  )
}

/** Manual report form (alternative to the assistant), with photo, map pin and duplicate check. */
export function CitizenReportForm() {
  const lang = useLang()
  const nav = useNavigate()
  const toast = useToast()
  const { user } = useAuth()
  const [cats, setCats] = useState<string[]>([])
  const [desc, setDesc] = useState('')
  const [loc, setLoc] = useState(user?.profile?.address ?? '')
  const [pin, setPin] = useState<[number, number] | null>(user?.profile?.lat ? [user.profile.lat, user.profile.lng!] : null)
  const [photo, setPhoto] = useState<File | null>(null)
  const [dups, setDups] = useState<{ ref: string; title: string; distance_m: number }[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const submit = async (e: FormEvent, duplicate_of?: string) => {
    e.preventDefault()
    setError(null)
    if (!cats.length) return setError('Choose at least one problem type.')
    setBusy(true)
    try {
      if (!duplicate_of && dups === null && pin) {
        const r = await api.post<{ possible_duplicates: { ref: string; title: string; distance_m: number }[] }>('/api/incidents/check-duplicates', { categories: cats, lat: pin[0], lng: pin[1] })
        if (r.possible_duplicates.length) { setDups(r.possible_duplicates); setBusy(false); return }
      }
      let photo_ids: number[] = []
      if (photo) {
        const fd = new FormData(); fd.append('file', photo)
        photo_ids = [(await api.upload<{ id: number }>('/api/assistant/uploads', fd)).id]
      }
      const title = cats.map((c) => label(CATEGORY_LABEL, c)).join(', ')
      const r = await api.post<{ merged: boolean; incident: IncidentBrief }>('/api/incidents', {
        title, description: desc, categories: cats, priority: 'medium', location_text: loc, lat: pin?.[0], lng: pin?.[1], photo_ids, duplicate_of,
      })
      toast(r.merged ? `Added to ${r.incident.ref}` : `Report ${r.incident.ref} submitted`)
      nav(`/citizen/incidents/${r.incident.id}`)
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Report a problem" subtitle="Prefer talking? The assistant can fill this in for you from a voice message." />
      <form onSubmit={submit} className="space-y-5">
        <Card className="space-y-5 p-5">
          <ErrorNote error={error} />
          <fieldset>
            <legend className="text-sm font-semibold">What kind of problem? (choose all that apply)</legend>
            <div className="mt-2 space-y-3">
              {CATEGORY_GROUPS.map((g) => (
                <div key={g.key}>
                  <div className="mb-1.5 text-[12.5px] font-semibold text-muted">{t(lang, g.key)}</div>
                  <div className="flex flex-wrap gap-2">
                    {g.categories.map((k) => (
                      <button type="button" key={k} aria-pressed={cats.includes(k)} onClick={() => setCats((s) => s.includes(k) ? s.filter((x) => x !== k) : [...s, k])}
                        className={`rounded-full border px-3 py-1.5 text-sm font-semibold cursor-pointer ${cats.includes(k) ? 'border-forest bg-sage text-forest-dark' : 'border-line bg-white text-charcoal'}`}>{CATEGORY_LABEL[k]}</button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </fieldset>
          <Field label="Describe the problem" htmlFor="d"><Textarea id="d" value={desc} onChange={(e) => setDesc(e.target.value)} required minLength={8} placeholder="e.g. Water is standing knee-deep and the drain is blocked with plastic." /></Field>
          <Field label="Location / landmark" htmlFor="l"><Input id="l" value={loc} onChange={(e) => setLoc(e.target.value)} /></Field>
          <div>
            <MapView height={260} center={pin ?? undefined} zoom={16} picked={pin} onPick={(a, b) => { setPin([a, b]); setDups(null) }} showAssets={false} />
            <p className="mt-1 text-[13px] text-muted">Tap the map to place the pin exactly.</p>
          </div>
          <Field label="Photo (optional)" htmlFor="ph" hint="JPEG, PNG or WebP up to 8 MB">
            <Input id="ph" type="file" accept="image/jpeg,image/png,image/webp" capture="environment" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
          </Field>
        </Card>
        {dups && dups.length > 0 && (
          <Card className="border-warn/50 bg-[#fbf3e3] p-5">
            <h2 className="font-semibold">A similar report is already open nearby</h2>
            {dups.map((d) => (
              <div key={d.ref} className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
                <span><b>{d.ref}</b> {d.title} · {d.distance_m} m</span>
                <Button size="sm" variant="secondary" type="button" onClick={(e) => submit(e, d.ref)}>Same problem — add me</Button>
              </div>
            ))}
            <Button className="mt-3" type="submit" variant="accent" loading={busy}>No, submit as a new report</Button>
          </Card>
        )}
        {!dups?.length && <Button type="submit" variant="accent" size="lg" loading={busy}>Submit report</Button>}
      </form>
    </div>
  )
}

interface Service { key: string; name: string; description: string; sla_days: number; fields: { key: string; label: string; required: boolean }[] }
interface SR { id: number; ref: string; service_type: string; status: string; staff_note: string; created_at: string; details: Record<string, string> }

export function CitizenServices() {
  const qc = useQueryClient()
  const toast = useToast()
  const services = useQuery({ queryKey: ['services'], queryFn: () => api.get<Service[]>('/api/services') })
  const mine = useQuery({ queryKey: ['service-requests'], queryFn: () => api.get<SR[]>('/api/service-requests') })
  const [sel, setSel] = useState('')
  const [vals, setVals] = useState<Record<string, string>>({})
  const create = useMutation({
    mutationFn: () => api.post('/api/service-requests', { service_key: sel, details: vals }),
    onSuccess: () => { toast('Request submitted'); setSel(''); setVals({}); qc.invalidateQueries({ queryKey: ['service-requests'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  const svc = services.data?.find((s) => s.key === sel)
  return (
    <div className="space-y-6">
      <PageHeader title="Municipal services" subtitle="Apply for services and track their status." />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <Field label="Choose a service" htmlFor="svc">
            <Select id="svc" value={sel} onChange={(e) => { setSel(e.target.value); setVals({}) }}>
              <option value="">Select…</option>
              {services.data?.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
            </Select>
          </Field>
          {svc && (
            <form className="mt-4 space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
              <p className="text-sm text-muted">{svc.description} Expected within {svc.sla_days} days.</p>
              {svc.fields.map((f) => (
                <Field key={f.key} label={f.label + (f.required ? '' : ' (optional)')} htmlFor={f.key}>
                  <Input id={f.key} required={f.required} value={vals[f.key] ?? ''} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
                </Field>
              ))}
              <Button type="submit" loading={create.isPending}>Submit request</Button>
            </form>
          )}
        </Card>
        <Card>
          <CardHeader title="My requests" />
          <ul className="divide-y divide-line">
            {mine.data?.length === 0 && <EmptyState title="No service requests yet" />}
            {mine.data?.map((r) => (
              <li key={r.id} className="px-5 py-3.5">
                <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-[13px] text-muted">{r.ref}</span><StatusBadge status={r.status} /></div>
                <div className="font-semibold">{r.service_type}</div>
                <div className="text-[13px] text-muted">{timeAgo(r.created_at)}{r.staff_note && ` · ${r.staff_note}`}</div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <Badge>Service requests are reviewed by the responsible department.</Badge>
    </div>
  )
}
