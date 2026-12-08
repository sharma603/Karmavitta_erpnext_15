"""Keep the existing API key and attendance settings under the configuration name."""
import frappe
from frappe.model.rename_doc import rename_doc


def execute():
    if frappe.db.exists("DocType", "Mobile Attendance Settings"):
        rename_doc("DocType", "Mobile Attendance Settings", "Mobile App Configuration", force=True, validate=False)
