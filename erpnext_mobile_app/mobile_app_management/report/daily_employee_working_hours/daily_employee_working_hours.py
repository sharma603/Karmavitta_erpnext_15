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
		{"label": _("First In"), "fieldname": "first_check_in", "fieldtype": "Datetime", "width": 165},
		{"label": _("Last Out"), "fieldname": "last_check_out", "fieldtype": "Datetime", "width": 165},
		{"label": _("Gross Hours"), "fieldname": "gross_working_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": _("Break Hours"), "fieldname": "total_break_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": _("Net Hours"), "fieldname": "net_working_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": _("Normal Hours"), "fieldname": "normal_working_hours", "fieldtype": "Float", "precision": 2, "width": 120},
		{"label": _("Overtime"), "fieldname": "overtime_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": _("Approved OT"), "fieldname": "approved_overtime_hours", "fieldtype": "Float", "precision": 2, "width": 125},
		{"label": _("OT Status"), "fieldname": "overtime_approval_status", "fieldtype": "Data", "width": 120},
		{"label": _("Status"), "fieldname": "processing_status", "fieldtype": "Data", "width": 120},
	]


def get_data(filters):
	conditions = []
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

	if filters.get("working_policy"):
		conditions.append("working_policy = %(working_policy)s")
		values["working_policy"] = filters["working_policy"]

	if filters.get("processing_status"):
		conditions.append("processing_status = %(processing_status)s")
		values["processing_status"] = filters["processing_status"]

	where_str = f"WHERE {' AND '.join(conditions)}" if conditions else ""

	return frappe.db.sql(
		f"""
		SELECT
			attendance_date,
			employee,
			employee_name,
			company,
			working_policy,
			first_check_in,
			last_check_out,
			gross_working_hours,
			total_break_hours,
			net_working_hours,
			normal_working_hours,
			overtime_hours,
			approved_overtime_hours,
			overtime_approval_status,
			processing_status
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

	total_net = round(sum(d.get("net_working_hours") or 0 for d in data), 2)
	total_breaks = round(sum(d.get("total_break_hours") or 0 for d in data), 2)
	total_ot = round(sum(d.get("overtime_hours") or 0 for d in data), 2)
	total_approved_ot = round(sum(d.get("approved_overtime_hours") or 0 for d in data), 2)

	return [
		{
			"value": format_hours_minutes(total_net),
			"indicator": "Blue",
			"label": _("Total Net Hours"),
			"datatype": "Data",
		},
		{
			"value": format_hours_minutes(total_breaks),
			"indicator": "Gray",
			"label": _("Total Break Hours"),
			"datatype": "Data",
		},
		{
			"value": format_hours_minutes(total_ot),
			"indicator": "Orange",
			"label": _("Total Overtime Hours"),
			"datatype": "Data",
		},
		{
			"value": format_hours_minutes(total_approved_ot),
			"indicator": "Green",
			"label": _("Approved Overtime Hours"),
			"datatype": "Data",
		},
	]
