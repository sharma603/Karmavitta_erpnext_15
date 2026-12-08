import frappe


def execute():
	old_name = "Flexible Attendance Session"
	new_name = "Attendance Session"
	if frappe.db.exists("DocType", old_name) and not frappe.db.exists("DocType", new_name):
		frappe.rename_doc(
			"DocType",
			old_name,
			new_name,
			force=True,
			show_alert=False,
			rebuild_search=False,
		)
		frappe.clear_cache(doctype=new_name)
	elif frappe.db.exists("DocType", old_name) and frappe.db.exists("DocType", new_name):
		frappe.throw(
			"Both Flexible Attendance Session and Attendance Session exist. "
			"Resolve the duplicate DocType before migrating."
		)
