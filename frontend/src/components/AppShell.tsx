import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import {
  BadgeCheck, Bell, BookOpen, Building2, ClipboardList, FileText, Gauge, HardHat, Home, LayoutDashboard, LogOut,
  Map as MapIcon, Menu, MessageCircle, Repeat, Settings, Siren, TrendingUp, Users, Wrench, X,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ROLE_LABEL } from '../lib/format'
import { t } from '../lib/i18n'
import { useRealtime } from '../lib/realtime'
import type { Notification, RoleKey } from '../lib/types'
import { Logo } from './Logo'

type NavItem = { to: string; label: string; icon: ReactNode; end?: boolean }

function navFor(role: RoleKey, lang: string): NavItem[] {
  const s = 18
  const assistant = { to: role === 'citizen' ? '/citizen/assistant' : '/assistant', label: t(lang, 'assistant'), icon: <MessageCircle size={s} /> }
  const updates = { to: '/notifications', label: role === 'citizen' ? t(lang, 'notifications') : 'Notifications', icon: <Bell size={s} /> }
  const map = { to: '/map', label: 'City map', icon: <MapIcon size={s} /> }
  const knowledge = { to: '/knowledge', label: 'Knowledge', icon: <BookOpen size={s} /> }
  const incidents = { to: '/incidents', label: 'Incidents', icon: <Siren size={s} /> }
  switch (role) {
    case 'citizen':
      return [
        { to: '/citizen', label: 'Home', icon: <Home size={s} />, end: true }, assistant,
        { to: '/citizen/reports', label: t(lang, 'myReports'), icon: <ClipboardList size={s} /> },
        { to: '/citizen/services', label: t(lang, 'services'), icon: <FileText size={s} /> }, updates,
      ]
    case 'field_employee':
      return [{ to: '/field', label: 'My tasks', icon: <HardHat size={s} />, end: true }, assistant, map, updates]
    case 'dept_supervisor':
    case 'dept_admin':
      return [
        { to: '/dept', label: 'Department', icon: <LayoutDashboard size={s} />, end: true },
        { to: '/dept/work-orders', label: 'Work orders', icon: <Wrench size={s} /> },
        { to: '/dept/approvals', label: 'Approvals', icon: <BadgeCheck size={s} /> },
        { to: '/dept/team', label: 'Team', icon: <Users size={s} /> },
        ...(role === 'dept_admin' ? [{ to: '/dept/performance', label: 'Performance', icon: <TrendingUp size={s} /> }] : []),
        { to: '/dept/services', label: 'Service requests', icon: <FileText size={s} /> },
        incidents, map, assistant, knowledge, updates,
      ]
    case 'contractor':
      return [{ to: '/contractor', label: 'Work orders', icon: <Building2 size={s} />, end: true }, assistant, updates]
    case 'command_operator':
      return [{ to: '/command', label: 'Command centre', icon: <Gauge size={s} />, end: true }, incidents, map, assistant, knowledge, updates]
    case 'municipal_admin':
      return [
        { to: '/command', label: 'Command centre', icon: <Gauge size={s} />, end: true }, incidents, map,
        { to: '/dept/approvals', label: 'Approvals', icon: <BadgeCheck size={s} /> },
        { to: '/admin', label: 'Governance', icon: <Settings size={s} /> }, assistant, knowledge, updates,
      ]
    case 'system_admin':
      return [
        { to: '/admin', label: 'Administration', icon: <Settings size={s} />, end: true },
        { to: '/command', label: 'Command centre', icon: <Gauge size={s} /> }, incidents, map, knowledge, assistant, updates,
      ]
  }
}

function NavLinks({ items, onNavigate, unread }: { items: NavItem[]; onNavigate?: () => void; unread: number }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {items.map((n) => (
        <NavLink key={n.to} to={n.to} end={n.end} onClick={onNavigate}
          className={({ isActive }) => clsx('flex items-center gap-3 rounded-lg px-3 py-2.5 text-[15px] font-medium transition-colors',
            isActive ? 'bg-sage text-forest-dark' : 'text-charcoal/80 hover:bg-sand hover:text-charcoal')}>
          {n.icon}
          <span className="flex-1">{n.label}</span>
          {n.to === '/notifications' && unread > 0 && (
            <span className="rounded-full bg-terracotta px-2 text-xs font-bold text-white">{unread}</span>
          )}
        </NavLink>
      ))}
    </nav>
  )
}

export function AppShell() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  const connected = useRealtime(!!user)
  const lang = user?.profile?.preferred_language ?? 'en'
  const { data: notes } = useQuery({
    queryKey: ['notifications', 'count'],
    queryFn: () => api.get<{ unread: number; items: Notification[] }>('/api/notifications?unread_only=true'),
    enabled: !!user,
    refetchInterval: 60000,
  })
  const { data: ai } = useQuery({
    queryKey: ['ai-status'],
    queryFn: () => api.get<{ provider: string; label: string; live_ai: boolean }>('/api/assistant/status'),
    enabled: !!user,
    staleTime: 300000,
  })
  if (!user) return null
  const items = navFor(user.role, lang)
  const unread = notes?.unread ?? 0
  const mobileTabs = ['citizen', 'field_employee', 'contractor'].includes(user.role) ? items.slice(0, 5) : null

  const identity = (
    <div className="rounded-xl bg-sand/70 p-3">
      <div className="font-semibold leading-tight">{user.name}</div>
      <div className="text-[13px] text-muted">{user.profile?.title || ROLE_LABEL[user.role]}</div>
      {user.department && <div className="mt-0.5 text-[13px] text-forest">{user.department.name}</div>}
      {user.contractor && <div className="mt-0.5 text-[13px] text-forest">{user.contractor.company_name}</div>}
      <div className="mt-3 flex gap-2">
        <Link to="/login" className="inline-flex items-center gap-1.5 rounded-md bg-white px-2.5 py-1.5 text-[13px] font-semibold text-forest border border-line hover:bg-ivory">
          <Repeat size={14} /> Switch role
        </Link>
        <button onClick={logout} className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[13px] font-semibold text-muted hover:bg-white cursor-pointer">
          <LogOut size={14} /> Sign out
        </button>
      </div>
    </div>
  )

  return (
    <div className="min-h-screen lg:flex">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2">Skip to content</a>
      {/* desktop sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col gap-6 border-r border-line bg-ivory px-4 py-5 lg:flex lg:sticky lg:top-0 lg:h-screen">
        <Link to="/"><Logo /></Link>
        <div className="flex-1 overflow-y-auto"><NavLinks items={items} unread={unread} /></div>
        {identity}
      </aside>
      {/* mobile top bar */}
      <header className="sticky top-0 z-[500] flex items-center justify-between border-b border-line bg-ivory/95 px-4 py-3 backdrop-blur lg:hidden">
        <Link to="/"><Logo /></Link>
        <div className="flex items-center gap-1">
          <Link to="/notifications" aria-label={`Notifications, ${unread} unread`} className="relative rounded-lg p-2 hover:bg-sand">
            <Bell size={22} />
            {unread > 0 && <span className="absolute right-1 top-1 h-2.5 w-2.5 rounded-full bg-terracotta" />}
          </Link>
          <button onClick={() => setOpen(true)} aria-label="Open menu" className="rounded-lg p-2 hover:bg-sand cursor-pointer"><Menu size={24} /></button>
        </div>
      </header>
      {open && (
        <div className="fixed inset-0 z-[900] bg-charcoal/40 lg:hidden" onClick={() => setOpen(false)}>
          <div className="absolute right-0 top-0 flex h-full w-72 flex-col gap-5 bg-ivory p-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex justify-between"><Logo /><button aria-label="Close menu" onClick={() => setOpen(false)} className="p-1 cursor-pointer"><X /></button></div>
            <div className="flex-1 overflow-y-auto"><NavLinks items={items} unread={unread} onNavigate={() => setOpen(false)} /></div>
            {identity}
          </div>
        </div>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-sand/60 px-4 py-1.5 text-[12.5px] text-muted sm:px-8">
          <span>Fictional demo city · records marked <b>Demo data</b> are not real</span>
          <span className="flex items-center gap-1.5">
            <span className={clsx('h-2 w-2 rounded-full', ai?.live_ai ? 'bg-ok' : 'bg-warn')} />
            AI: {ai ? (ai.live_ai ? ai.label : 'Demo mode (no Gemini key)') : '…'}
          </span>
          <span className="flex items-center gap-1.5">
            <span className={clsx('h-2 w-2 rounded-full', connected ? 'bg-ok' : 'bg-muted/50')} />
            {connected ? 'Live updates on' : 'Connecting…'}
          </span>
        </div>
        <main id="main" key={loc.pathname} className={clsx('mx-auto w-full max-w-7xl px-4 py-6 sm:px-8', mobileTabs && 'pb-24 lg:pb-6')}>
          <Outlet />
        </main>
      </div>
      {mobileTabs && (
        <nav aria-label="Quick" className="fixed inset-x-0 bottom-0 z-[500] grid border-t border-line bg-white lg:hidden"
          style={{ gridTemplateColumns: `repeat(${mobileTabs.length}, minmax(0, 1fr))` }}>
          {mobileTabs.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}
              className={({ isActive }) => clsx('flex flex-col items-center gap-0.5 py-2 text-[11px] font-semibold', isActive ? 'text-forest' : 'text-muted')}>
              {n.icon}
              <span className="max-w-full truncate px-1">{n.label}</span>
            </NavLink>
          ))}
        </nav>
      )}
    </div>
  )
}
