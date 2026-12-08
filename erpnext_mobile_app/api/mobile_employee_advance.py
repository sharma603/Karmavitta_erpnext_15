"""Self-service mobile creation for standard HRMS Employee Advance drafts."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from erpnext_mobile_app.mobile_attendance.utils import get_employee_for_user


def _require_employee_advance_create() -> tuple[str, dict]:
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw(_("Log in to request an employee advance."), frappe.PermissionError)

	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions

	permissions = get_mobile_permissions()
	from erpnext_mobile_app.ess import mobile_feature_identity
	employee = mobile_feature_identity("advances", "request_advance")
	if employee:
		return employee, permissions
	if not permissions.get("mobile_access") or not (
		permissions.get("quick_actions", {}).get("request_advance")
		or permissions.get("quick_actions", {}).get("add_employee_advance")
	):
		frappe.throw(_("Employee Advance requests are not enabled for this mobile account."), frappe.PermissionError)
	if not frappe.has_permission("Employee Advance", "create", user=user, throw=False):
		frappe.throw(_("Your ERPNext role does not allow Employee Advance creation."), frappe.PermissionError)

	employee = get_employee_for_user(user)
	if not employee:
		frappe.throw(_("No active employee is linked to this account."), frappe.PermissionError)
	return employee, permissions


def _employee_context(employee: str) -> dict:
	row = frappe.db.get_value(
		"Employee", employee, ["employee_name", "company", "department"], as_dict=True
	)
	if not row or not row.company:
		frappe.throw(_("Your employee record needs a company before you can request an advance."))
	row.employee = employee
	row.company_currency = frappe.db.get_value("Company", row.company, "default_currency")
	row.default_advance_account = frappe.db.get_value(
		"Company", row.company, "default_employee_advance_account"
	)
	return row


def _advance_accounts(company: str, currency: str) -> list[dict]:
	company_currency = frappe.db.get_value("Company", company, "default_currency")
	currencies = list({value for value in (company_currency, currency) if value})
	return frappe.get_all(
		"Account",
		filters={
			"company": company,
			"root_type": "Asset",
			"is_group": 0,
			"account_type": "Receivable",
			"account_currency": ["in", currencies],
		},
		fields=["name", "account_currency"],
		order_by="name asc",
		limit_page_length=0,
	)


@frappe.whitelist()
def get_my_employee_advance_setup():
	"""Return the current employee context and valid accounting choices."""
	employee, _permissions = _require_employee_advance_create()
	context = _employee_context(employee)
	currency = context.company_currency
	accounts = _advance_accounts(context.company, currency)
	default_account = context.default_advance_account
	if default_account and not any(account.name == default_account for account in accounts):
		default_account = None
	default_account_warning = None
	if context.default_advance_account and not default_account:
		default_account_warning = _(
			"Company default Employee Advance account {0} is not a valid Receivable account. Ask Accounts to correct the company default, or choose a valid account for this request."
		).format(context.default_advance_account)
	return {
		"employee": employee,
		"employee_name": context.employee_name,
		"company": context.company,
		"department": context.department,
		"posting_date": nowdate(),
		"currency": currency,
		"currencies": [row.name for row in frappe.get_all("Currency", filters={"enabled": 1}, fields=["name"], order_by="name asc", limit_page_length=0)],
		"accounts": accounts,
		"default_advance_account": default_account,
		"default_account_warning": default_account_warning,
		"modes_of_payment": [row.name for row in frappe.get_all("Mode of Payment", fields=["name"], order_by="name asc", limit_page_length=0)],
	}


@frappe.whitelist()
def get_my_employee_advance_requests():
	"""Return only the logged-in employee's advances when list access is enabled."""
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw(_("Log in to view your employee advances."), frappe.PermissionError)
	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions

	permissions = get_mobile_permissions()
	from erpnext_mobile_app.ess import mobile_feature_identity
	employee = mobile_feature_identity("advances")
	if not employee and (not permissions.get("mobile_access") or not (
		permissions.get("modules", {}).get("employee_advance")
		or permissions.get("quick_actions", {}).get("my_advances")
	)):
		frappe.throw(_("Your Employee Advance list is not enabled for this mobile account."), frappe.PermissionError)
	if not employee and not frappe.has_permission("Employee Advance", "read", user=user, throw=False):
		frappe.throw(_("Your ERPNext role does not allow viewing Employee Advances."), frappe.PermissionError)
	employee = employee or get_employee_for_user(user)
	if not employee:
		frappe.throw(_("No active employee is linked to this account."), frappe.PermissionError)
	return frappe.get_list(
		"Employee Advance",
		filters={"employee": employee},
		fields=["name", "posting_date", "purpose", "advance_amount", "currency", "status", "docstatus", "repay_unclaimed_amount_from_salary"],
		order_by="posting_date desc, creation desc",
		limit_page_length=100,
	)


@frappe.whitelist()
def create_my_employee_advance(
	posting_date: str,
	currency: str,
	purpose: str,
	advance_amount: float,
	advance_account: str,
	mode_of_payment: str | None = None,
	repay_unclaimed_amount_from_salary: int = 0,
):
	"""Create an Employee Advance draft for the signed-in employee only."""
	employee, _permissions = _require_employee_advance_create()
	context = _employee_context(employee)
	purpose = (purpose or "").strip()
	currency = (currency or "").strip()
	advance_account = (advance_account or "").strip()
	if cint(repay_unclaimed_amount_from_salary):
		frappe.throw(_("Salary recovery requires a separately authorized payroll process."), frappe.PermissionError)
	amount = flt(advance_amount)
	if not purpose:
		frappe.throw(_("Enter the purpose of this advance."))
	if amount <= 0:
		frappe.throw(_("Advance Amount must be greater than zero."))
	if not currency or not frappe.db.exists("Currency", currency):
		frappe.throw(_("Select a valid currency."))
	posting_date = getdate(posting_date)
	accounts = _advance_accounts(context.company, currency)
	valid_accounts = {row.name for row in accounts}
	if not advance_account:
		advance_account = context.default_advance_account if context.default_advance_account in valid_accounts else None
	if not advance_account or advance_account not in valid_accounts:
		frappe.throw(_("Select a valid Employee Advance account for your company and currency."))
	if mode_of_payment and not frappe.db.exists("Mode of Payment", mode_of_payment):
		frappe.throw(_("Select a valid Mode of Payment."))
	if context.department and not frappe.db.exists("Department", context.department):
		frappe.throw(_("The department on your Employee record is no longer valid. Ask HR to update your Employee record."))

	company_currency = context.company_currency
	if currency == company_currency:
		exchange_rate = 1
	else:
		from erpnext.setup.utils import get_exchange_rate

		exchange_rate = flt(get_exchange_rate(currency, company_currency))
		if exchange_rate <= 0:
			frappe.throw(_("A valid exchange rate is not available for {0} to {1}.").format(currency, company_currency))

	doc = frappe.get_doc({
		"doctype": "Employee Advance",
		"naming_series": "HR-EAD-.YYYY.-",
		"employee": employee,
		"employee_name": context.employee_name,
		"posting_date": posting_date,
		"company": context.company,
		"department": context.department,
		"currency": currency,
		"exchange_rate": exchange_rate,
		"purpose": purpose,
		"advance_amount": amount,
		"advance_account": advance_account,
		"mode_of_payment": mode_of_payment,
		"repay_unclaimed_amount_from_salary": 0,
	})
	from erpnext_mobile_app.ess import mobile_feature_identity, identity, approver as ess_approver
	ess_employee = mobile_feature_identity("advances", "request_advance")
	if ess_employee:
		if getdate(posting_date) < getdate(nowdate()):
			frappe.throw(_("Business advance date cannot be in the past."))
		doc.ess_approver = ess_approver(identity("advances"), "expenses")
		doc.ess_decision = "Pending"
		doc.ess_required_date = getdate(posting_date)
	# Frappe's fetch_from on advance_account unconditionally replaces an
	# explicitly selected account with the Company default during link
	# validation. Validate every Link field above, then skip that fetch so the
	# selected, company-scoped Receivable account is preserved.
	previous_ess_write = getattr(frappe.flags, "ess_write", False)
	try:
		frappe.flags.ess_write = True
		doc.insert(ignore_links=True, ignore_permissions=True)
	finally:
		frappe.flags.ess_write = previous_ess_write
	if ess_employee:
		from frappe.desk.form.assign_to import _add as add
		add({"assign_to": [doc.ess_approver], "doctype": doc.doctype, "name": doc.name, "description": "Review business expense advance"}, ignore_permissions=True)
	return {
		"name": doc.name,
		"employee": doc.employee,
		"employee_name": doc.employee_name,
		"company": doc.company,
		"posting_date": str(doc.posting_date),
		"currency": doc.currency,
		"advance_amount": flt(doc.advance_amount),
		"status": doc.status or "Draft",
		"docstatus": doc.docstatus,
	}
