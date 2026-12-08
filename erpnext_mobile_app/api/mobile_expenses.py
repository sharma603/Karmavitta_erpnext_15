"""Authenticated mobile self-service endpoints for standard HRMS Expense Claims."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from erpnext_mobile_app.mobile_attendance.utils import get_employee_for_user


def _require_mobile_expenses(*, create: bool = False) -> tuple[str, dict]:
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw(_("Log in to view expense claims."), frappe.PermissionError)

	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions

	permissions = get_mobile_permissions()
	from erpnext_mobile_app.ess import mobile_feature_identity
	employee = mobile_feature_identity("expenses", "claim_expenses" if create else None)
	if employee:
		return employee, permissions
	claim_action = "create" if create else "view"
	if not permissions.get("mobile_access"):
		frappe.throw(_("Expense Claims are not enabled for this mobile account."), frappe.PermissionError)
	if create:
		if not permissions.get("quick_actions", {}).get("add_expense_claim"):
			frappe.throw(_("Expense Claim creation is not enabled for this mobile account."), frappe.PermissionError)
	elif not permissions.get("screens", {}).get("expense_claims") or not permissions.get("actions", {}).get("Expense Claim", {}).get(claim_action):
		frappe.throw(_("Your mobile permissions do not allow this expense claim action."), frappe.PermissionError)
	permission_type = "create" if create else "read"
	if not frappe.has_permission("Expense Claim", permission_type, user=user, throw=False):
		frappe.throw(_("Your ERPNext role does not allow this expense claim action."), frappe.PermissionError)

	employee = get_employee_for_user(user)
	if not employee:
		frappe.throw(_("No active employee is linked to this account."), frappe.PermissionError)
	return employee, permissions


def _employee_context(employee: str) -> frappe._dict:
	row = frappe.db.get_value(
		"Employee",
		employee,
		["employee_name", "company", "department", "expense_approver"],
		as_dict=True,
	)
	if not row or not row.company:
		frappe.throw(_("Your employee record needs a company before you can submit expenses."))
	row.employee = employee
	return row

	


def _configured_expense_approver(employee: str) -> str | None:
	"""Use HRMS' configured Employee or primary Department approver."""
	from hrms.api import get_expense_approval_details

	return get_expense_approval_details(employee).get("expense_approver")


def _workflow_state(doc) -> str | None:
	from frappe.model.workflow import get_workflow_name

	workflow_name = get_workflow_name("Expense Claim")
	if not workflow_name:
		return None
	workflow = frappe.get_cached_doc("Workflow", workflow_name)
	fieldname = workflow.workflow_state_field or "workflow_state"
	return doc.get(fieldname) if doc.meta.get_field(fieldname) else None


def _claim_payload(doc, *, include_details: bool = False) -> dict:
	from hrms.hr.doctype.expense_claim.expense_claim import get_outstanding_amount_for_claim

	company_currency = frappe.db.get_value("Company", doc.company, "default_currency")
	reimbursed = flt(doc.total_amount_reimbursed)
	outstanding = get_outstanding_amount_for_claim(doc)
	approval_status = doc.get("approval_status") or "Draft"
	status = doc.get("status") or "Draft"
	if status == "Paid" or (doc.docstatus == 1 and outstanding <= 0):
		payment_status = "Reimbursed"
	elif doc.docstatus == 1 and reimbursed > 0:
		payment_status = "Partially Reimbursed"
	elif doc.docstatus == 1 and approval_status == "Approved":
		payment_status = "Awaiting Reimbursement"
	elif status == "Cancelled":
		payment_status = "Cancelled"
	else:
		payment_status = "Not Paid"

	payload = {
		"name": doc.name,
		"employee": doc.employee,
		"employee_name": doc.employee_name,
		"company": doc.company,
		"currency": company_currency,
		"claim_date": str(doc.posting_date or doc.creation or nowdate()),
		"posting_date": str(doc.posting_date or ""),
		"description": doc.remark or "",
		"approval_status": approval_status,
		"workflow_state": _workflow_state(doc),
		"mobile_submitted_for_approval": bool(cint(doc.get("mobile_submitted_for_approval"))),
		"mobile_submitted_at": str(doc.get("mobile_submitted_at") or ""),
		"status": status,
		"docstatus": cint(doc.docstatus),
		"is_paid": bool(cint(doc.is_paid)),
		"clearance_date": str(doc.clearance_date or ""),
		"mode_of_payment": doc.mode_of_payment,
		"payment_status": payment_status,
		"expense_approver": doc.expense_approver,
		"expense_approver_name": frappe.db.get_value("User", doc.expense_approver, "full_name") if doc.expense_approver else None,
		"mobile_request_id": doc.get("mobile_request_id"),
		"project": doc.project,
		"cost_center": doc.cost_center,
		"total_claimed_amount": flt(doc.total_claimed_amount),
		"total_sanctioned_amount": flt(doc.total_sanctioned_amount),
		"total_amount_reimbursed": reimbursed,
		"outstanding_amount": max(outstanding, 0),
		"total_advance_amount": flt(doc.total_advance_amount),
		"total_taxes_and_charges": flt(doc.total_taxes_and_charges),
		"grand_total": flt(doc.grand_total),
		"modified": str(doc.modified or ""),
		"modified_by": doc.modified_by,
	}
	if include_details:
		payload["expenses"] = [
			{
				"name": row.name,
				"expense_date": str(row.expense_date or ""),
				"expense_type": row.expense_type,
				"description": row.description or "",
				"amount": flt(row.amount),
				"sanctioned_amount": flt(row.sanctioned_amount),
				"project": row.project,
				"cost_center": row.cost_center,
			}
			for row in doc.get("expenses", [])
		]
		payload["taxes"] = [
			{"description": row.description or row.account_head, "rate": flt(row.rate), "tax_amount": flt(row.tax_amount), "total": flt(row.total)}
			for row in doc.get("taxes", [])
		]
		payload["advances"] = [
			{"employee_advance": row.employee_advance, "allocated_amount": flt(row.allocated_amount), "return_amount": flt(row.return_amount)}
			for row in doc.get("advances", [])
		]
		payload["receipts"] = [
			{"name": file.name, "file_name": file.file_name, "file_url": file.file_url, "is_private": bool(file.is_private)}
			for file in frappe.get_all(
				"File",
				filters={"attached_to_doctype": "Expense Claim", "attached_to_name": doc.name},
				fields=["name", "file_name", "file_url", "is_private"],
				order_by="creation asc",
				limit_page_length=100,
			)
		]
		payload["approval_comments"] = _approval_comments(doc)
		payload["timeline"] = _claim_timeline(doc)
	return payload


def _approval_comments(doc) -> list[dict]:
	rows = frappe.get_all(
		"Comment",
		filters={"reference_doctype": doc.doctype, "reference_name": doc.name},
		fields=["content", "comment_by", "creation", "comment_type"],
		order_by="creation asc",
		limit_page_length=200,
	)
	return [
		{"content": row.content, "by": row.comment_by, "at": str(row.creation), "type": row.comment_type}
		for row in rows
		if row.content and row.comment_type in ("Comment", "Info", "Label")
	]


def _claim_timeline(doc) -> list[dict]:
	events = [{"kind": "created", "label": "Claim created", "at": str(doc.creation), "by": doc.owner}]
	if doc.get("mobile_submitted_for_approval"):
		events.append({
			"kind": "sent",
			"label": "Sent for approval",
			"at": str(doc.get("mobile_submitted_at") or doc.creation),
			"by": doc.owner,
		})

	for version in frappe.get_all(
		"Version",
		filters={"ref_doctype": doc.doctype, "docname": doc.name},
		fields=["data", "owner", "creation"],
		order_by="creation asc",
		limit_page_length=200,
	):
		try:
			changes = json.loads(version.data or "{}").get("changed", [])
		except (TypeError, ValueError):
			continue
		for change in changes:
			if not change or change[0] not in {"approval_status", "workflow_state"}:
				continue
			state = str(change[-1] or "")
			if state in {"Approved", "Rejected"}:
				events.append({"kind": state.lower(), "label": state, "at": str(version.creation), "by": version.owner})

	for doctype, child_doctype, ref_field, ref_type_field, date_field, amount_field in (
		("Payment Entry", "Payment Entry Reference", "reference_name", "reference_doctype", "posting_date", "allocated_amount"),
		("Journal Entry", "Journal Entry Account", "reference_name", "reference_type", "posting_date", "debit_in_account_currency"),
	):
		refs = frappe.get_all(
			child_doctype,
			filters={ref_field: doc.name, ref_type_field: "Expense Claim", "docstatus": 1},
			fields=["parent", amount_field],
			limit_page_length=100,
		)
		for ref in refs:
			payment = frappe.db.get_value(doctype, ref.parent, [date_field, "docstatus"], as_dict=True)
			if payment and cint(payment.docstatus) == 1:
				events.append({
					"kind": "reimbursement",
					"label": "Reimbursement recorded",
					"at": str(payment.posting_date or ""),
					"reference": ref.parent,
					"amount": flt(ref.get(amount_field)),
				})
	return sorted(events, key=lambda event: event.get("at") or "")


def _doc_for_employee(name: str, employee: str):
	if not frappe.db.exists("Expense Claim", name):
		frappe.throw(_("Expense Claim not found."), frappe.DoesNotExistError)
	doc = frappe.get_doc("Expense Claim", name)
	if doc.employee != employee:
		frappe.throw(_("This claim does not belong to your employee record."), frappe.PermissionError)
	return doc


@frappe.whitelist()
def get_my_expense_claim_data(from_date: str | None = None, to_date: str | None = None):
	employee, permissions = _require_mobile_expenses()
	context = _employee_context(employee)
	filters: dict = {"employee": employee}
	if from_date and to_date:
		filters["posting_date"] = ["between", [getdate(from_date), getdate(to_date)]]
	elif from_date:
		filters["posting_date"] = [">=", getdate(from_date)]
	elif to_date:
		filters["posting_date"] = ["<=", getdate(to_date)]
	claims = frappe.get_all(
		"Expense Claim",
		filters=filters,
		fields=["name"],
		order_by="posting_date desc, modified desc",
		limit_page_length=200,
	)
	docs = [frappe.get_doc("Expense Claim", row.name) for row in claims]
	items = [_claim_payload(doc) for doc in docs]
	currency = frappe.db.get_value("Company", context.company, "default_currency")
	awaiting = [item for item in items if item["mobile_submitted_for_approval"] and item["approval_status"] == "Draft" and item["docstatus"] == 0]
	approved_unpaid = [item for item in items if item["approval_status"] == "Approved" and item["docstatus"] == 1 and item["outstanding_amount"] > 0]
	expense_approver = _configured_expense_approver(employee)
	return {
		"success": True,
		"employee": employee,
		"employee_name": context.employee_name,
		"company": context.company,
		"currency": currency,
		"expense_approver": expense_approver,
		"expense_approver_name": frappe.db.get_value("User", expense_approver, "full_name") if expense_approver else None,
		"expense_approver_required": bool(frappe.db.get_single_value("HR Settings", "expense_approver_mandatory_in_expense_claim")),
		"expense_types": _expense_types(context.company),
		"projects": _link_options("Project", permissions, context.company) if permissions.get("modules", {}).get("projects") else [],
		"cost_centers": _link_options("Cost Center", permissions, context.company) if permissions.get("modules", {}).get("accounting") else [],
		"summary": {
			"awaiting_approval": sum(item["total_claimed_amount"] for item in awaiting),
			"approved_unpaid": sum(item["outstanding_amount"] for item in approved_unpaid),
			"reimbursed": sum(item["total_amount_reimbursed"] for item in items if item["approval_status"] == "Approved"),
			"awaiting_count": len(awaiting),
			"approved_unpaid_count": len(approved_unpaid),
			"reimbursed_count": sum(1 for item in items if item["approval_status"] == "Approved" and item["total_amount_reimbursed"] > 0),
		},
		"claims": items,
	}


@frappe.whitelist()
def get_my_expense_claim_setup():
	"""Return only the setup needed to create a self-service expense claim."""
	employee, permissions = _require_mobile_expenses(create=True)
	context = _employee_context(employee)
	expense_approver = _configured_expense_approver(employee)
	return {
		"success": True,
		"employee": employee,
		"employee_name": context.employee_name,
		"company": context.company,
		"currency": frappe.db.get_value("Company", context.company, "default_currency"),
		"expense_approver": expense_approver,
		"expense_approver_name": frappe.db.get_value("User", expense_approver, "full_name") if expense_approver else None,
		"expense_approver_required": bool(frappe.db.get_single_value("HR Settings", "expense_approver_mandatory_in_expense_claim")),
		"expense_types": _expense_types(context.company),
		"projects": _link_options("Project", permissions, context.company) if permissions.get("modules", {}).get("projects") else [],
		"cost_centers": _link_options("Cost Center", permissions, context.company) if permissions.get("modules", {}).get("accounting") else [],
	}


def _expense_types(company: str) -> list[dict]:
	rows = frappe.get_all("Expense Claim Type", fields=["name"], order_by="name asc", limit_page_length=0)
	configured = set(
		frappe.get_all(
			"Expense Claim Account",
			filters={"company": company, "default_account": ["is", "set"]},
			fields=["parent"],
			pluck="parent",
			limit_page_length=0,
		)
	)
	return [{"name": row.name} for row in rows if row.name in configured]


def _link_options(doctype: str, permissions: dict, company: str) -> list[dict]:
	if not frappe.has_permission(doctype, "read", throw=False):
		return []
	try:
		filters = {"company": company}
		if doctype == "Cost Center":
			filters["is_group"] = 0
		else:
			filters["status"] = ["not in", ["Cancelled", "Completed"]]
		return frappe.get_list(doctype, filters=filters, fields=["name"], order_by="name asc", limit_page_length=1000)
	except Exception:
		return []


@frappe.whitelist()
def get_my_expense_claim_details(name: str):
	employee, _ = _require_mobile_expenses()
	doc = _doc_for_employee(name, employee)
	return _claim_payload(doc, include_details=True)


@frappe.whitelist()
def get_expense_claim_approval_details(name: str):
	"""Return full claim details only to the assigned mobile expense approver."""
	user = frappe.session.user
	_require_expense_approval_access(user)
	if not frappe.db.has_column("Expense Claim", "mobile_submitted_for_approval"):
		frappe.throw(_("Run Bench Migrate to install the mobile expense fields before reviewing claims."))
	if not frappe.db.exists("Expense Claim", name):
		frappe.throw(_("Expense Claim not found."), frappe.DoesNotExistError)
	doc = frappe.get_doc("Expense Claim", name)
	if doc.employee == get_employee_for_user(user):
		frappe.throw(_("Employees cannot approve their own claims."), frappe.PermissionError)
	if doc.expense_approver != user:
		frappe.throw(_("This claim is not assigned to you for approval."), frappe.PermissionError)
	if doc.docstatus != 0 or doc.approval_status != "Draft" or not cint(doc.get("mobile_submitted_for_approval")):
		frappe.throw(_("This expense claim is no longer awaiting your approval."))
	return _claim_payload(doc, include_details=True)


@frappe.whitelist()
def decide_expense_claim_approval(name: str, action: str):
	"""Approve or reject a pending claim as its assigned Expense Approver."""
	user = frappe.session.user
	permissions = _require_expense_approval_access(user)
	action = (action or "").strip().title()
	if action not in {"Approve", "Reject"}:
		frappe.throw(_("Choose Approve or Reject."))
	if not permissions.get("actions", {}).get("Expense Claim", {}).get("submit"):
		frappe.throw(_("Your mobile permissions do not allow expense claim approval."), frappe.PermissionError)
	if not frappe.db.exists("Expense Claim", name):
		frappe.throw(_("Expense Claim not found."), frappe.DoesNotExistError)
	doc = frappe.get_doc("Expense Claim", name)
	if doc.employee == get_employee_for_user(user):
		frappe.throw(_("Employees cannot approve their own claims."), frappe.PermissionError)
	if doc.expense_approver != user:
		frappe.throw(_("This claim is not assigned to you for approval."), frappe.PermissionError)
	if doc.docstatus != 0 or doc.approval_status != "Draft" or not cint(doc.get("mobile_submitted_for_approval")):
		frappe.throw(_("This expense claim is no longer awaiting your approval."))
	if not frappe.has_permission("Expense Claim", "submit", doc=doc, user=user, throw=False):
		frappe.throw(_("Your ERPNext role does not allow you to submit this expense claim."), frappe.PermissionError)

	doc.approval_status = "Approved" if action == "Approve" else "Rejected"
	if action == "Approve":
		for row in doc.get("expenses", []):
			row.sanctioned_amount = row.amount

	from frappe.model.workflow import get_workflow_name, get_transitions

	workflow_name = get_workflow_name(doc.doctype)
	workflow = frappe.get_cached_doc("Workflow", workflow_name) if workflow_name else None
	if workflow:
		if not frappe.has_permission("Expense Claim", "write", doc=doc, user=user, throw=False):
			frappe.throw(_("Your ERPNext role does not allow updating this expense claim."), frappe.PermissionError)
		transition = next(
			(
				item
				for item in get_transitions(doc, workflow)
				if item.action.strip().lower().startswith(action.lower())
			),
			None,
		)
		if not transition:
			frappe.throw(_("No {0} workflow action is available for this claim.").format(action.lower()))
		doc.save()
		doc.reload()
		from frappe.model.workflow import apply_workflow

		doc = apply_workflow(doc.as_dict(), transition.action)
	else:
		doc.submit()

	return _claim_payload(doc, include_details=True)


@frappe.whitelist()
def save_my_expense_claim(
	request_id: str,
	claim: str,
	send_for_approval: int = 0,
):
	employee, permissions = _require_mobile_expenses(create=True)
	if not frappe.db.has_column("Expense Claim", "mobile_request_id"):
		frappe.throw(_("Run Bench Migrate to install the mobile expense fields before submitting claims."))
	request_id = (request_id or "").strip()
	if not request_id or len(request_id) > 100:
		frappe.throw(_("A valid request identifier is required."))
	try:
		payload = json.loads(claim or "{}") if isinstance(claim, str) else (claim or {})
	except (TypeError, ValueError):
		frappe.throw(_("Invalid expense claim data."))
	if not isinstance(payload, dict):
		frappe.throw(_("Invalid expense claim data."))

	context = _employee_context(employee)
	configured_expense_types = {item["name"] for item in _expense_types(context.company)}
	rows = payload.get("expenses") or []
	if not isinstance(rows, list) or not rows:
		frappe.throw(_("Add at least one expense row."))
	clean_rows = []
	for index, row in enumerate(rows, start=1):
		date = getdate(row.get("expense_date")) if row.get("expense_date") else None
		expense_type = (row.get("expense_type") or "").strip()
		description = (row.get("description") or "").strip()
		amount = flt(row.get("amount"))
		if not date or not expense_type or not description or amount <= 0:
			frappe.throw(_("Expense row {0} needs a date, type, description, and amount greater than zero.").format(index))
		if expense_type not in configured_expense_types:
			frappe.throw(_("Expense row {0} uses an expense type not configured for this company.").format(index))
		clean_rows.append({
			"expense_date": date,
			"expense_type": expense_type,
			"description": description,
			"amount": amount,
		})

	approver = _configured_expense_approver(employee)
	from erpnext_mobile_app.ess import mobile_feature_identity, identity, approver as ess_approver
	if cint(send_for_approval) and mobile_feature_identity("expenses", "claim_expenses"):
		approver = ess_approver(identity("expenses"), "expenses")
	if cint(send_for_approval) and not approver:
		frappe.throw(_("No expense approver is assigned to your employee or department. Ask HR to assign one."))

	claim_name = frappe.db.get_value("Expense Claim", {"mobile_request_id": request_id}, "name")
	is_new = not bool(claim_name)
	if claim_name:
		doc = frappe.get_doc("Expense Claim", claim_name)
		if doc.employee != employee:
			frappe.throw(_("This request identifier belongs to another employee."), frappe.PermissionError)
		from erpnext_mobile_app.ess import mobile_feature_identity
		ess_employee = mobile_feature_identity("expenses", "claim_expenses")
		if not ess_employee and (not permissions.get("actions", {}).get("Expense Claim", {}).get("edit") or not frappe.has_permission(
			"Expense Claim", "write", doc=doc, user=frappe.session.user, throw=False
		)):
			frappe.throw(_("Your permissions do not allow editing this claim."), frappe.PermissionError)
		if doc.docstatus != 0 or doc.approval_status != "Draft":
			return _claim_payload(doc)
		was_sent = bool(cint(doc.get("mobile_submitted_for_approval")))
		if was_sent and not cint(send_for_approval):
			frappe.throw(_("This claim has already been sent for approval and can no longer be edited."))
		if was_sent:
			return _claim_payload(doc)
	else:
		doc = frappe.new_doc("Expense Claim")
		was_sent = False
		doc.mobile_request_id = request_id

	if doc.employee and doc.employee != employee:
		frappe.throw(_("This request identifier belongs to another employee."), frappe.PermissionError)
	if payload.get("project"):
		project = payload["project"]
		if not permissions.get("modules", {}).get("projects") or not frappe.has_permission("Project", "read", project, throw=False):
			frappe.throw(_("You do not have permission to select this project."), frappe.PermissionError)
		if frappe.db.get_value("Project", project, "company") not in (None, "", context.company):
			frappe.throw(_("The selected project belongs to another company."))
	if payload.get("cost_center"):
		cost_center = payload["cost_center"]
		if not permissions.get("modules", {}).get("accounting") or not frappe.has_permission("Cost Center", "read", cost_center, throw=False):
			frappe.throw(_("You do not have permission to select this cost center."), frappe.PermissionError)
		if frappe.db.get_value("Cost Center", cost_center, "company") != context.company:
			frappe.throw(_("The selected cost center belongs to another company."))
	import erpnext
	selected_cost_center = payload.get("cost_center") or erpnext.get_default_cost_center(context.company)
	if not selected_cost_center:
		frappe.throw(_("Select a cost center or ask Accounts to set a company default cost center."))

	doc.employee = employee
	doc.company = context.company
	# Mobile expense amounts are entered in the company's currency. Desk
	# normally supplies this rate, but API inserts must set it explicitly.
	company_currency = frappe.get_cached_value("Company", context.company, "default_currency")
	if not company_currency:
		frappe.throw(_("Set the company's default currency before saving expenses."))
	if doc.currency and doc.currency != company_currency:
		frappe.throw(_("Edit foreign-currency expense claims in ERPNext Desk."))
	doc.currency = company_currency
	doc.exchange_rate = 1
	doc.department = context.department
	# HRMS notifies the approver unconditionally after insert. Keep saved drafts
	# unassigned so they do not look like approval requests; assign only on send.
	doc.expense_approver = approver if cint(send_for_approval) else None
	doc.posting_date = doc.posting_date or nowdate()
	doc.project = payload.get("project") or None
	doc.cost_center = selected_cost_center
	doc.remark = (payload.get("description") or "").strip()
	doc.set("expenses", [])
	for row in clean_rows:
		item = doc.append("expenses", row)
		item.project = doc.project
		item.cost_center = doc.cost_center
	doc.mobile_submitted_for_approval = cint(send_for_approval)
	if send_for_approval:
		doc.mobile_submitted_at = doc.mobile_submitted_at or now_datetime()
	else:
		doc.mobile_submitted_at = None
	doc.flags.ignore_permissions = True
	previous_ess_write = getattr(frappe.flags, "ess_write", False)
	try:
		frappe.flags.ess_write = True
		if doc.is_new():
			doc.insert(ignore_permissions=True)
		else:
			doc.save(ignore_permissions=True)
	finally:
		frappe.flags.ess_write = previous_ess_write
	if send_for_approval and was_sent is False and not is_new:
		# HRMS notifies automatically on insert; an existing saved draft needs its send event.
		doc.notify_approver()
	return _claim_payload(doc)


@frappe.whitelist()
def get_pending_expense_approvals():
	user = frappe.session.user
	_require_expense_approval_access(user)
	if not frappe.db.has_column("Expense Claim", "mobile_submitted_for_approval"):
		return []
	claims = frappe.get_all(
		"Expense Claim",
		filters={
			"expense_approver": user,
			"approval_status": "Draft",
			"docstatus": 0,
			"mobile_submitted_for_approval": 1,
		},
		fields=["name"],
		order_by="modified desc",
		limit_page_length=100,
	)
	return [_claim_payload(frappe.get_doc("Expense Claim", row.name)) for row in claims]


def _require_expense_approval_access(user: str) -> dict:
	if not user or user == "Guest":
		frappe.throw(_("Log in to view expense approvals."), frappe.PermissionError)
	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions

	permissions = get_mobile_permissions()
	if (
		not permissions.get("mobile_access")
		or not (
			permissions.get("screens", {}).get("approvals")
			and permissions.get("modules", {}).get("approvals")
			or permissions.get("quick_actions", {}).get("pending_approvals")
		)
		or not frappe.has_permission("Expense Claim", "read", user=user, throw=False)
	):
		frappe.throw(_("You do not have permission to review expense claims."), frappe.PermissionError)
	return permissions


@frappe.whitelist(methods=["POST"])
def upload_my_expense_receipt(docname: str, **kwargs):
	"""Attach private receipts only to the authenticated employee's claim."""
	employee, _ = _require_mobile_expenses(create=True)
	doc = _doc_for_employee(docname, employee)
	if doc.docstatus == 2 or doc.approval_status == "Rejected":
		frappe.throw(_("Receipts cannot be added to a cancelled or rejected claim."))
	file = frappe.request.files.get("file")
	if not file:
		frappe.throw(_("Choose a receipt file."))
	from pathlib import Path
	from mimetypes import guess_type
	filename = Path(file.filename or "receipt").name
	if guess_type(filename)[0] not in {"image/jpeg", "image/png", "application/pdf"}:
		frappe.throw(_("Receipts must be JPG, PNG or PDF files."))
	content = file.stream.read(10 * 1024 * 1024 + 1)
	if not content or len(content) > 10 * 1024 * 1024:
		frappe.throw(_("Receipt files must be non-empty and no larger than 10 MB."))
	return frappe.get_doc({
		"doctype": "File", "file_name": filename, "content": content,
		"is_private": 1, "attached_to_doctype": "Expense Claim", "attached_to_name": doc.name,
	}).insert(ignore_permissions=True)
