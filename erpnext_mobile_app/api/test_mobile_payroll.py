"""Salary data must remain scoped even when callers guess another slip name."""
import unittest
from unittest.mock import patch, MagicMock
import frappe
from erpnext_mobile_app.api import mobile_payroll


class TestMobilePayroll(unittest.TestCase):
    def setUp(self):
        frappe.local.db = MagicMock()

    def tearDown(self):
        frappe.local.db = None

    def test_list_is_own_submitted_only_and_limit_is_bounded(self):
        with patch.object(mobile_payroll, '_employee', return_value='EMP-001'), patch.object(frappe, 'get_all', return_value=[]) as query:
            self.assertEqual(mobile_payroll.get_my_salary_slips(9999), [])
            self.assertEqual(query.call_args.kwargs['filters'], {'employee': 'EMP-001', 'docstatus': 1})
            self.assertEqual(query.call_args.kwargs['limit_page_length'], 100)

    def test_other_employee_or_draft_is_rejected_before_document_load(self):
        with patch.object(mobile_payroll, '_employee', return_value='EMP-001'), patch.object(frappe, 'db', new=MagicMock()) as db, patch.object(frappe, 'get_doc') as load, patch.object(frappe, 'throw', side_effect=frappe.PermissionError):
            db.exists.return_value = False
            with self.assertRaises(frappe.PermissionError):
                mobile_payroll.get_my_salary_slip('OTHER-SLIP')
            db.exists.assert_called_once_with('Salary Slip', {'name': 'OTHER-SLIP', 'employee': 'EMP-001', 'docstatus': 1})
            load.assert_not_called()

    def test_denied_permission_prevents_query(self):
        with patch.object(mobile_payroll, '_employee', side_effect=frappe.PermissionError), patch.object(frappe, 'get_all') as query:
            with self.assertRaises(frappe.PermissionError):
                mobile_payroll.get_my_salary_slips()
            query.assert_not_called()
