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
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 200},
		{"label": _("Employees With OT"), "fieldname": "employee_count", "fieldtype": "Int", "width": 160},
		{"label": _("Total OT Records"), "fieldname": "record_count", "fieldtype": "Int", "width": 150},
		{"label": _("Total Calculated OT (Hours)"), "fieldname": "total_calculated_ot", "fieldtype": "Float", "precision": 2, "width": 200},
		{"label": _("Total Approved OT (Hours)"), "fieldname": "total_approved_ot", "fieldtype": "Float", "precision": 2, "width": 200},
		{"label": _("Pending OT (Hours)"), "fieldname": "total_pending_ot", "fieldtype": "Float", "precision": 2, "width": 180},
	]


def get_data(filters):
	conditions = ["overtime_hours > 0"]
	values = {}

	if filters.get("company"):
		conditions.append("company = %(company)s")
		values["company"] = filters["company"]

	if filters.get("from_date"):
		conditions.append("attendance_date >= %(from_date)s")
		values["from_date"] = filters["from_date"]

	if filters.get("to_date"):
		conditions.append("attendance_date <= %(to_date)s")
		values["to_date"] = filters["to_date"]

	where_str = f"WHERE {' AND '.join(conditions)}"

	return frappe.db.sql(
		f"""
		SELECT
			company,
			COUNT(DISTINCT employee) as employee_count,
			COUNT(name) as record_count,
			ROUND(SUM(overtime_hours), 2) as total_calculated_ot,
			ROUND(SUM(approved_overtime_hours), 2) as total_approved_ot,
			ROUND(SUM(CASE WHEN overtime_approval_status = 'Pending' THEN overtime_hours ELSE 0 END), 2) as total_pending_ot
		FROM `tabDaily Attendance Summary`
		{where_str}
		GROUP BY company
		ORDER BY company ASC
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

	total_calc_ot = round(sum(d.get("total_calculated_ot") or 0 for d in data), 2)
	total_appr_ot = round(sum(d.get("total_approved_ot") or 0 for d in data), 2)
	total_pend_ot = round(sum(d.get("total_pending_ot") or 0 for d in data), 2)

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
			"value": format_hours_minutes(total_pend_ot),
			"indicator": "Orange",
			"label": _("Total Pending OT"),
			"datatype": "Data",
		},
	]
