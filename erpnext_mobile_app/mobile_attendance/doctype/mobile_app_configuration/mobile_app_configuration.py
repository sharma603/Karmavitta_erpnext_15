import frappe
from frappe.model.document import Document
from frappe.utils import random_string


class MobileAppConfiguration(Document):
    def validate(self):
        if not self.mobile_api_key:
            self.mobile_api_key = random_string(32)
        self.min_minutes_between_checkin_checkout = max(0, int(self.min_minutes_between_checkin_checkout or 0))
        self.geofence_radius_meters = max(100, min(int(self.geofence_radius_meters or 500), 5000))
        self.max_checkins_per_day = max(1, min(int(self.max_checkins_per_day or 20), 100))


def _require_settings_write():
	if not frappe.has_permission("Mobile App Configuration", "write"):
		frappe.throw("Not permitted", frappe.PermissionError)


@frappe.whitelist()
def get_mobile_api_key():
	"""Return plaintext Mobile API Key for authorized Desk users (download / reveal)."""
	_require_settings_write()
	doc = frappe.get_single("Mobile App Configuration")
	key = (doc.mobile_api_key or "").strip()
	if not key:
		key = random_string(32)
		doc.mobile_api_key = key
		doc.save(ignore_permissions=True)
		frappe.clear_cache()
	return {"mobile_api_key": key}


@frappe.whitelist()
def regenerate_mobile_api_key():
	"""Generate a new Mobile API Key. Old key stops working immediately."""
	_require_settings_write()
	doc = frappe.get_single("Mobile App Configuration")
	new_key = random_string(32)
	doc.mobile_api_key = new_key
	doc.save(ignore_permissions=True)
	frappe.clear_cache()
	frappe.msgprint(
		"New Mobile API Key generated. Update mobile devices that still use the old key.",
		indicator="orange",
		alert=True,
	)
	return {"mobile_api_key": new_key}


