import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, AlertTriangle, CheckCircle2, ClipboardList, Filter, GitBranch, Radio, RefreshCw, Siren, Sparkles, Timer, Wrench,
} from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MapLegend, MapView } from '../components/MapView'
import { CategoryChips, EvidenceGallery, IncidentRow, Timeline, WorkOrderRow } from '../components/shared'
import {
  Badge, Button, Card, CardHeader, DemoTag, EmptyState, ErrorNote, Field, Input, Loading, Modal, PageHeader, PriorityBadge,
  Select, SimulatedTag, Stat, StatusBadge, Textarea, useToast,
} from '../components/ui'
import { api, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { CATEGORY_LABEL, dateTime, label, timeAgo } from '../lib/format'
import type { Asset, Department, IncidentBrief, IncidentDetail, TimelineEvent, WorkOrderBrief } from '../lib/types'

interface Overview {
  data_note: string
  generated_at: string
  kpis: Record<string, number | null>
  workload: { department: { id: number; code: string; name: string; color: string }; open: number; in_progress: number; unassigned: number; blocked: number; pending_verification: number; completed: number; overdue: number }[]
  by_category: { category: string; count: number }[]
  critical: IncidentBrief[]
  escalations: WorkOrderBrief[]
  dependencies: WorkOrderBrief[]
  alerts: { id: number; kind: string; value: number; unit: string; severity: string; message: string; asset: string | null; is_simulated: boolean; created_at: string; incident_id: number | null }[]
}

interface Filters { department_id: string; category: string; priority: string; status: string; ward: string; date_from: string }
const WARDS = ['Ward 12 – Gulmohar Colony', 'Ward 7 – Lakshmi Nagar', 'Ward 3 – Old Market', 'Ward 15 – Riverside Layout', 'Ward 9 – Station Road', 'Ward 18 – Hilltop Extension']

function FilterBar({ f, setF, depts }: { f: Filters; setF: (f: Filters) => void; depts: Department[] }) {
  const set = (k: keyof Filters) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-white p-3">
      <Filter size={16} className="text-muted" aria-hidden />
      <Select aria-label="Department" value={f.department_id} onChange={set('department_id')} className="!w-auto !py-1.5 text-sm">
        <option value="">All departments</option>{depts.filter((d) => !d.is_external).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
      </Select>
      <Select aria-label="Category" value={f.category} onChange={set('category')} className="!w-auto !py-1.5 text-sm">
        <option value="">All categories</option>{Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </Select>
      <Select aria-label="Priority" value={f.priority} onChange={set('priority')} className="!w-auto !py-1.5 text-sm">
        <option value="">Any priority</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
      </Select>
      <Select aria-label="Status" value={f.status} onChange={set('status')} className="!w-auto !py-1.5 text-sm">
        <option value="">Any status</option><option value="reported,triaged,in_progress">Open</option><option value="in_progress">In progress</option><option value="resolved,closed">Resolved / closed</option>
      </Select>
      <Select aria-label="Location" value={f.ward} onChange={set('ward')} className="!w-auto !py-1.5 text-sm">
        <option value="">All wards</option>{WARDS.map((w) => <option key={w} value={w}>{w}</option>)}
      </Select>
      <label className="flex items-center gap-1.5 text-sm text-muted">From <Input type="date" aria-label="From date" value={f.date_from} onChange={set('date_from')} className="!w-auto !py-1.5 text-sm" /></label>
      {Object.values(f).some(Boolean) && <Button size="sm" variant="ghost" onClick={() => setF({ department_id: '', category: '', priority: '', status: '', ward: '', date_from: '' })}>Clear</Button>}
    </div>
  )
}

export function CommandCentre() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const [f, setF] = useState<Filters>({ department_id: '', category: '', priority: '', status: '', ward: '', date_from: '' })
  const params = qs({ ...f, date_from: f.date_from ? f.date_from + 'T00:00:00' : '' })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get<Department[]>('/api/departments') })
  const ov = useQuery({ queryKey: ['command', params], queryFn: () => api.get<Overview>(`/api/command/overview${params}`), refetchInterval: 30000 })
  const map = useQuery({ queryKey: ['map'], queryFn: () => api.get<{ incidents: IncidentBrief[]; assets: Asset[]; work_orders: WorkOrderBrief[] }>('/api/map') })
  const activity = useQuery({ queryKey: ['activity'], queryFn: () => api.get<TimelineEvent[]>('/api/command/activity?limit=25'), refetchInterval: 30000 })
  const summary = useMutation({ mutationFn: () => api.post<{ summary: string; provider_label: string; live_ai: boolean; note: string; generated_at: string; disclaimer: string }>('/api/command/summary') })
  const [simOpen, setSimOpen] = useState(false)
  const [sim, setSim] = useState({ asset_code: 'SEN-WL-1201', value: 38 })
  const simulate = useMutation({
    mutationFn: () => api.post<{ severity: string; created_incident: string | null }>('/api/simulation/sensor-event', { ...sim, kind: 'water_level', unit: 'cm' }),
    onSuccess: (r) => { toast(`Simulated reading: ${r.severity}${r.created_incident ? ` — opened ${r.created_incident}` : ''}`); setSimOpen(false); qc.invalidateQueries() },
    onError: (e: Error) => toast(e.message, 'error'),
  })

  const k = ov.data?.kpis
  const filteredIncidents = map.data?.incidents.filter((i) =>
    (!f.category || i.category === f.category) && (!f.priority || i.priority === f.priority) && (!f.ward || i.ward === f.ward) &&
    (!f.department_id || i.departments.some((d) => String(d.id) === f.department_id))) ?? []

  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Navapur civic operations" title="City command centre"
        subtitle={ov.data ? <>Live from the database · updated {timeAgo(ov.data.generated_at)}. {ov.data.data_note}</> : undefined}
        action={<>
          {can('simulation.run') && <Button variant="secondary" onClick={() => setSimOpen(true)}><Radio size={17} /> Simulate sensor</Button>}
          <Button onClick={() => summary.mutate()} loading={summary.isPending}><Sparkles size={17} /> Situation summary</Button>
        </>} />
      <FilterBar f={f} setF={setF} depts={depts.data ?? []} />

      {summary.data && (
        <Card className="border-forest/40">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-sage/50 px-5 py-3">
            <div className="flex items-center gap-2 font-semibold text-forest-dark"><Sparkles size={17} /> Situation summary</div>
            <span className={`text-[12.5px] font-semibold ${summary.data.live_ai ? 'text-forest' : 'text-[#8a5a12]'}`}>{summary.data.live_ai ? summary.data.provider_label : 'Demo mode — deterministic summary of live figures'}</span>
          </div>
          <div className="space-y-2 p-5">
            <p className="text-[15.5px] leading-relaxed">{summary.data.summary}</p>
            <p className="text-[12.5px] text-muted">{summary.data.disclaimer} {summary.data.note}</p>
          </div>
        </Card>
      )}
      <ErrorNote error={ov.error} />

      {k && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Stat label="Active incidents" value={k.active_incidents ?? 0} icon={<Siren size={16} />} />
          <Stat label="Critical / high" value={`${k.critical_incidents} / ${k.high_incidents}`} tone={k.critical_incidents ? 'danger' : 'warn'} icon={<AlertTriangle size={16} />} />
          <Stat label="Pending work orders" value={k.pending_work_orders ?? 0} hint={`${k.unassigned_work_orders} unassigned`} icon={<ClipboardList size={16} />} />
          <Stat label="Escalations" value={k.escalations ?? 0} tone={k.escalations ? 'danger' : undefined} hint="blocked or overdue" icon={<Timer size={16} />} />
          <Stat label="Work orders completed" value={k.completed_work_orders ?? 0} tone="ok" hint={k.completion_rate_pct !== null ? `${k.completion_rate_pct}% of all` : undefined} icon={<CheckCircle2 size={16} />} />
          <Stat label="Incidents resolved" value={`${k.resolved_incidents}/${k.total_incidents}`} icon={<Activity size={16} />} />
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <Card>
          <CardHeader title="Infrastructure map" subtitle="Incidents, open work (rings) and municipal assets" action={<Link to="/map" className="text-sm font-semibold text-forest">Full map</Link>} />
          <div className="space-y-3 p-4">
            <MapView height={430} incidents={filteredIncidents} assets={map.data?.assets ?? []} workOrders={map.data?.work_orders ?? []} />
            <MapLegend />
          </div>
        </Card>
        <div className="space-y-5">
          <Card>
            <CardHeader title="Operational alerts" icon={<Radio size={20} />} subtitle="Sensor feed is simulated in this demo" />
            <ul className="max-h-60 divide-y divide-line overflow-y-auto">
              {ov.data?.alerts.length === 0 && <EmptyState title="No alerts in the last 24 h" />}
              {ov.data?.alerts.map((a) => (
                <li key={a.id} className="px-5 py-3 text-sm">
                  <div className="flex items-center gap-2">{a.is_simulated && <SimulatedTag />}<Badge tone={a.severity === 'critical' ? 'danger' : 'warn'}>{a.severity}</Badge><span className="text-muted">{timeAgo(a.created_at)}</span></div>
                  <p className="mt-1">{a.message.replace('[SIMULATED] ', '')}</p>
                  {a.incident_id && <Link to={`/incidents/${a.incident_id}`} className="text-[13px] font-semibold text-forest underline">Linked incident</Link>}
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <CardHeader title="Needs attention" icon={<AlertTriangle size={20} />} />
            <div className="max-h-72 space-y-2 overflow-y-auto p-3">
              {ov.data?.critical.map((i) => <IncidentRow key={i.id} i={i} to={`/incidents/${i.id}`} />)}
            </div>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader title="Department workload" icon={<Wrench size={20} />} subtitle="Open work orders by state" />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="bg-ivory text-[12.5px] uppercase text-muted">
              <tr><th className="px-5 py-2.5">Department</th><th className="px-3">Open</th><th className="px-3">Unassigned</th><th className="px-3">In progress</th><th className="px-3">To verify</th><th className="px-3">Blocked</th><th className="px-3">Overdue</th><th className="px-3">Completed</th><th className="w-1/4 px-5">Load</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {ov.data?.workload.map((w) => {
                const max = Math.max(1, ...ov.data!.workload.map((x) => x.open))
                return (
                  <tr key={w.department.id}>
                    <td className="px-5 py-3 font-semibold" style={{ color: w.department.color }}>{w.department.name}</td>
                    <td className="px-3 tabular-nums">{w.open}</td><td className="px-3 tabular-nums">{w.unassigned}</td><td className="px-3 tabular-nums">{w.in_progress}</td>
                    <td className="px-3 tabular-nums">{w.pending_verification}</td>
                    <td className={`px-3 tabular-nums ${w.blocked ? 'font-bold text-danger' : ''}`}>{w.blocked}</td>
                    <td className={`px-3 tabular-nums ${w.overdue ? 'font-bold text-danger' : ''}`}>{w.overdue}</td>
                    <td className="px-3 tabular-nums text-ok">{w.completed}</td>
                    <td className="px-5"><div className="h-2 rounded-full bg-sand"><div className="h-2 rounded-full" style={{ width: `${(w.open / max) * 100}%`, background: w.department.color }} /></div></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Escalations" icon={<Timer size={20} />} />
          <div className="max-h-96 space-y-2 overflow-y-auto p-3">
            {ov.data?.escalations.length === 0 && <EmptyState title="None" />}
            {ov.data?.escalations.map((w) => <WorkOrderRow key={w.id} w={w} to={`/incidents/${w.incident_id}`} />)}
          </div>
        </Card>
        <Card>
          <CardHeader title="Cross-department dependencies" icon={<GitBranch size={20} />} />
          <div className="max-h-96 space-y-2 overflow-y-auto p-3">
            {ov.data?.dependencies.length === 0 && <EmptyState title="None active" />}
            {ov.data?.dependencies.map((w) => (
              <Link key={w.id} to={`/incidents/${w.incident_id}`} className="block rounded-lg border border-line p-3 text-sm hover:bg-ivory">
                <div><b>{w.ref}</b> <span style={{ color: w.department.color }}>{w.department.code}</span> → follows <b>{w.depends_on?.ref}</b> ({w.depends_on?.department})</div>
                <div className="text-muted">{w.dependency_note}</div>
                <div className="mt-1 flex gap-2"><StatusBadge status={w.status} /><span className="text-muted">upstream: {w.depends_on?.status.replace('_', ' ')}</span></div>
              </Link>
            ))}
          </div>
        </Card>
        <Card>
          <CardHeader title="Recent activity" icon={<Activity size={20} />} action={<button onClick={() => activity.refetch()} aria-label="Refresh" className="cursor-pointer text-muted"><RefreshCw size={16} /></button>} />
          <div className="max-h-96 overflow-y-auto p-4">
            <ul className="space-y-3">
              {activity.data?.map((e) => (
                <li key={e.id} className="text-sm">
                  <p>{e.incident_ref && <Link to={`/incidents/${e.incident_id}`} className="mr-1 font-mono text-[12.5px] font-semibold text-forest">{e.incident_ref}</Link>}{e.message}</p>
                  <p className="text-[12px] text-muted">{timeAgo(e.created_at)}{e.actor ? ` · ${e.actor.name}` : ''}</p>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>

      {ov.data && ov.data.by_category.length > 0 && (
        <Card className="p-5">
          <h2 className="font-semibold">Open incidents by category</h2>
          <div className="mt-3 space-y-2">
            {ov.data.by_category.map((c) => (
              <div key={c.category} className="flex items-center gap-3 text-sm">
                <span className="w-32 shrink-0">{label(CATEGORY_LABEL, c.category)}</span>
                <div className="h-2.5 flex-1 rounded-full bg-sand"><div className="h-2.5 rounded-full bg-terracotta" style={{ width: `${(c.count / ov.data!.by_category[0].count) * 100}%` }} /></div>
                <span className="w-6 text-right tabular-nums">{c.count}</span>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Modal open={simOpen} onClose={() => setSimOpen(false)} title="Simulate a sensor reading"
        footer={<Button onClick={() => simulate.mutate()} loading={simulate.isPending}><Radio size={16} /> Send simulated reading</Button>}>
        <p className="text-sm text-muted">This injects a <b>SIMULATED</b> water-level reading. Above the threshold it opens a sensor-sourced incident for human triage, or links to an existing nearby one.</p>
        <Field label="Sensor" htmlFor="sens"><Select id="sens" value={sim.asset_code} onChange={(e) => setSim({ ...sim, asset_code: e.target.value })}>
          <option value="SEN-WL-1201">SEN-WL-1201 · Gulmohar 3rd Cross (threshold 30 cm)</option>
          <option value="SEN-WL-0301">SEN-WL-0301 · Old Market underpass (threshold 25 cm)</option>
        </Select></Field>
        <Field label={`Water level: ${sim.value} cm`} htmlFor="lvl"><input id="lvl" type="range" min={0} max={80} value={sim.value} onChange={(e) => setSim({ ...sim, value: Number(e.target.value) })} className="w-full accent-[#315C49]" /></Field>
      </Modal>
    </div>
  )
}

/* =========================================================== Incidents list */
export function IncidentList() {
  const [f, setF] = useState<Filters>({ department_id: '', category: '', priority: '', status: '', ward: '', date_from: '' })
  const [q, setQ] = useState('')
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get<Department[]>('/api/departments') })
  const { data, isLoading } = useQuery({
    queryKey: ['incidents', f, q],
    queryFn: () => api.get<{ total: number; items: IncidentBrief[] }>(`/api/incidents${qs({ ...f, q, date_from: f.date_from ? f.date_from + 'T00:00:00' : '', limit: 200 })}`),
  })
  return (
    <div className="space-y-4">
      <PageHeader title="Incidents" subtitle={data ? `${data.total} incidents you are allowed to see` : undefined}
        action={<Input aria-label="Search incidents" placeholder="Search ref, title, place" value={q} onChange={(e) => setQ(e.target.value)} className="!w-64" />} />
      <FilterBar f={f} setF={setF} depts={depts.data ?? []} />
      {isLoading ? <Loading /> : (
        <div className="grid gap-3 lg:grid-cols-2">
          {data?.items.map((i) => <IncidentRow key={i.id} i={i} to={`/incidents/${i.id}`} />)}
          {data?.items.length === 0 && <EmptyState title="No incidents match these filters" />}
        </div>
      )}
    </div>
  )
}

/* =========================================================== Incident detail (staff) */
export function IncidentView() {
  const { id } = useParams()
  const { can, user } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const { data: inc, isLoading, error } = useQuery({ queryKey: ['incident', id], queryFn: () => api.get<IncidentDetail>(`/api/incidents/${id}`) })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get<Department[]>('/api/departments') })
  const [modal, setModal] = useState<null | 'wo' | 'status' | 'notify' | 'merge'>(null)
  const [form, setForm] = useState({ department_id: '', title: '', category: 'other', priority: 'medium', status: '', reason: '', message: '', dup: '' })
  const [comment, setComment] = useState('')
  const [vis, setVis] = useState<'internal' | 'public'>('internal')
  const ok = (m: string) => () => { toast(m); setModal(null); qc.invalidateQueries() }
  const fail = (e: Error) => toast(e.message, 'error')
  const addWo = useMutation({ mutationFn: () => api.post(`/api/incidents/${id}/work-orders`, { department_id: Number(form.department_id), title: form.title, category: form.category, priority: form.priority }), onSuccess: ok('Work order created'), onError: fail })
  const update = useMutation({ mutationFn: () => api.patch(`/api/incidents/${id}`, { status: form.status || null, priority: form.priority, reason: form.reason }), onSuccess: ok('Incident updated'), onError: fail })
  const notify = useMutation({ mutationFn: () => api.post(`/api/incidents/${id}/comments`, { body: form.message, visibility: 'public' }), onSuccess: ok('Citizen notified'), onError: fail })
  const merge = useMutation({ mutationFn: () => api.post(`/api/incidents/${id}/merge`, { duplicate_of: form.dup.trim().toUpperCase() }), onSuccess: ok('Merged'), onError: fail })
  const addComment = useMutation({ mutationFn: () => api.post(`/api/incidents/${id}/comments`, { body: comment, visibility: vis }), onSuccess: () => { setComment(''); qc.invalidateQueries({ queryKey: ['incident', id] }) }, onError: fail })

  if (isLoading) return <Loading />
  if (error || !inc) return <ErrorNote error={error ?? 'Not found'} />
  const extraction = inc.ai_extraction as { issues?: { category: string; description: string; confidence: number }[]; priority_reason?: string; safety_hazards?: string[]; location_source?: string } | undefined
  const woBase = user?.role === 'contractor' ? '/contractor/work-orders' : user?.role === 'field_employee' ? '/field/tasks' : '/dept/work-orders'

  return (
    <div className="space-y-5">
      <PageHeader eyebrow={<span className="font-mono">{inc.ref}</span>} title={inc.title}
        subtitle={<>{inc.location_text} · {inc.ward} · reported {dateTime(inc.created_at)} via {inc.source.replace('_', ' ')}{inc.is_demo_data && <> · <DemoTag /></>}</>}
        action={<>
          <StatusBadge status={inc.status} /><PriorityBadge priority={inc.priority} />
          {can('incident.update') && <Button size="sm" variant="secondary" onClick={() => { setForm({ ...form, status: '', priority: inc.priority }); setModal('status') }}>Update</Button>}
          {can('work_order.create') && <Button size="sm" variant="secondary" onClick={() => setModal('wo')}>Add work order</Button>}
          {can('incident.update') && inc.reporter && <Button size="sm" variant="secondary" onClick={() => setModal('notify')}>Message citizen</Button>}
          {can('incident.merge') && <Button size="sm" variant="ghost" onClick={() => setModal('merge')}>Mark duplicate</Button>}
        </>} />

      <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-5">
          <Card>
            <CardHeader title="Linked work orders" subtitle={`${inc.work_orders.filter((w) => w.status === 'completed').length} of ${inc.work_orders.length} complete · the incident resolves when all are verified`} />
            <div className="grid gap-3 p-4 md:grid-cols-2">
              {inc.work_orders.map((w) => <WorkOrderRow key={w.id} w={w} to={`${woBase}/${w.id}`} />)}
              {inc.work_orders.length === 0 && <EmptyState title="No work orders yet" />}
            </div>
          </Card>
          <Card><CardHeader title="Lifecycle timeline" subtitle="Every change across citizens, departments, workers and supervisors" /><div className="p-5"><Timeline events={inc.timeline} /></div></Card>
          {inc.evidence.length > 0 && <Card><CardHeader title="Evidence" /><div className="p-5"><EvidenceGallery items={inc.evidence} /></div></Card>}
        </div>
        <div className="space-y-5">
          {inc.lat && inc.lng && <MapView height={240} center={[inc.lat, inc.lng]} zoom={16} incidents={[inc]} assets={inc.assets ?? []} />}
          <Card className="p-5">
            <h2 className="font-semibold">Original report</h2>
            <p className="mt-2 rounded-lg bg-ivory p-3 text-[14.5px] italic">“{inc.original_report}”</p>
            <p className="mt-2 text-sm text-muted">Reporter: {inc.reporter?.name ?? '—'} · language: {inc.language}{inc.supporters_count > 0 && ` · +${inc.supporters_count} residents reported the same`}</p>
            <div className="mt-3"><CategoryChips categories={inc.categories} /></div>
          </Card>
          {extraction?.issues && (
            <Card className="p-5">
              <h2 className="flex items-center gap-2 font-semibold"><Sparkles size={16} className="text-forest" /> AI extraction</h2>
              <p className="text-[12.5px] text-muted">Produced by: {inc.ai_provider === 'demo' ? 'demo rules engine (no Gemini key)' : inc.ai_provider === 'gemini' ? 'Google Gemini' : inc.ai_provider} · confirmed by the citizen before submission</p>
              <ul className="mt-2 space-y-1 text-sm">{extraction.issues.map((i, n) => <li key={n}>• <b>{label(CATEGORY_LABEL, i.category)}</b> — {i.description} <span className="text-muted">({Math.round(i.confidence * 100)}%)</span></li>)}</ul>
              {extraction.priority_reason && <p className="mt-2 text-sm"><b>Priority reason:</b> {extraction.priority_reason}</p>}
              {extraction.safety_hazards?.map((h) => <p key={h} className="mt-1 text-sm text-danger">⚠ {h}</p>)}
            </Card>
          )}
          {inc.assets && inc.assets.length > 0 && (
            <Card className="p-5">
              <h2 className="font-semibold">Related assets</h2>
              <ul className="mt-2 space-y-1 text-sm">{inc.assets.map((a) => <li key={a.id}><b>{a.code}</b> {a.name} · {a.status}</li>)}</ul>
            </Card>
          )}
          <Card className="p-5">
            <h2 className="font-semibold">Comments</h2>
            <div className="mt-2 space-y-2">
              {inc.comments.map((c) => (
                <div key={c.id} className="rounded-lg bg-ivory p-2.5 text-sm"><b>{c.author.name}</b>{c.visibility === 'public' && <Badge className="ml-1 !text-[11px]" tone="info">visible to citizen</Badge>}: {c.body}<div className="text-[12px] text-muted">{timeAgo(c.created_at)}</div></div>
              ))}
            </div>
            <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); if (comment.trim()) addComment.mutate() }}>
              <Textarea value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Add a comment" aria-label="Comment" />
              <div className="flex items-center justify-between gap-2">
                <Select aria-label="Visibility" value={vis} onChange={(e) => setVis(e.target.value as 'internal' | 'public')} className="!w-auto !py-1.5 text-sm"><option value="internal">Internal</option><option value="public">Visible to citizen</option></Select>
                <Button size="sm" type="submit" loading={addComment.isPending}>Post</Button>
              </div>
            </form>
          </Card>
        </div>
      </div>

      <Modal open={modal === 'wo'} onClose={() => setModal(null)} title="Add a work order" footer={<Button onClick={() => addWo.mutate()} loading={addWo.isPending} disabled={!form.department_id || form.title.length < 3}>Create</Button>}>
        <Field label="Department" htmlFor="wd"><Select id="wd" value={form.department_id} onChange={(e) => setForm({ ...form, department_id: e.target.value })}>
          <option value="">Choose…</option>{depts.data?.filter((d) => !d.is_external).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </Select></Field>
        <Field label="Title" htmlFor="wt"><Input id="wt" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        <Field label="Category" htmlFor="wc"><Select id="wc" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>{Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Priority" htmlFor="wp"><Select id="wp" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}><option>low</option><option>medium</option><option>high</option><option>critical</option></Select></Field>
      </Modal>
      <Modal open={modal === 'status'} onClose={() => setModal(null)} title="Update incident" footer={<Button onClick={() => update.mutate()} loading={update.isPending}>Save</Button>}>
        <Field label="Priority" htmlFor="up"><Select id="up" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}><option>low</option><option>medium</option><option>high</option><option>critical</option></Select></Field>
        <Field label="Status (optional)" htmlFor="us"><Select id="us" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
          <option value="">Keep current</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option><option value="closed">Closed</option><option value="rejected">Rejected</option>
        </Select></Field>
        <Field label="Reason" htmlFor="ur" hint="Required when closing or rejecting"><Textarea id="ur" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
      </Modal>
      <Modal open={modal === 'notify'} onClose={() => setModal(null)} title="Message the citizen" footer={<Button onClick={() => notify.mutate()} loading={notify.isPending} disabled={form.message.length < 5}>Send</Button>}>
        <Textarea value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} placeholder="Plain-language update for the resident" aria-label="Message" />
      </Modal>
      <Modal open={modal === 'merge'} onClose={() => setModal(null)} title="Mark as duplicate" footer={<Button variant="danger" onClick={() => merge.mutate()} loading={merge.isPending}>Merge</Button>}>
        <p className="text-sm text-muted">Unstarted work orders on this incident are cancelled and the reporter is moved to the original incident's updates.</p>
        <Field label="Original incident reference" htmlFor="md"><Input id="md" placeholder="INC-2026-00001" value={form.dup} onChange={(e) => setForm({ ...form, dup: e.target.value })} /></Field>
      </Modal>
    </div>
  )
}

/* =========================================================== Map page */
export function CityMap() {
  const [closed, setClosed] = useState(false)
  const [assets, setAssets] = useState(true)
  const { data, isLoading } = useQuery({ queryKey: ['map', closed], queryFn: () => api.get<{ incidents: IncidentBrief[]; assets: Asset[]; work_orders: WorkOrderBrief[]; basemap_note: string }>(`/api/map?include_closed=${closed}`) })
  return (
    <div className="space-y-4">
      <PageHeader title="City infrastructure map" subtitle={data?.basemap_note}
        action={<>
          <label className="flex items-center gap-2 text-sm font-semibold"><input type="checkbox" checked={assets} onChange={(e) => setAssets(e.target.checked)} className="accent-[#315C49]" /> Assets</label>
          <label className="flex items-center gap-2 text-sm font-semibold"><input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} className="accent-[#315C49]" /> Include closed</label>
        </>} />
      {isLoading ? <Loading /> : <MapView height="calc(100vh - 260px)" incidents={data?.incidents} assets={data?.assets} workOrders={data?.work_orders} showAssets={assets} />}
      <MapLegend />
    </div>
  )
}
