"""Read-only, employee-scoped salary slips for the mobile app."""
import frappe
from frappe.utils import cint
from erpnext_mobile_app.mobile_attendance.utils import get_employee_for_user


def _employee():
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)
    from erpnext_mobile_app.ess import mobile_feature_identity
    employee = mobile_feature_identity("payroll")
    if employee:
        return employee
    from erpnext_mobile_app.api.mobile_permissions import get_mobile_permissions
    permissions = get_mobile_permissions()
    if not permissions.get("mobile_access") or not (
        permissions.get("screens", {}).get("payslips") or
        permissions.get("quick_actions", {}).get("view_payslips")
    ) or not frappe.has_permission("Salary Slip", "read", user=user):
        frappe.throw("Salary slips are disabled in Mobile App Permission", frappe.PermissionError)
    employee = get_employee_for_user(user)
    if not employee:
        frappe.throw("No active employee is linked to this account", frappe.PermissionError)
    return employee


@frappe.whitelist()
def get_my_salary_slips(limit=50):
    employee = _employee()
    return frappe.get_all("Salary Slip", filters={"employee": employee, "docstatus": 1},
        fields=["name", "employee", "employee_name", "start_date", "end_date", "currency", "gross_pay", "total_deduction", "net_pay", "status"],
        order_by="end_date desc, name desc", limit_page_length=max(1, min(cint(limit), 100)))


@frappe.whitelist()
def get_my_salary_slip(name):
    employee = _employee()
    # Check ownership before loading any salary document or its child rows.
    if not frappe.db.exists("Salary Slip", {"name": name, "employee": employee, "docstatus": 1}):
        frappe.throw("Salary slip is unavailable", frappe.PermissionError)
    doc = frappe.get_doc("Salary Slip", name)
    fields = ("name", "employee", "employee_name", "company", "start_date", "end_date", "posting_date", "currency", "gross_pay", "total_deduction", "net_pay", "rounded_total", "total_working_days", "payment_days", "leave_without_pay", "status")
    result = {key: doc.get(key) for key in fields}
    for table in ("earnings", "deductions"):
        result[table] = [{"salary_component": row.salary_component, "amount": row.amount} for row in doc.get(table, [])]
    return result
