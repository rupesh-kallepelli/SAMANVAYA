import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Building2, Gauge, HardHat, Landmark, LayoutDashboard, Settings, UserRound, Users } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { CommunityIllustration, Logo } from '../components/Logo'
import { Button, ErrorNote, Field, Input } from '../components/ui'
import { api } from '../lib/api'
import { homeFor, useAuth } from '../lib/auth'
import type { RoleKey } from '../lib/types'

interface DemoAccount { email: string; name: string; role: RoleKey; role_name: string; title: string; department: string | null; contractor: string | null }

const ROLE_ICON: Record<RoleKey, ReactNode> = {
  citizen: <UserRound size={20} />, field_employee: <HardHat size={20} />, dept_supervisor: <Users size={20} />,
  dept_admin: <LayoutDashboard size={20} />, contractor: <Building2 size={20} />, command_operator: <Gauge size={20} />,
  municipal_admin: <Landmark size={20} />, system_admin: <Settings size={20} />,
}

const DEMO_STEPS = [
  ['Asha Reddy', 'Citizen', 'Report the waterlogging problem to the assistant'],
  ['Meena Joshi / Arjun Nair', 'Supervisors', 'Assign the drainage and streetlight work orders'],
  ['Ravi Kumar / Imran Khan', 'Field employees', 'Start work, upload a photo, request verification'],
  ['Meena Joshi / Arjun Nair', 'Supervisors', 'Verify the photos and close the work'],
  ['Farah Ali', 'Command centre', 'Watch the whole lifecycle; ask the assistant about it'],
]

export default function Login() {
  const { login, demoLogin } = useAuth()
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const demo = useQuery({ queryKey: ['demo-accounts'], queryFn: () => api.get<{ enabled: boolean; password_hint: string; accounts: DemoAccount[] }>('/api/auth/demo-accounts') })

  const go = async (fn: () => Promise<{ role: RoleKey }>, key: string) => {
    setError(null)
    setBusy(key)
    try {
      const u = await fn()
      nav(homeFor(u.role), { replace: true })
    } catch (e) {
      setError(e)
    } finally {
      setBusy(null)
    }
  }
  const onSubmit = (e: FormEvent) => { e.preventDefault(); go(() => login(email, password), 'form') }

  return (
    <div className="min-h-screen bg-ivory">
      <div className="mx-auto grid max-w-6xl gap-8 px-4 py-8 sm:px-8 lg:grid-cols-[1fr_1.15fr] lg:py-14">
        <div className="flex flex-col">
          <Logo />
          <h1 className="mt-10 text-4xl font-semibold leading-tight sm:text-5xl">One City.<br />One Connected Intelligence.</h1>
          <p className="mt-4 max-w-md text-lg text-muted">
            SAMANVAYA connects residents, field teams, departments and contractors so a problem reported once reaches every team that needs to act — and everyone can see it get fixed.
          </p>
          <CommunityIllustration className="mt-8 w-full max-w-md" />
          <div className="mt-8 rounded-2xl border border-line bg-white p-5">
            <h2 className="text-lg font-semibold">Judge walkthrough · about 5 minutes</h2>
            <ol className="mt-3 space-y-2.5">
              {DEMO_STEPS.map(([who, role, what], i) => (
                <li key={i} className="flex gap-3 text-[14.5px]">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sage text-[13px] font-bold text-forest">{i + 1}</span>
                  <span><b>{who}</b> <span className="text-muted">({role})</span> — {what}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>

        <div className="space-y-6">
          <section className="rounded-2xl border border-line bg-white p-5 sm:p-6">
            <h2 className="text-xl font-semibold">Explore as a demo user</h2>
            <p className="mt-1 text-sm text-muted">One click — no registration. All people, places and records are fictional. {demo.data?.password_hint}</p>
            <ErrorNote error={error} />
            <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
              {demo.data?.accounts.map((a) => (
                <button key={a.email} onClick={() => go(() => demoLogin(a.email), a.email)} disabled={!!busy}
                  className="group flex items-start gap-3 rounded-xl border border-line bg-ivory p-3.5 text-left transition-colors hover:border-forest/50 hover:bg-sage/30 disabled:opacity-60 cursor-pointer">
                  <span className="mt-0.5 rounded-lg bg-white p-2 text-forest shadow-sm">{ROLE_ICON[a.role]}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-semibold text-terracotta-dark">{a.role_name}</span>
                    <span className="block font-semibold">{a.name}</span>
                    <span className="block truncate text-[13px] text-muted">{a.department ?? a.contractor ?? a.title}</span>
                  </span>
                  <ArrowRight size={16} className="mt-1 text-muted transition-transform group-hover:translate-x-0.5" />
                </button>
              ))}
            </div>
            {demo.isError && <p className="mt-3 text-sm text-danger">Can't reach the server. Start the backend (see README) and reload.</p>}
          </section>

          <section className="rounded-2xl border border-line bg-white p-5 sm:p-6">
            <h2 className="text-lg font-semibold">Sign in with email</h2>
            <form onSubmit={onSubmit} className="mt-4 space-y-4">
              <Field label="Email" htmlFor="email"><Input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
              <Field label="Password" htmlFor="password"><Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
              <Button type="submit" loading={busy === 'form'} className="w-full">Sign in</Button>
            </form>
            <p className="mt-3 text-center text-sm text-muted">New resident? <a href="/register" className="font-semibold text-forest underline">Create an account</a></p>
          </section>
        </div>
      </div>
    </div>
  )
}
