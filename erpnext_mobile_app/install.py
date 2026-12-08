"""Post-install setup for ERPNext Mobile App Mobile Attendance."""

from __future__ import annotations

import json
from urllib.parse import urlsplit

import frappe
from frappe.utils import cint, random_string





def after_install():
	_ensure_settings()
	_ensure_workspace()
	_ensure_mobile_management()
	_ensure_desktop_icons()
	_ensure_mobile_expense_claim_fields()
	from erpnext_mobile_app.ess import setup
	setup()
	frappe.db.commit()


def after_migrate():
	_ensure_settings()
	_ensure_workspace()
	_ensure_mobile_management()
	_ensure_desktop_icons()
	_ensure_mobile_expense_claim_fields()
	from erpnext_mobile_app.ess import setup
	setup()
	_enable_hr_sync_defaults()
	frappe.db.commit()


def remove_flexible_attendance_settings():
	"""Remove Flexible Attendance Settings DocType and all its workspace references."""
	import json
	frappe.conf.developer_mode = 1
	frappe.flags.in_migrate = 1
	if frappe.db.exists("DocType", "Flexible Attendance Settings"):
		frappe.delete_doc("DocType", "Flexible Attendance Settings", force=1, ignore_permissions=True)
	frappe.db.delete("Singles", {"doctype": "Flexible Attendance Settings"})
	frappe.db.delete("Workspace Shortcut", {"link_to": "Flexible Attendance Settings"})
	frappe.db.delete("Workspace Link", {"link_to": "Flexible Attendance Settings"})
	for ws_name in ["Mobile App Management", "Mobile Attendance"]:
		if frappe.db.exists("Workspace", ws_name):
			ws = frappe.get_doc("Workspace", ws_name)
			if ws.shortcuts:
				ws.shortcuts = [s for s in ws.shortcuts if s.link_to != "Flexible Attendance Settings"]
			if ws.links:
				ws.links = [l for l in ws.links if l.link_to != "Flexible Attendance Settings"]
			if ws.content:
				try:
					blocks = json.loads(ws.content)
					blocks = [b for b in blocks if not (isinstance(b, dict) and b.get("data", {}).get("shortcut_name") == "Flexible Attendance Settings")]
					ws.content = json.dumps(blocks)
				except Exception:
					pass
			ws.save(ignore_permissions=True)
	frappe.db.commit()
	_ensure_mobile_management()
	_ensure_workspace()
	frappe.clear_cache()
	print("Flexible Attendance Settings removed successfully")


def _ensure_desktop_icons():
	"""Ensure standard desktop icons exist with proper SVG icons and colors."""
	icon_name = "Mobile App Management"
	if frappe.db.exists("Workspace Sidebar", icon_name):
		values = {
			"app": "erpnext_mobile_app",
			"icon": "smartphone",
			"logo_url": "/assets/erpnext_mobile_app/icons/desktop_icons/mobile_app_management.svg",
			"bg_color": "blue",
			"standard": 1,
			"hidden": 0,
		}
		if frappe.db.exists("Desktop Icon", icon_name):
			frappe.db.set_value("Desktop Icon", icon_name, values)
		else:
			doc = frappe.get_doc({
				"doctype": "Desktop Icon",
				"name": icon_name,
				"label": icon_name,
				"icon_type": "Link",
				"link_type": "Workspace Sidebar",
				"link_to": icon_name,
				**values,
			})
			doc.insert(ignore_permissions=True)




def _ensure_mobile_expense_claim_fields():
	"""Store mobile idempotency and send-to-approver markers on standard claims."""
	if not frappe.db.exists("DocType", "Expense Claim"):
		return
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Expense Claim": [
				{
					"fieldname": "mobile_request_id",
					"label": "Mobile Request ID",
					"fieldtype": "Data",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"unique": 1,
					"insert_after": "remark",
				},
				{
					"fieldname": "mobile_submitted_for_approval",
					"label": "Mobile Submitted for Approval",
					"fieldtype": "Check",
					"default": "0",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"in_standard_filter": 1,
					"insert_after": "mobile_request_id",
				},
				{
					"fieldname": "mobile_submitted_at",
					"label": "Mobile Submitted At",
					"fieldtype": "Datetime",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "mobile_submitted_for_approval",
				},
			]
		},
		update=True,
	)


def _ensure_mobile_management():
	"""Create a populated Mobile App Management workspace and its entry points."""
	if not frappe.db.exists("DocType", "Mobile App Settings"):
		return
	try:
		settings = frappe.get_single("Mobile App Settings")
		if not settings.permission_version:
			settings.permission_version = 1
		if not settings.app_name:
			settings.app_name = "ERPNext Mobile App"
		if not settings.default_landing_screen:
			settings.default_landing_screen = "MainDashboard"
		if settings.enabled is None:
			settings.enabled = 1
		if settings.default_allow_mobile_access is None:
			settings.default_allow_mobile_access = 0
		if settings.allow_offline_mode is None:
			settings.allow_offline_mode = 1
		if not settings.session_timeout_minutes:
			settings.session_timeout_minutes = 60
		settings.save(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="ERPNext Mobile App Mobile Settings Setup", message=frappe.get_traceback())

	if not frappe.db.exists("DocType", "Mobile App Permission"):
		return
	try:
		title = "Mobile App Management"
		ws_name = frappe.db.get_value("Workspace", {"title": title}, "name")
		if not ws_name and frappe.db.exists("Workspace", title):
			ws_name = title
		is_new = not ws_name
		ws = frappe.new_doc("Workspace") if is_new else frappe.get_doc("Workspace", ws_name)
		if is_new:
			ws.label = title
			ws.title = title
			ws.module = title
			ws.icon = "smartphone"
			ws.public = 1
			ws.sequence_id = 3
			ws.content = "[]"
		elif ws.icon != "smartphone":
			ws.icon = "smartphone"
			changed = True
		changed = False
		groups = [
			("Attendance & Employees", [
				("Attendance Overview", "Page", "flexible-attendance", "Blue"),
				("Employee Checkin", "DocType", "Employee Checkin", "Blue"),
				("Attendance Sessions", "DocType", "Attendance Session", "Blue"),
				("Employee Details", "Page", "employee-details", "Blue"),
				("Attendance Corrections", "DocType", "Attendance Correction Request", "Orange"),
				("Mobile Attendance Log", "DocType", "Mobile Attendance Log", "Blue"),
			]),
			("Working Policy & Overtime", [
				("Working Policy", "DocType", "Working Policy", "Blue"),
				("Daily Attendance Summary", "DocType", "Daily Attendance Summary", "Blue"),
				("Pending Overtime Approval", "Report", "Pending Overtime Approval", "Orange"),
				("Daily Employee Working Hours", "Report", "Daily Employee Working Hours", "Blue"),
				("Monthly Working Hours", "Report", "Monthly Employee Working Hours", "Blue"),
				("Employee Overtime Report", "Report", "Employee Overtime Report", "Green"),
				("Break Time Report", "Report", "Break Time Report", "Blue"),
				("Attendance Exceptions", "Report", "Attendance Exception Report", "Red"),
			]),
			("Access & Payroll", [
				("Mobile App Permissions", "Page", "mobile-app-permissions", "Blue"),
				("Permission Profiles", "DocType", "Mobile App Permission", "Blue"),
				("Salary Slips", "DocType", "Salary Slip", "Green"),
			]),
			("App Configuration", [
				("Mobile App Configuration", "DocType", "Mobile App Configuration", "Green"),
				("Mobile App Settings", "DocType", "Mobile App Settings", "Green"),
			]),
		]
		shortcuts = []
		links = []
		content_blocks = [
			{"id": "erpnext_mobile_app_mobile_management_title", "type": "header", "data": {"text": '<span class="h3"><b>Mobile operations</b></span>', "col": 12}},
			{"id": "erpnext_mobile_app_mobile_management_help", "type": "paragraph", "data": {"text": "Review attendance, manage employee access and configure your mobile app.", "col": 12}},
		]
		for index, (label, entries) in enumerate(groups):
			available = [entry for entry in entries if frappe.db.exists(entry[1], entry[2])]
			links.append({"type": "Card Break", "label": label, "link_count": len(available)})
			content_blocks.extend([
				{"id": f"erpnext_mobile_app_mobile_management_space_{index}", "type": "spacer", "data": {"col": 12}},
				{"id": f"erpnext_mobile_app_mobile_management_group_{index}", "type": "header", "data": {"text": f'<span class="h4"><b>{label}</b></span>', "col": 12}},
			])
			for offset, (entry_label, kind, target, color) in enumerate(available):
				shortcut = {"label": entry_label, "type": kind, "link_to": target, "color": color}
				if kind == "DocType" and not frappe.get_meta(target).issingle:
					shortcut["doc_view"] = "List"
				shortcuts.append(shortcut)
				links.append({"type": "Link", "label": entry_label, "link_type": kind, "link_to": target, "onboard": 1})
				content_blocks.append({"id": f"erpnext_mobile_app_mobile_management_item_{index}_{offset}", "type": "shortcut", "data": {"shortcut_name": entry_label, "col": 4}})
		managed_targets = {(kind, target) for _, entries in groups for _, kind, target, _ in entries}
		managed_card_labels = {label for label, _ in groups} | {"Access & Profiles", "Configuration", "Configuration & API Key", "Roles & Access", "Employees & Attendance"}
		preserved_links = [
			row for row in (ws.links or [])
			if (row.link_type, row.link_to) not in managed_targets
			and not (row.type == "Card Break" and row.label in managed_card_labels)
		]
		previous_managed_links = [
			(row.type, row.label, row.link_type, row.link_to, row.link_count)
			for row in (ws.links or [])
			if (row.link_type, row.link_to) in managed_targets
			or (row.type == "Card Break" and row.label in managed_card_labels)
		]
		desired_managed_links = [
			(row["type"], row["label"], row.get("link_type"), row.get("link_to"), row.get("link_count", 0))
			for row in links
		]
		if previous_managed_links != desired_managed_links:
			ws.links = preserved_links
			for link in links:
				ws.append("links", link)
			changed = True

		existing_shortcuts = {row.label: row for row in (ws.shortcuts or [])}
		for shortcut in shortcuts:
			existing = existing_shortcuts.get(shortcut["label"])
			if not existing:
				ws.append("shortcuts", shortcut)
				changed = True
			elif any(getattr(existing, field, None) != value for field, value in shortcut.items()):
				for field, value in shortcut.items():
					setattr(existing, field, value)
				changed = True

		try:
			current_content = json.loads(ws.content or "[]")
		except (TypeError, ValueError):
			current_content = []
		if not isinstance(current_content, list):
			current_content = []
		current_content = [block for block in current_content if not isinstance(block, dict) or not str(block.get("id", "")).startswith("erpnext_mobile_app_mobile_management_")]
		current_ids = {block.get("id") for block in current_content if isinstance(block, dict)}
		for block in content_blocks:
			if block["id"] not in current_ids:
				current_content.append(block)
				changed = True
		updated_content = json.dumps(current_content, ensure_ascii=False)
		if ws.content != updated_content:
			ws.content = updated_content
			changed = True
		if is_new:
			ws.insert(ignore_permissions=True)
		elif changed:
			ws.save(ignore_permissions=True)
		_ensure_mobile_management_sidebar(ws)
		if is_new or changed:
			frappe.clear_cache()
	except Exception:
		frappe.log_error(title="ERPNext Mobile App Mobile Workspace Setup", message=frappe.get_traceback())


def _ensure_mobile_management_sidebar(workspace):
	"""Keep the module sidebar aligned with its grouped workspace links."""
	title = "Mobile App Management"
	sidebar = (
		frappe.get_doc("Workspace Sidebar", title)
		if frappe.db.exists("Workspace Sidebar", title)
		else frappe.new_doc("Workspace Sidebar")
	)
	sidebar.title = title
	sidebar.header_icon = "smartphone"
	sidebar.app = "erpnext_mobile_app"
	sidebar.standard = 1

	icon_map = {
		"Home": "home",
		"Attendance Overview": "layout-dashboard",
		"Employee Checkin": "pointer",
		"Attendance Sessions": "calendar-clock",
		"Employee Details": "users",
		"Attendance Corrections": "clipboard-check",
		"Mobile Attendance Log": "notepad-text",
		"Working Policy": "file-text",
		"Daily Attendance Summary": "calendar",
		"Pending Overtime Approval": "clock",
		"Daily Working Hours": "bar-chart-2",
		"Daily Employee Working Hours": "bar-chart-2",
		"Monthly Working Hours": "trending-up",
		"Employee Overtime": "file-check",
		"Employee Overtime Report": "file-check",
		"Break Time Report": "coffee",
		"Attendance Exceptions": "alert-circle",
		"Attendance Exception Report": "alert-circle",
		"Mobile App Permissions": "shield-check",
		"Permission Profiles": "user-check",
		"Salary Slips": "receipt-text",
		"Mobile App Configuration": "settings",
		"Mobile App Settings": "sliders-horizontal",
	}

	items = [{"type": "Link", "label": "Home", "link_type": "Workspace", "link_to": title, "icon": "home"}]
	for row in workspace.links:
		if row.type == "Card Break":
			items.append({"type": "Section Break", "label": row.label, "collapsible": 0, "keep_closed": 0})
		elif row.type == "Link" and row.link_to:
			icon = icon_map.get(row.label, "")
			items.append({
				"type": "Link",
				"label": row.label,
				"link_type": row.link_type,
				"link_to": row.link_to,
				"icon": icon,
				"child": 1,
			})
	sidebar.set("items", items)
	sidebar.save(ignore_permissions=True)
	frappe.clear_cache()


def _enable_hr_sync_defaults():
	"""Turn on HRMS sync flags for existing sites after migrate."""
	if not frappe.db.exists("DocType", "Mobile App Configuration"):
		return
	try:
		doc = frappe.get_single("Mobile App Configuration")
		changed = False
		if hasattr(doc, "sync_to_employee_checkin") and not doc.sync_to_employee_checkin:
			doc.sync_to_employee_checkin = 1
			changed = True
		if hasattr(doc, "sync_to_hr_attendance") and not doc.sync_to_hr_attendance:
			doc.sync_to_hr_attendance = 1
			changed = True
		# Kiosk Mobile Attendance without login (API key only)
			changed = True
		# 100m is too tight for phone GPS — raise to a practical default
		if hasattr(doc, "geofence_radius_meters"):
			radius = cint(doc.geofence_radius_meters or 0)
			if radius and radius < 300:
				doc.geofence_radius_meters = 500
				changed = True
		if changed:
			doc.save(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="ERPNext Mobile App HR sync defaults", message=frappe.get_traceback())
















def _ensure_workspace():
	title = "Mobile Attendance"
	try:
		ws_name = frappe.db.get_value("Workspace", {"title": title}, "name")
		if not ws_name and frappe.db.exists("Workspace", title):
			ws_name = title

		is_new = not ws_name
		if is_new:
			ws = frappe.new_doc("Workspace")
			ws.label = title
			ws.title = title
			ws.module = title
			ws.public = 1
			ws.sequence_id = 2
			ws.content = "[]"
		else:
			ws = frappe.get_doc("Workspace", ws_name)

		ws.is_hidden = 1
		workspace_changed = True
		shortcut_definitions = [
			("Mobile App Configuration", "Mobile App Configuration", "Green"),
			("Attendance Logs", "Mobile Attendance Log", "Blue"),
			("Attendance Session", "Attendance Session", "Blue"),
			("Attendance Corrections", "Attendance Correction Request", "Grey"),
		]
		shortcuts = [
			{
				"label": label,
				"link_to": doctype,
				"type": "DocType",
				"doc_view": "List",
				"color": color,
			}
			for label, doctype, color in shortcut_definitions
			if frappe.db.exists("DocType", doctype)
		]
		attendance_page_shortcut = ("Attendance Overview", "flexible-attendance", "Green", "Page")
		if frappe.db.exists("Page", "flexible-attendance"):
			shortcuts.append({"label": attendance_page_shortcut[0], "link_to": attendance_page_shortcut[1], "type": "Page", "color": attendance_page_shortcut[2]})
		if frappe.db.exists("Page", "employee-details"):
			shortcuts.append(
				{
					"label": "Employee Details",
					"link_to": "employee-details",
					"type": "Page",
					"color": "Green",
				}
			)
		group_definitions = [
			("Attendance & Settings", [shortcut_definitions[0], shortcut_definitions[1], shortcut_definitions[2], shortcut_definitions[3], attendance_page_shortcut]),
			("Employee Identities", [("Employee Details", "employee-details", "Green", "Page")]),
		]
		links = []
		content_blocks = [
			{
				"id": "erpnext_mobile_app_mobile_attendance_title",
				"type": "header",
				"data": {"text": '<span class="h4"><b>Attendance Operations</b></span>', "col": 12},
			},
			{
				"id": "erpnext_mobile_app_mobile_attendance_help",
				"type": "paragraph",
				"data": {
					"text": "Review flexible employee sessions and correction requests, configure attendance and location settings.",
					"col": 12,
				},
			},
			{"id": "erpnext_mobile_app_mobile_attendance_spacer1", "type": "spacer", "data": {"col": 12}},
			{
				"id": "erpnext_mobile_app_mobile_attendance_shortcuts_title",
				"type": "header",
				"data": {"text": '<span class="h4"><b>Quick Access</b></span>', "col": 12},
			},
		]
		for index, (label, doctype, color) in enumerate(shortcut_definitions):
			if not frappe.db.exists("DocType", doctype):
				continue
			content_blocks.append({
				"id": f"erpnext_mobile_app_mobile_attendance_shortcut_{index}",
				"type": "shortcut",
				"data": {"shortcut_name": label, "col": 3},
			})
		if frappe.db.exists("Page", "flexible-attendance"):
			content_blocks.append({
				"id": "erpnext_mobile_app_flexible_attendance_page_shortcut",
				"type": "shortcut",
				"data": {"shortcut_name": attendance_page_shortcut[0], "col": 3},
			})
		if frappe.db.exists("Page", "employee-details"):
			content_blocks.append({
				"id": "erpnext_mobile_app_mobile_attendance_shortcut_employee_details",
				"type": "shortcut",
				"data": {"shortcut_name": "Employee Details", "col": 3},
			})
		content_blocks.append({"id": "erpnext_mobile_app_mobile_attendance_spacer2", "type": "spacer", "data": {"col": 12}})
		content_blocks.append({
			"id": "erpnext_mobile_app_mobile_attendance_cards_title",
			"type": "header",
			"data": {"text": '<span class="h4"><b>Management</b></span>', "col": 12},
		})
		for index, (group_label, group_links) in enumerate(group_definitions):
			available_links = []
			for item in group_links:
				label, target, color, *type_override = item
				link_type = type_override[0] if type_override else "DocType"
				if frappe.db.exists(link_type, target):
					available_links.append((label, target, color, link_type))
			if not available_links:
				continue
			links.append({"type": "Card Break", "label": group_label, "link_count": len(available_links)})
			for label, target, _color, link_type in available_links:
				links.append({
					"type": "Link",
					"label": label,
					"link_type": link_type,
					"link_to": target,
					"onboard": 1,
				})
			content_blocks.append({
				"id": f"erpnext_mobile_app_mobile_attendance_card_{index}",
				"type": "card",
				"data": {"card_name": group_label, "col": 4},
			})

		managed_targets = {("DocType", doctype) for _label, doctype, _color in shortcut_definitions}
		managed_targets.update(
			(type_override[0] if type_override else "DocType", target)
			for _group_label, group_links in group_definitions
			for _label, target, _color, *type_override in group_links
		)
		# Replace the earlier Employee list shortcut with the dedicated Page link.
		managed_targets.add(("DocType", "Employee"))
		# Mobile Attendance Location is a child table managed inside settings, not a standalone screen.
		managed_targets.add(("DocType", "Mobile Attendance Location"))
		managed_card_labels = {label for label, _items in group_definitions} | {"Location Management"}
		managed_content_prefix = "erpnext_mobile_app_mobile_attendance_"
		kept_shortcuts = [
			row
			for row in (ws.shortcuts or [])
			if row.label != "Mobile Attendance Locations"
			and not (row.type == "DocType" and row.link_to == "Employee")
		]
		if len(kept_shortcuts) != len(ws.shortcuts or []):
			ws.shortcuts = kept_shortcuts
			workspace_changed = True
		preserved_links = [
			row for row in (ws.links or [])
			if (row.link_type, row.link_to) not in managed_targets
			and not (row.type == "Card Break" and row.label in managed_card_labels)
		]
		previous_managed_links = [
			(row.type, row.label, row.link_type, row.link_to, row.link_count)
			for row in (ws.links or [])
			if (row.link_type, row.link_to) in managed_targets
			or (row.type == "Card Break" and row.label in managed_card_labels)
		]
		desired_managed_links = [
			(row["type"], row["label"], row.get("link_type"), row.get("link_to"), row.get("link_count", 0))
			for row in links
		]
		if previous_managed_links != desired_managed_links:
			ws.links = preserved_links
			for link in links:
				ws.append("links", link)
			workspace_changed = True

		existing_shortcuts = {row.label: row for row in (ws.shortcuts or [])}
		for shortcut in shortcuts:
			existing = existing_shortcuts.get(shortcut["label"])
			if not existing:
				ws.append("shortcuts", shortcut)
				workspace_changed = True
			elif any(getattr(existing, field, None) != value for field, value in shortcut.items()):
				for field, value in shortcut.items():
					setattr(existing, field, value)
				workspace_changed = True

		try:
			current_content = json.loads(ws.content or "[]")
		except (TypeError, ValueError):
			current_content = []
		if not isinstance(current_content, list):
			current_content = []
		managed_positions = [
			index for index, block in enumerate(current_content)
			if isinstance(block, dict)
			and isinstance(block.get("id"), str)
			and block["id"].startswith(managed_content_prefix)
		]
		first_managed_position = min(managed_positions, default=len(current_content))
		insertion_index = sum(
			1 for block in current_content[:first_managed_position]
			if not (
				isinstance(block, dict)
				and isinstance(block.get("id"), str)
				and block["id"].startswith(managed_content_prefix)
			)
		)
		kept_content = [
			block for block in current_content
			if not (
				isinstance(block, dict)
				and isinstance(block.get("id"), str)
				and block["id"].startswith(managed_content_prefix)
			)
		]
		updated_blocks = kept_content[:insertion_index] + content_blocks + kept_content[insertion_index:]
		if updated_blocks != current_content:
			current_content = updated_blocks
			workspace_changed = True
		updated_content = json.dumps(current_content, ensure_ascii=False)
		if ws.content != updated_content:
			ws.content = updated_content
			workspace_changed = True

		if is_new:
			ws.insert(ignore_permissions=True)
		elif workspace_changed:
			ws.save(ignore_permissions=True)
		if is_new or workspace_changed:
			frappe.clear_cache()
	except Exception:
		frappe.log_error(title="ERPNext Mobile App Workspace Setup", message=frappe.get_traceback())




def _ensure_settings():
    doc = frappe.get_single("Mobile App Configuration")
    if not doc.mobile_api_key:
        doc.mobile_api_key = random_string(32)
        doc.save(ignore_permissions=True)
