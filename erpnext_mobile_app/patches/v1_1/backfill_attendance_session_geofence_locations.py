import frappe

from erpnext_mobile_app.api.flexible_attendance import _geofence_location


def execute():
	for row in frappe.get_all(
		"Attendance Session",
		fields=[
			"name",
			"check_in_location",
			"check_in_latitude",
			"check_in_longitude",
			"check_out_location",
			"check_out_latitude",
			"check_out_longitude",
		],
		limit_page_length=0,
	):
		updates = {}
		if not row.check_in_location and row.check_in_latitude is not None and row.check_in_longitude is not None:
			updates["check_in_location"] = _geofence_location(row.check_in_latitude, row.check_in_longitude)
		if not row.check_out_location and row.check_out_latitude is not None and row.check_out_longitude is not None:
			updates["check_out_location"] = _geofence_location(row.check_out_latitude, row.check_out_longitude)
		if updates:
			frappe.db.set_value("Attendance Session", row.name, updates, update_modified=False)
