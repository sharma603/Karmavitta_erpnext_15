"""Automated Test Suite for Working Policy & Automatic Overtime Calculation."""

import unittest
import frappe
from frappe.utils import getdate, now_datetime

from erpnext_mobile_app.working_policy.engine import (
	analyze_attendance_logs,
	get_applicable_working_policy,
	process_daily_attendance_summary,
)
from erpnext_mobile_app.working_policy.overtime import approve_overtime, reject_overtime


class TestWorkingPolicy(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		# Ensure test company exists (CHM Global from prompt)
		if not frappe.db.exists("Company", "CHM Global"):
			comp = frappe.new_doc("Company")
			comp.company_name = "CHM Global"
			comp.default_currency = "USD"
			comp.insert(ignore_permissions=True)

		# Ensure test policy exists: Normal 8h, OT after 8h
		if not frappe.db.exists("Working Policy", "Standard 8 Hours"):
			p = frappe.get_doc({
				"doctype": "Working Policy",
				"policy_name": "Standard 8 Hours",
				"company": "CHM Global",
				"normal_working_hours": 8.0,
				"overtime_after": 8.0,
				"enable_overtime": 1,
				"effective_from": "2026-01-01",
				"is_active": 1,
			})
			p.insert(ignore_permissions=True)

	def test_01_user_specification_example(self):
		"""Test exact prompt example:

		IN: 08:00 AM
		Break Started: 12:00 PM
		Break Ended: 01:00 PM
		OUT: 07:00 PM

		Working Policy:
		Normal Working Hours = 8
		Overtime After = 8

		Expected:
		Gross Hours = 11.0
		Break Hours = 1.0
		Net Working Hours = 10.0
		Normal Working Hours = 8.0
		Overtime Hours = 2.0
		"""
		test_date = "2026-11-01"
		mock_logs = [
			{"log_type": "IN", "log_time": f"{test_date} 08:00:00"},
			{"log_type": "START_BREAK", "log_time": f"{test_date} 12:00:00"},
			{"log_type": "END_BREAK", "log_time": f"{test_date} 13:00:00"},
			{"log_type": "OUT", "log_time": f"{test_date} 19:00:00"},
		]

		policy = frappe.get_doc("Working Policy", "Standard 8 Hours")
		result = analyze_attendance_logs(mock_logs, test_date, policy)

		self.assertEqual(result["gross_working_hours"], 11.0)
		self.assertEqual(result["total_break_hours"], 1.0)
		self.assertEqual(result["net_working_hours"], 10.0)
		self.assertEqual(result["normal_working_hours"], 8.0)
		self.assertEqual(result["overtime_hours"], 2.0)
		self.assertEqual(result["processing_status"], "Processed")
		self.assertEqual(len(result["exceptions"]), 0)

	def test_02_multiple_sessions_and_breaks(self):
		"""Test multiple check-ins/check-outs and multiple breaks in a day.

		Session 1: 08:00 to 12:00 (4 hours), with 30 min break (10:00-10:30) -> Net 3.5h
		Session 2: 13:00 to 19:00 (6 hours), with 45 min break (15:00-15:45) -> Net 5.25h
		Total Net: 3.5 + 5.25 = 8.75h
		Gross: 4 + 6 = 10.0h
		Break: 0.5 + 0.75 = 1.25h
		Normal: 8.0h
		Overtime: 0.75h
		"""
		test_date = "2026-11-02"
		mock_logs = [
			{"log_type": "IN", "log_time": f"{test_date} 08:00:00"},
			{"log_type": "START_BREAK", "log_time": f"{test_date} 10:00:00"},
			{"log_type": "END_BREAK", "log_time": f"{test_date} 10:30:00"},
			{"log_type": "OUT", "log_time": f"{test_date} 12:00:00"},
			{"log_type": "IN", "log_time": f"{test_date} 13:00:00"},
			{"log_type": "START_BREAK", "log_time": f"{test_date} 15:00:00"},
			{"log_type": "END_BREAK", "log_time": f"{test_date} 15:45:00"},
			{"log_type": "OUT", "log_time": f"{test_date} 19:00:00"},
		]

		policy = frappe.get_doc("Working Policy", "Standard 8 Hours")
		result = analyze_attendance_logs(mock_logs, test_date, policy)

		self.assertEqual(result["gross_working_hours"], 10.0)
		self.assertEqual(result["total_break_hours"], 1.25)
		self.assertEqual(result["net_working_hours"], 8.75)
		self.assertEqual(result["normal_working_hours"], 8.0)
		self.assertEqual(result["overtime_hours"], 0.75)
		self.assertEqual(len(result["sessions"]), 2)
		self.assertEqual(len(result["breaks"]), 2)

	def test_03_attendance_validation_exceptions(self):
		"""Test edge cases: Break without IN, duplicate IN, missing OUT."""
		test_date = "2026-11-03"
		invalid_logs = [
			{"log_type": "START_BREAK", "log_time": f"{test_date} 07:00:00"},  # Break before IN
			{"log_type": "IN", "log_time": f"{test_date} 08:00:00"},
			{"log_type": "IN", "log_time": f"{test_date} 09:00:00"},  # Duplicate IN
		]

		policy = frappe.get_doc("Working Policy", "Standard 8 Hours")
		result = analyze_attendance_logs(invalid_logs, test_date, policy)

		self.assertIn(result["processing_status"], ("Exception", "Flagged for Review"))
		self.assertGreater(len(result["exceptions"]), 0)

	def test_04_overtime_approval_workflow(self):
		"""Test overtime approval, rejection, and audit tracking."""
		test_date = "2026-11-04"
		emp = frappe.db.get_value("Employee", {"status": "Active"}, "name") or "HR-EMP-00002"

		summary_name = f"DAS-{emp}-{test_date}"
		if frappe.db.exists("Daily Attendance Summary", summary_name):
			frappe.delete_doc("Daily Attendance Summary", summary_name, force=True)

		doc = frappe.get_doc({
			"doctype": "Daily Attendance Summary",
			"employee": emp,
			"company": "Synergy",
			"attendance_date": test_date,
			"gross_working_hours": 11.0,
			"total_break_hours": 1.0,
			"net_working_hours": 10.0,
			"normal_working_hours": 8.0,
			"overtime_hours": 2.0,
			"approved_overtime_hours": 0.0,
			"overtime_approval_status": "Pending",
			"processing_status": "Processed",
		})
		doc.insert(ignore_permissions=True)

		# Approve overtime (e.g. approve 1.5 hours out of 2.0)
		approve_overtime(doc.name, approved_hours=1.5, remarks="Approved 1.5 hours overtime")
		doc.reload()
		self.assertEqual(doc.overtime_approval_status, "Approved")
		self.assertEqual(doc.approved_overtime_hours, 1.5)
		self.assertEqual(doc.approved_by, "Administrator")
		self.assertIn("Approved 1.5 hours overtime", doc.approval_remarks)

		# Reject overtime
		reject_overtime(doc.name, remarks="Rejected extra overtime")
		doc.reload()
		self.assertEqual(doc.overtime_approval_status, "Rejected")
		self.assertEqual(doc.approved_overtime_hours, 0.0)

	def test_05_policy_validation_conflict(self):
		"""Test that conflicting overlapping company-wide policies are prevented."""
		if frappe.db.exists("Working Policy", "Conflicting Policy"):
			frappe.delete_doc("Working Policy", "Conflicting Policy", force=True)

		conflicting = frappe.get_doc({
			"doctype": "Working Policy",
			"policy_name": "Conflicting Policy",
			"company": "Synergy",
			"normal_working_hours": 8.0,
			"overtime_after": 8.0,
			"effective_from": "2026-01-01",
			"is_active": 1,
		})
		with self.assertRaises(frappe.ValidationError):
			conflicting.insert()

	def test_06_cross_day_continuous_attendance(self):
		"""Test Way 1: Continuous attendance starting Nov 6 08:00 to Nov 7 15:00."""
		emp = "HR-EMP-00002"
		att_date_1 = "2026-11-06"
		att_date_2 = "2026-11-07"

		# Clean previous
		frappe.db.sql(
			"DELETE FROM `tabMobile Attendance Log` WHERE employee = %s AND DATE(log_time) IN (%s, %s)",
			(emp, att_date_1, att_date_2),
		)
		for d in (f"DAS-{emp}-{att_date_1}", f"DAS-{emp}-{att_date_2}"):
			if frappe.db.exists("Daily Attendance Summary", d):
				frappe.delete_doc("Daily Attendance Summary", d, force=True)

		def _make_log(l_type, l_time):
			doc = frappe.get_doc({
				"doctype": "Mobile Attendance Log",
				"employee": emp,
				"log_type": l_type,
				"log_time": l_time,
			})
			doc.insert(ignore_permissions=True)
			return doc

		# Nov 6: Check In at 08:00 AM
		_make_log("IN", f"{att_date_1} 08:00:00")
		# Nov 6: Break 12:00 to 13:00 (1 hr)
		_make_log("START_BREAK", f"{att_date_1} 12:00:00")
		_make_log("END_BREAK", f"{att_date_1} 13:00:00")
		# Nov 7: Break 07:00 to 08:00 (1 hr)
		_make_log("START_BREAK", f"{att_date_2} 07:00:00")
		_make_log("END_BREAK", f"{att_date_2} 08:00:00")
		# Nov 7: Check Out at 15:00 (03:00 PM)
		_make_log("OUT", f"{att_date_2} 15:00:00")

		# Process Nov 6
		summary_6 = process_daily_attendance_summary(emp, att_date_1)
		self.assertIsNotNone(summary_6)
		self.assertEqual(summary_6.gross_working_hours, 31.0)
		self.assertEqual(summary_6.total_break_hours, 2.0)
		self.assertEqual(summary_6.net_working_hours, 29.0)
		# Under Synergy 10-hour policy: Normal=10, Overtime=19
		self.assertEqual(summary_6.normal_working_hours, 10.0)
		self.assertEqual(summary_6.overtime_hours, 19.0)
		self.assertEqual(summary_6.processing_status, "Processed")
		self.assertEqual(summary_6.overtime_approval_status, "Pending")

		# Nov 7 should have no unconsumed logs
		summary_7 = process_daily_attendance_summary(emp, att_date_2)
		self.assertIsNone(summary_7)

		# Clean up after test
		frappe.db.sql(
			"DELETE FROM `tabMobile Attendance Log` WHERE employee = %s AND DATE(log_time) IN (%s, %s)",
			(emp, att_date_1, att_date_2),
		)
		for d in (f"DAS-{emp}-{att_date_1}", f"DAS-{emp}-{att_date_2}"):
			if frappe.db.exists("Daily Attendance Summary", d):
				frappe.delete_doc("Daily Attendance Summary", d, force=True)


def run_tests():
	suite = unittest.TestLoader().loadTestsFromTestCase(TestWorkingPolicy)
	runner = unittest.TextTestRunner(verbosity=2)
	result = runner.run(suite)
	return result.wasSuccessful()


if __name__ == "__main__":
	frappe.init(site="erp.localhost")
	frappe.connect()
	success = run_tests()
	import sys
	sys.exit(0 if success else 1)
