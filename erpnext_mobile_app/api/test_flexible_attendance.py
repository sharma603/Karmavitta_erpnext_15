"""Focused regression tests for exact flexible-attendance time calculations."""

from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from erpnext_mobile_app.api.flexible_attendance import _local_day_bounds, _local_month_bounds, _summarize


def dt(value: str) -> datetime:
	return datetime.fromisoformat(value.replace("Z", "+00:00"))


def session(start: str, end: str | None, breaks=None, status="Completed"):
	return SimpleNamespace(
		check_in=dt(start),
		check_out=dt(end) if end else None,
		breaks=breaks or [],
		status=status,
	)


def pause(start: str, end: str | None, paid=False):
	return SimpleNamespace(started_at=dt(start), ended_at=dt(end) if end else None, is_paid=int(paid))


class FlexibleAttendanceCalculationTests(unittest.TestCase):
	def test_example_unpaid_break_is_subtracted_without_rounding(self):
		row = session("2026-10-05T07:20:00Z", "2026-10-05T16:00:00Z", [pause("2026-10-05T12:00:00Z", "2026-10-05T12:40:00Z")])
		total = _summarize([row], dt("2026-10-05T00:00:00Z"), dt("2026-10-06T00:00:00Z"))
		self.assertEqual(total["finalized_seconds"], 8 * 3600)
		self.assertEqual(total["unpaid_break_seconds"], 40 * 60)

	def test_paid_break_remains_in_working_time(self):
		row = session("2026-10-05T08:00:00Z", "2026-10-05T16:00:00Z", [pause("2026-10-05T12:00:00Z", "2026-10-05T12:40:00Z", paid=True)])
		total = _summarize([row], dt("2026-10-05T00:00:00Z"), dt("2026-10-06T00:00:00Z"))
		self.assertEqual(total["finalized_seconds"], 8 * 3600)
		self.assertEqual(total["unpaid_break_seconds"], 0)

	def test_separate_sessions_do_not_count_the_gap(self):
		first = session("2026-10-05T08:00:00Z", "2026-10-05T10:00:00Z")
		second = session("2026-10-05T13:00:00Z", "2026-10-05T15:00:00Z")
		total = _summarize([first, second], dt("2026-10-05T00:00:00Z"), dt("2026-10-06T00:00:00Z"))
		self.assertEqual(total["finalized_seconds"], 4 * 3600)

	def test_open_session_is_provisional_and_open_unpaid_break_pauses_it(self):
		row = session("2026-10-05T09:00:00Z", None, [pause("2026-10-05T10:30:00Z", None)], status="On Break")
		total = _summarize([row], dt("2026-10-05T00:00:00Z"), dt("2026-10-06T00:00:00Z"), dt("2026-10-05T11:00:00Z"))
		self.assertEqual(total["finalized_seconds"], 0)
		self.assertEqual(total["provisional_seconds"], 90 * 60)
		self.assertEqual(total["unpaid_break_seconds"], 30 * 60)

	def test_overnight_time_splits_at_company_local_midnight_and_month_boundary(self):
		zone = ZoneInfo("Asia/Qatar")
		row = session("2026-05-31T20:00:00Z", "2026-05-31T23:00:00Z")
		may_start, may_end = _local_day_bounds(datetime(2026, 5, 31).date(), zone)
		june_start, june_end = _local_day_bounds(datetime(2026, 6, 1).date(), zone)
		may = _summarize([row], may_start, may_end)
		june = _summarize([row], june_start, june_end)
		self.assertEqual(may["finalized_seconds"], 3600)
		self.assertEqual(june["finalized_seconds"], 2 * 3600)
		self.assertEqual(may["finalized_seconds"] + june["finalized_seconds"], 3 * 3600)

	def test_month_bounds_cover_the_whole_local_month(self):
		zone = ZoneInfo("Asia/Qatar")
		start, end = _local_month_bounds(datetime(2026, 2, 14).date(), zone)
		self.assertEqual(start.astimezone(zone).isoformat(), "2026-02-01T00:00:00+03:00")
		self.assertEqual(end.astimezone(zone).isoformat(), "2026-03-01T00:00:00+03:00")




class EmployeeCheckinSyncTests(unittest.TestCase):
	def setUp(self):
		from unittest.mock import MagicMock
		import frappe
		frappe.local.db = MagicMock()
		frappe.local.flags = frappe._dict()

	def tearDown(self):
		import frappe
		frappe.local.db = None

	def test_in_and_out_use_site_local_time_and_gps(self):
		from unittest.mock import patch, MagicMock
		from erpnext_mobile_app.api import flexible_attendance as api
		for action, log_type in (("CHECK_IN", "IN"), ("CHECK_OUT", "OUT")):
			api.frappe.db.exists.return_value = None
			doc = MagicMock(name="checkin")
			doc.name = "CHECKIN-001"
			with patch("frappe.utils.get_system_timezone", return_value="Asia/Qatar"), patch.object(api.frappe, "get_doc", return_value=doc) as make_doc:
				result = api._sync_employee_checkin("EMP-001", action, dt("2026-10-18T08:00:00Z"), 25.2, 51.4)
				fields = make_doc.call_args.args[0]
				self.assertEqual(fields["time"], datetime(2026, 10, 18, 11))
				self.assertEqual(fields["employee"], "EMP-001")
				self.assertEqual(fields["log_type"], log_type)
				self.assertEqual((fields["latitude"], fields["longitude"]), (25.2, 51.4))
				self.assertEqual(result, "CHECKIN-001")
				doc.insert.assert_called_once_with(ignore_permissions=True)
				self.assertFalse(api.frappe.flags.ess_write)

	def test_break_does_not_create_checkin(self):
		from unittest.mock import patch
		from erpnext_mobile_app.api import flexible_attendance as api
		with patch.object(api.frappe, "get_doc") as make_doc:
			for action in ("START_BREAK", "END_BREAK"):
				self.assertIsNone(api._sync_employee_checkin("EMP-001", action, dt("2026-10-18T08:00:00Z"), None, None))
			make_doc.assert_not_called()

	def test_existing_log_is_reused(self):
		from unittest.mock import patch
		from erpnext_mobile_app.api import flexible_attendance as api
		api.frappe.db.exists.return_value = "EXISTING"
		with patch("frappe.utils.get_system_timezone", return_value="Asia/Qatar"), patch.object(api.frappe, "get_doc") as make_doc:
			self.assertEqual(api._sync_employee_checkin("EMP-001", "CHECK_IN", dt("2026-10-18T08:00:00Z"), 25, 51), "EXISTING")
			make_doc.assert_not_called()

	def test_validation_failure_propagates_and_restores_write_flag(self):
		from unittest.mock import patch, MagicMock
		from erpnext_mobile_app.api import flexible_attendance as api
		api.frappe.db.exists.return_value = None
		doc = MagicMock()
		doc.insert.side_effect = api.frappe.ValidationError("Invalid shift location")
		with patch("frappe.utils.get_system_timezone", return_value="Asia/Qatar"), patch.object(api.frappe, "get_doc", return_value=doc):
			with self.assertRaises(api.frappe.ValidationError):
				api._sync_employee_checkin("EMP-001", "CHECK_OUT", dt("2026-10-18T08:00:00Z"), 25, 51)
			self.assertFalse(api.frappe.flags.ess_write)



	def test_retried_request_returns_without_syncing_again(self):
		from unittest.mock import patch
		from erpnext_mobile_app.api import flexible_attendance as api
		api.frappe.db.sql.return_value = [SimpleNamespace(employee="EMP-001", action="CHECK_IN")]
		with patch.object(api, "_require_mobile_route"), patch.object(api, "_require_employee", return_value="EMP-001"), patch.object(api, "_lock_employee"), patch.object(api, "_employee_state", return_value={}), patch.object(api, "_sync_employee_checkin") as sync:
			result = api.act_on_my_attendance("CHECK_IN", "same-request", latitude=25, longitude=51)
			self.assertTrue(result["duplicate"])
			sync.assert_not_called()


if __name__ == "__main__":
	unittest.main()
