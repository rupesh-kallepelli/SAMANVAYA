import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, BookOpen, FileUp, Search, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AssistantChat } from '../components/Assistant'
import {
  Badge, Button, Card, CardHeader, DemoTag, EmptyState, Field, Input, Loading, Modal, PageHeader, Select, useToast,
} from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { timeAgo } from '../lib/format'
import type { Notification } from '../lib/types'

export function Notifications() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const { user } = useAuth()
  const { data, isLoading } = useQuery({ queryKey: ['notifications', 'all'], queryFn: () => api.get<{ unread: number; items: Notification[] }>('/api/notifications') })
  const read = useMutation({ mutationFn: (id: number) => api.post(`/api/notifications/${id}/read`), onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  const readAll = useMutation({ mutationFn: () => api.post('/api/notifications/read-all'), onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  const open = (n: Notification) => {
    if (!n.is_read) read.mutate(n.id)
    if (!n.link) return
    let link = n.link
    if (user?.role === 'field_employee') link = link.replace('/dept/work-orders/', '/field/tasks/')
    if (user?.role === 'contractor') link = link.replace('/dept/work-orders/', '/contractor/work-orders/')
    if (user?.role !== 'citizen') link = link.replace('/citizen/incidents/', '/incidents/')
    nav(link)
  }
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Notifications" subtitle={data ? `${data.unread} unread` : undefined}
        action={data?.unread ? <Button variant="secondary" size="sm" onClick={() => readAll.mutate()}>Mark all read</Button> : undefined} />
      {isLoading && <Loading />}
      <Card>
        <ul className="divide-y divide-line">
          {data?.items.length === 0 && <EmptyState icon={<Bell size={36} />} title="No notifications yet" />}
          {data?.items.map((n) => (
            <li key={n.id}>
              <button onClick={() => open(n)} className={`flex w-full items-start gap-3 px-5 py-4 text-left hover:bg-ivory cursor-pointer ${n.is_read ? '' : 'bg-sage/25'}`}>
                <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${n.is_read ? 'bg-transparent' : 'bg-terracotta'}`} aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{n.title}</span>
                  {n.body && <span className="mt-0.5 block text-[14.5px] text-muted">{n.body}</span>}
                  <span className="mt-1 block text-[12.5px] text-muted">{timeAgo(n.created_at)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

export function StaffAssistant() {
  const { user } = useAuth()
  return <AssistantChat heading={<div><h1 className="text-2xl font-semibold">Operations assistant</h1><p className="text-sm text-muted">Acting with your permissions as {user?.role_name}. Actions are prepared for you to confirm.</p></div>} />
}

interface Doc { id: number; title: string; category: string; source: string; is_official: boolean; is_demo_data: boolean; visibility: string; department: string | null; chunks: number; characters: number; created_at: string; content?: string }
interface Hit { document_id: number; title: string; heading: string; text: string; is_official: boolean; visibility: string; score: number }

export function Knowledge() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const docId = params.get('doc')
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Hit[] | null>(null)
  const [upOpen, setUpOpen] = useState(false)
  const [up, setUp] = useState({ title: '', category: 'sop', visibility: 'staff', is_official: 'true', source: '' })
  const [file, setFile] = useState<File | null>(null)
  const docs = useQuery({ queryKey: ['knowledge'], queryFn: () => api.get<Doc[]>('/api/knowledge') })
  const doc = useQuery({ queryKey: ['knowledge', docId], queryFn: () => api.get<Doc>(`/api/knowledge/${docId}`), enabled: !!docId })
  const search = useMutation({ mutationFn: () => api.post<{ results: Hit[] }>('/api/knowledge/search', { query: q }), onSuccess: (r) => setHits(r.results) })
  const upload = useMutation({
    mutationFn: () => { const fd = new FormData(); fd.append('file', file!); Object.entries(up).forEach(([k, v]) => fd.append(k, v)); return api.upload<Doc>('/api/knowledge/upload', fd) },
    onSuccess: (d) => { toast(`Indexed “${d.title}” into ${d.chunks} passages`); setUpOpen(false); qc.invalidateQueries({ queryKey: ['knowledge'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  const del = useMutation({ mutationFn: (id: number) => api.del(`/api/knowledge/${id}`), onSuccess: () => { setParams({}); qc.invalidateQueries({ queryKey: ['knowledge'] }) } })
  useEffect(() => { if (docId) window.scrollTo({ top: 0 }) }, [docId])

  return (
    <div className="space-y-5">
      <PageHeader title="Municipal knowledge" subtitle="The documents the assistant answers from. Answers always cite these; anything else is labelled as guidance, not policy."
        action={can('knowledge.upload') ? <Button onClick={() => setUpOpen(true)}><FileUp size={17} /> Upload document</Button> : undefined} />
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 1) search.mutate() }}>
        <div className="relative flex-1"><Search size={16} className="absolute left-3 top-3.5 text-muted" /><Input aria-label="Search documents" className="pl-9" placeholder="Search, e.g. “safety near standing water”" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <Button type="submit" loading={search.isPending}>Search</Button>
      </form>
      {hits && (
        <Card>
          <CardHeader title={`${hits.length} passage(s) found`} subtitle="Ranked by relevance (BM25). Only documents you are allowed to read are searched." />
          <ul className="divide-y divide-line">
            {hits.map((h, i) => (
              <li key={i} className="px-5 py-4">
                <button onClick={() => setParams({ doc: String(h.document_id) })} className="font-semibold text-forest underline cursor-pointer">{h.title}{h.heading && ` › ${h.heading}`}</button>
                <p className="mt-1 line-clamp-3 text-[14.5px] text-muted">{h.text}</p>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
        <Card>
          <CardHeader title="Documents" icon={<BookOpen size={20} />} />
          <ul className="divide-y divide-line">
            {docs.data?.map((d) => (
              <li key={d.id}>
                <button onClick={() => setParams({ doc: String(d.id) })} className={`w-full px-5 py-3 text-left hover:bg-ivory cursor-pointer ${String(d.id) === docId ? 'bg-sage/30' : ''}`}>
                  <div className="font-semibold">{d.title}</div>
                  <div className="mt-1 flex flex-wrap gap-1.5 text-[12px]">
                    <Badge tone={d.is_official ? 'ok' : 'neutral'} className="!text-[11px]">{d.is_official ? 'Official' : 'Guidance'}</Badge>
                    <Badge className="!text-[11px]">{d.visibility}</Badge><Badge className="!text-[11px]">{d.category}</Badge>
                    {d.is_demo_data && <DemoTag>Fictional</DemoTag>}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          {!docId && <EmptyState icon={<BookOpen size={36} />} title="Choose a document" body="Or search above to find the passage the assistant would use." />}
          {doc.data && (
            <div className="p-5">
              <div className="flex items-start justify-between gap-2">
                <div><h2 className="text-xl font-semibold">{doc.data.title}</h2><p className="text-sm text-muted">{doc.data.source} · {doc.data.chunks} indexed passages</p></div>
                {can('knowledge.upload') && <Button size="sm" variant="danger" onClick={() => confirm('Delete this document from the knowledge base?') && del.mutate(doc.data!.id)}><Trash2 size={15} /></Button>}
              </div>
              <div className="mt-4 whitespace-pre-wrap text-[15px] leading-relaxed">{doc.data.content}</div>
            </div>
          )}
        </Card>
      </div>
      <Modal open={upOpen} onClose={() => setUpOpen(false)} title="Upload to the knowledge base"
        footer={<Button onClick={() => upload.mutate()} loading={upload.isPending} disabled={!file || up.title.length < 3}>Upload and index</Button>}>
        <Field label="File (.pdf, .md, .txt — max 10 MB)" htmlFor="kf"><Input id="kf" type="file" accept=".pdf,.md,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
        <Field label="Title" htmlFor="kt"><Input id="kt" value={up.title} onChange={(e) => setUp({ ...up, title: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Category" htmlFor="kc"><Select id="kc" value={up.category} onChange={(e) => setUp({ ...up, category: e.target.value })}>
            {['service_rules', 'sop', 'responsibilities', 'escalation', 'contractor', 'public_notice', 'maintenance_records', 'general'].map((c) => <option key={c}>{c}</option>)}
          </Select></Field>
          <Field label="Who can read it" htmlFor="kv"><Select id="kv" value={up.visibility} onChange={(e) => setUp({ ...up, visibility: e.target.value })}>
            <option value="public">Public (citizens too)</option><option value="staff">All staff</option><option value="department">My department only</option>
          </Select></Field>
        </div>
        <Field label="Status" htmlFor="ko"><Select id="ko" value={up.is_official} onChange={(e) => setUp({ ...up, is_official: e.target.value })}>
          <option value="true">Official document</option><option value="false">Guidance / reference (not official policy)</option>
        </Select></Field>
        <Field label="Source / reference" htmlFor="ks"><Input id="ks" value={up.source} onChange={(e) => setUp({ ...up, source: e.target.value })} placeholder="e.g. Commissioner's Order 2026/12" /></Field>
      </Modal>
    </div>
  )
}

export function NotFound() {
  return <EmptyState title="Page not found" action={<Link to="/" className="font-semibold text-forest underline">Go home</Link>} />
}
