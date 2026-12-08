"""Mobile app APIs for ERPNext Mobile App Mobile Attendance."""

from __future__ import annotations

import json

import frappe
from frappe.utils import cint, flt, getdate, now_datetime, time_diff_in_seconds

from erpnext_mobile_app.mobile_attendance.utils import (
	get_employee_for_user,
	get_settings,
	mobile_config_dict,
	resolve_log_type,
	validate_checkout_gap,
	validate_geofence,
	validate_mobile_api_key,
)


def _ok(**kwargs):
	return {"success": True, **kwargs}


def _fail(message, **kwargs):
	return {"success": False, "message": message, **kwargs}


@frappe.whitelist(allow_guest=True)
def get_config(api_key: str | None = None):
	"""Public config for mobile app bootstrap (requires Mobile API Key)."""
	try:
		validate_mobile_api_key(api_key)
		settings = get_settings()
		return _ok(config=mobile_config_dict(settings), site=frappe.utils.get_url())
	except Exception as exc:
		return _fail(str(exc))




def _require_attendance():
	from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions
	permissions = get_mobile_permissions()
	if not permissions.get("mobile_access") or not (permissions.get("screens", {}).get("attendance_hub") or permissions.get("modules", {}).get("attendance")):
		frappe.throw("Mobile attendance is disabled", frappe.PermissionError)
	employee = get_employee_for_user()
	if not employee:
		frappe.throw("No active employee is linked to this account", frappe.PermissionError)
	return employee


def _require_hr_dashboard():
	if frappe.session.user != "Administrator" and not {"HR Manager", "System Manager"}.intersection(frappe.get_roles()):
		frappe.throw("HR dashboard permission required", frappe.PermissionError)


def _my_checkin_state(employee: str, today=None):
	"""Return today's Employee Checkin state for the authenticated employee."""
	today = today or getdate(now_datetime())
	logs = frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee, "time": [">=", today]},
		fields=["name", "log_type", "time", "latitude", "longitude"],
		order_by="time asc",
		limit_page_length=200,
	)
	ins = [row for row in logs if row.log_type == "IN"]
	outs = [row for row in logs if row.log_type == "OUT"]
	attendance = None
	if frappe.db.exists("DocType", "Attendance"):
		attendance_name = frappe.db.exists(
			"Attendance",
			{"employee": employee, "attendance_date": today, "docstatus": ["!=", 2]},
		)
		if attendance_name:
			attendance = frappe.db.get_value(
				"Attendance",
				attendance_name,
				["working_hours", "in_time", "out_time"],
				as_dict=True,
			)
	latest = frappe.get_all("Employee Checkin", filters={"employee": employee}, fields=["log_type"], order_by="time desc", limit_page_length=1)
	last = latest[0] if latest else None
	working_hours = flt(attendance.working_hours, 2) if attendance else 0
	if not working_hours and ins and outs:
		working_hours = flt(time_diff_in_seconds(outs[-1].time, ins[0].time) / 3600, 2)
	return {
		"employee": employee,
		"next_action": "CHECK_OUT" if last and last.log_type == "IN" else "CHECK_IN",
		"check_in_time": str(ins[0].time) if ins else None,
		"check_out_time": str(outs[-1].time) if outs else None,
		"working_hours": working_hours,
		"logs": len(logs),
	}


@frappe.whitelist()
def get_my_checkin_status():
	"""Return check-in status for the employee linked to the signed-in user."""
	employee = _require_attendance()
	if not employee:
		return _fail("No active employee is linked to this user")
	if not frappe.db.exists("DocType", "Employee Checkin"):
		return _fail("HRMS Employee Checkin is unavailable on this site")
	return _ok(**_my_checkin_state(employee))


@frappe.whitelist()
def mark_my_checkin(
	latitude: float | None = None,
	longitude: float | None = None,
	device_id: str | None = None,
	location_name: str | None = None,
):
	"""Create the signed-in employee's next check-in or check-out with GPS."""
	employee = _require_attendance()
	if not employee:
		return _fail("No active employee is linked to this user")
	if not frappe.db.exists("DocType", "Employee Checkin"):
		return _fail("HRMS Employee Checkin is unavailable on this site")
	frappe.db.sql("select name from `tabEmployee` where name=%s for update", employee)
	latest = frappe.get_all("Employee Checkin", filters={"employee": employee}, fields=["name", "time", "log_type"], order_by="time desc", limit_page_length=1)
	if latest and time_diff_in_seconds(now_datetime(), latest[0].time) < 30:
		return _ok(log=latest[0].name, log_type=latest[0].log_type, duplicate=True, **_my_checkin_state(employee))

	settings = get_settings()
	geo = validate_geofence(latitude, longitude, settings, preferred_location=location_name)
	state = _my_checkin_state(employee)
	log_type = "OUT" if latest and latest[0].log_type == "IN" else "IN"
	now = now_datetime().replace(microsecond=0)

	sync_attendance = False  # HRMS shift processing owns Attendance creation.
	if log_type == "OUT":
		minimum_minutes = cint(
			getattr(settings, "min_minutes_between_checkin_checkout", 10) or 0
		)
		last_in = frappe.db.get_value(
			"Employee Checkin",
			{"employee": employee, "log_type": "IN"},
			"time",
			order_by="time desc",
		)
		if last_in and minimum_minutes > 0:
			elapsed = time_diff_in_seconds(now, last_in)
			if elapsed < minimum_minutes * 60:
				return _fail(
					f"Check-out can be marked only after {minimum_minutes} minutes from check-in.",
					code="CHECK_OUT_TOO_SOON",
					minimumMinutes=minimum_minutes,
				)
	doc = frappe.get_doc(
		{
			"doctype": "Employee Checkin",
			"employee": employee,
			"log_type": log_type,
			"time": now,
			"device_id": device_id,
			"latitude": latitude,
			"longitude": longitude,
			"skip_auto_attendance": 1 if sync_attendance else 0,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)

	mobile_log_name = None
	try:
		from erpnext_mobile_app.mobile_attendance.utils import (
			create_mobile_attendance_log,
			format_seconds,
		)

		working_time_str = "-"
		if log_type == "OUT":
			last_in = frappe.db.get_value(
				"Employee Checkin",
				{
					"employee": employee,
					"log_type": "IN",
					"time": ["<", now],
				},
				"time",
				order_by="time desc",
			)
			if last_in:
				diff_secs = time_diff_in_seconds(now, last_in)
				working_time_str = format_seconds(diff_secs)
		elif log_type == "IN":
			working_time_str = "Session Started"

		mobile_log_name = create_mobile_attendance_log(
			employee=employee,
			log_type=log_type,
			log_time=now,
			working_time=working_time_str,
			verification_status="Verified",
			latitude=latitude,
			longitude=longitude,
			location_name=geo.get("location_name") or location_name,
			device_id=device_id,
			remarks=f"Mobile Attendance {log_type}",
			employee_checkin=doc.name,
		)
	except Exception as exc:
		frappe.log_error(
			title="Mobile Attendance Log Creation Failed",
			message=frappe.get_traceback(),
		)

	if sync_attendance and frappe.db.exists("DocType", "Attendance"):
		from erpnext_mobile_app.mobile_attendance.hr_sync import _upsert_hr_attendance

		_upsert_hr_attendance(
			frappe._dict(employee=employee, log_time=now, log_type=log_type)
		)

	return _ok(
		log=doc.name,
		mobile_attendance_log=mobile_log_name,
		log_type=log_type,
		log_time=str(now),
		location_name=geo.get("location_name") or location_name,
		latitude=latitude,
		longitude=longitude,
		**_my_checkin_state(employee),
	)










@frappe.whitelist()
def get_today_logs(employee: str | None = None):
	current = _require_attendance()
	if employee and employee != current:
		frappe.throw("Only your own attendance is available", frappe.PermissionError)
	employee = current
	if not employee:
		return _fail("Employee is required")

	logs = frappe.get_all(
		"Mobile Attendance Log",
		filters={"employee": employee, "log_time": [">=", getdate(now_datetime())]},
		fields=[
			"name",
			"log_type",
			"log_time",
			"verification_status",
			"location_name",
			"device_name",
		],
		order_by="log_time desc",
	)
	return _ok(logs=logs)


@frappe.whitelist()
def get_today_attendance_summary(company: str | None = None):
	"""Dashboard graph data: total / present / absent / late / on_leave today.

	Present = distinct employees with at least one IN log today.
	Late = first IN after shift start + 15 min grace (else 09:15).
	On Leave = HR Attendance count (0 when HRMS is absent).
	Requires login (admin dashboard use).
	"""
	_require_hr_dashboard()
	try:
		settings = get_settings()
		company = company or settings.default_company
		today = getdate(now_datetime())
		filters = {"status": "Active"}
		if company:
			filters["company"] = company

		total = len(frappe.get_list("Employee", filters=filters, pluck="name", limit_page_length=0))

		log_filters = {
			"log_type": "IN",
			"log_time": [">=", today],
		}
		if company:
			log_filters["company"] = company
		today_logs = frappe.get_list(
			"Mobile Attendance Log",
			filters=log_filters,
			fields=["employee", "log_time"],
			order_by="log_time asc",
		)
		first_in: dict[str, object] = {}
		for row in today_logs:
			if row.employee and row.employee not in first_in and row.log_time:
				first_in[row.employee] = row.log_time.time()
		shift_cache: dict[str, object] = {}
		late = sum(
			1
			for emp, first_time in first_in.items()
			if first_time > _late_cutoff_for(emp, shift_cache, today)
		)

		on_leave = 0
		try:
			if frappe.db.exists("DocType", "Attendance"):
				leave_filters = {
					"attendance_date": today,
					"status": "On Leave",
					"docstatus": ["!=", 2],
				}
				if company:
					leave_filters["company"] = company
				on_leave = len(frappe.get_list("Attendance", filters=leave_filters, pluck="name", limit_page_length=0))
		except Exception:
			pass

		present = min(len(first_in), total)
		return _ok(
			total=total,
			present=present,
			absent=max(total - present, 0),
			late=late,
			on_leave=on_leave,
		)
	except Exception as exc:
		return _fail(str(exc))


def _late_cutoff_for(employee, cache, today):
	"""Latest allowed first-IN time. Shift start + 15 min grace, else 09:15."""
	from datetime import date, datetime, time, timedelta

	if employee in cache:
		return cache[employee]
	cutoff = time(9, 15)
	try:
		if frappe.db.exists("DocType", "Shift Type"):
			shift = frappe.db.get_value("Employee", employee, "default_shift")
			if shift:
				start = frappe.db.get_value("Shift Type", shift, "start_time")
				if start is not None:
					if isinstance(start, timedelta):
						secs = int(start.total_seconds())
					else:
						secs = start.hour * 3600 + start.minute * 60 + start.second
					cutoff = (
						datetime.combine(today, time(0, 0))
						+ timedelta(seconds=secs + 900)
					).time()
	except Exception:
		pass
	cache[employee] = cutoff
	return cutoff


@frappe.whitelist()
def get_my_attendance_dashboard():
	"""Dashboard design data: company week/month chart + personal stats + recent.

	Week: Mon–Sun daily present/absent/late (late = first IN after shift/grace).
	Month: W1–W4 average daily counts. Stats/recent: logged-in user's month.
	"""
	_require_hr_dashboard()
	from collections import defaultdict
	from datetime import timedelta

	try:
		employee = _require_attendance()
		settings = get_settings()
		company = settings.default_company
		now = now_datetime()
		today = getdate(now)

		emp_filters = {"status": "Active"}
		if company:
			emp_filters["company"] = company
		total = len(frappe.get_list("Employee", filters=emp_filters, pluck="name", limit_page_length=0))

		monday = today - timedelta(days=today.weekday())
		month_start = today.replace(day=1)
		query_start = min(monday, month_start)

		log_filters = {"log_type": "IN", "log_time": [">=", query_start]}
		if company:
			log_filters["company"] = company
		month_logs = frappe.get_list(
			"Mobile Attendance Log",
			filters=log_filters,
			fields=["employee", "log_time"],
			order_by="log_time asc",
		)

		day_first: dict[str, dict[str, object]] = defaultdict(dict)
		for row in month_logs:
			if not row.employee or not row.log_time:
				continue
			day_iso = getdate(row.log_time).isoformat()
			if row.employee not in day_first[day_iso]:
				day_first[day_iso][row.employee] = row.log_time.time()

		shift_cache: dict[str, object] = {}

		leave_by_day: dict[str, int] = defaultdict(int)
		try:
			if frappe.db.exists("DocType", "Attendance"):
				leave_filters = {
					"status": "On Leave",
					"attendance_date": [">=", query_start],
					"docstatus": ["!=", 2],
				}
				if company:
					leave_filters["company"] = company
				for row in frappe.get_list(
					"Attendance", filters=leave_filters, fields=["attendance_date"]
				):
					leave_by_day[getdate(row.attendance_date).isoformat()] += 1
		except Exception:
			pass

		def day_counts(day_iso, is_future):
			if is_future:
				return {"present": 0, "absent": 0, "late": 0, "leave": 0}
			firsts = day_first.get(day_iso, {})
			leave = leave_by_day.get(day_iso, 0)
			late = sum(
				1
				for emp, t in firsts.items()
				if t > _late_cutoff_for(emp, shift_cache, today)
			)
			present = len(firsts)
			# absent = remaining after present + leave; late is subset of present
			absent = max(total - present - leave, 0)
			return {
				"present": present,
				"absent": absent,
				"late": late,
				"leave": leave,
			}

		labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
		week = []
		for i in range(7):
			day = monday + timedelta(days=i)
			counts = day_counts(day.isoformat(), day > today)
			week.append({"label": labels[i], "date": day.isoformat(), **counts})

		next_month = (month_start + timedelta(days=32)).replace(day=1)
		last_day = (next_month - timedelta(days=1)).day
		month = []
		for label, start_no, end_no in [
			("W1", 1, 7),
			("W2", 8, 14),
			("W3", 15, 21),
			("W4", 22, last_day),
		]:
			present_sum = absent_sum = late_sum = leave_sum = days = 0
			for day_no in range(start_no, end_no + 1):
				day = month_start + timedelta(days=day_no - 1)
				if day > today:
					continue
				counts = day_counts(day.isoformat(), False)
				present_sum += counts["present"]
				absent_sum += counts["absent"]
				late_sum += counts["late"]
				leave_sum += counts["leave"]
				days += 1
			if days:
				month.append(
					{
						"label": label,
						"present": round(present_sum / days),
						"absent": round(absent_sum / days),
						"late": round(late_sum / days),
						"leave": round(leave_sum / days),
					}
				)
			else:
				month.append(
					{"label": label, "present": 0, "absent": 0, "late": 0, "leave": 0}
				)

		working = sum(
			1
			for day_no in range(1, today.day + 1)
			if (month_start + timedelta(days=day_no - 1)).weekday() != 6
		)
		my_days: dict[str, object] = {}
		for day_iso, firsts in day_first.items():
			if employee and employee in firsts:
				my_days[day_iso] = firsts[employee]
		my_late_days = (
			{
				day_iso
				for day_iso, first_in in my_days.items()
				if first_in > _late_cutoff_for(employee, shift_cache, today)
			}
			if employee
			else set()
		)
		leave = half = 0
		try:
			if employee and frappe.db.exists("DocType", "Attendance"):
				records = frappe.get_all(
					"Attendance",
					filters={
						"employee": employee,
						"attendance_date": [">=", month_start],
						"docstatus": ["!=", 2],
					},
					fields=["status", "late_entry", "attendance_date"],
				)
				leave = sum(1 for r in records if r.status == "On Leave")
				half = sum(1 for r in records if r.status == "Half Day")
				my_late_days |= {
					getdate(r.attendance_date).isoformat()
					for r in records
					if r.status == "Present" and cint(r.late_entry)
				}
		except Exception:
			pass
		# present = total days with log (including late); late is subset, not separate absent
		my_present_total = len(set(my_days))
		my_late = len(my_late_days)
		my_present = my_present_total
		my_absent = max(working - my_present_total - leave - half, 0)

		recent = []
		if employee:
			my_logs = frappe.get_all(
				"Mobile Attendance Log",
				filters={"employee": employee},
				fields=["log_type", "log_time"],
				order_by="log_time desc",
				limit=200,
			)
			by_day: dict[str, list] = defaultdict(list)
			for row in my_logs:
				by_day[getdate(row.log_time).isoformat()].append(row)
			yesterday_iso = (today - timedelta(days=1)).isoformat()
			for day_iso in sorted(by_day, reverse=True)[:3]:
				rows = by_day[day_iso]
				ins = [r.log_time for r in rows if r.log_type == "IN"]
				outs = [r.log_time for r in rows if r.log_type == "OUT"]
				day = getdate(day_iso)
				if day_iso == today.isoformat():
					day_label = "Today"
				elif day_iso == yesterday_iso:
					day_label = "Yesterday"
				else:
					day_label = day.strftime("%A")
				in_label = min(ins).strftime("%I:%M %p").lstrip("0") if ins else "--"
				out_label = max(outs).strftime("%I:%M %p").lstrip("0") if outs else "--"
				recent.append(
					{
						"label": day_label,
						"time": f"{in_label} → {out_label}",
						"status": "Late" if day_iso in my_late_days else "Present",
					}
				)

		return _ok(
			week=week,
			month=month,
			stats={
				"working": working,
				"present": my_present,
				"absent": my_absent,
				"late": my_late,
				"leave": leave,
				"half": half,
			},
			recent=recent,
		)
	except Exception as exc:
		return _fail(str(exc))






@frappe.whitelist()
def get_my_profile():
    from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions
    if not get_mobile_permissions().get("mobile_access"):
        frappe.throw("Mobile access disabled", frappe.PermissionError)
    employee = get_employee_for_user()
    if not employee:
        return _fail("No active employee linked to this user")
    return _ok(employee=employee)
