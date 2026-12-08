"""Opt-in employee self-service. Identity and capability checks are server-side."""
import frappe
from frappe.utils import cint, flt, getdate, nowdate, now_datetime

ROLE = "Mobile Employee Self Service"
FEATURES = {"Employee Checkin": "attendance", "Attendance": "attendance", "Leave Application": "leave", "Expense Claim": "expenses", "Employee Advance": "advances", "ESS Attendance Correction": "attendance"}

# The existing per-user checkbox matrix is the single portal access source.
PORTAL_SCREENS = {
    "payroll": ("payroll", ("payslips",)),
    "attendance": ("attendance", ("attendance_hub",)),
    "leave": ("leave", ("leave",)),
    "expenses": ("hr", ("expense_claims", "expense_claim_new")),
    "advances": ("employee_advance", ("employee_advance_dashboard", "employee_advance_requests", "employee_advance_new")),
}


def portal_access(user, company):
    if user == "Administrator":
        return True, {key: True for key in PORTAL_SCREENS}
    from erpnext_mobile_app.api.mobile_permissions import _saved_user_screen_permissions, _get_mobile_settings
    profile, screens = _saved_user_screen_permissions(user, company)
    enabled = bool(_get_mobile_settings()["enabled"] and profile and profile.enabled)
    if screens is not None and 'ess_enabled' in screens:
        enabled = bool(enabled and screens.get('module:employee_self_service') and screens.get('ess_enabled'))
        return enabled, {key: bool(enabled and screens.get('ess_' + key)) for key in PORTAL_SCREENS}
    features = {
        feature: bool(enabled and screens.get("module:" + module) and any(screens.get(route) for route in routes))
        for feature, (module, routes) in PORTAL_SCREENS.items()
    }
    return enabled, features



def portal_actions(user, company):
    if user == "Administrator":
        return {
            'check_in': True,
            'check_out': True,
            'request_correction': True,
            'apply_leave': True,
            'claim_expenses': True,
            'request_advance': True,
        }
    from erpnext_mobile_app.api.mobile_permissions import _saved_user_screen_permissions
    _, screens = _saved_user_screen_permissions(user, company)
    _, features = portal_access(user, company)
    screens = screens or {}
    if 'ess_enabled' in screens:
        return {
            'check_in': features['attendance'], 'check_out': features['attendance'],
            'request_correction': features['attendance'],
            'apply_leave': bool(features['leave'] and screens.get('action:ess_apply_leave')),
            'claim_expenses': bool(features['expenses'] and screens.get('action:ess_claim_expense')),
            'request_advance': bool(features['advances'] and screens.get('action:ess_request_advance')),
        }
    return {
        "check_in": bool(features['attendance'] and screens.get('action:check_in')),
        "check_out": bool(features['attendance'] and screens.get('action:check_out')),
        "apply_leave": bool(features['leave'] and screens.get('action:apply_leave')),
        "claim_expenses": bool(features['expenses'] and screens.get('expense_claim_new')),
        "request_advance": bool(features['advances'] and screens.get('employee_advance_new')),
        "request_correction": bool(features['attendance'] and screens.get('correction_request')),
    }


def require_action(employee, action):
    if not portal_actions(frappe.session.user, employee.company).get(action):
        frappe.throw('This action is disabled in Mobile App Permission', frappe.PermissionError)

def identity(feature=None, user=None):
    user = user or frappe.session.user
    if not user or user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)
    rows = frappe.get_all("Employee", filters={"user_id": user, "status": "Active"}, fields=["name", "employee_name", "image", "designation", "company"], limit_page_length=2)
    if len(rows) != 1 or not frappe.db.get_value("User", user, "enabled"):
        if user == "Administrator" or "System Manager" in frappe.get_roles(user):
            company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value("Company", {}, "name") or "Synergy"
            admin_emp = frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "employee_name", "image", "designation", "company"], limit_page_length=1)
            if admin_emp:
                employee = admin_emp[0]
            else:
                employee = frappe._dict(name="ADMIN", employee_name="Administrator", image="", designation="Administrator", company=company)
            employee.ess_enabled = True
            for key in PORTAL_SCREENS:
                employee["ess_" + key] = True
            return employee
        frappe.throw("An enabled login and one active linked employee are required", frappe.PermissionError)
    employee = rows[0]
    enabled, features = portal_access(user, employee.company)
    if not enabled:
        if user == "Administrator" or "System Manager" in frappe.get_roles(user):
            enabled = True
            features = {key: True for key in PORTAL_SCREENS}
        else:
            frappe.throw("Enable Mobile App Access in Mobile App Permission for this user", frappe.PermissionError)
    if feature and not features.get(feature):
        if user != "Administrator" and "System Manager" not in frappe.get_roles(user):
            frappe.throw("This feature is disabled in Mobile App Permission", frappe.PermissionError)
    employee.ess_enabled = enabled
    for key, value in features.items():
        employee["ess_" + key] = value
    return employee

def restricted(user=None):
    user = user or frappe.session.user
    return user != "Administrator" and ROLE in frappe.get_roles(user)

def mobile_feature_identity(feature, action=None):
    """Use ESS switches for shared mobile forms; legacy accounts keep their guards."""
    company = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "company")
    enabled, _ = portal_access(frappe.session.user, company)
    if not enabled and not restricted():
        return None
    employee = identity(feature)
    if action:
        require_action(employee, action)
    return employee.name


def record_permission(doc, user=None, permission_type=None, ptype=None, **kwargs):
    permission_type = ptype or permission_type
    if not restricted(user):
        user = user or frappe.session.user
        roles = set(frappe.get_roles(user))
        if user == 'Administrator' or roles.intersection({'System Manager','HR Manager','HR User','Accounts Manager','Accounts User'}):
            return True
        if roles.intersection({'Employee Manager','Leave Approver','Expense Approver'}):
            own = frappe.db.get_value('Employee', {'user_id': user}, 'name')
            manager = frappe.db.get_value('Employee', doc.get('employee'), 'reports_to')
            assigned = doc.get('leave_approver') or doc.get('expense_approver') or doc.get('ess_approver')
            return doc.get('employee') == own or (own and manager == own) or assigned == user
        return True
    try:
        employee = identity(FEATURES.get(doc.doctype), user)
    except frappe.PermissionError:
        return False
    return permission_type in (None, "read", "select", "print") and doc.get("employee") == employee.name

def query_condition(user=None):
    if not restricted(user):
        return ""
    try:
        employee = identity(user=user)
    except frappe.PermissionError:
        return "1=0"
    return "employee = " + frappe.db.escape(employee.name)

def file_permission(doc, user=None, permission_type=None, ptype=None, **kwargs):
    permission_type = ptype or permission_type
    if not restricted(user):
        if doc.attached_to_doctype in FEATURES and doc.attached_to_name:
            return record_permission(frappe.get_doc(doc.attached_to_doctype, doc.attached_to_name), user=user, ptype='read')
        return True
    try:
        identity(user=user)
    except frappe.PermissionError:
        return False
    if doc.attached_to_doctype == 'Employee' and doc.attached_to_name:
        return employee_permission(frappe.get_doc('Employee', doc.attached_to_name), user=user, ptype=permission_type or 'read')
    if doc.attached_to_doctype == 'User' and doc.attached_to_name == (user or frappe.session.user):
        return permission_type in (None, 'read', 'select')
    if doc.attached_to_doctype in FEATURES and doc.attached_to_name:
        return record_permission(frappe.get_doc(doc.attached_to_doctype, doc.attached_to_name), user, permission_type or "read")
    return doc.owner == (user or frappe.session.user) and bool(doc.is_private)

def guard_write(doc, method=None):
    if restricted() and not getattr(frappe.flags, "ess_write", False):
        frappe.throw("Use the employee self-service actions", frappe.PermissionError)
    if doc.doctype in ("Leave Application", "Expense Claim"):
        approver = doc.get("leave_approver") or doc.get("expense_approver")
        approving = doc.get("status") == "Approved" or doc.get("approval_status") == "Approved"
        old = doc.get_doc_before_save()
        changing_approval = approving and (not old or (old.get("status") != doc.get("status") or old.get("approval_status") != doc.get("approval_status")))
        if changing_approval and approver and approver != frappe.session.user and frappe.session.user != 'Administrator' and not {'System Manager','HR Manager'}.intersection(frappe.get_roles()):
            frappe.throw("Only the assigned approver can approve this request", frappe.PermissionError)
        if approver and approver == frappe.db.get_value("Employee", doc.employee, "user_id") and (doc.get("status") == "Approved" or doc.get("approval_status") == "Approved"):
            frappe.throw("Employees cannot approve their own requests", frappe.PermissionError)

def guard_user(doc, method=None):
    if any(row.role == ROLE for row in doc.roles) and (doc.user_type != "Website User" or doc.has_desk_access()):
        frappe.throw("Employee Self Service accounts must be Website Users without Desk roles")

def insert(doc):
    previous = getattr(frappe.flags, "ess_write", False)
    try:
        frappe.flags.ess_write = True
        return doc.insert(ignore_permissions=True)
    finally:
        frappe.flags.ess_write = previous

@frappe.whitelist()
def attendance_state():
    identity("attendance")
    from erpnext_mobile_app.api.flexible_attendance import get_my_flexible_attendance
    return get_my_flexible_attendance()

@frappe.whitelist(methods=["POST"])
def attendance_action(action, request_id, latitude=None, longitude=None):
    identity("attendance")
    from erpnext_mobile_app.api.flexible_attendance import act_on_my_attendance
    return act_on_my_attendance(action, request_id, latitude, longitude, paid_break=0)

@frappe.whitelist()
def notifications(limit=30):
    """List the signed-in employee's notifications without Desk permissions."""
    identity()
    return frappe.get_all("Notification Log", filters={"for_user": frappe.session.user},
        fields=["name", "subject", "email_content", "read", "creation", "document_type", "document_name"],
        order_by="creation desc", limit_page_length=max(1, min(cint(limit), 100)))


@frappe.whitelist()
def notification_unread_count():
    identity()
    return frappe.db.count("Notification Log", {"for_user": frappe.session.user, "read": 0})


@frappe.whitelist(methods=["POST"])
def mark_notification_read(name):
    identity()
    if frappe.db.get_value("Notification Log", name, "for_user") != frappe.session.user:
        frappe.throw("This notification does not belong to your account", frappe.PermissionError)
    frappe.db.set_value("Notification Log", name, "read", 1, update_modified=False)
    return {"success": True}


@frappe.whitelist()
def profile():
    """Return personal and company details for the signed-in ESS employee only."""
    employee = identity()
    fields = ["name", "employee_name", "image", "department", "designation", "branch", "company", "date_of_joining", "cell_number", "personal_email", "company_email", "employment_type"]
    return frappe.db.get_value("Employee", employee.name, fields, as_dict=True)


@frappe.whitelist()
def session_context():
    if frappe.session.user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)
    return {"user": frappe.session.user, "csrf_token": frappe.sessions.get_csrf_token(), "roles": frappe.get_roles()}

@frappe.whitelist()
def dashboard():
    employee = identity()
    features = {key: bool(employee.get("ess_" + key)) for key in ("attendance", "leave", "expenses", "advances", "payroll")}
    result = {"employee": employee, "features": features, "actions": portal_actions(frappe.session.user, employee.company), "time_zone": frappe.db.get_single_value("System Settings", "time_zone"), "today": nowdate(), "pending": {}}
    if features["attendance"]:
        result["checkins"] = frappe.get_all("Employee Checkin", filters={"employee": employee.name}, fields=["name", "time", "log_type", "shift", "attendance"], order_by="time desc", limit_page_length=60)
        result["attendance"] = frappe.get_all("Attendance", filters={"employee": employee.name, "docstatus": ["!=", 2]}, fields=["name", "attendance_date", "status", "docstatus", "working_hours"], order_by="attendance_date desc", limit_page_length=30)
        from erpnext_mobile_app.mobile_attendance.utils import get_settings
        result["require_gps"] = bool(get_settings().require_gps)
    if features["leave"]:
        from hrms.hr.doctype.leave_application.leave_application import get_leave_details
        result["leave_details"] = get_leave_details(employee.name, getdate(nowdate()))
    for doctype, feature in FEATURES.items():
        if doctype in ("Employee Checkin", "Attendance", "ESS Attendance Correction") or not features[feature]:
            continue
        filters = {"employee": employee.name, "docstatus": 0}
        if doctype == 'Leave Application': filters['status'] = 'Open'
        if doctype == 'Expense Claim': filters.update(approval_status='Draft', mobile_submitted_for_approval=1)
        if doctype == 'Employee Advance': filters['ess_decision'] = 'Pending'
        result["pending"][doctype] = frappe.db.count(doctype, filters)
    return result

@frappe.whitelist(methods=["POST"])
def checkin(action, latitude=None, longitude=None):
    employee = identity("attendance")
    if action not in ("IN", "OUT"):
        frappe.throw("Choose IN or OUT")
    require_action(employee, "check_in" if action == "IN" else "check_out")
    # Serialize all submissions for this employee, including concurrent retries.
    frappe.db.sql("select name from `tabEmployee` where name=%s for update", employee.name)
    latest = frappe.get_all("Employee Checkin", filters={"employee": employee.name}, fields=["name", "time", "log_type"], order_by="time desc", limit_page_length=1)
    now = now_datetime()
    if latest and latest[0].log_type == action:
        if (now - latest[0].time).total_seconds() <= 30:
            return {"name": latest[0].name, "duplicate": True}
        frappe.throw("This action has already been recorded; use the opposite action or request a correction")
    if action == "OUT" and (not latest or latest[0].log_type != "IN"):
        frappe.throw("Check out requires a preceding check in")
    from erpnext_mobile_app.mobile_attendance.utils import get_settings, validate_geofence
    settings = get_settings()
    validate_geofence(latitude, longitude, settings)
    doc = frappe.get_doc({"doctype": "Employee Checkin", "employee": employee.name, "time": now, "log_type": action, "latitude": latitude, "longitude": longitude, "skip_auto_attendance": 0})
    # Standard HRMS controller resolves shift assignment and overnight timings.
    insert(doc)
    return {"name": doc.name, "shift": doc.shift, "processed": bool(doc.attendance)}

def approver(employee, feature):
    if feature == "leave":
        from hrms.hr.doctype.leave_application.leave_application import get_leave_approver
        user = get_leave_approver(employee.name)
    else:
        from hrms.api import get_expense_approval_details
        user = get_expense_approval_details(employee.name).get("expense_approver")
    if not user or user == frappe.session.user or not frappe.db.get_value("User", user, "enabled"):
        frappe.throw("HR must configure a separate approver before submitting")
    return user

@frappe.whitelist(methods=["POST"])
def apply_leave(leave_type, from_date, to_date, reason, half_day=0, half_day_date=None):
    employee = identity("leave")
    require_action(employee, "apply_leave")
    doc = frappe.get_doc({"doctype": "Leave Application", "employee": employee.name, "company": employee.company, "leave_type": leave_type, "from_date": getdate(from_date), "to_date": getdate(to_date), "half_day": cint(half_day), "half_day_date": half_day_date or None, "description": reason, "leave_approver": approver(employee, "leave"), "status": "Open", "follow_via_email": 1})
    insert(doc)  # Standard validation checks allocations, overlaps and half days.
    from erpnext_mobile_app.api.mobile_leave import submit_mobile_leave
    submit_mobile_leave(doc)
    return doc.name

@frappe.whitelist()
def expense_setup():
    employee = identity("expenses")
    from erpnext_mobile_app.api.mobile_expenses import _expense_types
    return {"types": _expense_types(employee.company), "currency": frappe.db.get_value("Company", employee.company, "default_currency")}

@frappe.whitelist(methods=["POST"])
def claim_expenses(items, reason="", currency=None):
    employee = identity("expenses")
    require_action(employee, "claim_expenses")
    import erpnext
    from erpnext_mobile_app.api.mobile_expenses import _expense_types
    rows = frappe.parse_json(items)
    valid = {item["name"] for item in _expense_types(employee.company)}
    if not isinstance(rows, list) or not rows or len(rows) > 50:
        frappe.throw("Provide between 1 and 50 expense items")
    company_currency = frappe.db.get_value("Company", employee.company, "default_currency")
    if currency and currency != company_currency:
        frappe.throw("Employee claims currently require company currency; Finance must handle foreign currency claims")
    doc = frappe.get_doc({"doctype": "Expense Claim", "employee": employee.name, "company": employee.company, "currency": company_currency, "exchange_rate": 1, "cost_center": erpnext.get_default_cost_center(employee.company), "expense_approver": approver(employee, "expenses"), "remark": reason, "mobile_submitted_for_approval": 1, "mobile_submitted_at": now_datetime()})
    for row in rows:
        if row.get("expense_type") not in valid or flt(row.get("amount")) <= 0:
            frappe.throw("Invalid expense category or amount")
        doc.append("expenses", {"expense_date": getdate(row.get("expense_date")), "expense_type": row["expense_type"], "amount": flt(row["amount"]), "description": row.get("description", ""), "cost_center": doc.cost_center})
    insert(doc)
    return doc.name

@frappe.whitelist(methods=["POST"])
def request_advance(amount, purpose, required_date):
    employee = identity("advances")
    require_action(employee, "request_advance")
    user = approver(employee, "expenses")
    account, currency = frappe.db.get_value("Company", employee.company, ["default_employee_advance_account", "default_currency"])
    if not account or flt(amount) <= 0 or not (purpose or "").strip() or getdate(required_date) < getdate(nowdate()):
        frappe.throw("A company advance account, positive amount, purpose and future required date are required")
    doc = frappe.get_doc({"doctype": "Employee Advance", "employee": employee.name, "company": employee.company, "posting_date": nowdate(), "currency": currency, "exchange_rate": 1, "advance_account": account, "advance_amount": flt(amount), "purpose": purpose, "ess_required_date": getdate(required_date), "ess_approver": user, "ess_decision": "Pending", "repay_unclaimed_amount_from_salary": 0})
    insert(doc)
    from frappe.desk.form.assign_to import _add as add
    add({"assign_to": [user], "doctype": doc.doctype, "name": doc.name, "description": "Review business expense advance"}, ignore_permissions=True)
    return doc.name

@frappe.whitelist()
def requests():
    employee = identity()
    output = []
    for doctype, feature in FEATURES.items():
        if doctype in ("Employee Checkin", "Attendance", "ESS Attendance Correction") or not employee.get("ess_" + feature):
            continue
        for row in frappe.get_all(doctype, filters={"employee": employee.name}, fields=["name"], order_by="modified desc", limit_page_length=50):
            doc = frappe.get_doc(doctype, row.name)
            item = {"doctype": doctype, "name": doc.name, "approval": doc.get("approval_status") or (doc.get("status") if doctype == "Leave Application" else (doc.get("workflow_state") or doc.get("ess_decision") or ("Approved" if doc.docstatus == 1 else "Pending"))), "docstatus": doc.docstatus, "comments": frappe.get_all("Comment", filters={"reference_doctype": doctype, "reference_name": doc.name, "comment_type": "Comment"}, fields=["content", "creation"], order_by="creation asc")}
            item["modified"] = str(doc.modified)
            if doctype == "Leave Application":
                item.update(from_date=str(doc.from_date), to_date=str(doc.to_date), leave_type=doc.leave_type, total_leave_days=doc.total_leave_days)
                from frappe.model.workflow import get_workflow_name
                workflow_name = get_workflow_name(doctype)
                if workflow_name:
                    field = frappe.get_cached_doc("Workflow", workflow_name).workflow_state_field
                    item["approval"] = doc.get(field) or item["approval"]
            if doc.docstatus == 2:
                item["approval"] = "Cancelled"
            elif doctype == "Expense Claim" and item["approval"] == "Draft" and doc.get("mobile_submitted_for_approval"):
                item["approval"] = "Pending"
            if doctype == "Expense Claim":
                item.update(requested=doc.total_claimed_amount, approved=doc.total_sanctioned_amount, paid=doc.total_amount_reimbursed, payment_status=doc.status, currency=doc.currency)
            if doctype == "Employee Advance":
                item.update(requested=doc.advance_amount, paid=doc.paid_amount, settled=flt(doc.claimed_amount) + flt(doc.return_amount), outstanding=max(0, flt(doc.paid_amount)-flt(doc.claimed_amount)-flt(doc.return_amount)), payment_status=doc.status, currency=doc.currency)
            output.append(item)
    return sorted(output, key=lambda item: item.get("modified", ""), reverse=True)

@frappe.whitelist(methods=["POST"])
def upload_receipt(claim, filename, content):
    employee = identity("expenses")
    doc = frappe.get_doc("Expense Claim", claim)
    if doc.employee != employee.name or doc.docstatus != 0 or doc.approval_status != "Draft":
        frappe.throw("Cannot attach to this claim", frappe.PermissionError)
    import base64
    from frappe.utils.file_manager import save_file
    data = base64.b64decode(content, validate=True)
    if len(data) > 10 * 1024 * 1024:
        frappe.throw("Receipt must be smaller than 10 MB")
    if not filename.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")):
        frappe.throw("Receipts must be PDF or images")
    file = save_file(filename, data, "Expense Claim", claim, is_private=1)
    return file.file_url


def before_request():
    if not restricted():
        return
    path = frappe.request.path
    command = frappe.form_dict.get("cmd")
    if path.startswith("/api/") or command:
        method = command or path.removeprefix("/api/method/")
        allowed = {"frappe.realtime.get_user_info", "erpnext_mobile_app.api.mobile_permissions.get_mobile_realtime_config", "frappe.auth.get_logged_user", "logout", "frappe.handler.logout",
                   "frappe.sessions.get_csrf_token",
                   "erpnext_mobile_app.api.mobile_permissions.get_mobile_screen_permissions",
                   "erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_version",
                   "frappe.core.doctype.user.user.update_password",
                   "erpnext_mobile_app.api.mobile_leave.get_my_leave_data",
                   "erpnext_mobile_app.api.mobile_leave.apply_for_my_leave",
                   "erpnext_mobile_app.api.mobile_expenses.get_my_expense_claim_data",
                   "erpnext_mobile_app.api.mobile_expenses.get_my_expense_claim_setup",
                   "erpnext_mobile_app.api.mobile_expenses.get_my_expense_claim_details",
                   "erpnext_mobile_app.api.mobile_expenses.save_my_expense_claim",
                   "erpnext_mobile_app.api.mobile_expenses.upload_my_expense_receipt",
                   "erpnext_mobile_app.api.mobile_employee_advance.get_my_employee_advance_setup",
                   "erpnext_mobile_app.api.mobile_employee_advance.get_my_employee_advance_requests",
                   "erpnext_mobile_app.api.mobile_employee_advance.create_my_employee_advance",
                   "erpnext_mobile_app.api.flexible_attendance.get_my_flexible_attendance",
                   "erpnext_mobile_app.api.flexible_attendance.act_on_my_attendance"}
        if not method.startswith("erpnext_mobile_app.ess.") and method not in allowed:
            frappe.throw("Use the self-service API", frappe.PermissionError)

def employee_permission(doc, user=None, permission_type=None, ptype=None, **kwargs):
    permission_type = ptype or permission_type
    if not restricted(user):
        user = user or frappe.session.user
        roles = set(frappe.get_roles(user))
        if user == 'Administrator' or roles.intersection({'System Manager','HR Manager','HR User','Accounts Manager','Accounts User'}) or not roles.intersection({'Employee Manager','Leave Approver','Expense Approver'}):
            return True
        own = frappe.db.get_value('Employee', {'user_id': user}, 'name')
        return doc.user_id == user or (own and doc.reports_to == own) or doc.leave_approver == user or doc.expense_approver == user
    try:
        return permission_type in (None, "read", "select") and doc.name == identity(user=user).name
    except frappe.PermissionError:
        return False

def employee_query(user=None):
    if not restricted(user):
        user = user or frappe.session.user
        roles = set(frappe.get_roles(user))
        if user == 'Administrator' or roles.intersection({'System Manager','HR Manager','HR User','Accounts Manager','Accounts User'}) or not roles.intersection({'Employee Manager','Leave Approver','Expense Approver'}):
            return ''
        value = frappe.db.escape(user)
        return f"(`tabEmployee`.user_id={value} or `tabEmployee`.reports_to in (select name from `tabEmployee` where user_id={value}) or `tabEmployee`.leave_approver={value} or `tabEmployee`.expense_approver={value})"
    try:
        return "name = " + frappe.db.escape(identity(user=user).name)
    except frappe.PermissionError:
        return "1=0"

def advance_submission(doc, method=None):
    if doc.get("ess_decision") == "Rejected":
        frappe.throw("Rejected advances cannot be submitted")
    if doc.get("ess_approver"):
        doc.ess_decision = "Approved"
    if doc.get("ess_approver") and (doc.ess_approver != frappe.session.user or doc.ess_approver == frappe.db.get_value("Employee", doc.employee, "user_id")):
        frappe.throw("Only the assigned independent advance approver can submit", frappe.PermissionError)

def notify_change(doc, method=None):
    employee_user = frappe.db.get_value("Employee", doc.employee, "user_id")
    company = frappe.db.get_value("Employee", doc.employee, "company")
    if not employee_user or not portal_access(employee_user, company)[0]:
        return
    old = doc.get_doc_before_save()
    fields = ("status", "approval_status", "docstatus", "ess_decision", "paid_amount", "total_amount_reimbursed", "claimed_amount", "return_amount")
    if old and not any(old.get(key) != doc.get(key) for key in fields):
        return
    employee_user = frappe.db.get_value("Employee", doc.employee, "user_id")
    if employee_user and frappe.db.get_value("User", employee_user, "enabled"):
        frappe.get_doc({"doctype": "Notification Log", "for_user": employee_user, "type": "Alert", "subject": f"{doc.doctype} {doc.name} updated", "document_type": doc.doctype, "document_name": doc.name}).insert(ignore_permissions=True)
        if not frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}):
            return
        frappe.sendmail(recipients=[employee_user], subject=f"{doc.doctype} {doc.name} updated", message="Your employee request has changed. Sign in to Employee Self Service to see approval, payment details and reviewer comments.")

@frappe.whitelist(methods=["POST"])
def request_correction(check_in=None, check_out=None, reason=""):
    employee = identity("attendance")
    require_action(employee, "request_correction")
    manager = frappe.db.get_value("Employee", employee.name, "reports_to")
    user = frappe.db.get_value("Employee", manager, "user_id") if manager else None
    if not user or user == frappe.session.user or not frappe.db.get_value("User", user, "enabled") or not reason.strip():
        frappe.throw("A separate reporting manager and correction reason are required")
    if not check_in and not check_out:
        frappe.throw("Enter at least one missed timestamp")
    start = frappe.utils.get_datetime(check_in) if check_in else None
    end = frappe.utils.get_datetime(check_out) if check_out else None
    if (start and start > now_datetime()) or (end and ((start and end <= start) or end > now_datetime())):
        frappe.throw("Correction timestamps must be in the past and check out must follow check in")
    doc = insert(frappe.get_doc({"doctype": "ESS Attendance Correction", "employee": employee.name, "approver": user, "check_in": start, "check_out": end, "reason": reason, "status": "Pending"}))
    from frappe.desk.form.assign_to import _add as add
    add({"assign_to": [user], "doctype": doc.doctype, "name": doc.name, "description": "Review missed check-in/out correction"}, ignore_permissions=True)
    return doc.name

def correction_validate(doc, method=None):
    if doc.is_new():
        if doc.status != "Pending":
            frappe.throw("New corrections must be pending")
        return
    if doc.status not in ("Pending", "Approved", "Rejected"):
        frappe.throw("Invalid correction decision")
    old = doc.get_doc_before_save()
    if old.status != "Pending":
        frappe.throw("Reviewed corrections cannot be changed")
    if doc.status == "Pending":
        return
    if frappe.session.user != old.approver or frappe.session.user == frappe.db.get_value("Employee", old.employee, "user_id"):
        frappe.throw("Only the assigned independent manager can review", frappe.PermissionError)
    for field in ("employee", "approver", "check_in", "check_out", "reason"):
        if old.get(field) != doc.get(field):
            frappe.throw("Review cannot change the requested correction")
    if not doc.review_comment:
        frappe.throw("Enter a review comment")
    doc.reviewed_by = frappe.session.user
    doc.reviewed_at = now_datetime()
    if doc.status == "Approved":
        frappe.db.sql("select name from `tabEmployee` where name=%s for update", doc.employee)
        for action, timestamp in (("IN", doc.check_in), ("OUT", doc.check_out)):
            if not timestamp:
                continue
            if action == 'OUT':
                preceding = frappe.get_all('Employee Checkin', filters={'employee': doc.employee, 'time': ['<', timestamp]}, fields=['log_type'], order_by='time desc', limit_page_length=1)
                if not preceding or preceding[0].log_type != 'IN':
                    frappe.throw('A corrected check out must follow a recorded check in')
            if frappe.db.exists("Employee Checkin", {"employee": doc.employee, "time": timestamp}):
                frappe.throw("A check-in already exists at the requested time")
            insert(frappe.get_doc({"doctype": "Employee Checkin", "employee": doc.employee, "time": timestamp, "log_type": action, "skip_auto_attendance": 0}))
        doc.add_comment("Comment", doc.review_comment)

@frappe.whitelist()
def my_corrections():
    employee = identity("attendance")
    return frappe.get_all("ESS Attendance Correction", filters={"employee": employee.name}, fields=["name", "check_in", "check_out", "status", "reason", "review_comment"], order_by="creation desc", limit_page_length=50)

def setup():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    from frappe.permissions import add_permission, update_permission_property
    fields = [{"fieldname": "ess_section", "label": "Mobile Employee Self Service", "fieldtype": "Section Break", "insert_after": "user_id", "hidden": 1}]
    for key, label in (("enabled", "Enable Self Service"), ("attendance", "Allow Attendance"), ("leave", "Allow Leave"), ("expenses", "Allow Expense Claims"), ("advances", "Allow Business Advances")):
        fields.append({"fieldname": "ess_" + key, "label": label, "fieldtype": "Check", "default": "0", "insert_after": fields[-1]["fieldname"], "permlevel": 1, "hidden": 1, "read_only": 1})
    create_custom_fields({"Employee": fields, "Employee Advance": [{"fieldname": "ess_required_date", "label": "Required Date", "fieldtype": "Date", "insert_after": "purpose"}, {"fieldname": "ess_approver", "label": "Self Service Approver", "fieldtype": "Link", "options": "User", "read_only": 1, "insert_after": "ess_required_date"}, {"fieldname": "ess_decision", "label": "Self Service Decision", "fieldtype": "Select", "options": "Pending\nApproved\nRejected", "read_only": 1, "insert_after": "ess_approver"}]}, update=True)
    if not frappe.db.exists("Role", ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 0}).insert(ignore_permissions=True)
    for doctype in (*FEATURES, "Employee", "Leave Type", "Department"):
        add_permission(doctype, ROLE, 0)
        update_permission_property(doctype, ROLE, 0, "read", 1)
    for admin_role in ("HR Manager", "System Manager"):
        add_permission("Employee", admin_role, 1)
        update_permission_property("Employee", admin_role, 1, "read", 1)
        update_permission_property("Employee", admin_role, 1, "write", 1)
    role = frappe.get_doc("Role", ROLE)
    role.desk_access = 0
    role.save(ignore_permissions=True)

class SelfServiceEmployeeMixin:
    def update_user(self):
        # Core automatically adds the Desk-enabled Employee role. Dedicated
        # portal accounts keep their Website User role; profile reads Employee.
        if self.user_id and ROLE in frappe.get_roles(self.user_id):
            return
        return super().update_user()


def correction_permission(doc, user=None, ptype=None, **kwargs):
    user = user or frappe.session.user
    if restricted(user):
        return record_permission(doc, user=user, ptype=ptype)
    if user == 'Administrator' or {'System Manager', 'HR Manager'}.intersection(frappe.get_roles(user)):
        return True
    return doc.approver == user


def correction_query(user=None):
    user = user or frappe.session.user
    if restricted(user):
        return query_condition(user)
    if user == 'Administrator' or {'System Manager', 'HR Manager'}.intersection(frappe.get_roles(user)):
        return ''
    return 'approver = ' + frappe.db.escape(user)


def payment_notification(doc, method=None):
    for row in (doc.get('references') or []) + (doc.get('accounts') or []):
        doctype = row.get('reference_doctype') or row.get('reference_type')
        if doctype in ('Expense Claim', 'Employee Advance') and row.reference_name:
            notify_change(frappe.get_doc(doctype, row.reference_name))


def scoped_query(doctype, user=None):
    user = user or frappe.session.user
    if restricted(user):
        try:
            employee = identity(FEATURES[doctype], user)
        except frappe.PermissionError:
            return '1=0'
        return f"`tab{doctype}`.employee = " + frappe.db.escape(employee.name)
    roles = set(frappe.get_roles(user))
    if user == 'Administrator' or roles.intersection({'System Manager','HR Manager','HR User','Accounts Manager','Accounts User'}) or not roles.intersection({'Employee Manager','Leave Approver','Expense Approver'}):
        return ''
    value = frappe.db.escape(user)
    table = f'`tab{doctype}`'
    condition = f"{table}.employee in (select name from `tabEmployee` where user_id={value} or reports_to in (select name from `tabEmployee` where user_id={value}))"
    field = {'Leave Application':'leave_approver','Expense Claim':'expense_approver','Employee Advance':'ess_approver'}.get(doctype)
    return f'({condition} or {table}.{field} = {value})' if field else condition


def checkin_query(user=None): return scoped_query('Employee Checkin', user)
def attendance_query(user=None): return scoped_query('Attendance', user)
def leave_query(user=None): return scoped_query('Leave Application', user)
def expense_query(user=None): return scoped_query('Expense Claim', user)
def advance_query(user=None): return scoped_query('Employee Advance', user)


@frappe.whitelist(methods=['POST'])
def review_advance(name, decision, comment):
    if decision not in ('Approved', 'Rejected') or not (comment or '').strip():
        frappe.throw('Choose Approve or Reject and enter a review comment')
    doc = frappe.get_doc('Employee Advance', name)
    doc.check_permission('write')
    if not doc.get('ess_approver') or doc.ess_approver != frappe.session.user or frappe.session.user == frappe.db.get_value('Employee', doc.employee, 'user_id'):
        frappe.throw('Only the assigned independent approver can review', frappe.PermissionError)
    if doc.docstatus != 0 or doc.get('ess_decision') != 'Pending':
        frappe.throw('This advance is no longer pending')
    from frappe.model.workflow import get_workflow_name, get_transitions, apply_workflow
    workflow_name = get_workflow_name(doc.doctype)
    if workflow_name:
        action_prefix = 'approve' if decision == 'Approved' else 'reject'
        actions = [t.action for t in get_transitions(doc) if t.action.lower().startswith(action_prefix)]
        if len(actions) != 1:
            frappe.throw('No unique configured workflow action is available')
        doc = apply_workflow(doc.as_dict(), actions[0])
    else:
        doc.ess_decision = decision
        if decision == 'Approved':
            doc.submit()
        else:
            doc.save()
    doc.add_comment('Comment', comment)
    return doc.name


def get_website_user_home_page(user):
    if not user or user in ('Guest', 'Administrator'):
        return None
    if frappe.db.get_value('User', user, 'user_type') != 'Website User':
        return None
    if ROLE in frappe.get_roles(user):
        return 'employee-self-service'
    return None

