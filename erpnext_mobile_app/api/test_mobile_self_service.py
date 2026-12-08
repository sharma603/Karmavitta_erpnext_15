"""Shared mobile forms must respect ESS feature and action switches."""
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from erpnext_mobile_app import ess
from erpnext_mobile_app.api import mobile_leave, mobile_expenses, mobile_employee_advance


class TestSharedMobileSelfService(unittest.TestCase):
    def setUp(self):
        self.employee = SimpleNamespace(name="EMP-SELF", company="Company")
        self.frappe = MagicMock()
        self.frappe.session.user = "employee@example.invalid"
        self.frappe.db.get_value.return_value = "Company"

    def test_feature_identity_binds_to_authenticated_employee(self):
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "portal_access", return_value=(True, {})), patch.object(ess, "identity", return_value=self.employee) as identity, patch.object(ess, "require_action") as action:
            self.assertEqual(ess.mobile_feature_identity("expenses", "claim_expenses"), "EMP-SELF")
            identity.assert_called_once_with("expenses")
            action.assert_called_once_with(self.employee, "claim_expenses")

    def test_disabled_feature_and_action_are_not_bypassed(self):
        for deny_identity in (True, False):
            with self.subTest(deny_identity=deny_identity), patch.object(ess, "frappe", self.frappe), patch.object(ess, "portal_access", return_value=(True, {})), patch.object(ess, "identity", side_effect=PermissionError if deny_identity else None, return_value=self.employee), patch.object(ess, "require_action", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    ess.mobile_feature_identity("leave", "apply_leave")

    def test_restricted_employee_cannot_fall_back_when_portal_disabled(self):
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "portal_access", return_value=(False, {})), patch.object(ess, "restricted", return_value=True), patch.object(ess, "identity", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                ess.mobile_feature_identity("advances")

    def test_legacy_account_keeps_existing_checks(self):
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "portal_access", return_value=(False, {})), patch.object(ess, "restricted", return_value=False), patch.object(ess, "identity") as identity:
            self.assertIsNone(ess.mobile_feature_identity("leave"))
            identity.assert_not_called()

    def test_shared_leave_read_and_create_use_distinct_capabilities(self):
        with patch.object(ess, "mobile_feature_identity", return_value="EMP-SELF") as identity:
            self.assertEqual(mobile_leave._require_mobile_leave(), "EMP-SELF")
            identity.assert_called_with("leave", None)
            self.assertEqual(mobile_leave._require_mobile_leave(create=True), "EMP-SELF")
            identity.assert_called_with("leave", "apply_leave")

    def test_shared_expenses_and_advances_accept_ess_without_legacy_roles(self):
        from erpnext_mobile_app.api import mobile_permissions
        with patch.object(mobile_permissions, "get_mobile_permissions", return_value={}), patch.object(ess, "mobile_feature_identity", return_value="EMP-SELF") as identity, patch.object(mobile_expenses, "frappe", self.frappe), patch.object(mobile_employee_advance, "frappe", self.frappe):
            self.assertEqual(mobile_expenses._require_mobile_expenses()[0], "EMP-SELF")
            identity.assert_called_with("expenses", None)
            self.assertEqual(mobile_expenses._require_mobile_expenses(create=True)[0], "EMP-SELF")
            identity.assert_called_with("expenses", "claim_expenses")
            self.assertEqual(mobile_employee_advance._require_employee_advance_create()[0], "EMP-SELF")
            identity.assert_called_with("advances", "request_advance")

    def test_receipt_upload_checks_claim_ownership_before_reading_file(self):
        with patch.object(mobile_expenses, "_require_mobile_expenses", return_value=("EMP-SELF", {})), patch.object(mobile_expenses, "_doc_for_employee", side_effect=PermissionError) as ownership, patch.object(mobile_expenses, "frappe", self.frappe):
            with self.assertRaises(PermissionError):
                mobile_expenses.upload_my_expense_receipt("OTHER-CLAIM")
            ownership.assert_called_once_with("OTHER-CLAIM", "EMP-SELF")
            self.frappe.get_doc.assert_not_called()

    def test_receipt_upload_forces_private_attachment_to_own_claim(self):
        from io import BytesIO
        self.frappe.request.files = {"file": SimpleNamespace(filename="receipt.jpg", stream=BytesIO(b"receipt image"))}
        claim = SimpleNamespace(name="OWN-CLAIM", docstatus=0, approval_status="Draft")
        with patch.object(mobile_expenses, "_require_mobile_expenses", return_value=("EMP-SELF", {})), patch.object(mobile_expenses, "_doc_for_employee", return_value=claim), patch.object(mobile_expenses, "frappe", self.frappe):
            mobile_expenses.upload_my_expense_receipt("OWN-CLAIM", is_private=0, doctype="Other")
            payload = self.frappe.get_doc.call_args.args[0]
            self.assertEqual(payload["is_private"], 1)
            self.assertEqual(payload["attached_to_doctype"], "Expense Claim")
            self.assertEqual(payload["attached_to_name"], "OWN-CLAIM")

    def test_restricted_request_gate_allows_shared_forms_but_blocks_desk_writes(self):
        self.frappe.form_dict.get.return_value = None
        self.frappe.throw.side_effect = PermissionError
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "restricted", return_value=True):
            for method in ("erpnext_mobile_app.api.mobile_leave.apply_for_my_leave", "erpnext_mobile_app.api.mobile_expenses.save_my_expense_claim", "erpnext_mobile_app.api.mobile_expenses.upload_my_expense_receipt", "erpnext_mobile_app.api.mobile_employee_advance.create_my_employee_advance", "erpnext_mobile_app.api.flexible_attendance.get_my_flexible_attendance"):
                self.frappe.request.path = "/api/method/" + method
                ess.before_request()
            for path in ("/api/resource/Employee/OTHER", "/api/method/frappe.client.set_value", "/api/method/erpnext_mobile_app.api.mobile_expenses.decide_expense_claim"):
                self.frappe.request.path = path
                with self.assertRaises(PermissionError):
                    ess.before_request()

    def test_profile_reads_only_session_employee(self):
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "identity", return_value=self.employee):
            ess.profile()
            self.assertEqual(self.frappe.db.get_value.call_args.args[0:2], ("Employee", "EMP-SELF"))

    def test_notifications_are_filtered_to_current_user_and_limit_is_bounded(self):
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "identity") as identity:
            ess.notifications(1000)
            identity.assert_called_once()
            self.assertEqual(self.frappe.get_all.call_args.kwargs["filters"], {"for_user": "employee@example.invalid"})
            self.assertEqual(self.frappe.get_all.call_args.kwargs["limit_page_length"], 100)
            ess.notification_unread_count()
            self.frappe.db.count.assert_called_once_with("Notification Log", {"for_user": "employee@example.invalid", "read": 0})

    def test_cannot_mark_another_users_notification_read(self):
        self.frappe.db.get_value.return_value = "other@example.invalid"
        self.frappe.throw.side_effect = PermissionError
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "identity"):
            with self.assertRaises(PermissionError):
                ess.mark_notification_read("OTHER-NOTIFICATION")
            self.frappe.db.set_value.assert_not_called()

    def test_own_notification_can_be_marked_read(self):
        self.frappe.db.get_value.return_value = "employee@example.invalid"
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "identity"):
            self.assertEqual(ess.mark_notification_read("OWN-NOTIFICATION"), {"success": True})
            self.frappe.db.set_value.assert_called_once_with("Notification Log", "OWN-NOTIFICATION", "read", 1, update_modified=False)

    def test_permission_save_publishes_only_version_after_commit(self):
        from erpnext_mobile_app.mobile_app_management.doctype.mobile_app_permission import mobile_app_permission
        self.frappe.db.get_single_value.return_value = 7
        with patch.object(mobile_app_permission, "frappe", self.frappe):
            mobile_app_permission._bump_mobile_permission_version()
            self.frappe.db.set_single_value.assert_called_once_with("Mobile App Settings", "permission_version", 8)
            self.frappe.publish_realtime.assert_called_once_with("mobile_permissions_changed", {"permission_version": 8}, room="website", after_commit=True)

    def test_payment_entry_notification_handles_missing_accounts(self):
        import frappe
        doc = frappe._dict(references=[frappe._dict(reference_doctype="Expense Claim", reference_name="HR-EXP-2026-00001")])
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "notify_change") as notify:
            ess.payment_notification(doc, "on_submit")
            self.frappe.get_doc.assert_called_once_with("Expense Claim", "HR-EXP-2026-00001")
            notify.assert_called_once_with(self.frappe.get_doc.return_value)

    def test_journal_entry_notification_handles_missing_references(self):
        import frappe
        doc = frappe._dict(accounts=[frappe._dict(reference_type="Employee Advance", reference_name="HR-EAD-2026-00001")])
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "notify_change") as notify:
            ess.payment_notification(doc, "on_cancel")
            self.frappe.get_doc.assert_called_once_with("Employee Advance", "HR-EAD-2026-00001")
            notify.assert_called_once()

    def test_payment_notification_handles_empty_or_unrelated_tables(self):
        import frappe
        with patch.object(ess, "frappe", self.frappe), patch.object(ess, "notify_change") as notify:
            for doc in (frappe._dict(), frappe._dict(references=None, accounts=None), frappe._dict(references=[], accounts=[]), frappe._dict(references=[frappe._dict(reference_doctype="Sales Invoice", reference_name="INV-1")])):
                ess.payment_notification(doc)
            notify.assert_not_called()
