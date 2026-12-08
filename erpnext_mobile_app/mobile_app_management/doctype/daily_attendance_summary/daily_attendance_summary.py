# Copyright (c) 2026, Synergy and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime


class DailyAttendanceSummary(Document):
	def autoname(self):
		self.name = f"DAS-{self.employee}-{self.attendance_date}"

	def validate(self):
		self.validate_overtime_values()

	def validate_overtime_values(self):
		if flt(self.approved_overtime_hours) < 0:
			frappe.throw(_("Approved Overtime Hours cannot be negative"))

		if flt(self.approved_overtime_hours) > flt(self.overtime_hours):
			# Alert HR that approved exceeds calculated
			pass

	@frappe.whitelist()
	def approve_overtime(self, approved_hours=None, remarks=None):
		"""Manager/HR action to approve calculated overtime."""
		_check_hr_permission()
		if approved_hours is not None and str(approved_hours).strip() not in ("", "0", "0.0"):
			hours = flt(approved_hours)
		else:
			hours = flt(self.overtime_hours)
		if hours < 0:
			frappe.throw(_("Approved Overtime Hours cannot be negative"))

		self.approved_overtime_hours = hours
		self.overtime_approval_status = "Approved"
		self.approved_by = frappe.session.user
		self.approval_date = now_datetime()
		if remarks:
			self.approval_remarks = (self.approval_remarks or "") + f"\n[{frappe.session.user}]: {remarks}"
		self.save(ignore_permissions=True)
		frappe.msgprint(_("Overtime approved ({0} hours)").format(hours))

	@frappe.whitelist()
	def reject_overtime(self, remarks=None):
		"""Manager/HR action to reject calculated overtime."""
		_check_hr_permission()
		self.approved_overtime_hours = 0.0
		self.overtime_approval_status = "Rejected"
		self.approved_by = frappe.session.user
		self.approval_date = now_datetime()
		if remarks:
			self.approval_remarks = (self.approval_remarks or "") + f"\n[{frappe.session.user} Rejected]: {remarks}"
		self.save(ignore_permissions=True)
		frappe.msgprint(_("Overtime rejected"))

	@frappe.whitelist()
	def reprocess(self):
		"""Recalculate summary from source Mobile Attendance Logs."""
		from erpnext_mobile_app.working_policy.engine import process_daily_attendance_summary

		doc = process_daily_attendance_summary(self.employee, self.attendance_date, force=True)
		return doc.as_dict()


def _check_hr_permission():
	roles = frappe.get_roles(frappe.session.user)
	allowed = {"System Manager", "HR Manager", "HR User"}
	if not allowed.intersection(set(roles)):
		frappe.throw(_("Only HR or System Managers are authorized to approve or reject overtime"), frappe.PermissionError)
