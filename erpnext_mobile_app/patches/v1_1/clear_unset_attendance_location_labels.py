import frappe


def execute():
	for row in frappe.get_all(
		"Attendance Session",
		fields=[
			"name",
			"check_in_latitude",
			"check_in_longitude",
			"check_out",
			"check_out_latitude",
			"check_out_longitude",
			"check_in_location",
			"check_out_location",
		],
		limit_page_length=0,
	):
		updates = {}
		if not row.check_in_latitude and not row.check_in_longitude:
			updates["check_in_location"] = None
		if not row.check_out or (not row.check_out_latitude and not row.check_out_longitude):
			updates["check_out_location"] = None
		if updates:
			frappe.db.set_value("Attendance Session", row.name, updates, update_modified=False)
