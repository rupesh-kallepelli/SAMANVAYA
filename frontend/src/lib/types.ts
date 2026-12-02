export type RoleKey =
  | 'citizen'
  | 'field_employee'
  | 'dept_supervisor'
  | 'dept_admin'
  | 'contractor'
  | 'command_operator'
  | 'municipal_admin'
  | 'system_admin'

export interface DeptBrief {
  id: number
  code: string
  name: string
  color: string
  is_external: boolean
}

export interface Department extends DeptBrief {
  description: string
  categories: string[]
  contact_email: string
  contact_phone: string
  is_simulated: boolean
}

export interface UserBrief {
  id: number
  name: string
  role: RoleKey
  title: string
  department_id: number | null
}

export interface Me {
  id: number
  email: string
  name: string
  role: RoleKey
  role_name: string
  permissions: string[]
  is_active: boolean
  is_demo: boolean
  department: DeptBrief | null
  contractor: { id: number; company_name: string } | null
  profile: {
    full_name: string
    phone: string
    preferred_language: string
    ward: string
    title: string
    address: string
    lat: number | null
    lng: number | null
  } | null
  created_at: string
  last_login_at: string | null
}

export interface WorkOrderBrief {
  id: number
  ref: string
  title: string
  status: string
  priority: string
  progress_pct: number
  department: DeptBrief
  category: string
  updated_at: string
  completed_at: string | null
  incident_id?: number | null
  incident_ref?: string | null
  location_text?: string
  lat?: number | null
  lng?: number | null
  due_at?: string | null
  is_overdue?: boolean
  assignees?: UserBrief[]
  contractor?: { id: number; company_name: string } | null
  depends_on?: { id: number; ref: string; status: string; department: string } | null
  dependency_note?: string
  blocker?: string
  created_at?: string
  is_demo_data?: boolean
}

export interface Evidence {
  id: number
  kind: string
  file_name: string
  mime_type: string
  size_bytes: number
  caption: string
  url: string
  uploaded_by: UserBrief | null
  sha256: string
  created_at: string
  work_order_id: number | null
}

export interface TimelineEvent {
  id: number
  type: string
  message: string
  public: boolean
  actor: UserBrief | null
  work_order_id: number | null
  created_at: string
  incident_ref?: string | null
  incident_id?: number | null
}

export interface Comment {
  id: number
  body: string
  visibility: 'public' | 'internal'
  author: UserBrief
  created_at: string
  work_order_id: number | null
}

export interface Approval {
  id: number
  kind: string
  status: string
  summary: string
  details: Record<string, unknown>
  decision_note: string
  requested_by: UserBrief
  decided_by: UserBrief | null
  created_at: string
  decided_at: string | null
  department_id: number | null
  work_order: { id: number; ref: string; title: string; status: string; evidence: Evidence[]; incident_ref: string | null } | null
}

export interface Asset {
  id: number
  code: string
  type: string
  name: string
  ward: string
  lat: number
  lng: number
  status: string
  department: DeptBrief | null
  attributes: Record<string, unknown>
  last_maintenance_at: string | null
}

export interface IncidentBrief {
  id: number
  ref: string
  title: string
  category: string
  categories: string[]
  priority: string
  status: string
  location_text: string
  ward: string
  lat: number | null
  lng: number | null
  source: string
  created_at: string
  updated_at: string
  resolved_at: string | null
  departments: DeptBrief[]
  work_order_count: number
  work_orders_done: number
  supporters_count: number
  is_demo_data: boolean
}

export interface IncidentDetail extends IncidentBrief {
  description: string
  original_report: string
  language: string
  ai_provider: string
  reporter: UserBrief | { name: string } | null
  work_orders: WorkOrderBrief[]
  timeline: TimelineEvent[]
  comments: Comment[]
  evidence: Evidence[]
  citizen_rating: number | null
  citizen_feedback: string
  can_rate: boolean
  ai_extraction?: Record<string, unknown>
  assets?: Asset[]
  duplicate_of_id?: number | null
}

export interface WorkOrderDetail extends WorkOrderBrief {
  description: string
  instructions: string
  started_at: string | null
  incident: IncidentBrief | null
  assignments: {
    id: number
    assignee: UserBrief
    assigned_by: UserBrief | null
    status: string
    note: string
    accepted_at: string | null
    created_at: string
  }[]
  evidence: Evidence[]
  milestones: { id: number; title: string; status: string; completed_at: string | null }[]
  comments: Comment[]
  timeline: TimelineEvent[]
  approvals: Approval[]
  permissions: { can_assign: boolean; can_work: boolean; is_assignee: boolean; can_verify: boolean }
}

export interface Notification {
  id: number
  kind: string
  title: string
  body: string
  link: string
  is_read: boolean
  created_at: string
}

export interface ToolTrace {
  tool: string
  arguments: Record<string, unknown>
  status: string
  summary: string
  duration_ms: number
}

export interface PlannedWorkOrder {
  department: string
  department_code: string
  title: string
  category: string
  categories: string[]
  depends_on_index: number | null
  dependency_note: string
  /** Owned by another authority (traffic police, power utility): forwarded, not a municipal work order. */
  external?: boolean
}

export interface ReportDraft {
  id: string
  status: 'pending' | 'submitted' | 'merged' | 'cancelled' | 'superseded'
  title: string
  description: string
  original_report: string
  categories: string[]
  issues: { category: string; description: string; confidence: number }[]
  priority: string
  priority_reason: string
  safety_hazards: string[]
  lat: number | null
  lng: number | null
  ward: string
  location_text: string
  location_source: string
  assets: { id: number; code: string; type: string; name: string; status: string; distance_m: number }[]
  duplicates: { id: number; ref: string; title: string; status: string; distance_m: number; match_score: number }[]
  planned_work_orders: PlannedWorkOrder[]
  sla: { title: string; heading: string; text: string; is_official: boolean }[]
  photo_ids: number[]
  language: string
  incident_ref?: string
  incident_id?: number
  work_order_refs?: string[]
}

export interface PendingAction {
  id: string
  tool: string
  arguments: Record<string, unknown>
  status: 'pending' | 'done' | 'declined' | 'failed'
  result?: Record<string, unknown>
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant' | 'system'
  content: string
  created_at: string
  payload: {
    provider?: string
    provider_label?: string
    live_ai?: boolean
    tool_trace?: ToolTrace[]
    notes?: string[]
    analysis?: { intent: string; language: string; priority: string; issues: unknown[] }
    draft?: ReportDraft
    sources?: { document_id: number; title: string; heading: string; is_official: boolean; is_demo_data: boolean; source: string }[]
    pending_actions?: PendingAction[]
    incident_ref?: string
    incident_id?: number
    photo_ids?: number[]
    proactive?: boolean
    revised?: boolean
    speech?: string
  }
}

export interface Conversation {
  id: number
  title: string
  language: string
  messages: ChatMessage[]
}
