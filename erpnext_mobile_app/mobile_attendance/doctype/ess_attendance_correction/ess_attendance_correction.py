# Copyright (c) 2026, Synergy and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, getdate, now_datetime


class ESSAttendanceCorrection(Document):
	def validate(self):
		if not self.check_in:
			frappe.throw(_("Requested Check In is required"))
		if self.check_out and get_datetime(self.check_out) <= get_datetime(self.check_in):
			frappe.throw(_("Requested Check Out must be later than Requested Check In"))

	def on_update(self):
		if self.status == "Approved":
			self.apply_correction()

	def apply_correction(self):
		"""Apply ESS attendance correction and recalculate working hours."""
		from erpnext_mobile_app.mobile_attendance.utils import create_mobile_attendance_log
		from erpnext_mobile_app.working_policy.engine import process_daily_attendance_summary

		req_in = get_datetime(self.check_in)
		req_out = get_datetime(self.check_out) if self.check_out else None

		create_mobile_attendance_log(
			employee=self.employee,
			log_type="IN",
			log_time=req_in,
			remarks=f"ESS Corrected Check-in ({self.name})",
		)
		if req_out:
			create_mobile_attendance_log(
				employee=self.employee,
				log_type="OUT",
				log_time=req_out,
				remarks=f"ESS Corrected Check-out ({self.name})",
			)

		att_date = getdate(req_in)
		process_daily_attendance_summary(self.employee, att_date, force=True)

		if not self.reviewed_by:
			self.db_set("reviewed_by", frappe.session.user)
		if not self.reviewed_at:
			self.db_set("reviewed_at", now_datetime())
