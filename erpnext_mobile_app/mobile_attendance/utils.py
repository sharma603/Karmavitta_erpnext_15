"""Helpers for mobile attendance integration."""

from __future__ import annotations

import json
import math

import frappe
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, time_diff_in_seconds


def get_settings():
	return frappe.get_cached_doc("Mobile App Configuration")


def validate_mobile_api_key(api_key: str | None):
	settings = get_settings()
	if not settings.enabled:
		frappe.throw("Mobile Attendance is disabled", frappe.ValidationError)
	if not api_key or api_key != settings.mobile_api_key:
		frappe.throw("Invalid Mobile API Key", frappe.AuthenticationError)


def haversine_meters(lat1, lon1, lat2, lon2) -> float:
	r = 6371000
	phi1, phi2 = math.radians(lat1), math.radians(lat2)
	dphi = math.radians(lat2 - lat1)
	dlambda = math.radians(lon2 - lon1)
	a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
	return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _is_junk_location_name(name: str) -> bool:
	"""Skip accidental child rows like \"1\" that pollute geofence matching."""
	cleaned = (name or "").strip()
	if not cleaned:
		return True
	# Numeric-only short labels are almost never real site names
	if cleaned.isdigit() and len(cleaned) <= 2:
		return True
	return False


def get_attendance_locations(settings=None):
	"""Locations for mobile picker + geofence.

	Includes:
	1) ERPNext Assets → Location (leaf records, e.g. \"doha\")
	2) Mobile App Configuration → Allowed Locations (Geofence)
	"""
	settings = settings or get_settings()
	default_radius = cint(settings.geofence_radius_meters) or 500
	rows = []
	seen = set()

	# Assets > Location master
	if frappe.db.exists("DocType", "Location"):
		for loc in frappe.get_all(
			"Location",
			filters={"is_group": 0},
			fields=["name", "location_name", "latitude", "longitude"],
			order_by="location_name asc",
			limit_page_length=500,
		):
			name = (loc.location_name or loc.name or "").strip()
			if _is_junk_location_name(name):
				continue
			key = name.lower()
			if key in seen:
				continue
			seen.add(key)
			rows.append(
				{
					"location_name": name,
					"latitude": loc.latitude,
					"longitude": loc.longitude,
					"radius_meters": default_radius,
					"source": "Location",
				}
			)

	# Mobile App Configuration child table (extra geofences)
	for row in settings.allowed_locations or []:
		if not cint(row.enabled):
			continue
		name = (row.location_name or "").strip()
		if _is_junk_location_name(name):
			continue
		key = name.lower()
		if key in seen:
			continue
		seen.add(key)
		rows.append(
			{
				"location_name": name,
				"latitude": row.latitude,
				"longitude": row.longitude,
				"radius_meters": cint(row.radius_meters) or default_radius,
				"source": "Geofence",
			}
		)

	return rows


def validate_geofence(
	latitude,
	longitude,
	settings=None,
	preferred_location: str | None = None,
):
	"""Validate GPS against allowed locations.

	Phone GPS is often ±30–100m, so effective radius uses a practical floor.

	When the app sends preferred_location (selected site), only that fence is
	checked — other pins must not reject a valid selection. If the master pin
	is wrong but the employee selected a known site, soft-pass unless
	strict_geofence is enabled.
	"""
	settings = settings or get_settings()
	if not settings.require_gps:
		return {"ok": True, "location_name": preferred_location or None}

	if latitude is None or longitude is None:
		frappe.throw("GPS location is required for attendance")

	# GPS accuracy floor — 100m fences reject almost everyone indoors
	GPS_RADIUS_FLOOR_M = 300
	strict = cint(getattr(settings, "strict_geofence", 0) or 0)

	all_locations = [
		row
		for row in get_attendance_locations(settings)
		if row.get("latitude") is not None and row.get("longitude") is not None
	]
	if not all_locations:
		# No geofence points configured — allow attendance, keep selected name
		return {
			"ok": True,
			"location_name": preferred_location or "Open Location",
		}

	def effective_radius(row) -> float:
		configured = flt(row.get("radius_meters") or settings.geofence_radius_meters or 500)
		return max(configured, GPS_RADIUS_FLOOR_M)

	pref = (preferred_location or "").strip()
	pref_key = pref.lower() if pref else ""
	matched_preferred = []
	if pref_key:
		matched_preferred = [
			row
			for row in all_locations
			if (row.get("location_name") or "").strip().lower() == pref_key
		]

	# App sent a selected site that is not a geofence pin — trust the picker
	# (GPS still stored). Strict mode requires a matching pin.
	if pref and not matched_preferred:
		if strict:
			frappe.throw(
				(
					f"Selected location '{pref}' is not in Allowed Locations / Assets → Location. "
					f"Add it in Mobile App Configuration, or turn off Strict Geofence."
				),
				title="Unknown Location",
			)
		return {"ok": True, "location_name": pref, "soft_pass": True}

	# Selected site only — never let another pin (e.g. junk \"1\") reject check-in
	candidates = matched_preferred if matched_preferred else list(all_locations)

	best_row = None
	best_distance = None
	for row in candidates:
		radius = effective_radius(row)
		distance = haversine_meters(
			float(latitude),
			float(longitude),
			float(row["latitude"]),
			float(row["longitude"]),
		)
		if best_distance is None or distance < best_distance:
			best_distance = distance
			best_row = row
		if distance <= radius:
			return {
				"ok": True,
				"location_name": row["location_name"],
				"distance_m": round(distance, 2),
			}

	# Soft-pass: selected known site, but ERPNext map pin/radius is wrong.
	# GPS is still stored on the log for audit. Enable Strict Geofence to block.
	if pref and matched_preferred and not strict:
		return {
			"ok": True,
			"location_name": matched_preferred[0]["location_name"],
			"distance_m": round(best_distance, 2) if best_distance is not None else None,
			"soft_pass": True,
		}

	# Helpful error — include nearest fence + phone GPS so admins can fix pins
	nearest_name = (best_row or {}).get("location_name") or pref or "allowed location"
	nearest_radius = effective_radius(best_row) if best_row else GPS_RADIUS_FLOOR_M
	dist_txt = f"{round(best_distance)} m" if best_distance is not None else "unknown"
	phone_txt = f"{float(latitude):.6f}, {float(longitude):.6f}"
	frappe.throw(
		(
			f"You are outside allowed attendance locations. "
			f"Nearest: {nearest_name} ({dist_txt} away, allowed {int(nearest_radius)} m). "
			f"Phone GPS: {phone_txt}. "
			f"Update Assets → Location latitude/longitude for {nearest_name}, "
			f"or increase Default Geofence Radius in Mobile App Configuration."
		),
		title="Outside Geofence",
	)


def resolve_log_type(employee: str, requested: str | None = None, settings=None) -> str:
	settings = settings or get_settings()
	mode = (requested or settings.auto_log_type or "Auto").upper()

	if mode in ("IN", "OUT"):
		return mode
	if mode == "ASK USER":
		if requested in ("IN", "OUT"):
			return requested
		frappe.throw("Log type (IN/OUT) is required")

	# Auto mode: alternate based on last log today
	last = frappe.db.get_value(
		"Mobile Attendance Log",
		{
			"employee": employee,
			"log_time": [">=", getdate(now_datetime())],
		},
		"log_type",
		order_by="log_time desc",
	)
	return "OUT" if last == "IN" else "IN"


def validate_checkout_gap(employee: str, log_type: str, settings=None):
	"""Block OUT if not enough minutes have passed since last IN today."""
	settings = settings or get_settings()
	if (log_type or "").upper() != "OUT":
		return

	min_minutes = cint(getattr(settings, "min_minutes_between_checkin_checkout", 0) or 0)
	if min_minutes <= 0:
		return

	last_in = frappe.db.get_value(
		"Mobile Attendance Log",
		{
			"employee": employee,
			"log_type": "IN",
			"verification_status": "Verified",
			"log_time": [">=", getdate(now_datetime())],
		},
		["name", "log_time"],
		as_dict=True,
		order_by="log_time desc",
	)
	if not last_in or not last_in.log_time:
		return

	elapsed = time_diff_in_seconds(now_datetime(), get_datetime(last_in.log_time))
	required_seconds = min_minutes * 60
	if elapsed < required_seconds:
		remaining = max(1, int((required_seconds - elapsed + 59) // 60))
		frappe.throw(
			(
				f"Check-out can be marked only after {min_minutes} minutes from check-in. "
				f"Please wait about {remaining} more minute(s)."
			),
			frappe.ValidationError,
		)


def get_employee_for_user(user: str | None = None) -> str | None:
	user = user or frappe.session.user
	if user == "Guest":
		return None
	return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"})




















def format_seconds(seconds: int | float | None) -> str:
	"""Convert seconds into a clean human-readable duration (e.g. 15 min, 1h 20m, 45 sec)."""
	if seconds is None:
		return "-"
	seconds = int(round(flt(seconds)))
	if seconds <= 0:
		return "-"
	hours = seconds // 3600
	minutes = (seconds % 3600) // 60
	rem_seconds = seconds % 60

	if hours > 0 and minutes > 0:
		return f"{hours}h {minutes}m"
	elif hours > 0:
		return f"{hours}h"
	elif minutes > 0:
		if minutes < 5 and rem_seconds > 0:
			return f"{minutes}m {rem_seconds}s"
		return f"{minutes} min"
	else:
		return f"{rem_seconds} sec"


def create_mobile_attendance_log(
	employee: str,
	log_type: str,
	log_time=None,
	verification_status: str = "Verified",
	latitude=None,
	longitude=None,
	location_name=None,
	device_id=None,
	device_name=None,
	remarks=None,
	employee_checkin=None,
	attendance=None,
	attendance_session=None,
	break_time=None,
	working_time=None,
	break_duration_seconds=None,
	net_working_seconds=None,
) -> str | None:
	"""Record an attendance event (check-in, check-out, break start, break end) in Mobile Attendance Log."""
	if not frappe.db.exists("DocType", "Mobile Attendance Log"):
		return None

	emp_info = frappe.db.get_value(
		"Employee",
		employee,
		["employee_name", "company"],
		as_dict=True,
	) or {}

	log = frappe.get_doc({
		"doctype": "Mobile Attendance Log",
		"employee": employee,
		"employee_name": emp_info.get("employee_name"),
		"company": emp_info.get("company"),
		"attendance_session": attendance_session,
		"log_type": log_type,
		"log_time": log_time or now_datetime(),
		"break_time": break_time,
		"working_time": working_time,
		"break_duration_seconds": cint(break_duration_seconds) if break_duration_seconds is not None else 0,
		"net_working_seconds": cint(net_working_seconds) if net_working_seconds is not None else 0,
		"verification_status": verification_status or "Verified",
		"latitude": flt(latitude) if latitude is not None else None,
		"longitude": flt(longitude) if longitude is not None else None,
		"location_name": location_name,
		"device_id": device_id,
		"device_name": device_name,
		"remarks": remarks,
		"employee_checkin": employee_checkin,
		"attendance": attendance,
	})
	log.flags.ignore_permissions = True
	log.insert(ignore_permissions=True)
	return log.name


def mobile_config_dict(settings=None):
    settings = settings or get_settings()
    return {
        "enabled": bool(settings.enabled),
        "require_gps": bool(settings.require_gps),
        "geofence_radius_meters": settings.geofence_radius_meters,
        "auto_log_type": settings.auto_log_type,
        "min_minutes_between_checkin_checkout": cint(settings.min_minutes_between_checkin_checkout or 0),
        "default_company": settings.default_company,
        "allowed_locations": get_attendance_locations(settings),
        "face_recognition_enabled": False,
    }
