"""Working Policy & Automatic Overtime Engine for ERPNext Mobile App.

Calculates normal working hours and overtime from Mobile Attendance Logs
based on company-configured Working Policy rules.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import (
	cint,
	convert_utc_to_system_timezone,
	flt,
	get_datetime,
	getdate,
	now_datetime,
	today,
)


def to_local_datetime(dt):
	"""Convert a UTC or naive DB timestamp from Attendance Session / Mobile Log to system timezone naive datetime."""
	if not dt:
		return None
	dt = get_datetime(dt)
	converted = convert_utc_to_system_timezone(dt)
	return converted.replace(tzinfo=None)


def get_local_date_bounds(target_date):
	"""Return UTC bounds (start_utc, end_utc) for a given calendar date in system timezone."""
	from datetime import datetime, time, timedelta, timezone
	from zoneinfo import ZoneInfo
	tz_name = frappe.db.get_single_value("System Settings", "time_zone") or "Asia/Qatar"
	try:
		zone = ZoneInfo(tz_name)
	except Exception:
		zone = timezone.utc
	d = getdate(target_date)
	start_utc = datetime.combine(d, time.min, tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)
	end_utc = datetime.combine(d + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)
	return start_utc, end_utc


def get_applicable_working_policy(employee: str, attendance_date=None):
	"""Find the active Working Policy for an employee on a given date.

	Precedence:
	1. Employee-specific override defined in policy's applicable_employees child table.
	2. Company-wide active policy with no employee restrictions.
	"""
	if not attendance_date:
		attendance_date = getdate(today())
	else:
		attendance_date = getdate(attendance_date)

	emp = frappe.db.get_value("Employee", employee, ["name", "company"], as_dict=True)
	if not emp:
		return None

	company = emp.company

	# 1. Check for employee-specific override in active policies
	override_policy = frappe.db.sql(
		"""
		SELECT wp.name
		FROM `tabWorking Policy` wp
		INNER JOIN `tabWorking Policy Employee Override` wpe
			ON wpe.parent = wp.name
		WHERE wp.is_active = 1
		  AND wp.company = %(company)s
		  AND wpe.employee = %(employee)s
		  AND wp.effective_from <= %(date)s
		  AND (wp.effective_to IS NULL OR wp.effective_to = '' OR wp.effective_to >= %(date)s)
		ORDER BY wp.effective_from DESC, wp.creation DESC
		LIMIT 1
		""",
		{"company": company, "employee": employee, "date": attendance_date},
		as_dict=True,
	)
	if override_policy:
		return frappe.get_doc("Working Policy", override_policy[0].name)

	# 2. Check for company-wide active policy
	company_policy = frappe.db.sql(
		"""
		SELECT wp.name
		FROM `tabWorking Policy` wp
		WHERE wp.is_active = 1
		  AND wp.company = %(company)s
		  AND wp.effective_from <= %(date)s
		  AND (wp.effective_to IS NULL OR wp.effective_to = '' OR wp.effective_to >= %(date)s)
		  AND NOT EXISTS (
			  SELECT 1 FROM `tabWorking Policy Employee Override` wpe
			  WHERE wpe.parent = wp.name
		  )
		ORDER BY wp.effective_from DESC, wp.creation DESC
		LIMIT 1
		""",
		{"company": company, "date": attendance_date},
		as_dict=True,
	)
	if company_policy:
		return frappe.get_doc("Working Policy", company_policy[0].name)

	# 3. Fallback: Any active policy for the company (e.g. without date constraint)
	fallback = frappe.db.get_value(
		"Working Policy",
		{"company": company, "is_active": 1},
		"name",
		order_by="effective_from desc",
	)
	if fallback:
		return frappe.get_doc("Working Policy", fallback)

	return None


def get_daily_attendance_logs(employee: str, attendance_date):
	"""Fetch all Mobile Attendance Logs for employee and attendance date, sorted chronologically.

	Supports cross-day / overnight continuous attendance (Way 1: single continuous attendance):
	- If a session began on `attendance_date` and extends across midnight into the next day(s),
	  all continuation logs (breaks and closing checkout) are included in `attendance_date`.
	- Any logs on `attendance_date` that were already consumed as part of yesterday's continuous session
	  are excluded from `attendance_date`.
	"""
	target_date = getdate(attendance_date)
	start_utc, end_utc = get_local_date_bounds(target_date)

	# 1. Fetch raw logs belonging strictly to target_date
	day_logs = frappe.db.sql(
		"""
		SELECT
			name,
			employee,
			employee_name,
			company,
			log_type,
			log_time,
			attendance_session,
			break_time,
			working_time,
			verification_status,
			remarks
		FROM `tabMobile Attendance Log`
		WHERE employee = %(employee)s
		  AND (
		      (log_time >= %(start_utc)s AND log_time < %(end_utc)s)
		      OR DATE(log_time) = %(target_date)s
		  )
		ORDER BY log_time ASC, creation ASC
		""",
		{"employee": employee, "target_date": target_date, "start_utc": start_utc, "end_utc": end_utc},
		as_dict=True,
	)

	# 2. Check if yesterday had an unclosed session that bled into target_date
	prev_date = frappe.utils.add_days(target_date, -1)
	prev_start_utc, prev_end_utc = get_local_date_bounds(prev_date)
	prev_logs = frappe.db.sql(
		"""
		SELECT name, log_type, log_time
		FROM `tabMobile Attendance Log`
		WHERE employee = %(employee)s
		  AND (
		      (log_time >= %(prev_start_utc)s AND log_time < %(prev_end_utc)s)
		      OR DATE(log_time) = %(prev_date)s
		  )
		ORDER BY log_time ASC, creation ASC
		""",
		{"employee": employee, "prev_date": prev_date, "prev_start_utc": prev_start_utc, "prev_end_utc": prev_end_utc},
		as_dict=True,
	)

	prev_in_count = sum(1 for l in prev_logs if (l.get("log_type") or "").strip().upper() in ("IN", "CHECK_IN"))
	prev_out_count = sum(1 for l in prev_logs if (l.get("log_type") or "").strip().upper() in ("OUT", "CHECK_OUT"))

	if prev_in_count > prev_out_count and prev_logs:
		last_prev_time = prev_logs[-1].log_time
		subsequent_logs = frappe.db.sql(
			"""
			SELECT name, log_type, log_time
			FROM `tabMobile Attendance Log`
			WHERE employee = %(employee)s
			  AND log_time > %(last_prev_time)s
			ORDER BY log_time ASC, creation ASC
			""",
			{"employee": employee, "last_prev_time": last_prev_time},
			as_dict=True,
		)
		consumed_until = None
		for sl in subsequent_logs:
			stype = (sl.get("log_type") or "").strip().upper()
			if stype in ("OUT", "CHECK_OUT"):
				consumed_until = sl.log_time
				break
			elif stype in ("IN", "CHECK_IN"):
				break

		if consumed_until:
			# Exclude any logs on target_date that completed yesterday's session
			day_logs = [l for l in day_logs if get_datetime(l.log_time) > get_datetime(consumed_until)]

	# 3. Check if target_date leaves an unclosed session bleeding into next days
	cur_in_count = sum(1 for l in day_logs if (l.get("log_type") or "").strip().upper() in ("IN", "CHECK_IN"))
	cur_out_count = sum(1 for l in day_logs if (l.get("log_type") or "").strip().upper() in ("OUT", "CHECK_OUT"))

	if cur_in_count > cur_out_count and day_logs:
		last_time = day_logs[-1].log_time
		# Look forward up to 48 hours for the closing checkout and intermediate breaks
		forward_cutoff = f"{frappe.utils.add_days(target_date, 2)} 23:59:59"
		forward_logs = frappe.db.sql(
			"""
			SELECT
				name,
				employee,
				employee_name,
				company,
				log_type,
				log_time,
				attendance_session,
				break_time,
				working_time,
				verification_status,
				remarks
			FROM `tabMobile Attendance Log`
			WHERE employee = %(employee)s
			  AND log_time > %(last_time)s
			  AND log_time <= %(forward_cutoff)s
			ORDER BY log_time ASC, creation ASC
			""",
			{"employee": employee, "last_time": last_time, "forward_cutoff": forward_cutoff},
			as_dict=True,
		)
		for fl in forward_logs:
			ftype = (fl.get("log_type") or "").strip().upper()
			day_logs.append(fl)
			if ftype in ("OUT", "CHECK_OUT"):
				break
			elif ftype in ("IN", "CHECK_IN"):
				# A new IN started before OUT was logged
				day_logs.pop()
				break

	return day_logs


def analyze_attendance_logs(logs: list[dict], attendance_date, policy=None):
	"""Parse logs chronologically, pair sessions and breaks, and compute hours."""
	target_date = getdate(attendance_date)
	is_today = (target_date == getdate(today()))

	sessions: list[dict] = []
	breaks: list[dict] = []
	exceptions: list[str] = []

	# Check if logs reference Attendance Session documents
	valid_session_ids = list(dict.fromkeys([
		l.get("attendance_session") for l in logs
		if l.get("attendance_session") and (l.get("log_type") or "").strip().upper() in ("IN", "CHECK_IN")
	]))

	first_check_in = None
	last_check_out = None
	active_in = None

	if valid_session_ids and any(frappe.db.exists("Attendance Session", s_id) for s_id in valid_session_ids):
		# Use verified Attendance Session documents for 100% exact parity with Mobile Attendance
		for s_id in valid_session_ids:
			if frappe.db.exists("Attendance Session", s_id):
				s_doc = frappe.get_doc("Attendance Session", s_id)
				s_cin = to_local_datetime(s_doc.check_in)
				s_cout = to_local_datetime(s_doc.check_out)

				if not first_check_in and s_cin:
					first_check_in = s_cin
				if s_cout:
					last_check_out = s_cout

				gross_sec = max(0, int((s_doc.check_out - s_doc.check_in).total_seconds())) if (s_doc.check_in and s_doc.check_out) else 0
				unpaid_sec = s_doc.unpaid_break_seconds or 0
				net_sec = s_doc.net_working_seconds if s_doc.net_working_seconds is not None else max(0, gross_sec - unpaid_sec)

				sessions.append({
					"check_in": s_cin,
					"check_out": s_cout,
					"gross_hours": round(gross_sec / 3600.0, 2),
					"break_hours": round(unpaid_sec / 3600.0, 2),
					"net_hours": round(net_sec / 3600.0, 2),
					"attendance_session": s_id,
				})

				for b in s_doc.breaks or []:
					breaks.append({
						"started_at": to_local_datetime(b.started_at),
						"ended_at": to_local_datetime(b.ended_at),
						"duration_seconds": b.duration_seconds or 0,
						"duration_hours": round((b.duration_seconds or 0) / 3600.0, 2),
						"is_paid": b.is_paid or 0,
					})

				if s_doc.status == "Working" and not s_doc.check_out:
					if is_today:
						exceptions.append(f"Session {s_id} is currently ongoing")
					else:
						exceptions.append(f"Missing Check Out for session {s_id}")
				elif s_doc.status == "On Break":
					exceptions.append(f"Session {s_id} is currently on break")
	else:
		# Fallback to pure chronological log pairing (for manual logs, test logs, etc.)
		active_in: frappe.utils.datetime.datetime | None = None
		active_break: frappe.utils.datetime.datetime | None = None
		active_session_name: str | None = None

		for log in logs:
			l_type = (log.get("log_type") or "").strip().upper()
			if l_type == "CHECK_IN":
				l_type = "IN"
			elif l_type == "CHECK_OUT":
				l_type = "OUT"

			l_time_raw = get_datetime(log.get("log_time"))
			if not l_time_raw:
				continue
			l_time = to_local_datetime(l_time_raw)

			if l_type == "IN":
				if not first_check_in:
					first_check_in = l_time

				if active_in:
					exceptions.append(
						f"Duplicate Check In at {l_time.strftime('%H:%M:%S')} without Check Out for session started at {active_in.strftime('%H:%M:%S')}"
					)
					gross_sec = max(0, int((l_time - active_in).total_seconds()))
					sessions.append({
						"check_in": active_in,
						"check_out": l_time,
						"gross_hours": round(gross_sec / 3600.0, 2),
						"break_hours": 0.0,
						"net_hours": round(gross_sec / 3600.0, 2),
						"attendance_session": active_session_name,
					})

				active_in = l_time
				active_session_name = log.get("attendance_session")

			elif l_type == "START_BREAK":
				if not active_in:
					exceptions.append(
						f"Break Started at {l_time.strftime('%H:%M:%S')} without an active Check In"
					)
				if active_break:
					exceptions.append(
						f"Duplicate Break Started at {l_time.strftime('%H:%M:%S')} while previous break at {active_break.strftime('%H:%M:%S')} was still open"
					)
				active_break = l_time

			elif l_type == "END_BREAK":
				if not active_break:
					exceptions.append(
						f"Break Ended at {l_time.strftime('%H:%M:%S')} without an active Break Start"
					)
				else:
					dur_sec = cint(log.get("break_duration_seconds")) or max(0, int((l_time - active_break).total_seconds()))
					breaks.append({
						"started_at": active_break,
						"ended_at": l_time,
						"duration_seconds": dur_sec,
						"duration_hours": round(dur_sec / 3600.0, 2),
						"is_paid": 0,
					})
					active_break = None

			elif l_type == "OUT":
				last_check_out = l_time
				if not active_in:
					exceptions.append(
						f"Check Out at {l_time.strftime('%H:%M:%S')} without an active Check In"
					)
				else:
					if active_break:
						exceptions.append(
							f"Check Out at {l_time.strftime('%H:%M:%S')} occurred while break started at {active_break.strftime('%H:%M:%S')} was not ended"
						)
						dur_sec = cint(log.get("break_duration_seconds") or 0)
						if dur_sec > 0:
							breaks.append({
								"started_at": active_break,
								"ended_at": l_time,
								"duration_seconds": dur_sec,
								"duration_hours": round(dur_sec / 3600.0, 2),
								"is_paid": 0,
							})
						active_break = None

					gross_sec = max(0, int((l_time - active_in).total_seconds()))
					sess_breaks = [
						b for b in breaks
						if b["started_at"] >= active_in and b["ended_at"] <= l_time and not b.get("is_paid")
					]
					sess_break_sec = sum(b["duration_seconds"] for b in sess_breaks)
					net_sec = max(0, gross_sec - sess_break_sec)

					sessions.append({
						"check_in": active_in,
						"check_out": l_time,
						"gross_hours": round(gross_sec / 3600.0, 2),
						"break_hours": round(sess_break_sec / 3600.0, 2),
						"net_hours": round(net_sec / 3600.0, 2),
						"attendance_session": active_session_name,
					})
					active_in = None
					active_session_name = None

		if active_break:
			exceptions.append(
				f"Break started at {active_break.strftime('%H:%M:%S')} has not been ended"
			)
		if active_in:
			if is_today:
				exceptions.append(
					f"Shift is currently ongoing (checked in at {active_in.strftime('%H:%M:%S')})"
				)
			else:
				exceptions.append(
					f"Missing Check Out for session started at {active_in.strftime('%H:%M:%S')}"
				)

	# Sum durations
	total_gross_hours = round(sum(s["gross_hours"] for s in sessions), 2)
	total_break_hours = round(sum(b["duration_hours"] for b in breaks if not b.get("is_paid")), 2)

	# Working Policy: check if unpaid breaks should be deducted
	deduct_breaks = True
	if policy and hasattr(policy, "deduct_unpaid_breaks"):
		deduct_breaks = bool(cint(policy.deduct_unpaid_breaks))

	if deduct_breaks:
		net_working_hours = max(0.0, round(total_gross_hours - total_break_hours, 2))
	else:
		net_working_hours = total_gross_hours

	# Apply Working Policy formulas
	normal_limit = flt(policy.normal_working_hours if policy else 8.0)
	overtime_after = flt(policy.overtime_after if policy else 8.0)
	enable_ot = bool(policy.enable_overtime if policy else True)

	normal_working_hours = min(net_working_hours, normal_limit)
	if enable_ot and net_working_hours > overtime_after:
		overtime_hours = round(net_working_hours - overtime_after, 2)
	else:
		overtime_hours = 0.0

	# Determine processing status
	if exceptions:
		has_critical_error = any(
			("without" in e or "Missing" in e or "Duplicate" in e) for e in exceptions
		)
		if has_critical_error:
			processing_status = "Exception"
		elif is_today and active_in:
			processing_status = "Incomplete"
		else:
			processing_status = "Flagged for Review"
	else:
		if is_today and active_in:
			processing_status = "Incomplete"
		else:
			processing_status = "Processed"

	return {
		"first_check_in": first_check_in,
		"last_check_out": last_check_out,
		"gross_working_hours": total_gross_hours,
		"total_break_hours": total_break_hours,
		"net_working_hours": net_working_hours,
		"normal_working_hours": normal_working_hours,
		"overtime_hours": overtime_hours,
		"processing_status": processing_status,
		"exceptions": exceptions,
		"sessions": sessions,
		"breaks": breaks,
	}


def process_daily_attendance_summary(employee: str, attendance_date, force: bool = False):
	"""Process or recalculate a Daily Attendance Summary for an employee and date.

	Creates or updates the Daily Attendance Summary and syncs to ERPNext HR Attendance.
	"""
	target_date = getdate(attendance_date)
	logs = get_daily_attendance_logs(employee, target_date)
	if not logs and not force:
		return None

	emp_info = frappe.db.get_value(
		"Employee",
		employee,
		["employee_name", "company"],
		as_dict=True,
	) or {}

	policy = get_applicable_working_policy(employee, target_date)
	analysis = analyze_attendance_logs(logs, target_date, policy)

	summary_name = f"DAS-{employee}-{target_date}"
	summary_doc = None

	if frappe.db.exists("Daily Attendance Summary", summary_name):
		summary_doc = frappe.get_doc("Daily Attendance Summary", summary_name)
	else:
		summary_doc = frappe.new_doc("Daily Attendance Summary")
		summary_doc.employee = employee
		summary_doc.attendance_date = target_date

	summary_doc.employee_name = emp_info.get("employee_name")
	summary_doc.company = emp_info.get("company")
	summary_doc.working_policy = policy.name if policy else None
	summary_doc.first_check_in = analysis["first_check_in"]
	summary_doc.last_check_out = analysis["last_check_out"]
	summary_doc.gross_working_hours = analysis["gross_working_hours"]
	summary_doc.total_break_hours = analysis["total_break_hours"]
	summary_doc.net_working_hours = analysis["net_working_hours"]
	summary_doc.normal_working_hours = analysis["normal_working_hours"]
	summary_doc.overtime_hours = analysis["overtime_hours"]
	summary_doc.processing_status = analysis["processing_status"]
	summary_doc.exception_remarks = "\n".join(analysis["exceptions"])
	summary_doc.last_processed_at = now_datetime()

	# Overtime Approval State
	if analysis["overtime_hours"] > 0:
		if summary_doc.overtime_approval_status not in ("Approved", "Rejected"):
			summary_doc.overtime_approval_status = "Pending"
			if not summary_doc.approved_overtime_hours:
				summary_doc.approved_overtime_hours = 0.0
	else:
		summary_doc.overtime_approval_status = "Not Applicable"
		summary_doc.approved_overtime_hours = 0.0

	# Child tables: sessions and breaks
	summary_doc.set("sessions", [])
	for s in analysis["sessions"]:
		summary_doc.append("sessions", s)

	summary_doc.set("breaks", [])
	for b in analysis["breaks"]:
		summary_doc.append("breaks", b)

	summary_doc.flags.ignore_permissions = True
	summary_doc.save(ignore_permissions=True)

	# Sync with ERPNext HR Attendance
	try:
		from erpnext_mobile_app.working_policy.sync import sync_daily_summary_to_hr_attendance
		att_name = sync_daily_summary_to_hr_attendance(summary_doc, policy)
		if att_name and summary_doc.attendance != att_name:
			frappe.db.set_value("Daily Attendance Summary", summary_doc.name, "attendance", att_name, update_modified=False)
			summary_doc.attendance = att_name
	except Exception:
		frappe.log_error(
			title=f"ERPNext HR Attendance Sync Failed for {summary_doc.name}",
			message=frappe.get_traceback(),
		)

	return summary_doc


def process_daily_attendance_for_log(doc, method=None):
	"""Event hook called after_insert on Mobile Attendance Log."""
	if not doc.employee or not doc.log_time:
		return

	log_date = getdate(doc.log_time)
	try:
		process_daily_attendance_summary(doc.employee, log_date)
		# In case of overnight/cross-day continuous shift, also reprocess yesterday
		yesterday = frappe.utils.add_days(log_date, -1)
		process_daily_attendance_summary(doc.employee, yesterday)
	except Exception:
		frappe.log_error(
			title=f"Automatic Daily Attendance Processing Failed for {doc.employee} on {log_date}",
			message=frappe.get_traceback(),
		)


def process_pending_daily_attendance():
	"""Scheduled job (e.g. Hourly) to recalculate ongoing or unfinalized daily summaries."""
	current_date = getdate(today())
	yesterday = frappe.utils.add_days(current_date, -1)

	# 1. Process all employees who had activity today
	active_employees = frappe.db.sql(
		"""
		SELECT DISTINCT employee
		FROM `tabMobile Attendance Log`
		WHERE DATE(log_time) IN (%(today)s, %(yesterday)s)
		""",
		{"today": current_date, "yesterday": yesterday},
		as_dict=True,
	)

	for row in active_employees:
		try:
			process_daily_attendance_summary(row.employee, current_date)
			process_daily_attendance_summary(row.employee, yesterday)
		except Exception:
			frappe.log_error(
				title=f"Scheduled Processing Failed for {row.employee}",
				message=frappe.get_traceback(),
			)


@frappe.whitelist()
def reprocess_attendance(employee=None, company=None, from_date=None, to_date=None):
	"""HR action to bulk reprocess attendance records within a date range."""
	roles = frappe.get_roles(frappe.session.user)
	if not {"System Manager", "HR Manager", "HR User"}.intersection(set(roles)):
		frappe.throw(_("Not authorized to reprocess attendance"), frappe.PermissionError)

	from_date = getdate(from_date) if from_date else getdate(today())
	to_date = getdate(to_date) if to_date else from_date

	filters = {}
	if employee:
		filters["employee"] = employee
	if company:
		filters["company"] = company

	logs = frappe.db.sql(
		"""
		SELECT DISTINCT employee, DATE(log_time) as att_date
		FROM `tabMobile Attendance Log`
		WHERE DATE(log_time) BETWEEN %(from_date)s AND %(to_date)s
		  {emp_cond}
		  {comp_cond}
		ORDER BY att_date ASC
		""".format(
			emp_cond="AND employee = %(employee)s" if employee else "",
			comp_cond="AND company = %(company)s" if company else "",
		),
		{"from_date": from_date, "to_date": to_date, "employee": employee, "company": company},
		as_dict=True,
	)

	processed_count = 0
	for row in logs:
		try:
			process_daily_attendance_summary(row.employee, row.att_date, force=True)
			processed_count += 1
		except Exception as exc:
			frappe.log_error(
				title=f"Reprocess Failed for {row.employee} on {row.att_date}",
				message=frappe.get_traceback(),
			)

	frappe.db.commit()
	return {"processed": processed_count, "message": _("Reprocessed {0} daily records").format(processed_count)}
