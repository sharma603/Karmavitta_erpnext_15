# Copyright (c) 2026, Synergy and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime

from erpnext_mobile_app.mobile_attendance.hr_sync import sync_attendance_log_to_hrms


class MobileAttendanceLog(Document):
	def before_insert(self):
		if not self.log_time:
			self.log_time = now_datetime()

	def validate(self):
		settings = frappe.get_cached_doc("Mobile App Configuration")
		if not settings.enabled:
			frappe.throw("Mobile Attendance is disabled in settings")

		self._validate_daily_limit(settings)

	def after_insert(self):
		# Sync to HRMS Employee Checkin + Attendance (best-effort) for IN / OUT
		if self.log_type in ("IN", "OUT", "CHECK_IN", "CHECK_OUT"):
			sync_attendance_log_to_hrms(self)

	def _validate_daily_limit(self, settings):
		if not settings.max_checkins_per_day:
			return

		if self.log_type not in ("IN", "CHECK_IN"):
			return

		count = frappe.db.count(
			"Mobile Attendance Log",
			{
				"employee": self.employee,
				"log_type": ["in", ["IN", "CHECK_IN"]],
				"log_time": [">=", getdate(self.log_time)],
			},
		)
		# Current row is not committed yet in some paths; allow == limit - 0 after insert check
		# Count includes rows already saved; this insert is not counted yet.
		if count >= settings.max_checkins_per_day:
			frappe.throw(
				f"Daily check-in limit ({settings.max_checkins_per_day}) reached for this employee"
			)
