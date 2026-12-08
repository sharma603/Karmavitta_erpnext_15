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
		{"label": _("Break Started"), "fieldname": "started_at", "fieldtype": "Datetime", "width": 165},
		{"label": _("Break Ended"), "fieldname": "ended_at", "fieldtype": "Datetime", "width": 165},
		{"label": _("Duration (Min)"), "fieldname": "duration_minutes", "fieldtype": "Float", "precision": 1, "width": 125},
		{"label": _("Duration (Hours)"), "fieldname": "duration_hours", "fieldtype": "Float", "precision": 2, "width": 125},
		{"label": _("Is Paid"), "fieldname": "is_paid", "fieldtype": "Check", "width": 80},
		{"label": _("Total Day Break (Hours)"), "fieldname": "total_break_hours", "fieldtype": "Float", "precision": 2, "width": 165},
	]


def get_data(filters):
	conditions = []
	values = {}

	if filters.get("company"):
		conditions.append("s.company = %(company)s")
		values["company"] = filters["company"]

	if filters.get("employee"):
		conditions.append("s.employee = %(employee)s")
		values["employee"] = filters["employee"]

	if filters.get("from_date"):
		conditions.append("s.attendance_date >= %(from_date)s")
		values["from_date"] = filters["from_date"]

	if filters.get("to_date"):
		conditions.append("s.attendance_date <= %(to_date)s")
		values["to_date"] = filters["to_date"]

	where_str = f"WHERE {' AND '.join(conditions)}" if conditions else ""

	return frappe.db.sql(
		f"""
		SELECT
			s.attendance_date,
			s.employee,
			s.employee_name,
			s.company,
			b.started_at,
			b.ended_at,
			ROUND(b.duration_seconds / 60.0, 1) as duration_minutes,
			b.duration_hours,
			b.is_paid,
			s.total_break_hours
		FROM `tabDaily Attendance Break Detail` b
		INNER JOIN `tabDaily Attendance Summary` s ON s.name = b.parent
		{where_str}
		ORDER BY s.attendance_date DESC, b.started_at ASC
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

	total_break_mins = round(sum(d.get("duration_minutes") or 0 for d in data), 1)
	total_break_hours = round(sum(d.get("duration_hours") or 0 for d in data), 2)
	total_breaks = len(data)

	return [
		{
			"value": format_hours_minutes(total_break_hours),
			"indicator": "Blue",
			"label": _("Total Break Time"),
			"datatype": "Data",
		},
		{
			"value": total_breaks,
			"indicator": "Orange",
			"label": _("Total Break Sessions"),
			"datatype": "Int",
		},
	]
