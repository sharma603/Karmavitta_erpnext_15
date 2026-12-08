"""Self-service mobile endpoints for HRMS Leave Applications."""

from __future__ import annotations

import frappe
from frappe.utils import cint, getdate, nowdate

from erpnext_mobile_app.mobile_attendance.utils import get_employee_for_user


def _require_mobile_leave(*, create=False) -> str:
	"""Require the Leave screen and bind every operation to the logged-in employee."""
	from erpnext_mobile_app.ess import mobile_feature_identity
	employee = mobile_feature_identity("leave", "apply_leave" if create else None)
	if employee:
		return employee
	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions

	permissions = get_mobile_permissions()
	if not permissions.get("mobile_access") or not (
		permissions.get("screens", {}).get("leave")
		or permissions.get("quick_actions", {}).get("apply_leave")
	):
		frappe.throw("Leave is not enabled for this mobile account", frappe.PermissionError)
	if not frappe.has_permission("Leave Application", "create", user=frappe.session.user, throw=False):
		frappe.throw("Your ERPNext role does not allow Leave Application creation", frappe.PermissionError)
	employee = get_employee_for_user(frappe.session.user)
	if not employee:
		frappe.throw("No active employee is linked to this account", frappe.PermissionError)
	return employee


def _application_payload(row) -> dict:
	return {
		"name": row.name,
		"employee": row.employee,
		"employee_name": row.employee_name,
		"leave_type": row.leave_type,
		"from_date": str(row.from_date),
		"to_date": str(row.to_date),
		"total_leave_days": row.total_leave_days,
		"half_day": bool(cint(row.half_day)),
		"status": row.status,
		"workflow_state": row.get("mobile_workflow_state"),
		"review_reason": row.get("synergy_review_reason"),
		"description": row.description,
		"follow_via_email": bool(cint(getattr(row, "follow_via_email", 0))),
	}


@frappe.whitelist()
def get_my_leave_data():
	"""Return only the signed-in employee's applications and HRMS-calculated balances."""
	employee = _require_mobile_leave()
	from hrms.hr.doctype.leave_application.leave_application import get_leave_details

	leave_details = get_leave_details(employee, getdate(nowdate()))
	leave_approver = leave_details.get("leave_approver")
	applications = frappe.get_all(
		"Leave Application",
		filters={"employee": employee},
		fields=[
			"name", "employee", "employee_name", "leave_type", "from_date", "to_date",
			"total_leave_days", "half_day", "status", "description",
		],
		order_by="modified desc",
		limit_page_length=50,
	)
	from frappe.model.workflow import get_workflow_name
	workflow_name = get_workflow_name("Leave Application")
	if workflow_name:
		field = frappe.get_cached_doc("Workflow", workflow_name).workflow_state_field
		for row in applications:
			row.mobile_workflow_state = frappe.db.get_value("Leave Application", row.name, field)
			if frappe.get_meta("Leave Application").has_field("synergy_review_reason"):
				row.synergy_review_reason = frappe.db.get_value("Leave Application", row.name, "synergy_review_reason")
	leave_types = frappe.get_all(
		"Leave Type",
		fields=["name", "is_lwp", "is_optional_leave"],
		order_by="name asc",
		limit_page_length=0,
	)
	balances = [
		{"leave_type": leave_type, **details}
		for leave_type, details in leave_details.get("leave_allocation", {}).items()
	]
	return {
		"success": True,
		"employee": employee,
		"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
		"applications": [_application_payload(row) for row in applications],
		"balances": balances,
		"leave_types": leave_types,
		"leave_approver": leave_approver,
		"leave_approver_name": frappe.db.get_value("User", leave_approver, "full_name") if leave_approver else None,
		"posting_date": nowdate(),
		"approver_required": bool(
			frappe.db.get_single_value("HR Settings", "leave_approver_mandatory_in_leave_application")
		),
	}


@frappe.whitelist()
def apply_for_my_leave(
	leave_type: str,
	from_date: str,
	to_date: str,
	description: str = "",
	half_day: int = 0,
	half_day_date: str | None = None,
	follow_via_email: int = 1,
):
	"""Create a pending Leave Application for the current employee only."""
	employee = _require_mobile_leave(create=True)
	leave_type = (leave_type or "").strip()
	description = (description or "").strip()
	if not leave_type or not frappe.db.exists("Leave Type", leave_type):
		frappe.throw("Select a valid leave type")

	start, end = getdate(from_date), getdate(to_date)
	if end < start:
		frappe.throw("To date cannot be before from date")
	is_half_day = cint(half_day)
	selected_half_day_date = getdate(half_day_date) if half_day_date else None
	if is_half_day and selected_half_day_date and not start <= selected_half_day_date <= end:
		frappe.throw("Half-day date must be within the selected leave dates")

	from hrms.hr.doctype.leave_application.leave_application import get_leave_approver

	approver = get_leave_approver(employee)
	from erpnext_mobile_app.ess import mobile_feature_identity, identity, approver as ess_approver
	if mobile_feature_identity("leave", "apply_leave"):
		approver = ess_approver(identity("leave"), "leave")
	approver_required = frappe.db.get_single_value(
		"HR Settings", "leave_approver_mandatory_in_leave_application"
	)
	if approver_required and not approver:
		frappe.throw(
			"A leave approver is required, but none is assigned to your employee or department. "
			"Ask HR to assign an approver before submitting."
		)

	doc = frappe.get_doc({
		"doctype": "Leave Application",
		"employee": employee,
		"leave_type": leave_type,
		"company": frappe.db.get_value("Employee", employee, "company"),
		"leave_approver": approver,
		"from_date": start,
		"to_date": end,
		"half_day": is_half_day,
		"half_day_date": selected_half_day_date if is_half_day else None,
		"description": description,
		"follow_via_email": cint(follow_via_email),
	})
	doc.flags.ignore_permissions = True
	from erpnext_mobile_app.ess import insert
	insert(doc)
	doc = submit_mobile_leave(doc)
	return {"success": True, "application": _application_payload(doc)}


def submit_mobile_leave(doc):
	"""Advance a freshly created, identity-bound mobile request to its first review."""
	from frappe.model.workflow import get_workflow_name, get_transitions, apply_workflow
	workflow_name = get_workflow_name(doc.doctype)
	if not workflow_name:
		return doc
	workflow = frappe.get_cached_doc("Workflow", workflow_name)
	actions = sorted({t.action for t in get_transitions(doc, workflow)
		if t.action.strip().lower() in ("submit for approval", "submit", "send for approval")})
	if len(actions) != 1:
		frappe.throw("The leave workflow needs one employee Submit for Approval action.")
	previous = getattr(frappe.flags, "ess_write", False)
	try:
		frappe.flags.ess_write = True
		doc = apply_workflow(doc, actions[0])
	finally:
		frappe.flags.ess_write = previous
	doc.mobile_workflow_state = doc.get(workflow.workflow_state_field)
	return doc


def _require_approval_access():
	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions
	permissions = get_mobile_permissions()
	if not permissions.get("mobile_access") or not (
		permissions.get("screens", {}).get("approvals") and permissions.get("modules", {}).get("approvals")
		or permissions.get("quick_actions", {}).get("pending_approvals")
	):
		frappe.throw("Mobile approvals are not enabled for this account", frappe.PermissionError)
	if not frappe.has_permission("Leave Application", "read"):
		frappe.throw("You cannot read leave approvals", frappe.PermissionError)
	return permissions


def _review_actions(doc):
	from frappe.model.workflow import get_workflow_name, get_transitions, has_approval_access
	if frappe.db.get_value("Employee", doc.employee, "user_id") == frappe.session.user:
		return []
	if not frappe.has_permission(doc.doctype, "write", doc=doc):
		return []
	if get_workflow_name(doc.doctype):
		return [t.action for t in get_transitions(doc)
			if has_approval_access(frappe.session.user, doc, t)
			and t.action.strip().lower() in ("approve", "reject", "return for correction")]
	if doc.docstatus != 0 or doc.status != "Open" or doc.leave_approver != frappe.session.user:
		return []
	return ["Approve", "Reject"] if frappe.has_permission(doc.doctype, "submit", doc=doc) else []


@frappe.whitelist()
def list_pending_leave_approvals():
	_require_approval_access()
	from frappe.model.workflow import get_workflow_name
	workflow_name = get_workflow_name("Leave Application")
	field = frappe.get_cached_doc("Workflow", workflow_name).workflow_state_field if workflow_name else None
	rows = frappe.get_list("Leave Application", filters={"docstatus": 0},
		fields=["name"], order_by="modified desc", limit_page_length=500)
	result = []
	for row in rows:
		doc = frappe.get_doc("Leave Application", row.name)
		actions = _review_actions(doc)
		if actions:
			doc.mobile_workflow_state = doc.get(field) if field else None
			result.append({**_application_payload(doc), "available_actions": actions})
	return result


@frappe.whitelist(methods=["POST"])
def decide_leave_approval(name, action, comment=""):
	permissions = _require_approval_access()
	capabilities = permissions.get("actions", {}).get("Leave Application", {})
	if not capabilities.get("edit"):
		frappe.throw("Mobile leave review is not enabled for this account", frappe.PermissionError)
	doc = frappe.get_doc("Leave Application", name)
	doc.check_permission("write")
	if action not in _review_actions(doc):
		frappe.throw("This action is no longer available for your account. Refresh approvals.", frappe.PermissionError)
	comment = (comment or "").strip()
	if action in ("Reject", "Return for Correction") and not comment:
		frappe.throw("Enter a review reason")
	from frappe.model.workflow import get_workflow_name, get_transitions, apply_workflow
	workflow_name = get_workflow_name(doc.doctype)
	final_action = not workflow_name
	if workflow_name:
		workflow = frappe.get_cached_doc("Workflow", workflow_name)
		transition = next(t for t in get_transitions(doc, workflow) if t.action == action)
		target = next(s for s in workflow.states if s.state == transition.next_state)
		final_action = cint(target.doc_status) == 1
	if final_action and not capabilities.get("submit"):
		frappe.throw("Mobile leave submission is not enabled for this account", frappe.PermissionError)
	if comment and doc.meta.has_field("synergy_review_reason"):
		doc.synergy_review_reason = comment
		doc.save()
	if workflow_name:
		doc = apply_workflow(doc, action)
		doc.mobile_workflow_state = doc.get(frappe.get_cached_doc("Workflow", workflow_name).workflow_state_field)
	else:
		doc.status = "Approved" if action == "Approve" else "Rejected"
		doc.submit()
	if comment:
		doc.add_comment("Comment", comment)
	return {"success": True, "application": _application_payload(doc)}


@frappe.whitelist(methods=["POST"])
def resubmit_my_leave(name, description=""):
	employee = _require_mobile_leave(create=True)
	doc = frappe.get_doc("Leave Application", name)
	if doc.employee != employee:
		frappe.throw("This is not your leave request", frappe.PermissionError)
	from frappe.model.workflow import get_workflow_name, get_transitions, apply_workflow
	workflow_name = get_workflow_name(doc.doctype)
	if not workflow_name or doc.docstatus != 0:
		frappe.throw("This request cannot be resubmitted")
	workflow = frappe.get_cached_doc("Workflow", workflow_name)
	if doc.get(workflow.workflow_state_field) not in (workflow.states[0].state, "Returned for Correction"):
		frappe.throw("Only drafts and returned requests can be resubmitted")
	previous = getattr(frappe.flags, "ess_write", False)
	try:
		frappe.flags.ess_write = True
		doc.flags.ignore_permissions = True
		doc.description = (description or "").strip()
		doc.status = "Open"
		doc.save()
		actions = sorted({t.action for t in get_transitions(doc, workflow)
			if t.action.strip().lower() in ("resubmit", "submit for approval", "submit", "send for approval")})
		if len(actions) != 1:
			frappe.throw("No unique resubmission action is configured")
		doc = apply_workflow(doc, actions[0])
	finally:
		frappe.flags.ess_write = previous
	doc.mobile_workflow_state = doc.get(workflow.workflow_state_field)
	return {"success": True, "application": _application_payload(doc)}
