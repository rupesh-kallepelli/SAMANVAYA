import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, BadgeCheck, CheckCircle2, ClipboardList, GitBranch, HardHat, Inbox, Search, Star, Timer, Users } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EvidenceGallery, WorkOrderRow } from '../components/shared'
import {
  Badge, Button, Card, CardHeader, EmptyState, Input, Loading, PageHeader, Select, Stat, StatusBadge, Tabs, Textarea, useToast,
} from '../components/ui'
import { api, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { timeAgo } from '../lib/format'
import type { Approval, Department, WorkOrderBrief } from '../lib/types'

/* =========================================================== Field employee */
export function FieldInbox() {
  const { user } = useAuth()
  const [tab, setTab] = useState<'active' | 'done'>('active')
  const { data, isLoading } = useQuery({ queryKey: ['work-orders', 'mine'], queryFn: () => api.get<{ items: WorkOrderBrief[] }>('/api/work-orders?assigned_to_me=true&limit=200') })
  const active = data?.items.filter((w) => !['completed', 'cancelled'].includes(w.status)) ?? []
  const done = data?.items.filter((w) => ['completed', 'cancelled'].includes(w.status)) ?? []
  const newOnes = active.filter((w) => w.status === 'assigned').length
  return (
    <div>
      <PageHeader eyebrow={user?.department?.name} title={`Good day, ${user?.name.split(' ')[0]}`}
        subtitle={newOnes ? `You have ${newOnes} new assignment${newOnes > 1 ? 's' : ''} to accept.` : 'Your tasks for today.'} />
      <div className="mb-4 grid grid-cols-3 gap-3">
        <Stat label="New" value={newOnes} tone={newOnes ? 'warn' : undefined} />
        <Stat label="In progress" value={active.filter((w) => ['accepted', 'in_progress', 'paused', 'blocked'].includes(w.status)).length} />
        <Stat label="Awaiting check" value={active.filter((w) => w.status === 'pending_verification').length} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'active', label: `Active (${active.length})` }, { value: 'done', label: `Completed (${done.length})` }]} />
      <div className="mt-4 space-y-3">
        {isLoading && <Loading />}
        {(tab === 'active' ? active : done).map((w) => <WorkOrderRow key={w.id} w={w} to={`/field/tasks/${w.id}`} />)}
        {!isLoading && (tab === 'active' ? active : done).length === 0 && <EmptyState icon={<HardHat size={36} />} title={tab === 'active' ? 'No active tasks' : 'Nothing completed yet'} />}
      </div>
    </div>
  )
}

/* =========================================================== Department */
interface DeptDash {
  department: Department
  stats: { open: number; overdue: number; completed: number; unassigned: number; blocked: number; pending_verification: number; pending_approvals: number; avg_resolution_hours: number | null }
  incoming: WorkOrderBrief[]
  active: WorkOrderBrief[]
  escalations: WorkOrderBrief[]
  dependencies: { waiting_on_others: WorkOrderBrief[]; others_waiting_on_us: (WorkOrderBrief & { blocking: WorkOrderBrief[] })[] }
}

export function DeptDashboard() {
  const { user } = useAuth()
  const deptId = user?.department?.id
  const { data, isLoading } = useQuery({ queryKey: ['dept', deptId], queryFn: () => api.get<DeptDash>(`/api/departments/${deptId}/dashboard`), enabled: !!deptId })
  if (isLoading || !data) return <Loading />
  const s = data.stats
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Department workspace" title={data.department.name} subtitle={data.department.description}
        action={<Link to="/dept/work-orders"><Button variant="secondary"><ClipboardList size={17} /> All work orders</Button></Link>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Awaiting assignment" value={s.unassigned} tone={s.unassigned ? 'warn' : undefined} icon={<Inbox size={16} />} />
        <Stat label="Open work orders" value={s.open} />
        <Stat label="Blocked" value={s.blocked} tone={s.blocked ? 'danger' : undefined} icon={<AlertTriangle size={16} />} />
        <Stat label="Overdue" value={s.overdue} tone={s.overdue ? 'danger' : undefined} icon={<Timer size={16} />} />
        <Stat label="To verify" value={s.pending_approvals} tone={s.pending_approvals ? 'warn' : undefined} icon={<BadgeCheck size={16} />} />
        <Stat label="Completed" value={s.completed} tone="ok" hint={s.avg_resolution_hours ? `avg ${s.avg_resolution_hours} h to close` : undefined} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Incoming — needs assignment" icon={<Inbox size={20} />} subtitle="New work orders routed to your department" />
          <div className="space-y-3 p-4">
            {data.incoming.length === 0 && <EmptyState title="Nothing waiting" body="New work orders appear here the moment they are created." />}
            {data.incoming.map((w) => <WorkOrderRow key={w.id} w={w} to={`/dept/work-orders/${w.id}`} />)}
          </div>
        </Card>
        <div className="space-y-5">
          <Card>
            <CardHeader title="Escalations" icon={<AlertTriangle size={20} />} subtitle="Blocked or past due" />
            <div className="space-y-3 p-4">
              {data.escalations.length === 0 && <EmptyState title="No escalations" />}
              {data.escalations.map((w) => <WorkOrderRow key={w.id} w={w} to={`/dept/work-orders/${w.id}`} />)}
            </div>
          </Card>
          <Card>
            <CardHeader title="Cross-department dependencies" icon={<GitBranch size={20} />} />
            <div className="space-y-3 p-4 text-[14.5px]">
              {data.dependencies.waiting_on_others.length + data.dependencies.others_waiting_on_us.length === 0 && <p className="text-muted">No active dependencies.</p>}
              {data.dependencies.waiting_on_others.map((w) => (
                <div key={w.id} className="rounded-lg bg-ivory p-3"><Link to={`/dept/work-orders/${w.id}`} className="font-semibold text-forest underline">{w.ref}</Link> waits for <b>{w.depends_on?.ref}</b> ({w.depends_on?.department}, {w.depends_on?.status.replace('_', ' ')})<div className="text-muted">{w.dependency_note}</div></div>
              ))}
              {data.dependencies.others_waiting_on_us.map((w) => (
                <div key={w.id} className="rounded-lg bg-[#fbf3e3] p-3"><Link to={`/dept/work-orders/${w.id}`} className="font-semibold text-forest underline">{w.ref}</Link> is holding up {w.blocking.map((b) => `${b.ref} (${b.department.name})`).join(', ')}</div>
              ))}
            </div>
          </Card>
        </div>
      </div>
      <Card>
        <CardHeader title="Active work" subtitle="Assigned, in progress and awaiting verification" />
        <div className="grid gap-3 p-4 md:grid-cols-2">
          {data.active.map((w) => <WorkOrderRow key={w.id} w={w} to={`/dept/work-orders/${w.id}`} />)}
        </div>
      </Card>
    </div>
  )
}

export function DeptWorkOrders() {
  const { user } = useAuth()
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const [overdue, setOverdue] = useState(false)
  const { data, isLoading } = useQuery({
    queryKey: ['work-orders', status, q, overdue],
    queryFn: () => api.get<{ total: number; items: WorkOrderBrief[] }>(`/api/work-orders${qs({ status, q, overdue: overdue || undefined, limit: 200 })}`),
  })
  return (
    <div>
      <PageHeader eyebrow={user?.department?.name} title="Work orders" subtitle={data ? `${data.total} work orders` : undefined} />
      <div className="mb-4 flex flex-wrap gap-2">
        <div className="relative"><Search size={16} className="absolute left-3 top-3 text-muted" /><Input aria-label="Search" placeholder="Search ref or title" value={q} onChange={(e) => setQ(e.target.value)} className="!w-60 pl-9" /></div>
        <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="!w-56">
          <option value="">All statuses</option>
          <option value="created">Awaiting assignment</option><option value="assigned,accepted">Assigned</option><option value="in_progress">In progress</option>
          <option value="blocked">Blocked</option><option value="pending_verification">Awaiting verification</option><option value="completed">Completed</option>
        </Select>
        <label className="flex items-center gap-2 rounded-lg border border-line bg-white px-3 text-sm font-semibold"><input type="checkbox" checked={overdue} onChange={(e) => setOverdue(e.target.checked)} className="accent-[#315C49]" /> Overdue only</label>
      </div>
      {isLoading ? <Loading /> : (
        <div className="grid gap-3 md:grid-cols-2">
          {data?.items.map((w) => <WorkOrderRow key={w.id} w={w} to={`/dept/work-orders/${w.id}`} />)}
          {data?.items.length === 0 && <EmptyState title="No work orders match" />}
        </div>
      )}
    </div>
  )
}

export function Approvals() {
  const qc = useQueryClient()
  const toast = useToast()
  const [status, setStatus] = useState<'pending' | 'all'>('pending')
  const [notes, setNotes] = useState<Record<number, string>>({})
  const { data, isLoading } = useQuery({ queryKey: ['approvals', status], queryFn: () => api.get<{ items: Approval[] }>(`/api/approvals?status=${status}`) })
  const decide = useMutation({
    mutationFn: ({ id, approve }: { id: number; approve: boolean }) => api.post(`/api/approvals/${id}/decide`, { approve, note: notes[id] ?? '' }),
    onSuccess: (_d, v) => { toast(v.approve ? 'Approved' : 'Returned'); qc.invalidateQueries() },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  return (
    <div>
      <PageHeader title="Approvals" subtitle="Completion verification, resource requests and contractor milestones. Every decision is yours — the assistant can’t approve." />
      <Tabs value={status} onChange={setStatus} tabs={[{ value: 'pending', label: 'Waiting for you' }, { value: 'all', label: 'History' }]} />
      <div className="mt-4 space-y-4">
        {isLoading && <Loading />}
        {data?.items.length === 0 && <EmptyState icon={<CheckCircle2 size={36} />} title="All caught up" body="New requests appear here instantly." />}
        {data?.items.map((a) => (
          <Card key={a.id}>
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-5 py-4">
              <div>
                <div className="text-[12px] font-bold uppercase text-terracotta-dark">{a.kind.replace(/_/g, ' ')}</div>
                <div className="font-semibold">{a.work_order && <Link to={`/dept/work-orders/${a.work_order.id}`} className="text-forest underline">{a.work_order.ref}</Link>} · {a.work_order?.title}</div>
                <div className="text-sm text-muted">Requested by {a.requested_by.name} · {timeAgo(a.created_at)}{a.work_order?.incident_ref && ` · incident ${a.work_order.incident_ref}`}</div>
              </div>
              <StatusBadge status={a.status} />
            </div>
            <div className="space-y-3 p-5">
              <p>“{a.summary}”</p>
              {a.kind === 'completion_verification' && a.work_order && <EvidenceGallery items={a.work_order.evidence} />}
              {a.status === 'pending' ? (
                <>
                  <Textarea placeholder="Note (required to return or reject)" value={notes[a.id] ?? ''} onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })} />
                  <div className="flex flex-wrap gap-2">
                    <Button onClick={() => decide.mutate({ id: a.id, approve: true })} loading={decide.isPending}><CheckCircle2 size={17} /> {a.kind === 'completion_verification' ? 'Verify and close' : 'Approve'}</Button>
                    <Button variant="danger" onClick={() => decide.mutate({ id: a.id, approve: false })}>{a.kind === 'completion_verification' ? 'Return for rework' : 'Reject'}</Button>
                  </div>
                </>
              ) : (
                <p className="text-sm text-muted">Decided by {a.decided_by?.name} {timeAgo(a.decided_at)}{a.decision_note && ` — “${a.decision_note}”`}</p>
              )}
            </div>
          </Card>
        ))}
      </div>
    </div>
  )
}

interface Member { id: number; name: string; title: string; role: string; phone: string; ward: string; open_tasks: WorkOrderBrief[]; completed_tasks: number }

export function Team() {
  const { user } = useAuth()
  const { data, isLoading } = useQuery({ queryKey: ['team', user?.department?.id], queryFn: () => api.get<{ members: Member[] }>(`/api/departments/${user?.department?.id}/team`), enabled: !!user?.department })
  return (
    <div>
      <PageHeader eyebrow={user?.department?.name} title="Team & workload" subtitle="Open assignments per person, to balance work fairly." />
      {isLoading && <Loading />}
      <div className="grid gap-4 md:grid-cols-2">
        {data?.members.map((m) => (
          <Card key={m.id} className="p-5">
            <div className="flex items-start justify-between gap-2">
              <div><div className="font-semibold">{m.name}</div><div className="text-sm text-muted">{m.title}</div></div>
              <Badge tone={m.open_tasks.length > 2 ? 'warn' : 'progress'}><Users size={12} /> {m.open_tasks.length} open</Badge>
            </div>
            <div className="mt-1 text-[13px] text-muted">{m.completed_tasks} completed · {m.phone}</div>
            <ul className="mt-3 space-y-1.5">
              {m.open_tasks.map((w) => (
                <li key={w.id} className="flex items-center justify-between gap-2 text-sm"><Link to={`/dept/work-orders/${w.id}`} className="truncate text-forest underline">{w.ref} · {w.title}</Link><StatusBadge status={w.status} /></li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
    </div>
  )
}

interface Perf { window_days: number; created: number; completed: number; on_time_pct: number | null; avg_citizen_rating: number | null; ratings_count: number; avg_resolution_hours: number | null; series: { date: string; created: number; completed: number }[] }

export function Performance() {
  const { user } = useAuth()
  const { data } = useQuery({ queryKey: ['perf', user?.department?.id], queryFn: () => api.get<Perf>(`/api/departments/${user?.department?.id}/performance?days=30`), enabled: !!user?.department })
  if (!data) return <Loading />
  const max = Math.max(1, ...data.series.map((s) => Math.max(s.created, s.completed)))
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={user?.department?.name} title="Performance — last 30 days" subtitle="Computed from work-order records. Seeded history is fictional demo data." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Work orders created" value={data.created} />
        <Stat label="Completed" value={data.completed} tone="ok" />
        <Stat label="Completed on time" value={data.on_time_pct === null ? '—' : `${data.on_time_pct}%`} />
        <Stat label="Citizen rating" value={data.avg_citizen_rating ?? '—'} hint={`${data.ratings_count} rating(s)`} icon={<Star size={16} />} />
      </div>
      <Card>
        <CardHeader title="Daily work orders" subtitle="Created vs completed" />
        <div className="p-5">
          <div className="flex h-48 items-end gap-1.5" role="img" aria-label="Bar chart of work orders created and completed per day">
            {data.series.map((s) => (
              <div key={s.date} className="flex flex-1 flex-col items-center gap-1" title={`${s.date}: ${s.created} created, ${s.completed} completed`}>
                <div className="flex w-full flex-1 items-end justify-center gap-0.5">
                  <div className="w-1/2 rounded-t bg-sand-dark" style={{ height: `${(s.created / max) * 100}%` }} />
                  <div className="w-1/2 rounded-t bg-forest" style={{ height: `${(s.completed / max) * 100}%` }} />
                </div>
                <span className="text-[10px] text-muted">{s.date.slice(5)}</span>
              </div>
            ))}
          </div>
          <div className="mt-3 flex gap-4 text-[13px] text-muted"><span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-sand-dark" />Created</span><span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-forest" />Completed</span></div>
        </div>
      </Card>
    </div>
  )
}

interface SR { id: number; ref: string; service_type: string; status: string; staff_note: string; created_at: string; details: Record<string, string>; citizen: string }

export function DeptServiceRequests() {
  const qc = useQueryClient()
  const toast = useToast()
  const { data } = useQuery({ queryKey: ['service-requests'], queryFn: () => api.get<SR[]>('/api/service-requests') })
  const [notes, setNotes] = useState<Record<number, string>>({})
  const review = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) => api.patch(`/api/service-requests/${id}`, { status, staff_note: notes[id] ?? '' }),
    onSuccess: () => { toast('Updated — citizen notified'); qc.invalidateQueries({ queryKey: ['service-requests'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  return (
    <div>
      <PageHeader title="Citizen service requests" />
      <div className="space-y-3">
        {data?.length === 0 && <EmptyState title="No service requests for your department" />}
        {data?.map((r) => (
          <Card key={r.id} className="p-5">
            <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-[13px] text-muted">{r.ref}</span><StatusBadge status={r.status} /></div>
            <div className="mt-1 font-semibold">{r.service_type} · {r.citizen}</div>
            <dl className="mt-2 grid gap-1 text-sm sm:grid-cols-2">{Object.entries(r.details).map(([k, v]) => <div key={k}><dt className="inline text-muted">{k.replace('_', ' ')}: </dt><dd className="inline">{v || '—'}</dd></div>)}</dl>
            {!['completed', 'rejected'].includes(r.status) && (
              <div className="mt-3 flex flex-wrap gap-2">
                <Input placeholder="Note to citizen" value={notes[r.id] ?? ''} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} className="!w-72" />
                <Button size="sm" variant="secondary" onClick={() => review.mutate({ id: r.id, status: 'approved' })}>Approve</Button>
                <Button size="sm" onClick={() => review.mutate({ id: r.id, status: 'completed' })}>Mark completed</Button>
                <Button size="sm" variant="danger" onClick={() => review.mutate({ id: r.id, status: 'rejected' })}>Reject</Button>
              </div>
            )}
          </Card>
        ))}
      </div>
    </div>
  )
}

/* =========================================================== Contractor */
interface ContractorMe {
  profile: { company_name: string; registration_no: string; contact_name: string; specialization: string; rating: number; department: string | null }
  stats: { active: number; completed: number; pending_verification: number; delayed: number }
  work_orders: WorkOrderBrief[]
  approval_history: Approval[]
}

export function ContractorHome() {
  const { data, isLoading } = useQuery({ queryKey: ['contractor-me'], queryFn: () => api.get<ContractorMe>('/api/contractors/me') })
  if (isLoading || !data) return <Loading />
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Contractor portal" title={data.profile.company_name}
        subtitle={`${data.profile.specialization} · Reg. ${data.profile.registration_no} · ★ ${data.profile.rating} · empanelled with ${data.profile.department}`} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Active work orders" value={data.stats.active} />
        <Stat label="Awaiting inspection" value={data.stats.pending_verification} tone={data.stats.pending_verification ? 'warn' : undefined} />
        <Stat label="Delayed" value={data.stats.delayed} tone={data.stats.delayed ? 'danger' : undefined} />
        <Stat label="Completed" value={data.stats.completed} tone="ok" />
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Work orders" />
          <div className="space-y-3 p-4">
            {data.work_orders.length === 0 && <EmptyState title="No work orders yet" />}
            {data.work_orders.map((w) => <WorkOrderRow key={w.id} w={w} to={`/contractor/work-orders/${w.id}`} />)}
          </div>
        </Card>
        <Card>
          <CardHeader title="Approval history" subtitle="Inspections, milestones and verification decisions" />
          <ul className="divide-y divide-line">
            {data.approval_history.map((a) => (
              <li key={a.id} className="px-5 py-3 text-sm">
                <div className="flex items-center justify-between gap-2"><span className="font-semibold capitalize">{a.kind.replace(/_/g, ' ')} · {a.work_order?.ref}</span><StatusBadge status={a.status} /></div>
                <div className="text-muted">{a.summary}</div>
                {a.decision_note && <div>“{a.decision_note}” — {a.decided_by?.name}</div>}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  )
}
