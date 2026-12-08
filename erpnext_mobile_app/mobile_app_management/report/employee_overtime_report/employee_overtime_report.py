# Copyright (c) 2026, Synergy and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def execute(filters=None):
	filters = filters or {}
	columns = get_columns()
	data = get_data(filters)
	report_summary = get_report_summary(data)
	return columns, data, None, None, report_summary


def get_columns():
	return [
		{"label": _("Date"), "fieldname": "attendance_date", "fieldtype": "Date", "width": 115},
		{"label": _("Employee"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 135},
		{"label": _("Employee Name"), "fieldname": "employee_name", "fieldtype": "Data", "width": 180},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 140},
		{"label": _("Working Policy"), "fieldname": "working_policy", "fieldtype": "Link", "options": "Working Policy", "width": 180},
		{"label": _("Net Hours"), "fieldname": "net_working_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": _("Normal Hours"), "fieldname": "normal_working_hours", "fieldtype": "Float", "precision": 2, "width": 120},
		{"label": _("Calculated OT"), "fieldname": "overtime_hours", "fieldtype": "Float", "precision": 2, "width": 125},
		{"label": _("Approved OT"), "fieldname": "approved_overtime_hours", "fieldtype": "Float", "precision": 2, "width": 125},
		{"label": _("Approval Status"), "fieldname": "overtime_approval_status", "fieldtype": "Data", "width": 130},
		{"label": _("Approved By"), "fieldname": "approved_by", "fieldtype": "Link", "options": "User", "width": 160},
		{"label": _("Approval Date"), "fieldname": "approval_date", "fieldtype": "Datetime", "width": 160},
		{"label": _("Approval Remarks"), "fieldname": "approval_remarks", "fieldtype": "Data", "width": 200},
	]


def get_data(filters):
	conditions = ["overtime_hours > 0"]
	values = {}

	if filters.get("company"):
		conditions.append("company = %(company)s")
		values["company"] = filters["company"]

	if filters.get("employee"):
		conditions.append("employee = %(employee)s")
		values["employee"] = filters["employee"]

	if filters.get("from_date"):
		conditions.append("attendance_date >= %(from_date)s")
		values["from_date"] = filters["from_date"]

	if filters.get("to_date"):
		conditions.append("attendance_date <= %(to_date)s")
		values["to_date"] = filters["to_date"]

	if filters.get("approval_status"):
		conditions.append("overtime_approval_status = %(approval_status)s")
		values["approval_status"] = filters["approval_status"]

	where_str = f"WHERE {' AND '.join(conditions)}"

	return frappe.db.sql(
		f"""
		SELECT
			attendance_date,
			employee,
			employee_name,
			company,
			working_policy,
			net_working_hours,
			normal_working_hours,
			overtime_hours,
			approved_overtime_hours,
			overtime_approval_status,
			approved_by,
			approval_date,
			approval_remarks
		FROM `tabDaily Attendance Summary`
		{where_str}
		ORDER BY attendance_date DESC, employee ASC
		""",
		values,
		as_dict=True,
	)


def format_hours_minutes(decimal_hours):
	if not decimal_hours:
		return "0 hrs 0 min"
	total_mins = int(round(float(decimal_hours) * 60))
	hrs = total_mins // 60
	mins = total_mins % 60
	if hrs > 0 and mins > 0:
		return f"{hrs} hrs {mins} min"
	elif hrs > 0:
		return f"{hrs} hrs"
	else:
		return f"{mins} min"


def get_report_summary(data):
	if not data:
		return []

	total_calc_ot = round(sum(d.get("overtime_hours") or 0 for d in data), 2)
	total_appr_ot = round(sum(d.get("approved_overtime_hours") or 0 for d in data), 2)
	pending_count = sum(1 for d in data if d.get("overtime_approval_status") == "Pending")
	approved_count = sum(1 for d in data if d.get("overtime_approval_status") == "Approved")

	return [
		{
			"value": format_hours_minutes(total_calc_ot),
			"indicator": "Blue",
			"label": _("Total Calculated OT"),
			"datatype": "Data",
		},
		{
			"value": format_hours_minutes(total_appr_ot),
			"indicator": "Green",
			"label": _("Total Approved OT"),
			"datatype": "Data",
		},
		{
			"value": pending_count,
			"indicator": "Orange",
			"label": _("Pending Approvals"),
			"datatype": "Int",
		},
		{
			"value": approved_count,
			"indicator": "Green",
			"label": _("Approved Records"),
			"datatype": "Int",
		},
	]
