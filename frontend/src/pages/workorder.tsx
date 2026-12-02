import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, BadgeCheck, Camera, CheckCircle2, Clock, GitBranch, MapPin, Pause, Play, Send, ShieldAlert, ThumbsUp,
  UserPlus, Wrench,
} from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MapView } from '../components/MapView'
import { EvidenceGallery, Timeline } from '../components/shared'
import {
  Badge, Button, Card, CardHeader, ErrorNote, Field, Input, Loading, Modal, PageHeader, PriorityBadge, Progress, Select,
  StatusBadge, Textarea, useToast,
} from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { dateTime, dueIn, label, STATUS_LABEL, timeAgo } from '../lib/format'
import type { WorkOrderDetail } from '../lib/types'

interface Assignable { staff: { id: number; name: string; title: string; open_tasks: number; ward: string }[]; contractors: { id: number; company_name: string; specialization: string; rating: number }[] }

export function WorkOrderView() {
  const { id } = useParams()
  const { user } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const key = ['work-order', id]
  const { data: wo, isLoading, error } = useQuery({ queryKey: key, queryFn: () => api.get<WorkOrderDetail>(`/api/work-orders/${id}`) })
  const [modal, setModal] = useState<null | 'assign' | 'block' | 'resource' | 'progress' | 'reject' | 'evidence' | 'verify'>(null)
  const [note, setNote] = useState('')
  const [progress, setProgress] = useState(50)
  const [picked, setPicked] = useState<number[]>([])
  const [contractor, setContractor] = useState<number | ''>('')
  const [kind, setKind] = useState('after')
  const [caption, setCaption] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const [comment, setComment] = useState('')

  const assignable = useQuery({ queryKey: ['assignable', id], queryFn: () => api.get<Assignable>(`/api/work-orders/${id}/assignable`), enabled: modal === 'assign' })
  const done = (msg: string) => () => { toast(msg); setModal(null); setNote(''); qc.invalidateQueries() }
  const fail = (e: Error) => toast(e.message, 'error')
  const act = useMutation({ mutationFn: (a: string) => api.post(`/api/work-orders/${id}/actions/${a}`, { note }), onSuccess: (_d, a) => done(`Marked: ${a}`)(), onError: fail })
  const assign = useMutation({ mutationFn: () => api.post(`/api/work-orders/${id}/assign`, { assignee_ids: picked, contractor_id: contractor || null, note }), onSuccess: done('Assigned'), onError: fail })
  const prog = useMutation({ mutationFn: () => api.post(`/api/work-orders/${id}/progress`, { progress_pct: progress, note }), onSuccess: done('Progress updated'), onError: fail })
  const resource = useMutation({ mutationFn: () => api.post(`/api/work-orders/${id}/resource-request`, { note }), onSuccess: done('Request sent to supervisor'), onError: fail })
  const verifyReq = useMutation({ mutationFn: () => api.post(`/api/work-orders/${id}/approvals`, { kind: 'completion_verification', summary: note || 'Work completed. Photos attached.' }), onSuccess: done('Sent for verification'), onError: fail })
  const decide = useMutation({
    mutationFn: ({ aid, approve }: { aid: number; approve: boolean }) => api.post(`/api/approvals/${aid}/decide`, { approve, note }),
    onSuccess: (_d, v) => done(v.approve ? 'Verified and closed' : 'Returned for rework')(), onError: fail,
  })
  const upload = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append('file', f); fd.append('kind', kind); fd.append('caption', caption); return api.upload(`/api/work-orders/${id}/evidence`, fd) },
    onSuccess: () => { toast('Photo uploaded'); setCaption(''); setModal(null); qc.invalidateQueries({ queryKey: key }) }, onError: fail,
  })
  const addComment = useMutation({ mutationFn: () => api.post(`/api/work-orders/${id}/comments`, { body: comment }), onSuccess: () => { setComment(''); qc.invalidateQueries({ queryKey: key }) }, onError: fail })
  const milestone = useMutation({ mutationFn: (mid: number) => api.post(`/api/work-orders/${id}/milestones/${mid}`, { status: 'submitted' }), onSuccess: done('Milestone submitted'), onError: fail })

  if (isLoading) return <Loading />
  if (error || !wo) return <ErrorNote error={error ?? 'Not found'} />
  const p = wo.permissions
  const pendingVerification = wo.approvals.find((a) => a.kind === 'completion_verification' && a.status === 'pending')
  const pendingOther = wo.approvals.filter((a) => a.status === 'pending' && a.kind !== 'completion_verification')
  const depOpen = wo.depends_on && wo.depends_on.status !== 'completed'
  const open = !['completed', 'cancelled'].includes(wo.status)
  const backTo = user?.role === 'field_employee' ? '/field' : user?.role === 'contractor' ? '/contractor' : '/dept/work-orders'

  return (
    <div className="space-y-5">
      <Link to={backTo} className="text-sm font-semibold text-forest hover:underline">← Back</Link>
      <PageHeader eyebrow={<span className="font-mono">{wo.ref}</span>} title={wo.title}
        subtitle={<span className="font-semibold" style={{ color: wo.department.color }}>{wo.department.name}</span>}
        action={<><StatusBadge status={wo.status} /><PriorityBadge priority={wo.priority} />{wo.is_overdue && <Badge tone="danger">Overdue</Badge>}</>} />

      {depOpen && (
        <div className="flex items-start gap-3 rounded-xl border border-warn/40 bg-[#fbf3e3] p-4 text-[14.5px]">
          <GitBranch className="mt-0.5 shrink-0 text-[#8a5a12]" size={18} />
          <div><b>Cross-department dependency:</b> this work should follow {wo.depends_on!.ref} ({wo.depends_on!.department}), currently {label(STATUS_LABEL, wo.depends_on!.status).toLowerCase()}.
            <div className="text-muted">{wo.dependency_note}</div></div>
        </div>
      )}
      {wo.blocker && (
        <div className="flex items-start gap-3 rounded-xl border border-danger/30 bg-[#fbeeeb] p-4 text-[14.5px] text-danger"><ShieldAlert className="mt-0.5 shrink-0" size={18} /><div><b>Obstacle:</b> {wo.blocker}</div></div>
      )}

      {/* ---------------- primary actions */}
      {open && (p.can_work || p.can_assign || p.can_verify) && (
        <Card className="p-4">
          <div className="flex flex-wrap items-center gap-2">
            {p.can_assign && <Button variant={wo.status === 'created' ? 'accent' : 'secondary'} onClick={() => setModal('assign')}><UserPlus size={17} /> {wo.status === 'created' ? 'Assign team' : 'Add / change assignee'}</Button>}
            {p.is_assignee && wo.status === 'assigned' && <Button onClick={() => act.mutate('accept')} loading={act.isPending}><ThumbsUp size={17} /> Accept</Button>}
            {p.can_work && ['assigned', 'accepted'].includes(wo.status) && <Button variant="accent" onClick={() => act.mutate('start')} loading={act.isPending}><Play size={17} /> Start work</Button>}
            {p.can_work && ['paused', 'blocked'].includes(wo.status) && <Button onClick={() => act.mutate('resume')} loading={act.isPending}><Play size={17} /> Resume</Button>}
            {p.can_work && wo.status === 'in_progress' && (
              <>
                <Button variant="secondary" onClick={() => { setProgress(Math.max(wo.progress_pct, 30)); setModal('progress') }}><Clock size={17} /> Update progress</Button>
                <Button variant="secondary" onClick={() => setModal('evidence')}><Camera size={17} /> Upload photo</Button>
                <Button variant="accent" onClick={() => setModal('verify')} disabled={!wo.evidence.length} title={wo.evidence.length ? '' : 'Upload a photo first'}><BadgeCheck size={17} /> Request verification</Button>
                <Button variant="ghost" onClick={() => act.mutate('pause')}><Pause size={17} /> Pause</Button>
                <Button variant="danger" onClick={() => setModal('block')}><AlertTriangle size={17} /> Report obstacle</Button>
                <Button variant="ghost" onClick={() => setModal('resource')}><Wrench size={17} /> Request resources</Button>
              </>
            )}
            {wo.status === 'pending_verification' && !p.can_verify && <span className="text-sm text-muted">Waiting for your supervisor to verify the evidence.</span>}
          </div>
          {wo.status === 'in_progress' && !wo.evidence.length && p.can_work && <p className="mt-2 text-[13px] text-muted">Upload at least one photo of the completed work before requesting verification.</p>}
        </Card>
      )}

      {p.can_verify && pendingVerification && (
        <Card className="border-forest/50">
          <CardHeader title="Verify completion" subtitle={`Requested by ${pendingVerification.requested_by.name} · ${timeAgo(pendingVerification.created_at)}`} icon={<BadgeCheck size={20} />} />
          <div className="space-y-4 p-5">
            <p className="text-[15px]">“{pendingVerification.summary}”</p>
            <EvidenceGallery items={wo.evidence} />
            <Field label="Note (required when returning for rework)" htmlFor="vnote"><Textarea id="vnote" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => decide.mutate({ aid: pendingVerification.id, approve: true })} loading={decide.isPending}><CheckCircle2 size={17} /> Approve and close</Button>
              <Button variant="danger" onClick={() => decide.mutate({ aid: pendingVerification.id, approve: false })}>Return for rework</Button>
            </div>
            <p className="text-[12.5px] text-muted">Approvals are human decisions. The assistant cannot approve work.</p>
          </div>
        </Card>
      )}
      {p.can_verify && pendingOther.map((a) => (
        <Card key={a.id} className="p-5">
          <div className="text-[12px] font-bold uppercase text-muted">{a.kind.replace('_', ' ')} request</div>
          <p className="mt-1">{a.summary} <span className="text-muted">— {a.requested_by.name}</span></p>
          <Textarea className="mt-2" placeholder="Decision note" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="mt-2 flex gap-2">
            <Button size="sm" onClick={() => decide.mutate({ aid: a.id, approve: true })}>Approve</Button>
            <Button size="sm" variant="danger" onClick={() => decide.mutate({ aid: a.id, approve: false })}>Reject</Button>
          </div>
        </Card>
      ))}

      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <div className="space-y-5">
          <Card className="p-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div><div className="text-[12px] font-bold uppercase text-muted">Location</div><p className="mt-1 flex items-start gap-1.5"><MapPin size={15} className="mt-1 text-terracotta" />{wo.location_text}</p></div>
              <div><div className="text-[12px] font-bold uppercase text-muted">Due</div><p className="mt-1">{dateTime(wo.due_at)} <span className="text-muted">({dueIn(wo.due_at)})</span></p></div>
              <div><div className="text-[12px] font-bold uppercase text-muted">Assigned to</div><p className="mt-1">{[...(wo.assignees ?? []).map((a) => a.name), wo.contractor?.company_name].filter(Boolean).join(', ') || '—'}</p></div>
              <div><div className="text-[12px] font-bold uppercase text-muted">Progress</div><div className="mt-2"><Progress value={wo.progress_pct} /></div><p className="mt-1 text-sm text-muted">{wo.progress_pct}%</p></div>
            </div>
            <div className="mt-5"><div className="text-[12px] font-bold uppercase text-muted">Instructions</div><p className="mt-1 text-[15px]">{wo.instructions || '—'}</p></div>
            {wo.incident && (
              <div className="mt-4 rounded-lg bg-ivory p-3 text-[14px]">
                Part of incident <Link to={`/incidents/${wo.incident.id}`} className="font-semibold text-forest underline">{wo.incident.ref}</Link> — {wo.incident.title}
                <div className="mt-1 text-muted">Report summary: {wo.description}</div>
              </div>
            )}
          </Card>
          <Card><CardHeader title="Evidence" action={p.can_work && open ? <Button size="sm" variant="secondary" onClick={() => setModal('evidence')}><Camera size={15} /> Add</Button> : undefined} /><div className="p-5"><EvidenceGallery items={wo.evidence} /></div></Card>
          <Card><CardHeader title="Activity" /><div className="p-5"><Timeline events={wo.timeline} /></div></Card>
        </div>
        <div className="space-y-5">
          {wo.lat && wo.lng && <MapView height={240} center={[wo.lat, wo.lng]} zoom={16} incidents={wo.incident ? [wo.incident] : []} />}
          <Card>
            <CardHeader title="Milestones" />
            <ul className="divide-y divide-line">
              {wo.milestones.map((m) => (
                <li key={m.id} className="flex items-center justify-between gap-2 px-5 py-3 text-[14.5px]">
                  <span className="flex items-center gap-2">{m.status === 'approved' ? <CheckCircle2 size={16} className="text-ok" /> : <span className="h-4 w-4 rounded-full border-2 border-line" />}{m.title}</span>
                  <span className="flex items-center gap-2"><StatusBadge status={m.status} />
                    {user?.role === 'contractor' && p.is_assignee && ['pending', 'in_progress'].includes(m.status) && wo.status === 'in_progress' &&
                      <Button size="sm" variant="secondary" onClick={() => milestone.mutate(m.id)}>Submit</Button>}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <CardHeader title="Team messages" subtitle="Internal — not visible to citizens" />
            <div className="space-y-2 p-4">
              {wo.comments.map((c) => <div key={c.id} className="rounded-lg bg-ivory p-2.5 text-sm"><b>{c.author.name}</b>: {c.body}<div className="text-[12px] text-muted">{timeAgo(c.created_at)}</div></div>)}
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (comment.trim()) addComment.mutate() }}>
                <Input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Message the team" aria-label="Message" />
                <Button type="submit" size="sm" loading={addComment.isPending}><Send size={15} /></Button>
              </form>
            </div>
          </Card>
          {wo.approvals.length > 0 && (
            <Card>
              <CardHeader title="Approval history" />
              <ul className="divide-y divide-line">
                {wo.approvals.map((a) => (
                  <li key={a.id} className="px-5 py-3 text-sm">
                    <div className="flex items-center justify-between gap-2"><span className="font-semibold capitalize">{a.kind.replace(/_/g, ' ')}</span><StatusBadge status={a.status} /></div>
                    <div className="text-muted">{a.requested_by.name} · {timeAgo(a.created_at)}{a.decided_by && ` · decided by ${a.decided_by.name}`}</div>
                    {a.decision_note && <div className="mt-0.5">“{a.decision_note}”</div>}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>

      {/* ---------------- modals */}
      <Modal open={modal === 'assign'} onClose={() => setModal(null)} title={`Assign ${wo.ref}`} wide
        footer={<><Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button><Button onClick={() => assign.mutate()} loading={assign.isPending} disabled={!picked.length && !contractor}>Assign</Button></>}>
        {assignable.isLoading && <Loading />}
        <fieldset>
          <legend className="text-sm font-semibold">Field employees ({wo.department.name})</legend>
          <div className="mt-2 space-y-2">
            {assignable.data?.staff.map((s) => (
              <label key={s.id} className="flex cursor-pointer items-center gap-3 rounded-lg border border-line bg-white p-3 has-[:checked]:border-forest has-[:checked]:bg-sage/40">
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => setPicked((x) => x.includes(s.id) ? x.filter((i) => i !== s.id) : [...x, s.id])} className="h-4 w-4 accent-[#315C49]" />
                <span className="flex-1"><b>{s.name}</b><span className="block text-[13px] text-muted">{s.title}</span></span>
                <Badge tone={s.open_tasks > 2 ? 'warn' : 'progress'}>{s.open_tasks} open task{s.open_tasks === 1 ? '' : 's'}</Badge>
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Or award to a contractor" htmlFor="ctr">
          <Select id="ctr" value={contractor} onChange={(e) => setContractor(e.target.value ? Number(e.target.value) : '')}>
            <option value="">No contractor</option>
            {assignable.data?.contractors.map((c) => <option key={c.id} value={c.id}>{c.company_name} — {c.specialization} (★ {c.rating})</option>)}
          </Select>
        </Field>
        <Field label="Note for the team (optional)" htmlFor="anote"><Input id="anote" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </Modal>

      <Modal open={modal === 'progress'} onClose={() => setModal(null)} title="Update progress"
        footer={<Button onClick={() => prog.mutate()} loading={prog.isPending}>Save</Button>}>
        <Field label={`Progress: ${progress}%`} htmlFor="pr"><input id="pr" type="range" min={0} max={95} step={5} value={progress} onChange={(e) => setProgress(Number(e.target.value))} className="w-full accent-[#315C49]" /></Field>
        <Field label="Note (optional)" htmlFor="pn"><Textarea id="pn" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </Modal>

      <Modal open={modal === 'block'} onClose={() => setModal(null)} title="Report an obstacle"
        footer={<Button variant="danger" onClick={() => act.mutate('block')} loading={act.isPending} disabled={!note.trim()}>Report obstacle</Button>}>
        <p className="text-sm text-muted">Your supervisor is notified immediately and the work is marked as blocked.</p>
        <Field label="What is stopping the work?" htmlFor="bn"><Textarea id="bn" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Standing water around the pole — unsafe for electrical work." /></Field>
      </Modal>

      <Modal open={modal === 'resource'} onClose={() => setModal(null)} title="Request additional resources"
        footer={<Button onClick={() => resource.mutate()} loading={resource.isPending} disabled={!note.trim()}>Send request</Button>}>
        <Field label="What do you need?" htmlFor="rn"><Textarea id="rn" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Dewatering pump and two more workers." /></Field>
      </Modal>

      <Modal open={modal === 'verify'} onClose={() => setModal(null)} title="Request supervisor verification"
        footer={<Button variant="accent" onClick={() => verifyReq.mutate()} loading={verifyReq.isPending}>Send for verification</Button>}>
        <EvidenceGallery items={wo.evidence} />
        <Field label="Completion note" htmlFor="cn"><Textarea id="cn" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Work completed. Drain cleared and water flowing." /></Field>
      </Modal>

      <Modal open={modal === 'evidence'} onClose={() => setModal(null)} title="Upload a photo"
        footer={<Button onClick={() => fileRef.current?.click()} loading={upload.isPending}><Camera size={16} /> Choose photo</Button>}>
        <Field label="Type" htmlFor="ek"><Select id="ek" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="before">Before work</option><option value="after">After work (completion)</option><option value="photo">Progress photo</option><option value="document">Document (PDF)</option>
        </Select></Field>
        <Field label="Caption (optional)" htmlFor="ec"><Input id="ec" value={caption} onChange={(e) => setCaption(e.target.value)} /></Field>
        <input ref={fileRef} type="file" hidden accept="image/jpeg,image/png,image/webp,application/pdf" capture="environment"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = '' }} />
        <p className="text-[12.5px] text-muted">Sample photos for the demo are in <code>docs/demo-assets/</code>.</p>
      </Modal>
    </div>
  )
}
