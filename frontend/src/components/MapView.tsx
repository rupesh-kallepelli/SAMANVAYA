import L from 'leaflet'
import { useEffect } from 'react'
import { CircleMarker, MapContainer, Marker, Popup, TileLayer, useMap, useMapEvents } from 'react-leaflet'
import { Link } from 'react-router-dom'
import { CATEGORY_LABEL, label, STATUS_LABEL } from '../lib/format'
import type { Asset, IncidentBrief, WorkOrderBrief } from '../lib/types'

export const CITY_CENTER: [number, number] = [17.432, 78.449]

const PRIORITY_COLOR: Record<string, string> = { critical: '#B4483A', high: '#C97858', medium: '#3C6E8F', low: '#646B63' }
const ASSET_COLOR: Record<string, string> = {
  drain: '#2F6F8F', streetlight: '#C9A227', road: '#7A5C3E', water_main: '#3D7EA6', pump_station: '#315C49',
  sensor: '#8E44AD', manhole: '#646B63', transformer: '#B5544B',
}

const pin = (color: string) =>
  L.divIcon({
    className: '',
    iconSize: [26, 34],
    iconAnchor: [13, 33],
    html: `<svg width="26" height="34" viewBox="0 0 26 34"><path d="M13 33s11-11.2 11-19.5A11 11 0 0 0 2 13.5C2 21.8 13 33 13 33z" fill="${color}" stroke="#fff" stroke-width="2"/><circle cx="13" cy="13" r="4.2" fill="#fff"/></svg>`,
  })

function Recenter({ center }: { center?: [number, number] }) {
  const map = useMap()
  useEffect(() => {
    if (center) map.setView(center, Math.max(map.getZoom(), 16))
  }, [center, map])
  return null
}

function ClickPicker({ onPick }: { onPick: (lat: number, lng: number) => void }) {
  useMapEvents({ click: (e) => onPick(e.latlng.lat, e.latlng.lng) })
  return null
}

export function MapView({
  incidents = [], assets = [], workOrders = [], center, zoom = 14, height = 420, picked, onPick, linkBase = '/incidents',
  showAssets = true,
}: {
  incidents?: IncidentBrief[]
  assets?: Asset[]
  workOrders?: WorkOrderBrief[]
  center?: [number, number]
  zoom?: number
  height?: number | string
  picked?: [number, number] | null
  onPick?: (lat: number, lng: number) => void
  linkBase?: string
  showAssets?: boolean
}) {
  return (
    <div style={{ height }} className="overflow-hidden rounded-xl border border-line">
      <MapContainer center={center ?? CITY_CENTER} zoom={zoom} style={{ height: '100%', width: '100%' }} scrollWheelZoom>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · fictional demo overlay'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        {center && <Recenter center={center} />}
        {onPick && <ClickPicker onPick={onPick} />}
        {showAssets && assets.map((a) => (
          <CircleMarker key={`a${a.id}`} center={[a.lat, a.lng]} radius={a.type === 'sensor' || a.type === 'pump_station' ? 7 : 5}
            pathOptions={{ color: '#fff', weight: 1.5, fillColor: a.status === 'faulty' ? '#B4483A' : ASSET_COLOR[a.type] ?? '#646B63', fillOpacity: 0.9 }}>
            <Popup>
              <div className="text-sm">
                <div className="font-semibold">{a.name}</div>
                <div>{a.code} · {a.type.replace('_', ' ')} · {a.status.replace('_', ' ')}</div>
                {a.department && <div className="text-muted">{a.department.name}</div>}
                {Boolean(a.attributes?.simulated) && <div className="font-bold text-terracotta-dark">SIMULATED sensor</div>}
              </div>
            </Popup>
          </CircleMarker>
        ))}
        {workOrders.filter((w) => w.lat && w.lng).map((w) => (
          <CircleMarker key={`w${w.id}`} center={[w.lat!, w.lng!]} radius={11}
            pathOptions={{ color: w.department.color, weight: 3, fill: false, dashArray: w.status === 'blocked' ? '4 4' : undefined }} />
        ))}
        {incidents.filter((i) => i.lat && i.lng).map((i) => (
          <Marker key={`i${i.id}`} position={[i.lat!, i.lng!]} icon={pin(i.status === 'resolved' ? '#3F7D4F' : PRIORITY_COLOR[i.priority] ?? '#315C49')}>
            <Popup>
              <div className="space-y-0.5 text-sm">
                <div className="font-semibold">{i.ref} · {i.title}</div>
                <div>{i.categories.map((c) => label(CATEGORY_LABEL, c)).join(', ')}</div>
                <div>{label(STATUS_LABEL, i.status)} · {i.priority} priority</div>
                <div className="text-muted">{i.location_text}</div>
                <Link to={`${linkBase}/${i.id}`} className="font-semibold text-forest underline">Open</Link>
              </div>
            </Popup>
          </Marker>
        ))}
        {picked && <Marker position={picked} icon={pin('#C97858')} />}
      </MapContainer>
    </div>
  )
}

export function MapLegend() {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted">
      {Object.entries(PRIORITY_COLOR).map(([k, c]) => (
        <span key={k} className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full" style={{ background: c }} />{k} incident</span>
      ))}
      <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-ok" />resolved</span>
      {Object.entries(ASSET_COLOR).map(([k, c]) => (
        <span key={k} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full border border-white" style={{ background: c }} />{k.replace('_', ' ')}</span>
      ))}
    </div>
  )
}
