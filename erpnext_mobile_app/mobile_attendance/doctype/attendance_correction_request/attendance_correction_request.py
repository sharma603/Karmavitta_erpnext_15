# Copyright (c) 2026, Synergy and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime


class AttendanceCorrectionRequest(Document):
	def validate(self):
		self.validate_times()

	def validate_times(self):
		if not self.requested_check_in:
			frappe.throw(_("Requested Check In is required"))
		if self.requested_check_out:
			if get_datetime(self.requested_check_out) <= get_datetime(self.requested_check_in):
				frappe.throw(_("Requested Check Out must be later than Requested Check In"))

	def on_update(self):
		if self.status == "Approved":
			self.apply_correction()

	def apply_correction(self):
		"""Apply the approved correction to Attendance Session, Mobile Attendance Log,
		Daily Attendance Summary, and ERPNext HR Attendance."""
		if not self.attendance_session:
			return

		if not frappe.db.exists("Attendance Session", self.attendance_session):
			frappe.throw(_("Attendance Session {0} not found").format(self.attendance_session))

		session = frappe.get_doc("Attendance Session", self.attendance_session)
		req_in = get_datetime(self.requested_check_in)
		req_out = get_datetime(self.requested_check_out) if self.requested_check_out else None

		# 1. Update Attendance Session times
		session.check_in = req_in
		if req_out:
			session.check_out = req_out
			session.status = "Completed"

		# Recompute session duration & unpaid breaks
		end_dt = session.check_out or now_datetime()
		span_sec = max(0, int((get_datetime(end_dt) - get_datetime(session.check_in)).total_seconds()))

		unpaid_sec = 0
		for b in session.breaks or []:
			b_start = get_datetime(b.started_at)
			b_end = get_datetime(b.ended_at) if b.ended_at else end_dt
			# Clamp breaks within the corrected session boundaries if needed
			if b_start < req_in:
				b.started_at = req_in
				b_start = req_in
			if req_out and b_end > req_out:
				b.ended_at = req_out
				b_end = req_out
			b_dur = max(0, int((b_end - b_start).total_seconds()))
			b.duration_seconds = b_dur
			if not cint(b.is_paid):
				unpaid_sec += b_dur

		session.unpaid_break_seconds = unpaid_sec
		session.net_working_seconds = max(0, span_sec - unpaid_sec)
		session.flags.ignore_permissions = True
		session.save(ignore_permissions=True)

		# 2. Update or Insert Mobile Attendance Logs for this session
		in_log_name = frappe.db.get_value(
			"Mobile Attendance Log",
			{
				"attendance_session": self.attendance_session,
				"log_type": ["in", ["IN", "CHECK_IN"]],
			},
			"name",
		)
		if in_log_name:
			frappe.db.set_value(
				"Mobile Attendance Log",
				in_log_name,
				{
					"log_time": req_in,
					"remarks": f"Corrected Check-in (Session {session.name})",
				},
				update_modified=True,
			)
		else:
			from erpnext_mobile_app.mobile_attendance.utils import create_mobile_attendance_log
			create_mobile_attendance_log(
				employee=self.employee,
				log_type="IN",
				log_time=req_in,
				remarks=f"Corrected Check-in (Session {session.name})",
				attendance_session=session.name,
			)

		if req_out:
			out_log_name = frappe.db.get_value(
				"Mobile Attendance Log",
				{
					"attendance_session": self.attendance_session,
					"log_type": ["in", ["OUT", "CHECK_OUT"]],
				},
				"name",
			)
			if out_log_name:
				frappe.db.set_value(
					"Mobile Attendance Log",
					out_log_name,
					{
						"log_time": req_out,
						"remarks": f"Corrected Check-out (Session {session.name})",
					},
					update_modified=True,
				)
			else:
				from erpnext_mobile_app.mobile_attendance.utils import create_mobile_attendance_log
				create_mobile_attendance_log(
					employee=self.employee,
					log_type="OUT",
					log_time=req_out,
					remarks=f"Corrected Check-out (Session {session.name})",
					attendance_session=session.name,
				)

		# 3. Recalculate Daily Attendance Summary and sync to ERPNext HR Attendance
		try:
			from erpnext_mobile_app.working_policy.engine import process_daily_attendance_summary
			att_date = getdate(req_in)
			process_daily_attendance_summary(self.employee, att_date, force=True)
		except Exception:
			frappe.log_error(
				title=f"Failed to recalculate Daily Attendance Summary for {self.employee}",
				message=frappe.get_traceback(),
			)

		# Set reviewer if empty
		if not self.reviewer:
			self.db_set("reviewer", frappe.session.user)
		if not self.reviewed_at:
			self.db_set("reviewed_at", now_datetime())

	@frappe.whitelist()
	def approve(self, reason=None):
		self.status = "Approved"
		self.reviewer = frappe.session.user
		self.reviewed_at = now_datetime()
		if reason:
			self.review_reason = reason
		self.save(ignore_permissions=True)
		return {"status": "success", "message": _("Attendance Correction Approved")}

	@frappe.whitelist()
	def reject(self, reason=None):
		self.status = "Rejected"
		self.reviewer = frappe.session.user
		self.reviewed_at = now_datetime()
		if reason:
			self.review_reason = reason
		self.save(ignore_permissions=True)
		return {"status": "success", "message": _("Attendance Correction Rejected")}
