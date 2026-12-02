import clsx from 'clsx'
import { X } from 'lucide-react'
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'
import { label, PRIORITY_LABEL, priorityTone, STATUS_LABEL, statusTone, type Tone } from '../lib/format'

/* ---------------------------------------------------------------- Button */
type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'accent'
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-forest text-ivory hover:bg-forest-dark disabled:bg-forest/50',
  accent: 'bg-terracotta text-white hover:bg-terracotta-dark disabled:bg-terracotta/50',
  secondary: 'bg-white text-charcoal border border-line hover:bg-sand disabled:opacity-60',
  ghost: 'text-forest hover:bg-sage/60 disabled:opacity-50',
  danger: 'bg-white text-danger border border-danger/30 hover:bg-danger/5 disabled:opacity-50',
}

export function Button({
  variant = 'primary', size = 'md', loading, className, children, ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' | 'lg'; loading?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || loading}
      className={clsx(
        'inline-flex items-center justify-center gap-2 rounded-lg font-semibold transition-colors cursor-pointer disabled:cursor-not-allowed',
        size === 'sm' && 'px-3 py-1.5 text-sm',
        size === 'md' && 'px-4 py-2.5 text-[15px]',
        size === 'lg' && 'px-5 py-3.5 text-base',
        VARIANTS[variant],
        className,
      )}
    >
      {loading && <Spinner className="h-4 w-4" />}
      {children}
    </button>
  )
}

/* ---------------------------------------------------------------- Card */
export function Card({ className, children, as: As = 'section' }: { className?: string; children: ReactNode; as?: 'section' | 'div' | 'article' }) {
  return <As className={clsx('rounded-[var(--radius-card)] border border-line bg-white shadow-[var(--shadow-card)]', className)}>{children}</As>
}

export function CardHeader({ title, subtitle, action, icon }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
      <div className="flex items-start gap-3 min-w-0">
        {icon && <span className="mt-0.5 text-forest">{icon}</span>}
        <div className="min-w-0">
          <h2 className="text-lg font-semibold leading-tight">{title}</h2>
          {subtitle && <p className="mt-0.5 text-sm text-muted">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  )
}

/* ---------------------------------------------------------------- Badges */
const TONES: Record<Tone, string> = {
  neutral: 'bg-sand text-charcoal',
  info: 'bg-[#e3edf3] text-info',
  progress: 'bg-sage text-forest-dark',
  ok: 'bg-[#dfeedd] text-ok',
  warn: 'bg-[#f6ead2] text-[#8a5a12]',
  danger: 'bg-[#f6dcd7] text-danger',
}

export function Badge({ tone = 'neutral', children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={clsx('inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[13px] font-semibold', TONES[tone], className)}>
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const tone = statusTone(status)
  return (
    <Badge tone={tone}>
      <span aria-hidden className={clsx('h-1.5 w-1.5 rounded-full', {
        'bg-ok': tone === 'ok', 'bg-danger': tone === 'danger', 'bg-warn': tone === 'warn',
        'bg-forest': tone === 'progress', 'bg-info': tone === 'info', 'bg-muted': tone === 'neutral',
      })} />
      {label(STATUS_LABEL, status)}
    </Badge>
  )
}

export function PriorityBadge({ priority }: { priority: string }) {
  return <Badge tone={priorityTone(priority)}>{label(PRIORITY_LABEL, priority)} priority</Badge>
}

export function DemoTag({ children = 'Demo data' }: { children?: ReactNode }) {
  return <span className="rounded border border-dashed border-muted/50 px-1.5 py-px text-[11px] font-semibold text-muted">{children}</span>
}

export function SimulatedTag() {
  return <span className="rounded bg-terracotta-light px-1.5 py-px text-[11px] font-bold text-terracotta-dark">SIMULATED</span>
}

/* ---------------------------------------------------------------- Form fields */
export function Field({ label: text, hint, error, children, htmlFor }: { label: string; hint?: string; error?: string; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={htmlFor} className="block text-sm font-semibold text-charcoal">{text}</label>
      {children}
      {hint && !error && <p className="text-[13px] text-muted">{hint}</p>}
      {error && <p className="text-[13px] font-medium text-danger" role="alert">{error}</p>}
    </div>
  )
}

const inputCls = 'w-full rounded-lg border border-line bg-white px-3 py-2.5 text-[15px] text-charcoal placeholder:text-muted/70 focus:border-forest focus:outline-none focus:ring-2 focus:ring-sage'

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={clsx(inputCls, props.className)} />
}
export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={clsx(inputCls, 'min-h-[90px]', props.className)} />
}
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={clsx(inputCls, 'pr-8', props.className)} />
}

/* ---------------------------------------------------------------- Misc */
export function Spinner({ className }: { className?: string }) {
  return (
    <svg className={clsx('animate-spin', className ?? 'h-5 w-5')} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}

export function Loading({ text = 'Loading…' }: { text?: string }) {
  return (
    <div className="flex items-center gap-3 p-8 text-muted" role="status">
      <Spinner /> {text}
    </div>
  )
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null
  return (
    <div role="alert" className="rounded-lg border border-danger/25 bg-[#fbeeeb] px-4 py-3 text-sm text-danger">
      {error instanceof Error ? error.message : String(error)}
    </div>
  )
}

export function EmptyState({ title, body, action, icon }: { title: string; body?: string; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      {icon && <div className="mb-1 text-forest/60">{icon}</div>}
      <p className="font-semibold">{title}</p>
      {body && <p className="max-w-sm text-sm text-muted">{body}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function Progress({ value, tone = 'forest' }: { value: number; tone?: 'forest' | 'terracotta' }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-sand" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      <div className={clsx('h-full rounded-full', tone === 'forest' ? 'bg-forest' : 'bg-terracotta')} style={{ width: `${value}%` }} />
    </div>
  )
}

export function Stat({ label: text, value, hint, tone, icon }: { label: string; value: ReactNode; hint?: ReactNode; tone?: 'danger' | 'warn' | 'ok'; icon?: ReactNode }) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-muted">{text}</p>
        {icon && <span className="text-muted">{icon}</span>}
      </div>
      <p className={clsx('mt-1 font-serif text-3xl font-semibold tabular-nums',
        tone === 'danger' && 'text-danger', tone === 'warn' && 'text-[#8a5a12]', tone === 'ok' && 'text-ok')}>{value}</p>
      {hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}
    </Card>
  )
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { value: T; label: ReactNode }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto rounded-lg bg-sand p-1">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value} onClick={() => onChange(t.value)}
          className={clsx('whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-semibold transition-colors cursor-pointer',
            value === t.value ? 'bg-white text-forest shadow-sm' : 'text-muted hover:text-charcoal')}>
          {t.label}
        </button>
      ))}
    </div>
  )
}

/* ---------------------------------------------------------------- Modal (accessible dialog) */
export function Modal({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement as HTMLElement | null
    ref.current?.querySelector<HTMLElement>('input,textarea,select,button')?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      prev?.focus()
    }
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-[1000] flex items-end justify-center bg-charcoal/40 p-0 sm:items-center sm:p-4" onMouseDown={onClose}>
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={id} onMouseDown={(e) => e.stopPropagation()}
        className={clsx('max-h-[92vh] w-full overflow-y-auto rounded-t-2xl bg-ivory shadow-xl sm:rounded-2xl', wide ? 'sm:max-w-2xl' : 'sm:max-w-md')}>
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <h2 id={id} className="text-lg font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="rounded-md p-1 text-muted hover:bg-sand cursor-pointer"><X size={20} /></button>
        </div>
        <div className="space-y-4 px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- Toasts */
type ToastItem = { id: number; text: string; tone: 'ok' | 'error' }
const ToastCtx = createContext<(text: string, tone?: 'ok' | 'error') => void>(() => {})

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const push = useCallback((text: string, tone: 'ok' | 'error' = 'ok') => {
    const id = Date.now() + Math.random()
    setItems((s) => [...s, { id, text, tone }])
    setTimeout(() => setItems((s) => s.filter((t) => t.id !== id)), 4500)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 left-1/2 z-[1100] flex w-[min(92vw,420px)] -translate-x-1/2 flex-col gap-2" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={clsx('pointer-events-auto rounded-lg px-4 py-3 text-sm font-medium shadow-lg',
            t.tone === 'ok' ? 'bg-forest text-ivory' : 'bg-danger text-white')}>{t.text}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}
export const useToast = () => useContext(ToastCtx)

/* ---------------------------------------------------------------- Page header */
export function PageHeader({ title, subtitle, action, eyebrow }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-sm font-semibold text-terracotta-dark">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold sm:text-[28px]">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-muted">{subtitle}</p>}
      </div>
      {action && <div className="flex flex-wrap gap-2">{action}</div>}
    </div>
  )
}
