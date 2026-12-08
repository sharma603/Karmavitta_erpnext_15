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
		{"label": _("Summary ID"), "fieldname": "name", "fieldtype": "Link", "options": "Daily Attendance Summary", "width": 240},
		{"label": _("Date"), "fieldname": "attendance_date", "fieldtype": "Date", "width": 115},
		{"label": _("Employee"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 135},
		{"label": _("Employee Name"), "fieldname": "employee_name", "fieldtype": "Data", "width": 180},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 140},
		{"label": _("Status"), "fieldname": "processing_status", "fieldtype": "Data", "width": 140},
		{"label": _("Exception Remarks"), "fieldname": "exception_remarks", "fieldtype": "Data", "width": 380},
		{"label": _("Gross Hours"), "fieldname": "gross_working_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": _("Net Hours"), "fieldname": "net_working_hours", "fieldtype": "Float", "precision": 2, "width": 110},
	]


def get_data(filters):
	conditions = ["processing_status IN ('Exception', 'Incomplete', 'Flagged for Review')"]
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

	if filters.get("processing_status"):
		conditions.append("processing_status = %(processing_status)s")
		values["processing_status"] = filters["processing_status"]

	where_str = f"WHERE {' AND '.join(conditions)}"

	return frappe.db.sql(
		f"""
		SELECT
			name,
			attendance_date,
			employee,
			employee_name,
			company,
			processing_status,
			exception_remarks,
			gross_working_hours,
			net_working_hours
		FROM `tabDaily Attendance Summary`
		{where_str}
		ORDER BY attendance_date DESC, employee ASC
		""",
		values,
		as_dict=True,
	)


def get_report_summary(data):
	if not data:
		return []

	incomplete_cnt = sum(1 for d in data if d.get("processing_status") == "Incomplete")
	exception_cnt = sum(1 for d in data if d.get("processing_status") in ("Exception", "Flagged for Review"))

	return [
		{
			"value": len(data),
			"indicator": "Red",
			"label": _("Total Exceptions"),
			"datatype": "Int",
		},
		{
			"value": incomplete_cnt,
			"indicator": "Orange",
			"label": _("Incomplete Logs"),
			"datatype": "Int",
		},
		{
			"value": exception_cnt,
			"indicator": "Red",
			"label": _("Flagged for HR"),
			"datatype": "Int",
		},
	]
