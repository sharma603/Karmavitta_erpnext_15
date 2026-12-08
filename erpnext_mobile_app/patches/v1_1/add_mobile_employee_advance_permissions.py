"""Add independent, disabled Employee Advance module and shortcut permissions."""

import frappe

from erpnext_mobile_app.mobile_app_management.catalog import QUICK_ACTION_REGISTRY


def execute():
	if not frappe.db.exists("DocType", "Mobile App Permission Screen"):
		return
	if not (
		frappe.db.has_column("Mobile App Permission Screen", "custom_label")
		and frappe.db.has_column("Mobile App Permission Screen", "display_order")
	):
		return

	profiles = frappe.get_all("Mobile App Permission", pluck="name", limit_page_length=0)
	default_action_orders = {
		item["key"]: item.get("display_order", 0)
		for item in QUICK_ACTION_REGISTRY
		if item.get("kind") == "quick_action"
	}
	new_rows = (
		("module:employee_advance", "Employee Advance", "Employee Advance", 0, 0),
		("action:request_advance", "Request Advance", "Employee Advance", 0, 30),
		("action:my_advances", "My Advance Requests", "Employee Advance", 0, 31),
	)
	for profile_name in profiles:
		present = set(
			frappe.get_all(
				"Mobile App Permission Screen",
				filters={"parent": profile_name, "parenttype": "Mobile App Permission", "parentfield": "screens"},
				pluck="screen_name",
			)
		)
		missing = [row for row in new_rows if row[0] not in present]
		profile = frappe.get_doc("Mobile App Permission", profile_name)
		changed = False
		for row in profile.screens:
			if row.screen_name in default_action_orders and not row.display_order:
				row.display_order = default_action_orders[row.screen_name]
				changed = True
		if not missing and not changed:
			continue
		for key, label, module, enabled, display_order in missing:
			profile.append("screens", {
				"screen_name": key,
				"screen_label": label,
				"module": module,
				"enabled": enabled,
				"custom_label": "",
				"display_order": display_order,
			})
		if changed or missing:
			profile.save(ignore_permissions=True)
	frappe.db.commit()
