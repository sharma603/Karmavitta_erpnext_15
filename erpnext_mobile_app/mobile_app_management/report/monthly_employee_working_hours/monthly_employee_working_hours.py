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
		{"label": _("Employee"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 135},
		{"label": _("Employee Name"), "fieldname": "employee_name", "fieldtype": "Data", "width": 180},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 140},
		{"label": _("Days Present"), "fieldname": "days_present", "fieldtype": "Int", "width": 115},
		{"label": _("Total Gross Hours"), "fieldname": "total_gross", "fieldtype": "Float", "precision": 2, "width": 140},
		{"label": _("Total Break Hours"), "fieldname": "total_break", "fieldtype": "Float", "precision": 2, "width": 140},
		{"label": _("Total Net Hours"), "fieldname": "total_net", "fieldtype": "Float", "precision": 2, "width": 140},
		{"label": _("Total Normal Hours"), "fieldname": "total_normal", "fieldtype": "Float", "precision": 2, "width": 145},
		{"label": _("Calculated Overtime"), "fieldname": "total_overtime", "fieldtype": "Float", "precision": 2, "width": 145},
		{"label": _("Approved Overtime"), "fieldname": "total_approved_overtime", "fieldtype": "Float", "precision": 2, "width": 145},
		{"label": _("Avg Daily Hours"), "fieldname": "avg_daily_hours", "fieldtype": "Float", "precision": 2, "width": 130},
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

	where_str = f"WHERE {' AND '.join(conditions)}" if conditions else ""

	data = frappe.db.sql(
		f"""
		SELECT
			employee,
			employee_name,
			company,
			COUNT(name) as days_present,
			ROUND(SUM(gross_working_hours), 2) as total_gross,
			ROUND(SUM(total_break_hours), 2) as total_break,
			ROUND(SUM(net_working_hours), 2) as total_net,
			ROUND(SUM(normal_working_hours), 2) as total_normal,
			ROUND(SUM(overtime_hours), 2) as total_overtime,
			ROUND(SUM(approved_overtime_hours), 2) as total_approved_overtime,
			ROUND(AVG(net_working_hours), 2) as avg_daily_hours
		FROM `tabDaily Attendance Summary`
		{where_str}
		GROUP BY employee, employee_name, company
		ORDER BY employee ASC
		""",
		values,
		as_dict=True,
	)

	return data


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

	total_net = round(sum(d.get("total_net") or 0 for d in data), 2)
	total_calc_ot = round(sum(d.get("total_overtime") or 0 for d in data), 2)
	total_appr_ot = round(sum(d.get("total_approved_overtime") or 0 for d in data), 2)

	return [
		{
			"value": format_hours_minutes(total_net),
			"indicator": "Blue",
			"label": _("Total Net Hours"),
			"datatype": "Data",
		},
		{
			"value": format_hours_minutes(total_calc_ot),
			"indicator": "Orange",
			"label": _("Total Overtime Hours"),
			"datatype": "Data",
		},
		{
			"value": format_hours_minutes(total_appr_ot),
			"indicator": "Green",
			"label": _("Approved Overtime Hours"),
			"datatype": "Data",
		},
		{
			"value": len(data),
			"indicator": "Gray",
			"label": _("Total Employees"),
			"datatype": "Int",
		},
	]
