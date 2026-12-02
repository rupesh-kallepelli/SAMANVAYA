import clsx from 'clsx'
import { MapPin, MapPinOff } from 'lucide-react'

export interface CallLocation { state: 'off' | 'asking' | 'on' | 'denied' | 'unavailable'; label?: string; inArea?: boolean; km?: number; accuracy?: number }

/** Shows what location the assistant can use during a voice call, with a tap to share or stop sharing. */
export function LocationChip({ location, sharing, onToggle }: { location: CallLocation; sharing: boolean; onToggle: () => void }) {
  const text = !sharing ? 'Location not shared — tap to share'
    : location.state === 'asking' ? 'Asking for your location…'
    : location.state === 'denied' ? 'Location blocked by the browser — say a landmark instead'
    : location.state === 'unavailable' ? 'Location unavailable — say a landmark instead'
    : location.state === 'on' && location.inArea === false ? `You are ${location.km} km outside Navapur — say the place instead`
    : location.state === 'on' ? `Sharing location · ${location.label}${location.accuracy && location.accuracy > 100 ? ` (±${Math.round(location.accuracy)} m)` : ''}`
    : 'Share location'
  const warn = sharing && (location.state === 'denied' || location.state === 'unavailable' || (location.state === 'on' && location.inArea === false))
  return (
    <button type="button" onClick={onToggle} aria-pressed={sharing}
      title={sharing ? 'The assistant can use where you are when you say "here". Tap to stop sharing.' : 'Let the assistant use your current location during this call'}
      className={clsx('inline-flex max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] font-semibold cursor-pointer',
        warn ? 'bg-terracotta/30 text-ivory' : sharing && location.state === 'on' ? 'bg-sage/25 text-ivory' : 'bg-ivory/10 text-sage')}>
      {sharing ? <MapPin size={13} className="shrink-0" /> : <MapPinOff size={13} className="shrink-0" />}
      <span className="truncate">{text}</span>
    </button>
  )
}
