/** SAMANVAYA mark: three people joined in coordination — two residents/workers and the city between them. */
export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden>
      <rect width="64" height="64" rx="16" fill="#315C49" />
      <g strokeLinecap="round" strokeWidth="4.5">
        <path d="M18 44c2-7 6-10 10-10" stroke="#FAF8F2" />
        <path d="M46 44c-2-7-6-10-10-10" stroke="#FAF8F2" />
        <path d="M24 22c3-4 13-4 16 0" stroke="#C97858" />
      </g>
      <circle cx="20" cy="27" r="5" fill="#FAF8F2" />
      <circle cx="44" cy="27" r="5" fill="#FAF8F2" />
      <circle cx="32" cy="15" r="5" fill="#C97858" />
      <circle cx="32" cy="38" r="4" fill="#DCE8D9" />
    </svg>
  )
}

export function Logo({ compact = false, light = false }: { compact?: boolean; light?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <LogoMark />
      {!compact && (
        <div className="leading-none">
          <div className={`font-serif text-lg font-bold tracking-wide ${light ? 'text-ivory' : 'text-forest'}`}>SAMANVAYA</div>
          <div className={`mt-0.5 text-xs ${light ? 'text-sage' : 'text-muted'}`}>समन्वय · Navapur</div>
        </div>
      )}
    </div>
  )
}

/** Hand-drawn style street scene: residents, a field worker and a streetlight — used on login and citizen home. */
export function CommunityIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 420 220" className={className} role="img" aria-label="Residents and a municipal worker on a neighbourhood street">
      <rect x="0" y="150" width="420" height="70" fill="#EEE8DC" />
      <rect x="0" y="146" width="420" height="6" fill="#DDD4C3" />
      {/* houses */}
      <path d="M20 150V92l40-28 40 28v58z" fill="#DCE8D9" />
      <rect x="48" y="112" width="22" height="38" rx="2" fill="#315C49" opacity=".85" />
      <path d="M300 150V100l35-24 35 24v50z" fill="#F3DFD5" />
      <rect x="322" y="116" width="14" height="14" rx="2" fill="#C97858" opacity=".7" />
      <rect x="342" y="116" width="14" height="14" rx="2" fill="#C97858" opacity=".7" />
      {/* tree */}
      <rect x="128" y="110" width="6" height="40" fill="#7A5C3E" />
      <circle cx="131" cy="100" r="22" fill="#4A7A63" />
      <circle cx="117" cy="110" r="14" fill="#315C49" />
      {/* streetlight */}
      <rect x="392" y="70" width="4" height="80" fill="#303630" />
      <path d="M394 72h-16" stroke="#303630" strokeWidth="4" strokeLinecap="round" />
      <circle cx="378" cy="78" r="6" fill="#F6D47A" />
      {/* resident 1 */}
      <circle cx="190" cy="98" r="10" fill="#8C5A3C" />
      <path d="M176 150v-30c0-10 6-14 14-14s14 4 14 14v30z" fill="#C97858" />
      <path d="M204 118l14-10" stroke="#8C5A3C" strokeWidth="5" strokeLinecap="round" />
      <rect x="216" y="100" width="9" height="14" rx="2" fill="#303630" />
      {/* resident 2 (child) */}
      <circle cx="160" cy="116" r="7" fill="#6B4430" />
      <path d="M150 150v-20c0-6 4-9 10-9s10 3 10 9v20z" fill="#315C49" />
      {/* worker */}
      <circle cx="262" cy="96" r="10" fill="#A26B4A" />
      <path d="M250 90c2-8 22-8 24 0z" fill="#E9B44C" />
      <path d="M248 150v-30c0-10 6-14 14-14s14 4 14 14v30z" fill="#E9B44C" />
      <path d="M252 124h20" stroke="#FAF8F2" strokeWidth="3" />
      <path d="M276 120l12 22" stroke="#303630" strokeWidth="4" strokeLinecap="round" />
      {/* connection arcs */}
      <path d="M205 80c15-14 35-14 50 0" stroke="#C97858" strokeWidth="2.5" strokeDasharray="4 6" fill="none" strokeLinecap="round" />
    </svg>
  )
}
