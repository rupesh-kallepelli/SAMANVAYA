import type { ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { Loading } from './components/ui'
import { homeFor, useAuth } from './lib/auth'
import type { RoleKey } from './lib/types'
import Admin from './pages/admin'
import { CitizenAssistant, CitizenHome, CitizenIncident, CitizenReportForm, CitizenReports, CitizenServices } from './pages/citizen'
import { CityMap, CommandCentre, IncidentList, IncidentView } from './pages/command'
import { Knowledge, NotFound, Notifications, StaffAssistant } from './pages/common'
import Login from './pages/Login'
import Register from './pages/Register'
import {
  Approvals, ContractorHome, DeptDashboard, DeptServiceRequests, DeptWorkOrders, FieldInbox, Performance, Team,
} from './pages/staff'
import { WorkOrderView } from './pages/workorder'

const STAFF: RoleKey[] = ['field_employee', 'dept_supervisor', 'dept_admin', 'command_operator', 'municipal_admin', 'system_admin', 'contractor']

function Guard({ roles, children }: { roles?: RoleKey[]; children: ReactNode }) {
  const { user } = useAuth()
  if (!user) return <Navigate to="/login" replace />
  if (roles && !roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />
  return <>{children}</>
}

export default function App() {
  const { user, loading } = useAuth()
  if (loading) return <Loading text="Starting SAMANVAYA…" />
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/" element={user ? <Navigate to={homeFor(user.role)} replace /> : <Navigate to="/login" replace />} />
      <Route element={<Guard><AppShell /></Guard>}>
        <Route path="/citizen" element={<Guard roles={['citizen']}><CitizenHome /></Guard>} />
        <Route path="/citizen/assistant" element={<Guard roles={['citizen']}><CitizenAssistant /></Guard>} />
        <Route path="/citizen/reports" element={<Guard roles={['citizen']}><CitizenReports /></Guard>} />
        <Route path="/citizen/report" element={<Guard roles={['citizen']}><CitizenReportForm /></Guard>} />
        <Route path="/citizen/incidents/:id" element={<Guard roles={['citizen']}><CitizenIncident /></Guard>} />
        <Route path="/citizen/services" element={<Guard roles={['citizen']}><CitizenServices /></Guard>} />

        <Route path="/field" element={<Guard roles={['field_employee']}><FieldInbox /></Guard>} />
        <Route path="/field/tasks/:id" element={<Guard roles={['field_employee']}><WorkOrderView /></Guard>} />

        <Route path="/dept" element={<Guard roles={['dept_supervisor', 'dept_admin']}><DeptDashboard /></Guard>} />
        <Route path="/dept/work-orders" element={<Guard roles={['dept_supervisor', 'dept_admin']}><DeptWorkOrders /></Guard>} />
        <Route path="/dept/work-orders/:id" element={<Guard roles={STAFF}><WorkOrderView /></Guard>} />
        <Route path="/dept/approvals" element={<Guard roles={['dept_supervisor', 'dept_admin', 'municipal_admin']}><Approvals /></Guard>} />
        <Route path="/dept/team" element={<Guard roles={['dept_supervisor', 'dept_admin']}><Team /></Guard>} />
        <Route path="/dept/performance" element={<Guard roles={['dept_supervisor', 'dept_admin']}><Performance /></Guard>} />
        <Route path="/dept/services" element={<Guard roles={['dept_supervisor', 'dept_admin']}><DeptServiceRequests /></Guard>} />

        <Route path="/contractor" element={<Guard roles={['contractor']}><ContractorHome /></Guard>} />
        <Route path="/contractor/work-orders/:id" element={<Guard roles={['contractor']}><WorkOrderView /></Guard>} />

        <Route path="/command" element={<Guard roles={['command_operator', 'municipal_admin', 'system_admin']}><CommandCentre /></Guard>} />
        <Route path="/incidents" element={<Guard roles={STAFF}><IncidentList /></Guard>} />
        <Route path="/incidents/:id" element={<Guard roles={STAFF}><IncidentView /></Guard>} />
        <Route path="/map" element={<Guard roles={STAFF}><CityMap /></Guard>} />
        <Route path="/admin" element={<Guard roles={['system_admin', 'municipal_admin']}><Admin /></Guard>} />

        <Route path="/assistant" element={<Guard roles={STAFF}><StaffAssistant /></Guard>} />
        <Route path="/knowledge" element={<Knowledge />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
