import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Logo } from '../components/Logo'
import { Button, ErrorNote, Field, Input, Select } from '../components/ui'
import { api, setToken } from '../lib/api'
import { useAuth } from '../lib/auth'
import { LANGUAGES } from '../lib/i18n'

export default function Register() {
  const { refresh } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ full_name: '', email: '', password: '', phone: '', preferred_language: 'en', address: '' })
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await api.post<{ access_token: string }>('/api/auth/register', f)
      setToken(r.access_token)
      await refresh()
      nav('/citizen', { replace: true })
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-md px-4 py-10">
      <Logo />
      <h1 className="mt-8 text-3xl font-semibold">Create your resident account</h1>
      <p className="mt-1 text-muted">Report problems, request services and follow every update.</p>
      <form onSubmit={submit} className="mt-6 space-y-4 rounded-2xl border border-line bg-white p-5">
        <ErrorNote error={error} />
        <Field label="Full name" htmlFor="n"><Input id="n" value={f.full_name} onChange={set('full_name')} required minLength={2} /></Field>
        <Field label="Email" htmlFor="e"><Input id="e" type="email" value={f.email} onChange={set('email')} required /></Field>
        <Field label="Password" htmlFor="p" hint="At least 8 characters"><Input id="p" type="password" value={f.password} onChange={set('password')} required minLength={8} /></Field>
        <Field label="Phone (optional)" htmlFor="ph"><Input id="ph" value={f.phone} onChange={set('phone')} /></Field>
        <Field label="Home address or landmark" htmlFor="a" hint="Used when you say “near my street”. Try “Lakshmi Nagar”."><Input id="a" value={f.address} onChange={set('address')} /></Field>
        <Field label="Preferred language" htmlFor="l">
          <Select id="l" value={f.preferred_language} onChange={set('preferred_language')}>
            {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </Select>
        </Field>
        <Button type="submit" loading={busy} className="w-full">Create account</Button>
        <p className="text-center text-sm text-muted">Already registered? <Link to="/login" className="font-semibold text-forest underline">Sign in</Link></p>
      </form>
    </div>
  )
}
