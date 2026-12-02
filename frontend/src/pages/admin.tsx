import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Building, KeyRound, Plug, ScrollText, ShieldCheck, UserPlus, Users } from 'lucide-react'
import { useState } from 'react'
import {
  Badge, Button, Card, CardHeader, Field, Input, Loading, Modal, PageHeader, Select, SimulatedTag, Tabs, useToast,
} from '../components/ui'
import { api, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { CATEGORY_LABEL, dateTime, ROLE_LABEL } from '../lib/format'
import type { Department, Me, UserBrief } from '../lib/types'

type Tab = 'users' | 'roles' | 'departments' | 'governance' | 'audit' | 'ai' | 'integrations'

export default function Admin() {
  const { can } = useAuth()
  const [tab, setTab] = useState<Tab>(can('admin.users') ? 'users' : 'audit')
  const tabs: { value: Tab; label: React.ReactNode }[] = [
    ...(can('admin.users') ? [{ value: 'users' as Tab, label: <span className="flex items-center gap-1.5"><Users size={15} />Users</span> }, { value: 'roles' as Tab, label: <span className="flex items-center gap-1.5"><KeyRound size={15} />Roles & permissions</span> }] : []),
    ...(can('admin.config') ? [{ value: 'departments' as Tab, label: <span className="flex items-center gap-1.5"><Building size={15} />Departments</span> }, { value: 'governance' as Tab, label: <span className="flex items-center gap-1.5"><ShieldCheck size={15} />Approvals & escalation</span> }] : []),
    ...(can('audit.read') ? [{ value: 'audit' as Tab, label: <span className="flex items-center gap-1.5"><ScrollText size={15} />Audit log</span> }] : []),
    ...(can('ai_logs.read') ? [{ value: 'ai' as Tab, label: <span className="flex items-center gap-1.5"><Bot size={15} />AI tool calls</span> }] : []),
    ...(can('admin.config') || can('integrations.manage') ? [{ value: 'integrations' as Tab, label: <span className="flex items-center gap-1.5"><Plug size={15} />Integrations</span> }] : []),
  ]
  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Administration & governance" title="Platform administration" subtitle="Every change made here is written to the audit log." />
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === 'users' && <UsersTab />}
      {tab === 'roles' && <RolesTab />}
      {tab === 'departments' && <DepartmentsTab />}
      {tab === 'governance' && <GovernanceTab />}
      {tab === 'audit' && <AuditTab />}
      {tab === 'ai' && <AiLogsTab />}
      {tab === 'integrations' && <IntegrationsTab />}
    </div>
  )
}

function UsersTab() {
  const qc = useQueryClient()
  const toast = useToast()
  const [role, setRole] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ email: '', full_name: '', role: 'field_employee', department_id: '', password: '', title: '' })
  const users = useQuery({ queryKey: ['admin-users', role, q], queryFn: () => api.get<Me[]>(`/api/admin/users${qs({ role, q })}`) })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get<Department[]>('/api/departments') })
  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) => api.patch(`/api/admin/users/${id}`, body),
    onSuccess: () => { toast('User updated'); qc.invalidateQueries({ queryKey: ['admin-users'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  const create = useMutation({
    mutationFn: () => api.post('/api/admin/users', { ...form, department_id: form.department_id ? Number(form.department_id) : null }),
    onSuccess: () => { toast('User created'); setOpen(false); qc.invalidateQueries({ queryKey: ['admin-users'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
        <Input aria-label="Search users" placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} className="!w-60" />
        <Select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value)} className="!w-56"><option value="">All roles</option>{Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
        <Button className="ml-auto" onClick={() => setOpen(true)}><UserPlus size={16} /> Add user</Button>
      </div>
      {users.isLoading ? <Loading /> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-left text-sm">
            <thead className="bg-ivory text-[12.5px] uppercase text-muted"><tr><th className="px-5 py-2.5">Name</th><th>Role</th><th>Department</th><th>Last sign-in</th><th>Status</th></tr></thead>
            <tbody className="divide-y divide-line">
              {users.data?.map((u) => (
                <tr key={u.id}>
                  <td className="px-5 py-3"><div className="font-semibold">{u.name}{u.is_demo && <Badge className="ml-2 !text-[11px]">demo</Badge>}</div><div className="text-muted">{u.email}</div></td>
                  <td><Select aria-label={`Role of ${u.name}`} value={u.role} onChange={(e) => update.mutate({ id: u.id, body: { role: e.target.value } })} className="!w-52 !py-1 text-sm">{Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></td>
                  <td><Select aria-label={`Department of ${u.name}`} value={u.department?.id ?? ''} onChange={(e) => update.mutate({ id: u.id, body: { department_id: Number(e.target.value) || 0 } })} className="!w-48 !py-1 text-sm">
                    <option value="">—</option>{depts.data?.filter((d) => !d.is_external).map((d) => <option key={d.id} value={d.id}>{d.code}</option>)}
                  </Select></td>
                  <td className="text-muted">{dateTime(u.last_login_at)}</td>
                  <td><button onClick={() => update.mutate({ id: u.id, body: { is_active: !u.is_active } })} className="cursor-pointer"><Badge tone={u.is_active ? 'ok' : 'danger'}>{u.is_active ? 'Active' : 'Disabled'}</Badge></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Modal open={open} onClose={() => setOpen(false)} title="Add a user" footer={<Button onClick={() => create.mutate()} loading={create.isPending}>Create</Button>}>
        <Field label="Full name" htmlFor="un"><Input id="un" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
        <Field label="Email" htmlFor="ue"><Input id="ue" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="Job title" htmlFor="ut"><Input id="ut" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        <Field label="Role" htmlFor="ur"><Select id="ur" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>{Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Department" htmlFor="ud"><Select id="ud" value={form.department_id} onChange={(e) => setForm({ ...form, department_id: e.target.value })}><option value="">—</option>{depts.data?.filter((d) => !d.is_external).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>
        <Field label="Temporary password" htmlFor="upw" hint="At least 8 characters"><Input id="upw" type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
      </Modal>
    </Card>
  )
}

function RolesTab() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const { data } = useQuery({ queryKey: ['roles'], queryFn: () => api.get<{ roles: { key: string; name: string; description: string; users: number; permissions: string[] }[]; permissions: { key: string; description: string }[] }>('/api/admin/roles') })
  const save = useMutation({
    mutationFn: ({ role, permissions }: { role: string; permissions: string[] }) => api.put(`/api/admin/roles/${role}/permissions`, { permissions }),
    onSuccess: () => { toast('Permissions saved'); qc.invalidateQueries({ queryKey: ['roles'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  if (!data) return <Loading />
  const editable = user?.role === 'system_admin'
  return (
    <Card>
      <CardHeader title="Permission matrix" subtitle={editable ? 'Click a cell to grant or revoke. Enforced on the server for every request and every AI tool call.' : 'Read-only — only system administrators can change permissions.'} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[1000px] text-sm">
          <thead className="bg-ivory text-[12px] text-muted"><tr><th className="sticky left-0 bg-ivory px-4 py-2 text-left">Permission</th>{data.roles.map((r) => <th key={r.key} className="px-2 py-2 font-semibold">{r.name}<div className="font-normal">{r.users} users</div></th>)}</tr></thead>
          <tbody className="divide-y divide-line">
            {data.permissions.map((p) => (
              <tr key={p.key}>
                <td className="sticky left-0 bg-white px-4 py-2"><code className="text-[12.5px] text-forest">{p.key}</code><div className="text-[12px] text-muted">{p.description}</div></td>
                {data.roles.map((r) => {
                  const has = r.permissions.includes(p.key)
                  return (
                    <td key={r.key} className="text-center">
                      <button disabled={!editable} aria-label={`${has ? 'Revoke' : 'Grant'} ${p.key} for ${r.name}`} aria-pressed={has}
                        onClick={() => save.mutate({ role: r.key, permissions: has ? r.permissions.filter((x) => x !== p.key) : [...r.permissions, p.key] })}
                        className={`h-6 w-6 rounded-md border ${has ? 'border-forest bg-forest text-white' : 'border-line bg-white'} ${editable ? 'cursor-pointer' : 'cursor-default'}`}>{has ? '✓' : ''}</button>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function DepartmentsTab() {
  const qc = useQueryClient()
  const toast = useToast()
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get<Department[]>('/api/departments') })
  const [edit, setEdit] = useState<Department | null>(null)
  const [isNew, setIsNew] = useState(false)
  const save = useMutation({
    mutationFn: (d: Department) => {
      const body = { code: d.code, name: d.name, description: d.description, responsibilities: d.categories, contact_email: d.contact_email, contact_phone: d.contact_phone, is_external: d.is_external, color: d.color }
      return isNew ? api.post('/api/admin/departments', body) : api.put(`/api/admin/departments/${d.id}`, body)
    },
    onSuccess: () => { toast('Department saved'); setEdit(null); qc.invalidateQueries({ queryKey: ['departments'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  return (
    <div className="space-y-3">
      <div className="flex justify-end"><Button onClick={() => { setIsNew(true); setEdit({ id: 0, code: '', name: '', color: '#315C49', is_external: false, description: '', categories: [], contact_email: '', contact_phone: '', is_simulated: false }) }}>Add department</Button></div>
      <div className="grid gap-3 md:grid-cols-2">
        {depts.data?.map((d) => (
          <Card key={d.id} className="p-5">
            <div className="flex items-start justify-between gap-2">
              <div><div className="font-semibold" style={{ color: d.color }}>{d.name}</div><div className="text-sm text-muted">{d.code} · {d.contact_phone}</div></div>
              <div className="flex items-center gap-2">{d.is_external && <Badge>External</Badge>}{d.is_simulated && <SimulatedTag />}<Button size="sm" variant="ghost" onClick={() => { setIsNew(false); setEdit(d) }}>Edit</Button></div>
            </div>
            <p className="mt-2 text-sm">{d.description}</p>
            <div className="mt-2 flex flex-wrap gap-1">{d.categories.map((c) => <Badge key={c} tone="progress" className="!text-[11.5px]">{CATEGORY_LABEL[c] ?? c}</Badge>)}</div>
          </Card>
        ))}
      </div>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={isNew ? 'New department' : `Edit ${edit?.name}`} footer={<Button onClick={() => edit && save.mutate(edit)} loading={save.isPending}>Save</Button>}>
        {edit && (
          <>
            <Field label="Code (A–Z)" htmlFor="dc"><Input id="dc" value={edit.code} disabled={!isNew} onChange={(e) => setEdit({ ...edit, code: e.target.value.toUpperCase() })} /></Field>
            <Field label="Name" htmlFor="dn"><Input id="dn" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Description" htmlFor="dd"><Input id="dd" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            <fieldset><legend className="text-sm font-semibold">Responsible for (used to route incidents)</legend>
              <div className="mt-2 flex flex-wrap gap-1.5">{Object.entries(CATEGORY_LABEL).map(([k, v]) => (
                <button type="button" key={k} aria-pressed={edit.categories.includes(k)} onClick={() => setEdit({ ...edit, categories: edit.categories.includes(k) ? edit.categories.filter((c) => c !== k) : [...edit.categories, k] })}
                  className={`rounded-full border px-2.5 py-1 text-[13px] font-semibold cursor-pointer ${edit.categories.includes(k) ? 'border-forest bg-sage' : 'border-line bg-white'}`}>{v}</button>
              ))}</div>
            </fieldset>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Phone" htmlFor="dp"><Input id="dp" value={edit.contact_phone} onChange={(e) => setEdit({ ...edit, contact_phone: e.target.value })} /></Field>
              <Field label="Email" htmlFor="de"><Input id="de" value={edit.contact_email} onChange={(e) => setEdit({ ...edit, contact_email: e.target.value })} /></Field>
            </div>
            <Field label="Colour" htmlFor="dcol"><Input id="dcol" type="color" value={edit.color} onChange={(e) => setEdit({ ...edit, color: e.target.value })} className="!h-10 !w-20 !p-1" /></Field>
          </>
        )}
      </Modal>
    </div>
  )
}

interface Gov {
  approval_rules: { kind: string; approver_roles: string[]; requires_evidence: boolean; description: string }[]
  escalation_policies: { priority: string; response_hours: number; resolution_hours: number; escalate_to_role: string; description: string }[]
  services: { key: string; name: string; description: string; sla_days: number; is_enabled: boolean }[]
  ai_guardrails: string[]
}

function GovernanceTab() {
  const qc = useQueryClient()
  const toast = useToast()
  const { data } = useQuery({ queryKey: ['governance'], queryFn: () => api.get<Gov>('/api/admin/governance') })
  const ok = () => { toast('Saved'); qc.invalidateQueries({ queryKey: ['governance'] }) }
  const fail = (e: Error) => toast(e.message, 'error')
  const rule = useMutation({ mutationFn: (r: Gov['approval_rules'][number]) => api.put(`/api/admin/approval-rules/${r.kind}`, { approver_roles: r.approver_roles, requires_evidence: r.requires_evidence }), onSuccess: ok, onError: fail })
  const esc = useMutation({ mutationFn: (p: Gov['escalation_policies'][number]) => api.put(`/api/admin/escalation-policies/${p.priority}`, p), onSuccess: ok, onError: fail })
  const svc = useMutation({ mutationFn: (s: { key: string; is_enabled?: boolean; sla_days?: number }) => api.put(`/api/admin/services/${s.key}`, s), onSuccess: ok, onError: fail })
  if (!data) return <Loading />
  const approverRoles = ['dept_supervisor', 'dept_admin', 'municipal_admin']
  return (
    <div className="space-y-5">
      <Card className="border-forest/40 p-5">
        <h2 className="flex items-center gap-2 font-semibold"><ShieldCheck size={18} className="text-forest" /> AI guardrails (enforced in code)</h2>
        <ul className="mt-2 space-y-1 text-[14.5px]">{data.ai_guardrails.map((g) => <li key={g}>• {g}</li>)}</ul>
      </Card>
      <Card>
        <CardHeader title="Approval rules" subtitle="Who may decide each type of request" />
        <div className="divide-y divide-line">
          {data.approval_rules.map((r) => (
            <div key={r.kind} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
              <div><div className="font-semibold capitalize">{r.kind.replace(/_/g, ' ')}</div><div className="text-sm text-muted">{r.description}</div></div>
              <div className="flex flex-wrap items-center gap-3 text-sm">
                {approverRoles.map((ar) => (
                  <label key={ar} className="flex items-center gap-1.5"><input type="checkbox" className="accent-[#315C49]" checked={r.approver_roles.includes(ar)}
                    onChange={() => rule.mutate({ ...r, approver_roles: r.approver_roles.includes(ar) ? r.approver_roles.filter((x) => x !== ar) : [...r.approver_roles, ar] })} />{ROLE_LABEL[ar]}</label>
                ))}
                <label className="flex items-center gap-1.5 font-semibold"><input type="checkbox" className="accent-[#315C49]" checked={r.requires_evidence} onChange={() => rule.mutate({ ...r, requires_evidence: !r.requires_evidence })} />Needs evidence</label>
              </div>
            </div>
          ))}
        </div>
      </Card>
      <Card>
        <CardHeader title="Escalation policies" subtitle="Service levels by priority" />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="bg-ivory text-[12.5px] uppercase text-muted"><tr><th className="px-5 py-2">Priority</th><th>Respond within (h)</th><th>Resolve within (h)</th><th>Escalate to</th></tr></thead>
            <tbody className="divide-y divide-line">
              {data.escalation_policies.map((p) => (
                <tr key={p.priority}>
                  <td className="px-5 py-2.5 font-semibold capitalize">{p.priority}</td>
                  <td><Input type="number" aria-label={`Response hours ${p.priority}`} defaultValue={p.response_hours} onBlur={(e) => Number(e.target.value) !== p.response_hours && esc.mutate({ ...p, response_hours: Number(e.target.value) })} className="!w-24 !py-1" /></td>
                  <td><Input type="number" aria-label={`Resolution hours ${p.priority}`} defaultValue={p.resolution_hours} onBlur={(e) => Number(e.target.value) !== p.resolution_hours && esc.mutate({ ...p, resolution_hours: Number(e.target.value) })} className="!w-24 !py-1" /></td>
                  <td><Select aria-label={`Escalate ${p.priority} to`} value={p.escalate_to_role} onChange={(e) => esc.mutate({ ...p, escalate_to_role: e.target.value })} className="!w-56 !py-1 text-sm">
                    {['dept_supervisor', 'dept_admin', 'command_operator', 'municipal_admin'].map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </Select></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card>
        <CardHeader title="Citizen services" subtitle="Services offered in the citizen app" />
        <div className="divide-y divide-line">
          {data.services.map((s) => (
            <div key={s.key} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
              <div><div className="font-semibold">{s.name}</div><div className="text-sm text-muted">{s.description}</div></div>
              <div className="flex items-center gap-3 text-sm">
                <label className="flex items-center gap-1.5">SLA <Input type="number" aria-label={`SLA days for ${s.name}`} defaultValue={s.sla_days} onBlur={(e) => Number(e.target.value) !== s.sla_days && svc.mutate({ key: s.key, sla_days: Number(e.target.value) })} className="!w-20 !py-1" /> days</label>
                <label className="flex items-center gap-1.5 font-semibold"><input type="checkbox" className="accent-[#315C49]" checked={s.is_enabled} onChange={() => svc.mutate({ key: s.key, is_enabled: !s.is_enabled })} />Enabled</label>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}

interface AuditRow { id: number; actor: UserBrief | null; action: string; entity_type: string; entity_id: string; details: Record<string, unknown>; via_ai: boolean; ip_address: string; created_at: string }

function AuditTab() {
  const [action, setAction] = useState('')
  const [viaAi, setViaAi] = useState('')
  const { data, isLoading } = useQuery({ queryKey: ['audit', action, viaAi], queryFn: () => api.get<{ total: number; items: AuditRow[] }>(`/api/admin/audit-logs${qs({ action, via_ai: viaAi, limit: 200 })}`) })
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
        <Input aria-label="Filter by action" placeholder="Filter action, e.g. approval" value={action} onChange={(e) => setAction(e.target.value)} className="!w-64" />
        <Select aria-label="Origin" value={viaAi} onChange={(e) => setViaAi(e.target.value)} className="!w-52"><option value="">All origins</option><option value="true">Via AI tools</option><option value="false">Direct user actions</option></Select>
        <span className="ml-auto text-sm text-muted">{data?.total ?? 0} entries</span>
      </div>
      {isLoading ? <Loading /> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-left text-sm">
            <thead className="bg-ivory text-[12.5px] uppercase text-muted"><tr><th className="px-5 py-2">When</th><th>Who</th><th>Action</th><th>Record</th><th>Details</th></tr></thead>
            <tbody className="divide-y divide-line">
              {data?.items.map((a) => (
                <tr key={a.id} className="align-top">
                  <td className="whitespace-nowrap px-5 py-2.5 text-muted">{dateTime(a.created_at)}</td>
                  <td className="py-2.5">{a.actor?.name ?? 'system'}<div className="text-[12px] text-muted">{a.actor ? ROLE_LABEL[a.actor.role] : ''}</div></td>
                  <td className="py-2.5"><code className="text-forest">{a.action}</code>{a.via_ai && <Badge className="ml-1.5 !text-[11px]" tone="info">via AI</Badge>}</td>
                  <td className="py-2.5">{a.entity_type} {a.entity_id}</td>
                  <td className="max-w-sm py-2.5 pr-4"><code className="break-all text-[12px] text-muted">{JSON.stringify(a.details)}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

interface ToolLog { id: number; tool: string; user: UserBrief | null; arguments: Record<string, unknown>; result: Record<string, unknown>; status: string; error: string; provider: string; duration_ms: number; created_at: string }

function AiLogsTab() {
  const [status, setStatus] = useState('')
  const [tool, setTool] = useState('')
  const [open, setOpen] = useState<ToolLog | null>(null)
  const { data, isLoading } = useQuery({ queryKey: ['ai-logs', status, tool], queryFn: () => api.get<{ total: number; stats: Record<string, number>; items: ToolLog[] }>(`/api/admin/ai-tool-logs${qs({ status, tool, limit: 200 })}`) })
  const tools = ['search_municipal_knowledge', 'get_nearby_assets', 'check_existing_incidents', 'create_incident', 'create_work_order', 'get_department_contacts', 'assign_work_order', 'update_work_status', 'submit_evidence', 'request_approval', 'get_incident_timeline', 'get_department_status', 'notify_citizen']
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {['ok', 'pending_confirmation', 'denied', 'invalid', 'error'].map((s) => (
          <Card key={s} className="p-4"><div className="text-sm text-muted">{s.replace('_', ' ')}</div><div className="font-serif text-2xl font-semibold">{data?.stats[s] ?? 0}</div></Card>
        ))}
      </div>
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
          <Select aria-label="Tool" value={tool} onChange={(e) => setTool(e.target.value)} className="!w-64"><option value="">All tools</option>{tools.map((t) => <option key={t}>{t}</option>)}</Select>
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="!w-48"><option value="">All results</option>{['ok', 'pending_confirmation', 'denied', 'invalid', 'error'].map((s) => <option key={s}>{s}</option>)}</Select>
          <span className="ml-auto text-sm text-muted">{data?.total ?? 0} calls · every call is validated, authorised and logged</span>
        </div>
        {isLoading ? <Loading /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead className="bg-ivory text-[12.5px] uppercase text-muted"><tr><th className="px-5 py-2">When</th><th>Tool</th><th>User</th><th>Result</th><th>Provider</th><th>ms</th></tr></thead>
              <tbody className="divide-y divide-line">
                {data?.items.map((l) => (
                  <tr key={l.id} className="cursor-pointer hover:bg-ivory" onClick={() => setOpen(l)}>
                    <td className="whitespace-nowrap px-5 py-2.5 text-muted">{dateTime(l.created_at)}</td>
                    <td><code className="text-forest">{l.tool}</code></td>
                    <td>{l.user?.name}</td>
                    <td><Badge tone={l.status === 'ok' ? 'ok' : l.status === 'pending_confirmation' ? 'warn' : 'danger'}>{l.status}</Badge>{l.error && <div className="mt-0.5 max-w-xs truncate text-[12px] text-danger">{l.error}</div>}</td>
                    <td className="text-muted">{l.provider}</td>
                    <td className="tabular-nums text-muted">{l.duration_ms}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Modal open={!!open} onClose={() => setOpen(null)} title={open?.tool ?? ''} wide>
        <div><div className="text-sm font-semibold">Arguments (validated)</div><pre className="mt-1 overflow-x-auto rounded-lg bg-white p-3 text-[12px]">{JSON.stringify(open?.arguments, null, 2)}</pre></div>
        <div><div className="text-sm font-semibold">Structured result</div><pre className="mt-1 max-h-80 overflow-auto rounded-lg bg-white p-3 text-[12px]">{JSON.stringify(open?.result, null, 2)}</pre></div>
      </Modal>
    </div>
  )
}

interface Integration { key: string; name: string; kind: string; status: string; is_simulated: boolean; description: string; config: Record<string, unknown>; updated_at: string }

function IntegrationsTab() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const { data } = useQuery({ queryKey: ['integrations'], queryFn: () => api.get<Integration[]>('/api/admin/integrations') })
  const toggle = useMutation({
    mutationFn: (i: Integration) => api.patch(`/api/admin/integrations/${i.key}`, { status: i.status === 'active' ? 'inactive' : 'active' }),
    onSuccess: () => { toast('Integration updated'); qc.invalidateQueries({ queryKey: ['integrations'] }) },
    onError: (e: Error) => toast(e.message, 'error'),
  })
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {data?.map((i) => (
        <Card key={i.key} className="p-5">
          <div className="flex items-start justify-between gap-2">
            <div><div className="font-semibold">{i.name}</div><div className="text-sm text-muted">{i.kind.replace('_', ' ')}</div></div>
            <div className="flex items-center gap-2">{i.is_simulated && <SimulatedTag />}<Badge tone={i.status === 'active' ? 'ok' : i.status === 'demo_mode' ? 'warn' : 'neutral'}>{i.status.replace('_', ' ')}</Badge></div>
          </div>
          <p className="mt-2 text-sm">{i.description}</p>
          <pre className="mt-2 overflow-x-auto rounded-lg bg-ivory p-2 text-[12px] text-muted">{JSON.stringify(i.config)}</pre>
          {can('integrations.manage') && i.key !== 'gemini' && <Button size="sm" variant="secondary" className="mt-3" onClick={() => toggle.mutate(i)}>{i.status === 'active' ? 'Deactivate' : 'Activate'}</Button>}
          {i.key === 'gemini' && <p className="mt-3 text-[12.5px] text-muted">Configured with the server-side GEMINI_API_KEY environment variable. Keys are never sent to browsers.</p>}
        </Card>
      ))}
    </div>
  )
}
