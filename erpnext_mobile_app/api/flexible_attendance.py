"""Flexible, self-service attendance with server timestamps and auditable corrections."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import frappe
from frappe.utils import cint, flt, getdate

from erpnext_mobile_app.mobile_attendance.utils import get_employee_for_user


ACTIVE_STATES = ("Working", "On Break")
MANAGER_ROLES = {"System Manager", "HR Manager", "HR User", "Employee Manager"}


def _utcnow() -> datetime:
	return datetime.now(timezone.utc).replace(microsecond=0)


def _as_utc(value) -> datetime | None:
	if not value:
		return None
	if isinstance(value, str):
		value = datetime.fromisoformat(value.replace("Z", "+00:00"))
	if value.tzinfo is None:
		return value.replace(tzinfo=timezone.utc)
	return value.astimezone(timezone.utc)


def _db_time(value: datetime) -> datetime:
	return value.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)


def _parse_company_time(value: str | datetime | None) -> datetime | None:
	if not value:
		return None
	parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
	if parsed.tzinfo is None:
		parsed = parsed.replace(tzinfo=_zone())
	return parsed.astimezone(timezone.utc)


def _iso(value) -> str | None:
	value = _as_utc(value)
	return value.isoformat(timespec="seconds").replace("+00:00", "Z") if value else None


def _settings():
	return frappe._dict(
		company_time_zone=frappe.db.get_single_value("System Settings", "time_zone") or "Asia/Qatar",
		long_session_review_hours=14,
		daily_target_enabled=0,
		daily_target_hours=8,
	)


def _zone():
	name = frappe.db.get_single_value("System Settings", "time_zone") or "Asia/Qatar"
	try:
		return ZoneInfo(name)
	except ZoneInfoNotFoundError:
		frappe.throw(f"Unknown company time zone: {name}")


def _geofence_location(latitude, longitude) -> str | None:
	"""Resolve GPS to the closest configured geofence without blocking attendance."""
	if latitude is None or longitude is None:
		return None
	# Frappe Float fields may read as 0.0 for an unset checkout coordinate pair.
	if flt(latitude) == 0 and flt(longitude) == 0:
		return None
	from erpnext_mobile_app.mobile_attendance.utils import get_attendance_locations, haversine_meters

	locations = [
		row for row in get_attendance_locations()
		if row.get("latitude") is not None and row.get("longitude") is not None
	]
	if not locations:
		return "Open Location"
	nearest = None
	nearest_distance = None
	for location in locations:
		distance = haversine_meters(
			flt(latitude), flt(longitude), flt(location["latitude"]), flt(location["longitude"])
		)
		if nearest_distance is None or distance < nearest_distance:
			nearest, nearest_distance = location, distance
	if not nearest:
		return "Open Location"
	radius = max(300, cint(nearest.get("radius_meters") or 500))
	name = nearest.get("location_name") or "Configured Location"
	if nearest_distance <= radius:
		return name
	return f"Outside geofence — nearest: {name} ({round(nearest_distance)} m)"


def _local_day_bounds(day: date, zone) -> tuple[datetime, datetime]:
	start = datetime.combine(day, time.min, tzinfo=zone).astimezone(timezone.utc)
	end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
	return start, end


def _local_month_bounds(day: date, zone) -> tuple[datetime, datetime]:
	first = day.replace(day=1)
	next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
	start, _ = _local_day_bounds(first, zone)
	end, _ = _local_day_bounds(next_month, zone)
	return start, end


def _seconds(start, end) -> int:
	start, end = _as_utc(start), _as_utc(end)
	return max(0, int((end - start).total_seconds())) if start and end else 0


def _overlap_seconds(start, end, lower, upper) -> int:
	start, end = _as_utc(start), _as_utc(end)
	if not start or not end:
		return 0
	return max(0, int((min(end, upper) - max(start, lower)).total_seconds()))


def _require_employee() -> str:
	employee = get_employee_for_user()
	if not employee:
		frappe.throw("No active employee is linked to this account", frappe.PermissionError)
	return employee


def _require_mobile_route(route_key: str, action_key: str | None = None):
	# Self-service attendance uses its own central switches, independently of
	# the legacy Attendance module. Resolve identity before allowing any action.
	from erpnext_mobile_app.ess import portal_access, identity, require_action, restricted
	company = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "company")
	enabled, _ = portal_access(frappe.session.user, company)
	if route_key == "attendance_hub" and (enabled or restricted()):
		employee = identity("attendance")
		if action_key in {"check_in", "check_out"}:
			require_action(employee, action_key)
		return
	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions

	config = get_mobile_permissions()
	allowed = bool(config.get("screens", {}).get(route_key))
	if action_key:
		quick_actions = config.get("quick_actions", {})
		allowed = allowed or bool(quick_actions.get(action_key))
		if action_key in {"check_in", "check_out"}:
			allowed = allowed or bool(quick_actions.get("attendance"))
	if not config.get("mobile_access") or not allowed:
		frappe.throw("Flexible attendance is not enabled for this mobile account", frappe.PermissionError)


def _lock_employee(employee: str):
	# Serializes check-in/break/check-out operations from every device for this employee.
	frappe.db.sql("select name from `tabEmployee` where name = %s for update", (employee,))


def _active_session(employee: str, for_update=False):
	if for_update:
		rows = frappe.db.sql(
			"select name from `tabAttendance Session` where employee = %s and check_out is null order by check_in desc limit 1 for update",
			(employee,),
	)
		return rows[0][0] if rows else None
	return frappe.db.get_value(
		"Attendance Session",
		{"employee": employee, "check_out": ["is", "not set"]},
		"name", order_by="check_in desc",
	)


def _session_payload(doc, now=None) -> dict:
	now = _as_utc(now or _utcnow())
	check_in = _as_utc(doc.check_in)
	check_out = _as_utc(doc.check_out)
	end = check_out or now
	unpaid_breaks = 0
	break_rows = []
	for row in doc.breaks or []:
		break_start, break_end = _as_utc(row.started_at), _as_utc(row.ended_at)
		break_end = break_end or (now if doc.status == "On Break" else None)
		seconds = _seconds(break_start, break_end)
		if not cint(row.is_paid):
			unpaid_breaks += seconds
		break_rows.append({
			"name": row.name, "started_at": _iso(row.started_at), "ended_at": _iso(row.ended_at),
			"is_paid": bool(cint(row.is_paid)), "duration_seconds": seconds,
			"provisional": bool(not row.ended_at),
		})
	span = _seconds(check_in, end)
	net = max(0, span - unpaid_breaks)
	return {
		"name": doc.name, "employee": doc.employee, "employee_name": doc.employee_name,
		"company": doc.company, "department": doc.department, "branch": doc.branch,
		"status": doc.status, "check_in": _iso(doc.check_in), "check_out": _iso(doc.check_out),
		"check_in_location": doc.get("check_in_location"), "check_out_location": doc.get("check_out_location"),
		"check_in_latitude": doc.check_in_latitude if doc.check_in_latitude or doc.check_in_longitude else None,
		"check_in_longitude": doc.check_in_longitude if doc.check_in_latitude or doc.check_in_longitude else None,
		"check_out_latitude": doc.check_out_latitude if check_out and (doc.check_out_latitude or doc.check_out_longitude) else None,
		"check_out_longitude": doc.check_out_longitude if check_out and (doc.check_out_latitude or doc.check_out_longitude) else None,
		"breaks": break_rows, "unpaid_break_seconds": unpaid_breaks,
		"net_working_seconds": net, "provisional_seconds": net if not check_out else 0,
		"flagged_for_review": bool(cint(doc.flagged_for_review)), "review_note": doc.review_note,
		"completion_status": "Incomplete" if not check_out else "Complete",
	}


def _recompute_session(doc, now=None):
	now = now or _utcnow()
	check_in = _as_utc(doc.check_in)
	end = _as_utc(doc.check_out) or now
	span = _seconds(check_in, end)
	unpaid = 0
	for row in doc.breaks or []:
		break_end = _as_utc(row.ended_at) or (now if doc.status == "On Break" else None)
		seconds = _seconds(row.started_at, break_end)
		row.duration_seconds = seconds
		if not cint(row.is_paid):
			unpaid += seconds
	doc.unpaid_break_seconds = unpaid
	doc.net_working_seconds = max(0, span - unpaid)


def _all_employee_sessions(employee: str, start: datetime, end: datetime):
	names = frappe.get_all(
		"Attendance Session",
		filters={"employee": employee, "check_in": ["<", _db_time(end)]},
		or_filters=[{"check_out": ["is", "not set"]}, {"check_out": [">", _db_time(start)]}],
		fields=["name"], order_by="check_in asc", limit_page_length=10000,
	)
	rows = []
	for item in names:
		doc = frappe.get_doc("Attendance Session", item.name)
		# Retain sessions recorded within the same second (including immediate
		# checkout), even though they contribute zero seconds to totals.
		if start <= _as_utc(doc.check_in) < end or _overlap_seconds(doc.check_in, doc.check_out or _utcnow(), start, end) > 0:
			rows.append(doc)
	return rows


def _summarize(sessions, start: datetime, end: datetime, now: datetime | None = None):
	now = now or _utcnow()
	worked = unpaid = provisional = 0
	for doc in sessions:
		lower = max(start, _as_utc(doc.check_in))
		upper = min(end, _as_utc(doc.check_out) or now)
		if upper <= lower:
			continue
		span = _seconds(lower, upper)
		break_seconds = 0
		for row in doc.breaks or []:
			bstart, bend = _as_utc(row.started_at), _as_utc(row.ended_at)
			if not bend and doc.status == "On Break":
				bend = now
			seconds = _overlap_seconds(bstart, bend, lower, upper)
			if not cint(row.is_paid):
				break_seconds += seconds
				unpaid += seconds
		net = max(0, span - break_seconds)
		if doc.check_out:
			worked += net
		else:
			provisional += net
	return {"finalized_seconds": worked, "provisional_seconds": provisional, "unpaid_break_seconds": unpaid}


def _employee_state(employee: str):
	zone = _zone()
	now = _utcnow()
	local_today = now.astimezone(zone).date()
	day_start, day_end = _local_day_bounds(local_today, zone)
	month_start, month_end = _local_month_bounds(local_today, zone)
	sessions = _all_employee_sessions(employee, day_start, day_end)
	month_sessions = _all_employee_sessions(employee, month_start, month_end)
	active_name = _active_session(employee)
	active = frappe.get_doc("Attendance Session", active_name) if active_name else None
	settings = _settings()
	today_totals = _summarize(sessions, day_start, day_end, now)
	month_totals = _summarize(month_sessions, month_start, month_end, now)
	long_hours = flt(settings.long_session_review_hours or 14)
	if active and long_hours > 0 and _seconds(active.check_in, now) >= long_hours * 3600 and not cint(active.flagged_for_review):
		active.db_set({"flagged_for_review": 1, "review_note": f"Open for longer than {long_hours:g} hours"}, update_modified=False)
		active.flagged_for_review = 1
		active.review_note = f"Open for longer than {long_hours:g} hours"
	return {
		"employee": employee, "status": active.status if active else ("Checked Out" if sessions else "Not Checked In"),
		"next_actions": (["END_BREAK", "CHECK_OUT"] if active and active.status == "On Break" else ["START_BREAK", "CHECK_OUT"] if active else ["CHECK_IN"]),
		"active_session": _session_payload(active, now) if active else None,
		"today": {**today_totals, "date": local_today.isoformat(), "sessions": [_session_payload(doc, now) for doc in sessions]},
		"month": {**month_totals, "month": local_today.strftime("%Y-%m")},
		"time_zone": str(zone), "server_time": _iso(now),
		"target": {"enabled": bool(cint(settings.daily_target_enabled)), "hours": flt(settings.daily_target_hours or 8)},
		"processed_request_ids": [row.request_id for row in frappe.get_all("Flexible Attendance Action", filters={"employee": employee}, fields=["request_id"], order_by="action_time desc", limit_page_length=1000)],
	}


@frappe.whitelist()
def get_my_flexible_attendance():
	"""Get self-only status and saved history. Timer values are derived from server timestamps."""
	_require_mobile_route("attendance_hub", "attendance")
	employee = _require_employee()
	state = _employee_state(employee)
	now = _utcnow()
	zone = _zone()
	history_start, _ = _local_day_bounds(now.astimezone(zone).date() - timedelta(days=30), zone)
	history = _all_employee_sessions(employee, history_start, now + timedelta(seconds=1))
	state["history"] = [_session_payload(doc, now) for doc in reversed(history)]
	return {"success": True, **state}


def _sync_employee_checkin(employee, action, now, latitude, longitude):
	"""Mirror only clock-in/out into HRMS, inside the attendance transaction."""
	if action not in ("CHECK_IN", "CHECK_OUT"):
		return None
	from frappe.utils import get_system_timezone
	# Flexible sessions store UTC; standard HRMS Checkin stores site-local time.
	local_time = now.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None, microsecond=0)
	log_type = "IN" if action == "CHECK_IN" else "OUT"
	existing = frappe.db.exists("Employee Checkin", {"employee": employee, "time": local_time, "log_type": log_type})
	if existing:
		return existing
	checkin = frappe.get_doc({
		"doctype": "Employee Checkin", "employee": employee, "time": local_time,
		"log_type": log_type, "latitude": flt(latitude), "longitude": flt(longitude),
		"skip_auto_attendance": 0,
	})
	# Identity and mobile action permission were checked by the caller. Keep
	# the standard HRMS validations and allow the scoped self-service write.
	previous = getattr(frappe.flags, "ess_write", False)
	try:
		frappe.flags.ess_write = True
		checkin.insert(ignore_permissions=True)
	finally:
		frappe.flags.ess_write = previous
	return checkin.name


@frappe.whitelist()
def act_on_my_attendance(action: str, request_id: str, latitude=None, longitude=None, paid_break=0):
	"""Apply a flexible attendance action using server time; employee comes from the session."""
	if action not in {"CHECK_IN", "START_BREAK", "END_BREAK", "CHECK_OUT"}:
		frappe.throw("Unsupported attendance action")
	permission_action = {"CHECK_IN": "check_in", "CHECK_OUT": "check_out"}.get(action, "attendance")
	_require_mobile_route("attendance_hub", permission_action)
	employee = _require_employee()
	if action in {"CHECK_IN", "CHECK_OUT"}:
		if latitude is None or longitude is None:
			frappe.throw("Phone location is required for check-in and check-out")
		if not (-90 <= flt(latitude) <= 90 and -180 <= flt(longitude) <= 180):
			frappe.throw("The phone location is invalid")
	if not request_id or len(str(request_id)) > 140:
		frappe.throw("A valid request ID is required for safe retries")
	_lock_employee(employee)
	prior_rows = frappe.db.sql(
		"select employee, action from `tabFlexible Attendance Action` where name = %s for update",
		(str(request_id),), as_dict=True,
	)
	prior = prior_rows[0] if prior_rows else None
	if prior:
		if prior.employee != employee or prior.action != action:
			frappe.throw("This request ID was already used for another action")
		return {"success": True, "duplicate": True, **_employee_state(employee)}

	now = _utcnow()
	active_name = _active_session(employee, for_update=True)
	if action == "CHECK_IN":
		if active_name:
			frappe.throw("You already have an active attendance session")
		doc = frappe.get_doc({
			"doctype": "Attendance Session", "employee": employee, "check_in": _db_time(now),
			"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
			"company": frappe.db.get_value("Employee", employee, "company"),
			"department": frappe.db.get_value("Employee", employee, "department"),
			"branch": frappe.db.get_value("Employee", employee, "branch"),
			"status": "Working", "check_in_latitude": flt(latitude) if latitude is not None else None,
			"check_in_longitude": flt(longitude) if longitude is not None else None,
			"check_in_location": _geofence_location(latitude, longitude),
			"check_in_request_id": str(request_id),
		})
		doc.flags.ignore_permissions = True
		_recompute_session(doc, now)
		doc.insert(ignore_permissions=True)
	else:
		if not active_name:
			frappe.throw("There is no active attendance session")
		doc = frappe.get_doc("Attendance Session", active_name)
		if action == "START_BREAK":
			if doc.status != "Working":
				frappe.throw("A break can only start while working")
			doc.append("breaks", {"started_at": _db_time(now), "is_paid": cint(paid_break)})
			doc.status = "On Break"
		elif action == "END_BREAK":
			if doc.status != "On Break" or not doc.breaks or doc.breaks[-1].ended_at:
				frappe.throw("There is no active break to end")
			doc.breaks[-1].ended_at = _db_time(now)
			doc.breaks[-1].duration_seconds = _seconds(doc.breaks[-1].started_at, _db_time(now))
			doc.status = "Working"
		elif action == "CHECK_OUT":
			if _as_utc(now) < _as_utc(doc.check_in):
				frappe.throw("Check-out cannot be earlier than check-in")
			if doc.status == "On Break" and doc.breaks and not doc.breaks[-1].ended_at:
				doc.breaks[-1].ended_at = _db_time(now)
				doc.breaks[-1].duration_seconds = _seconds(doc.breaks[-1].started_at, _db_time(now))
			doc.check_out = _db_time(now)
			doc.check_out_latitude = flt(latitude)
			doc.check_out_longitude = flt(longitude)
			doc.check_out_location = _geofence_location(latitude, longitude)
			doc.status = "Completed"
		else:
			frappe.throw("This attendance action is not valid for the current state")
		doc.last_action_request_id = str(request_id)
		_recompute_session(doc, now)
		doc.save(ignore_permissions=True)

	checkin_name = _sync_employee_checkin(employee, action, now, latitude, longitude)

	action_doc = frappe.get_doc({
		"doctype": "Flexible Attendance Action", "request_id": str(request_id), "employee": employee,
		"attendance_session": doc.name, "action": action, "action_time": _db_time(now),
	})
	action_doc.flags.ignore_permissions = True
	action_doc.insert(ignore_permissions=True)

	mobile_log_name = None
	try:
		from erpnext_mobile_app.mobile_attendance.utils import (
			create_mobile_attendance_log,
			format_seconds,
		)

		action_log_type = {
			"CHECK_IN": "IN",
			"CHECK_OUT": "OUT",
			"START_BREAK": "START_BREAK",
			"END_BREAK": "END_BREAK",
		}.get(action, action)

		break_time_str = "-"
		working_time_str = "-"
		break_dur_secs = 0
		work_secs = cint(doc.net_working_seconds or 0)

		if action == "CHECK_IN":
			break_time_str = "-"
			working_time_str = "Session Started"
			remarks = f"Mobile Check-in (Session {doc.name})"
		elif action == "START_BREAK":
			paid_label = "Paid" if cint(paid_break) else "Unpaid"
			break_time_str = f"Ongoing ({paid_label})"
			working_time_str = format_seconds(work_secs)
			remarks = f"Break Started ({paid_label})"
		elif action == "END_BREAK":
			last_break = doc.breaks[-1] if doc.breaks else None
			if last_break:
				break_dur_secs = cint(last_break.duration_seconds or _seconds(last_break.started_at, _db_time(now)))
			break_time_str = format_seconds(break_dur_secs)
			working_time_str = format_seconds(work_secs)
			remarks = f"Break Ended ({break_time_str})"
		elif action == "CHECK_OUT":
			break_dur_secs = cint(doc.unpaid_break_seconds or 0)
			break_time_str = format_seconds(break_dur_secs)
			working_time_str = format_seconds(work_secs)
			remarks = f"Mobile Check-out (Worked: {working_time_str}, Break: {break_time_str})"
		else:
			remarks = f"Mobile Attendance: {action}"

		loc_name = _geofence_location(latitude, longitude) if (latitude is not None and longitude is not None) else None

		mobile_log_name = create_mobile_attendance_log(
			employee=employee,
			log_type=action_log_type,
			log_time=_db_time(now),
			verification_status="Verified",
			latitude=latitude,
			longitude=longitude,
			location_name=loc_name,
			remarks=remarks,
			employee_checkin=checkin_name,
			attendance_session=doc.name,
			break_time=break_time_str,
			working_time=working_time_str,
			break_duration_seconds=break_dur_secs,
			net_working_seconds=work_secs,
		)
	except Exception as exc:
		frappe.log_error(
			title="Flexible Mobile Attendance Log Failed",
			message=frappe.get_traceback(),
		)

	return {"success": True, "action": action, "session": doc.name, "mobile_attendance_log": mobile_log_name, **_employee_state(employee)}


@frappe.whitelist()
def request_attendance_correction(session: str, requested_check_in: str, requested_check_out: str | None = None, reason: str = ""):
	_require_mobile_route("correction_request", "request_correction")
	employee = _require_employee()
	if not reason.strip():
		frappe.throw("Please explain why these attendance times need correction")
	doc = frappe.get_doc("Attendance Session", session)
	if doc.employee != employee:
		frappe.throw("You can request changes only to your own attendance", frappe.PermissionError)
	_lock_employee(employee)
	doc.reload()
	if not doc.check_out and not cint(doc.flagged_for_review):
		frappe.throw("Finish the active session before requesting a correction")
	pending = frappe.db.sql(
		"select name from `tabAttendance Correction Request` where attendance_session = %s and status = 'Pending' for update",
		(session,),
	)
	if pending:
		frappe.throw("A correction request for this session is already awaiting review")
	start = _parse_company_time(requested_check_in)
	end = _parse_company_time(requested_check_out) if requested_check_out else None
	now = _utcnow()
	if not start or start > now or (not doc.check_out and not end) or (end and (end <= start or end > now)):
		frappe.throw("Requested checkout must be after requested check-in")
	request = frappe.get_doc({
		"doctype": "Attendance Correction Request", "employee": employee, "attendance_session": session,
		"original_check_in": doc.check_in, "original_check_out": doc.check_out, "requested_check_in": _db_time(start),
		"requested_check_out": _db_time(end) if end else None, "reason": reason.strip(), "status": "Pending",
	})
	request.flags.ignore_permissions = True
	request.insert(ignore_permissions=True)
	return {"success": True, "request": request.name, "status": request.status}


def _allowed_employees():
	_require_mobile_route("today_attendance_list")
	if not set(frappe.get_roles()).intersection(MANAGER_ROLES) and frappe.session.user != "Administrator":
		frappe.throw("Attendance management permission is required", frappe.PermissionError)
	# get_list applies Employee User Permissions and match conditions for the signed-in manager.
	return {row.name for row in frappe.get_list("Employee", fields=["name"], limit_page_length=0)}


def _employee_scope_condition(doctype: str, user: str | None = None) -> str:
	user = user or frappe.session.user
	if user == "Administrator" or "System Manager" in frappe.get_roles(user):
		return ""
	allowed = [row.name for row in frappe.get_list("Employee", fields=["name"], limit_page_length=0, user=user)]
	if not allowed:
		return "1=0"
	values = ", ".join(frappe.db.escape(employee) for employee in allowed)
	return f"`tab{doctype}`.employee in ({values})"


def session_query_condition(user: str | None = None) -> str:
	return _employee_scope_condition("Attendance Session", user)


def correction_query_condition(user: str | None = None) -> str:
	return _employee_scope_condition("Attendance Correction Request", user)


def _document_employee_permission(doc, user: str | None, permission_type: str | None) -> bool | None:
	user = user or frappe.session.user
	if user == "Administrator" or "System Manager" in frappe.get_roles(user) or "HR Manager" in frappe.get_roles(user):
		return True
	if permission_type != "read" or not doc:
		return None
	allowed = {row.name for row in frappe.get_list("Employee", fields=["name"], limit_page_length=0, user=user)}
	return doc.employee in allowed


def session_has_permission(doc, user=None, permission_type=None):
	return _document_employee_permission(doc, user, permission_type)


def correction_has_permission(doc, user=None, permission_type=None):
	return _document_employee_permission(doc, user, permission_type)


@frappe.whitelist()
def get_attendance_management(date_from: str | None = None, date_to: str | None = None, employee: str | None = None, department: str | None = None, branch: str | None = None, status: str | None = None):
	"""Manager-scoped report; no absent status is inferred from missing punches."""
	allowed = _allowed_employees()
	zone = _zone()
	day = datetime.now(zone).date()
	start_day = getdate(date_from) if date_from else day
	end_day = getdate(date_to) if date_to else day
	if end_day < start_day:
		frappe.throw("End date must be on or after start date")
	if (end_day - start_day).days > 92:
		frappe.throw("Choose a date range of 93 days or less")
	start_utc, _ = _local_day_bounds(start_day, zone)
	_, end_utc = _local_day_bounds(end_day, zone)
	filters = {"check_in": ["<", _db_time(end_utc)]}
	if employee:
		if employee not in allowed:
			frappe.throw("You cannot view attendance for this employee", frappe.PermissionError)
		filters["employee"] = employee
	if department:
		filters["department"] = department
	if branch:
		filters["branch"] = branch
	rows = frappe.get_all("Attendance Session", filters=filters, or_filters=[{"check_out": ["is", "not set"]}, {"check_out": [">", _db_time(start_utc)]}], fields=["name"], order_by="check_in desc", limit_page_length=10000)
	groups = {}
	now = _utcnow()
	long_hours = flt(_settings().long_session_review_hours or 14)
	for row in rows:
		doc = frappe.get_doc("Attendance Session", row.name)
		if doc.employee not in allowed or _overlap_seconds(doc.check_in, doc.check_out or now, start_utc, end_utc) <= 0:
			continue
		if not doc.check_out and long_hours > 0 and _seconds(doc.check_in, now) >= long_hours * 3600 and not cint(doc.flagged_for_review):
			doc.db_set({"flagged_for_review": 1, "review_note": f"Open for longer than {long_hours:g} hours"}, update_modified=False)
			doc.flagged_for_review = 1
			doc.review_note = f"Open for longer than {long_hours:g} hours"
		item = _session_payload(doc, now)
		first_day = max(start_day, _as_utc(doc.check_in).astimezone(zone).date())
		last_instant = min(end_utc, _as_utc(doc.check_out) or now)
		last_day = min(end_day, last_instant.astimezone(zone).date())
		day = first_day
		while day <= last_day:
			day_start, day_end = _local_day_bounds(day, zone)
			daily = _summarize([doc], day_start, day_end, now)
			if _overlap_seconds(doc.check_in, doc.check_out or now, day_start, day_end) > 0:
				key = (doc.employee, day.isoformat())
				group = groups.setdefault(key, {
					"employee": doc.employee, "employee_name": doc.employee_name, "company": doc.company,
					"department": doc.department, "branch": doc.branch, "date": day.isoformat(),
					"first_check_in": None, "last_check_out": None, "session_count": 0,
					"unpaid_break_seconds": 0, "net_working_seconds": 0, "provisional_seconds": 0,
					"completion_status": "Complete", "status": "Completed", "sessions": [], "flagged_for_review": False,
				})
				segment_start = max(_as_utc(doc.check_in), day_start)
				segment_end = min(_as_utc(doc.check_out) or now, day_end)
				if not group["first_check_in"] or segment_start < _as_utc(group["first_check_in"]):
					group["first_check_in"] = _iso(segment_start)
				if doc.check_out and (not group["last_check_out"] or segment_end > _as_utc(group["last_check_out"])):
					group["last_check_out"] = _iso(segment_end)
				group["session_count"] += 1
				group["unpaid_break_seconds"] += daily["unpaid_break_seconds"]
				group["net_working_seconds"] += daily["finalized_seconds"]
				group["provisional_seconds"] += daily["provisional_seconds"]
				day_item = dict(item)
				day_item["reporting_seconds"] = daily["finalized_seconds"]
				day_item["daily_provisional_seconds"] = daily["provisional_seconds"]
				group["sessions"].append(day_item)
				group["flagged_for_review"] = bool(group["flagged_for_review"] or cint(doc.flagged_for_review))
				if not doc.check_out:
					group["completion_status"] = "Incomplete"
					group["status"] = doc.status
				elif group["status"] == "Completed":
					group["status"] = "Completed"
			day += timedelta(days=1)
	result = list(groups.values())
	if status and status.lower() not in ("all", "any"):
		wanted = {"working": "Working", "break": "On Break", "completed": "Completed", "incomplete": "Incomplete"}.get(status.lower())
		result = [row for row in result if (row["completion_status"] == "Incomplete" if status.lower() == "incomplete" else row["status"] == wanted)]
	result.sort(key=lambda row: (row["date"], row["employee_name"] or row["employee"]), reverse=True)
	return {"success": True, "rows": result, "time_zone": str(zone), "date_from": str(start_day), "date_to": str(end_day)}


@frappe.whitelist()
def get_attendance_management_summary():
	allowed = _allowed_employees()
	now = _utcnow()
	zone = _zone()
	today = now.astimezone(zone).date()
	rows = get_attendance_management(str(today), str(today)).get("rows", [])
	open_rows = [row for row in rows if row["status"] in ACTIVE_STATES]
	return {"success": True, "working": sum(row["status"] == "Working" for row in open_rows), "on_break": sum(row["status"] == "On Break" for row in open_rows), "incomplete": sum(row["flagged_for_review"] for row in rows), "finalized_seconds": sum(row["net_working_seconds"] for row in rows), "employees_in_scope": len(allowed)}


@frappe.whitelist()
def get_desk_flexible_attendance(date_from=None, date_to=None, employee=None, department=None, branch=None, status="All"):
	"""Return attendance rows for the Desk page, scoped to self or permitted employees."""
	if frappe.session.user == "Guest":
		frappe.throw("Please sign in to view attendance", frappe.PermissionError)
	roles = set(frappe.get_roles())
	if roles.intersection(MANAGER_ROLES) or frappe.session.user == "Administrator":
		if frappe.session.user == "Administrator" or "System Manager" in roles:
			allowed = {row.name for row in frappe.get_all("Employee", fields=["name"], limit_page_length=0)}
		else:
			allowed = {row.name for row in frappe.get_list("Employee", fields=["name"], limit_page_length=0)}
	else:
		self_employee = get_employee_for_user()
		if not self_employee:
			frappe.throw("No active employee is linked to this account", frappe.PermissionError)
		allowed = {self_employee}

	if employee:
		if employee not in allowed:
			frappe.throw("You do not have access to this employee's attendance", frappe.PermissionError)
		allowed = {employee}
	if not allowed:
		return {"success": True, "rows": [], "time_zone": str(_zone())}

	zone = _zone()
	today = _utcnow().astimezone(zone).date()
	start_day = getdate(date_from) if date_from else today.replace(day=1)
	end_day = getdate(date_to) if date_to else today
	if end_day < start_day:
		frappe.throw("End date must be on or after start date")
	lower, _ = _local_day_bounds(start_day, zone)
	upper, _ = _local_day_bounds(end_day + timedelta(days=1), zone)
	filters = {"employee": ["in", sorted(allowed)], "check_in": ["<", _db_time(upper)]}
	if department:
		filters["department"] = department
	if branch:
		filters["branch"] = branch
	if status and status.lower() not in ("all", "any"):
		if status.lower() == "incomplete":
			filters["check_out"] = ["is", "not set"]
		elif status.lower() == "review":
			filters["flagged_for_review"] = 1
		else:
			filters["status"] = status
	rows = frappe.get_all(
		"Attendance Session", filters=filters,
		or_filters=[{"check_out": ["is", "not set"]}, {"check_out": [">=", _db_time(lower)]}],
		fields=["name"], order_by="check_in desc", limit_page_length=1000,
	)
	now = _utcnow()
	result = []
	for row in rows:
		doc = frappe.get_doc("Attendance Session", row.name)
		result.append(_session_payload(doc, now))
	return {"success": True, "rows": result, "time_zone": str(zone), "date_from": str(start_day), "date_to": str(end_day), "can_filter_employees": bool(roles.intersection(MANAGER_ROLES) or frappe.session.user == "Administrator")}


@frappe.whitelist()
def get_attendance_corrections(status: str = "Pending"):
	_require_mobile_route("correction_request")
	allowed = _allowed_employees()
	filters = {"status": status} if status and status.lower() != "all" else {}
	rows = frappe.get_all("Attendance Correction Request", filters=filters, fields=["name", "employee", "attendance_session", "status", "reason", "original_check_in", "original_check_out", "requested_check_in", "requested_check_out", "reviewer", "reviewed_at", "review_reason", "creation"], order_by="creation desc", limit_page_length=300)
	return {"success": True, "rows": [row for row in rows if row.employee in allowed]}


@frappe.whitelist()
def review_attendance_correction(request: str, decision: str, review_reason: str = ""):
	_require_mobile_route("correction_request")
	if decision not in {"Approved", "Rejected"}:
		frappe.throw("Choose Approved or Rejected")
	allowed = _allowed_employees()
	doc = frappe.get_doc("Attendance Correction Request", request)
	if doc.employee not in allowed:
		frappe.throw("You cannot review this employee's request", frappe.PermissionError)
	_lock_employee(doc.employee)
	locked = frappe.db.sql("select status from `tabAttendance Correction Request` where name = %s for update", (request,))
	if not locked or locked[0][0] != "Pending":
		frappe.throw("This correction request has already been reviewed")
	if decision == "Approved":
		session = frappe.get_doc("Attendance Session", doc.attendance_session)
		start, end = _as_utc(doc.requested_check_in), _as_utc(doc.requested_check_out)
		end = end or _as_utc(session.check_out)
		if not start or not end or end <= start or end > _utcnow():
			frappe.throw("Both valid check-in and check-out timestamps are required to approve this change")
		for row in session.breaks or []:
			bs, be = _as_utc(row.started_at), _as_utc(row.ended_at)
			if bs < start or bs > end or (be and (be < start or be > end)):
				frappe.throw("Requested session times must contain every saved break")
			if not row.ended_at:
				row.ended_at = _db_time(end)
				row.duration_seconds = _seconds(row.started_at, row.ended_at)
		session.check_in, session.check_out = _db_time(start), _db_time(end)
		session.status = "Completed"
		_recompute_session(session, end)
		session.save(ignore_permissions=True)
	doc.status = decision
	doc.reviewer = frappe.session.user
	doc.reviewed_at = _db_time(_utcnow())
	doc.review_reason = review_reason.strip()
	doc.save(ignore_permissions=True)
	return {"success": True, "request": doc.name, "status": doc.status}
