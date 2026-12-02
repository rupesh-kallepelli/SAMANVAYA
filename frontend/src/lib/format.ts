export const STATUS_LABEL: Record<string, string> = {
  reported: 'Reported',
  triaged: 'Sent to teams',
  in_progress: 'In progress',
  resolved: 'Resolved',
  closed: 'Closed',
  rejected: 'Rejected',
  duplicate: 'Duplicate',
  created: 'Awaiting assignment',
  assigned: 'Assigned',
  accepted: 'Accepted',
  paused: 'Paused',
  blocked: 'Blocked',
  pending_verification: 'Awaiting verification',
  completed: 'Completed',
  cancelled: 'Cancelled',
  pending: 'Pending',
  approved: 'Approved',
  submitted: 'Submitted',
  under_review: 'Under review',
}

export type Tone = 'neutral' | 'info' | 'progress' | 'ok' | 'warn' | 'danger'

export function statusTone(status: string): Tone {
  if (['resolved', 'closed', 'completed', 'approved'].includes(status)) return 'ok'
  if (['blocked', 'rejected'].includes(status)) return 'danger'
  if (['pending_verification', 'paused', 'pending', 'under_review'].includes(status)) return 'warn'
  if (['in_progress', 'accepted', 'assigned', 'triaged'].includes(status)) return 'progress'
  if (['created', 'reported', 'submitted'].includes(status)) return 'info'
  return 'neutral'
}

export const PRIORITY_LABEL: Record<string, string> = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low' }

export function priorityTone(p: string): Tone {
  return p === 'critical' ? 'danger' : p === 'high' ? 'warn' : p === 'medium' ? 'info' : 'neutral'
}

export const CATEGORY_LABEL: Record<string, string> = {
  drainage: 'Blocked drain',
  waterlogging: 'Waterlogging',
  streetlight: 'Streetlight',
  fallen_pole: 'Fallen / leaning pole',
  road_damage: 'Pothole / road damage',
  footpath: 'Broken footpath',
  tree_fall: 'Fallen tree',
  water_supply: 'No water / leak',
  water_quality: 'Dirty / contaminated water',
  sewerage: 'Sewer overflow',
  open_manhole: 'Open manhole',
  garbage: 'Garbage not cleared',
  illegal_dumping: 'Illegal dumping / debris',
  burning_waste: 'Burning garbage',
  public_health: 'Public health',
  mosquito: 'Mosquito breeding',
  stray_animals: 'Stray dogs / animals',
  dead_animal: 'Dead animal',
  public_toilet: 'Public toilet',
  noise: 'Noise nuisance',
  air_pollution: 'Dust / smoke',
  park: 'Park / playground',
  encroachment: 'Encroachment',
  illegal_construction: 'Illegal construction',
  unsafe_building: 'Dangerous building',
  street_vendor: 'Footpath vending',
  traffic_signal: 'Traffic signal (police)',
  power_outage: 'Power cut (electricity board)',
  other: 'Something else',
}

/** Issue areas shown to citizens; keys are i18n keys (see locales.json). */
export const CATEGORY_GROUPS: { key: string; categories: string[] }[] = [
  { key: 'grpDrains', categories: ['drainage', 'waterlogging'] },
  { key: 'grpLights', categories: ['streetlight', 'fallen_pole'] },
  { key: 'grpRoads', categories: ['road_damage', 'footpath', 'tree_fall'] },
  { key: 'grpWater', categories: ['water_supply', 'water_quality', 'sewerage', 'open_manhole'] },
  { key: 'grpWaste', categories: ['garbage', 'illegal_dumping', 'burning_waste'] },
  { key: 'grpHealth', categories: ['mosquito', 'stray_animals', 'dead_animal', 'public_toilet', 'noise', 'air_pollution', 'public_health'] },
  { key: 'grpParks', categories: ['park'] },
  { key: 'grpBuildings', categories: ['encroachment', 'illegal_construction', 'unsafe_building', 'street_vendor'] },
  { key: 'grpOther', categories: ['traffic_signal', 'power_outage', 'other'] },
]

export const ROLE_LABEL: Record<string, string> = {
  citizen: 'Citizen',
  field_employee: 'Field employee',
  dept_supervisor: 'Department supervisor',
  dept_admin: 'Department administrator',
  contractor: 'Contractor',
  command_operator: 'Command-centre operator',
  municipal_admin: 'Municipal administrator',
  system_admin: 'System administrator',
}

export function label(map: Record<string, string>, key: string) {
  return map[key] ?? key.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}

function parse(d: string) {
  return new Date(d.endsWith('Z') || d.includes('+') ? d : d + 'Z')
}

export function timeAgo(d: string | null | undefined): string {
  if (!d) return ''
  const s = Math.round((Date.now() - parse(d).getTime()) / 1000)
  if (s < 45) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  if (s < 86400 * 7) return `${Math.round(s / 86400)} d ago`
  return parse(d).toLocaleDateString()
}

export function dateTime(d: string | null | undefined): string {
  if (!d) return '—'
  return parse(d).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function dueIn(d: string | null | undefined): string {
  if (!d) return ''
  const h = (parse(d).getTime() - Date.now()) / 3600000
  if (h < 0) return `overdue by ${Math.abs(h) < 24 ? Math.round(-h) + ' h' : Math.round(-h / 24) + ' d'}`
  return `due in ${h < 24 ? Math.round(h) + ' h' : Math.round(h / 24) + ' d'}`
}
