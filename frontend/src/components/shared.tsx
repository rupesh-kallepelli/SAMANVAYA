import clsx from 'clsx'
import { AlertTriangle, ArrowRight, Building2, Camera, CheckCircle2, Circle, Clock, GitBranch, HardHat, Link2, MapPin, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { fileUrl } from '../lib/api'
import { CATEGORY_LABEL, dateTime, dueIn, label, timeAgo } from '../lib/format'
import type { Evidence, IncidentBrief, TimelineEvent, WorkOrderBrief } from '../lib/types'
import { Badge, DemoTag, PriorityBadge, Progress, StatusBadge } from './ui'

const DONE_TYPES = new Set(['verified', 'resolved', 'closed', 'status_changed'])

export function Timeline({ events, compact }: { events: TimelineEvent[]; compact?: boolean }) {
  if (!events.length) return <p className="text-sm text-muted">No activity yet.</p>
  return (
    <ol className="relative space-y-4 pl-6">
      <span aria-hidden className="absolute left-[9px] top-1 bottom-1 w-px bg-line" />
      {events.map((e) => (
        <li key={e.id} className="relative">
          <span aria-hidden className={clsx('absolute -left-6 top-0.5 flex h-[18px] w-[18px] items-center justify-center rounded-full bg-ivory',
            DONE_TYPES.has(e.type) ? 'text-ok' : e.type === 'work_block' ? 'text-danger' : 'text-forest')}>
            {DONE_TYPES.has(e.type) ? <CheckCircle2 size={18} /> : e.type === 'work_block' ? <AlertTriangle size={16} /> :
              e.type === 'dependency' ? <GitBranch size={15} /> : <Circle size={10} fill="currentColor" />}
          </span>
          <p className={clsx('text-[15px] leading-snug', compact && 'text-sm')}>{e.message}</p>
          <p className="mt-0.5 text-[12.5px] text-muted">
            {dateTime(e.created_at)}{e.actor ? ` · ${e.actor.name}` : ''}{!e.public && <span className="ml-1.5 rounded bg-sand px-1 text-[11px]">internal</span>}
          </p>
        </li>
      ))}
    </ol>
  )
}

export function EvidenceGallery({ items }: { items: Evidence[] }) {
  if (!items.length) return <p className="text-sm text-muted">No photos yet.</p>
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {items.map((e) => (
        <figure key={e.id} className="overflow-hidden rounded-lg border border-line bg-white">
          {e.mime_type.startsWith('image/') ? (
            <a href={fileUrl(e.url)} target="_blank" rel="noreferrer"><img src={fileUrl(e.url)} alt={e.caption || `${e.kind} photo`} className="aspect-[3/2] w-full object-cover" loading="lazy" /></a>
          ) : (
            <a href={fileUrl(e.url)} target="_blank" rel="noreferrer" className="flex aspect-[3/2] items-center justify-center bg-sand text-sm font-semibold">PDF document</a>
          )}
          <figcaption className="px-2.5 py-2 text-[12.5px]">
            <div className="flex items-center gap-1.5 font-semibold capitalize"><Camera size={13} /> {e.kind}</div>
            <div className="text-muted">{e.uploaded_by?.name} · {timeAgo(e.created_at)}</div>
            {e.caption && <div className="mt-0.5 line-clamp-2">{e.caption}</div>}
          </figcaption>
        </figure>
      ))}
    </div>
  )
}

export function IncidentRow({ i, to }: { i: IncidentBrief; to: string }) {
  return (
    <Link to={to} className="block rounded-xl border border-line bg-white p-4 transition-colors hover:border-forest/40 hover:bg-ivory">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[13px] text-muted">{i.ref}</span>
        <StatusBadge status={i.status} />
        <PriorityBadge priority={i.priority} />
        {i.is_demo_data && <DemoTag />}
        {i.source === 'sensor' && <Badge tone="warn">Sensor</Badge>}
      </div>
      <div className="mt-1.5 font-semibold">{i.title}</div>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted">
        <span className="flex items-center gap-1"><MapPin size={13} />{i.location_text || i.ward}</span>
        <span className="flex items-center gap-1"><Clock size={13} />{timeAgo(i.created_at)}</span>
        {i.work_order_count > 0 && <span>{i.work_orders_done}/{i.work_order_count} work orders done</span>}
        {i.supporters_count > 0 && <span className="flex items-center gap-1"><Users size={13} />+{i.supporters_count} residents</span>}
        <span className="flex flex-wrap gap-1">{i.departments.map((d) => (
          <span key={d.id} className="rounded px-1.5 text-[12px] font-semibold" style={{ background: d.color + '22', color: d.color }}>{d.code}</span>
        ))}</span>
      </div>
    </Link>
  )
}

export function WorkOrderRow({ w, to }: { w: WorkOrderBrief; to: string }) {
  return (
    <Link to={to} className="block rounded-xl border border-line bg-white p-4 transition-colors hover:border-forest/40 hover:bg-ivory">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[13px] text-muted">{w.ref}</span>
        <StatusBadge status={w.status} />
        <PriorityBadge priority={w.priority} />
        {w.is_overdue && <Badge tone="danger">Overdue</Badge>}
        {w.is_demo_data && <DemoTag />}
      </div>
      <div className="mt-1.5 font-semibold">{w.title}</div>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted">
        <span className="font-semibold" style={{ color: w.department.color }}>{w.department.name}</span>
        {w.location_text && <span className="flex items-center gap-1"><MapPin size={13} />{w.location_text}</span>}
        {w.due_at && !['completed', 'cancelled'].includes(w.status) && <span className="flex items-center gap-1"><Clock size={13} />{dueIn(w.due_at)}</span>}
        {w.assignees && w.assignees.length > 0 && <span className="flex items-center gap-1"><HardHat size={13} />{w.assignees.map((a) => a.name).join(', ')}</span>}
        {w.contractor && <span className="flex items-center gap-1"><Building2 size={13} />{w.contractor.company_name}</span>}
      </div>
      {w.depends_on && (
        <div className="mt-2 flex items-center gap-1.5 text-[13px] text-[#8a5a12]"><Link2 size={13} />Follows {w.depends_on.ref} ({w.depends_on.department}, {w.depends_on.status.replace('_', ' ')})</div>
      )}
      {w.blocker && <div className="mt-2 flex items-start gap-1.5 text-[13px] text-danger"><AlertTriangle size={13} className="mt-0.5" />{w.blocker}</div>}
      {['in_progress', 'pending_verification', 'paused', 'blocked'].includes(w.status) && <div className="mt-3"><Progress value={w.progress_pct} /></div>}
    </Link>
  )
}

export function CategoryChips({ categories }: { categories: string[] }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {categories.map((c) => <Badge key={c} tone="neutral">{label(CATEGORY_LABEL, c)}</Badge>)}
    </div>
  )
}

export function MoreLink({ to, children }: { to: string; children: string }) {
  return <Link to={to} className="inline-flex items-center gap-1 text-sm font-semibold text-forest hover:underline">{children} <ArrowRight size={14} /></Link>
}
