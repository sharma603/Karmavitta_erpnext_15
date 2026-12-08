"""ERPNext HR Attendance Integration.

Syncs processed Daily Attendance Summary into standard ERPNext/Frappe HR Attendance doctype
without dependency on Shift Type or Shift Assignment.
"""

from __future__ import annotations

import frappe
from frappe.utils import flt, getdate


def sync_daily_summary_to_hr_attendance(summary_doc, policy=None) -> str | None:
	"""Upsert standard ERPNext HR Attendance record for employee and attendance_date."""
	if not frappe.db.exists("DocType", "Attendance"):
		return None

	employee = summary_doc.employee
	att_date = getdate(summary_doc.attendance_date)

	# Check for existing Attendance record (Draft or Submitted)
	att_name = frappe.db.get_value(
		"Attendance",
		{
			"employee": employee,
			"attendance_date": att_date,
			"docstatus": ["<", 2],
		},
		"name",
	)

	# Determine attendance status from policy and net working hours
	net_hours = flt(summary_doc.net_working_hours, 2)
	normal_limit = flt(policy.normal_working_hours if policy else 8.0)
	half_day_threshold = normal_limit / 2.0

	if net_hours >= half_day_threshold:
		new_status = "Present"
	elif net_hours > 0:
		new_status = "Half Day"
	else:
		new_status = "Absent"

	if att_name:
		att_doc = frappe.get_doc("Attendance", att_name)
		# Do not override approved leave
		if att_doc.status == "On Leave":
			return att_name

		if att_doc.docstatus == 1:
			# Update submitted Attendance without cancel
			values = {
				"working_hours": net_hours,
				"in_time": summary_doc.first_check_in,
				"out_time": summary_doc.last_check_out,
			}
			# Only update status if current is not Work From Home
			if att_doc.status not in ("Work From Home", "On Leave"):
				values["status"] = new_status

			frappe.db.set_value("Attendance", att_doc.name, values, update_modified=True)
			return att_doc.name

		elif att_doc.docstatus == 0:
			att_doc.working_hours = net_hours
			att_doc.in_time = summary_doc.first_check_in
			att_doc.out_time = summary_doc.last_check_out
			if att_doc.status not in ("Work From Home", "On Leave"):
				att_doc.status = new_status
			att_doc.save(ignore_permissions=True)
			att_doc.submit()
			return att_doc.name

	# Create new Attendance record
	att = frappe.new_doc("Attendance")
	att.employee = employee
	att.attendance_date = att_date
	att.status = new_status
	att.working_hours = net_hours
	att.in_time = summary_doc.first_check_in
	att.out_time = summary_doc.last_check_out
	att.company = summary_doc.company

	att.flags.ignore_permissions = True
	att.flags.ignore_validate = True
	att.insert(ignore_permissions=True)
	att.submit()
	return att.name
