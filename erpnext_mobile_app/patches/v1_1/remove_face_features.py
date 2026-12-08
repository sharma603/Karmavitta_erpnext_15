"""Remove unused biometrics and preserve shared mobile attendance configuration."""
import frappe
from frappe.model.rename_doc import rename_doc


def execute():
    removed = ("Employee Face Profile", "Face Biometric", "Face Registration Audit")
    for name in removed:
        if frappe.db.exists("DocType", name) and frappe.db.count(name):
            frappe.throw(f"Cannot remove {name}: records exist. Export and review them first.")
    if frappe.db.exists("Module Def", "Face Attendance"):
        rename_doc("Module Def", "Face Attendance", "Mobile Attendance", force=True, validate=False)
    for old, new in (
        ("Face Attendance Settings", "Mobile Attendance Settings"),
        ("Face Attendance Location", "Mobile Attendance Location"),
        ("Face Attendance Log", "Mobile Attendance Log"),
    ):
        if frappe.db.exists("DocType", old):
            rename_doc("DocType", old, new, force=True, validate=False)
    for name in removed:
        if frappe.db.exists("DocType", name):
            frappe.delete_doc("DocType", name, force=True, ignore_permissions=True)
    for doctype in ("Workspace", "Workspace Sidebar", "Desktop Icon"):
        if frappe.db.exists("DocType", doctype) and frappe.db.exists(doctype, "Face Attendance"):
            frappe.delete_doc(doctype, "Face Attendance", force=True, ignore_permissions=True)
