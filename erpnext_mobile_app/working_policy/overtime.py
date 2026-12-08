"""Overtime Management and Approval APIs.

Allows authorized HR / Manager users to approve or reject calculated overtime,
maintaining an audit trail and ensuring only approved overtime counts towards payroll.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, now_datetime


@frappe.whitelist()
def approve_overtime(summary_name: str, approved_hours: float | None = None, remarks: str | None = None):
	"""Approve overtime for a Daily Attendance Summary."""
	_check_hr_permission()
	if not frappe.db.exists("Daily Attendance Summary", summary_name):
		frappe.throw(_("Daily Attendance Summary {0} not found").format(summary_name))

	doc = frappe.get_doc("Daily Attendance Summary", summary_name)
	doc.approve_overtime(approved_hours=approved_hours, remarks=remarks)
	return {"status": "success", "approved_hours": doc.approved_overtime_hours}


@frappe.whitelist()
def reject_overtime(summary_name: str, remarks: str | None = None):
	"""Reject overtime for a Daily Attendance Summary."""
	_check_hr_permission()
	if not frappe.db.exists("Daily Attendance Summary", summary_name):
		frappe.throw(_("Daily Attendance Summary {0} not found").format(summary_name))

	doc = frappe.get_doc("Daily Attendance Summary", summary_name)
	doc.reject_overtime(remarks=remarks)
	return {"status": "success"}


@frappe.whitelist()
def bulk_approve_overtime(summary_names: list[str] | str, remarks: str | None = None):
	"""Bulk approve overtime using calculated hours."""
	_check_hr_permission()
	if isinstance(summary_names, str):
		summary_names = frappe.parse_json(summary_names)

	approved_count = 0
	for name in summary_names:
		if frappe.db.exists("Daily Attendance Summary", name):
			doc = frappe.get_doc("Daily Attendance Summary", name)
			if doc.overtime_hours > 0 and doc.overtime_approval_status != "Approved":
				doc.approve_overtime(approved_hours=doc.overtime_hours, remarks=remarks)
				approved_count += 1

	frappe.db.commit()
	return {"status": "success", "approved_count": approved_count}


def _check_hr_permission():
	roles = frappe.get_roles(frappe.session.user)
	allowed = {"System Manager", "HR Manager", "HR User"}
	if not allowed.intersection(set(roles)):
		frappe.throw(
			_("Only HR or System Managers are authorized to manage overtime"),
			frappe.PermissionError,
		)
