"""Permission catalogue and the default role → permission matrix (seeded into the DB, editable by admins)."""

PERMISSIONS: dict[str, str] = {
    "assistant.use": "Use the SAMANVAYA assistant",
    "incident.create": "Report a new incident",
    "incident.read.own": "View incidents you reported",
    "incident.read.department": "View incidents routed to your department",
    "incident.read.all": "View all incidents city-wide",
    "incident.update": "Change incident status, priority or details",
    "incident.merge": "Confirm or merge duplicate incidents",
    "work_order.create": "Create work orders",
    "work_order.read.assigned": "View work orders assigned to you or your company",
    "work_order.read.department": "View your department's work orders",
    "work_order.read.all": "View all work orders city-wide",
    "work_order.assign": "Assign work orders to staff or contractors",
    "work_order.update_status": "Update progress on work you are assigned",
    "evidence.upload": "Upload evidence for work orders",
    "approval.request": "Request approvals (verification, resources, inspections)",
    "approval.decide": "Approve or reject requests for your department",
    "department.view": "Open the department workspace",
    "command.view": "Open the city command centre",
    "knowledge.read.staff": "Read staff-only knowledge documents",
    "knowledge.upload": "Upload knowledge documents",
    "service_request.create": "Submit citizen service requests",
    "service_request.review": "Review citizen service requests",
    "admin.users": "Manage users and role assignments",
    "admin.config": "Manage departments, policies and service configuration",
    "audit.read": "Read audit logs",
    "ai_logs.read": "Read AI tool-call logs",
    "integrations.manage": "Configure integrations",
    "simulation.run": "Trigger simulated sensor events",
}

_STAFF_COMMON = ["assistant.use", "incident.create", "knowledge.read.staff"]

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "citizen": ["assistant.use", "incident.create", "incident.read.own", "service_request.create"],
    "field_employee": _STAFF_COMMON + [
        "incident.read.department", "work_order.read.assigned", "work_order.update_status",
        "evidence.upload", "approval.request",
    ],
    "dept_supervisor": _STAFF_COMMON + [
        "incident.read.department", "incident.update", "incident.merge", "work_order.create",
        "work_order.read.department", "work_order.assign", "work_order.update_status", "evidence.upload",
        "approval.request", "approval.decide", "department.view", "service_request.review",
    ],
    "dept_admin": _STAFF_COMMON + [
        "incident.read.department", "incident.update", "incident.merge", "work_order.create",
        "work_order.read.department", "work_order.assign", "approval.decide", "department.view",
        "knowledge.upload", "service_request.review",
    ],
    "contractor": ["assistant.use", "work_order.read.assigned", "work_order.update_status", "evidence.upload", "approval.request"],
    "command_operator": _STAFF_COMMON + [
        "incident.read.all", "incident.update", "incident.merge", "work_order.create", "work_order.read.all",
        "command.view", "simulation.run",
    ],
    "municipal_admin": _STAFF_COMMON + [
        "incident.read.all", "incident.update", "incident.merge", "work_order.create", "work_order.read.all",
        "approval.decide", "command.view", "knowledge.upload", "admin.users", "admin.config", "audit.read",
        "ai_logs.read", "service_request.review",
    ],
    "system_admin": _STAFF_COMMON + [
        "incident.read.all", "work_order.read.all", "command.view", "knowledge.upload", "admin.users",
        "admin.config", "audit.read", "ai_logs.read", "integrations.manage", "simulation.run",
    ],
}
