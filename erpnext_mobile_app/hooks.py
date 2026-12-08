app_name = "erpnext_mobile_app"
app_title = "ERPNext Mobile App"
app_publisher = "Synergy"
app_description = "ERPNext Mobile App for HR and employee management, attendance, and mobile app access control across multiple roles with role-based permissions."
app_email = "Bijay.sharma@synergy.com"
app_license = "mit"
app_version = "0.1.0"

# Apps
# ------------------

required_apps = ["erpnext", "hrms"]

after_install = "erpnext_mobile_app.install.after_install"
after_migrate = "erpnext_mobile_app.install.after_migrate"

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": "erpnext_mobile_app",
		"logo": "/assets/erpnext_mobile_app/icons/desktop_icons/mobile_app_management.svg",
		"title": "Mobile App",
		"route": "/desk",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = "/assets/erpnext_mobile_app/css/employee_details.css?v=20261110removelove"
# app_include_js = "/assets/erpnext_mobile_app/js/erpnext_mobile_app.js"

# include js, css files in header of web template
# web_include_css = "/assets/erpnext_mobile_app/css/erpnext_mobile_app.css"
# web_include_js = "/assets/erpnext_mobile_app/js/erpnext_mobile_app.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "erpnext_mobile_app/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}
doctype_js = {
	"Leave Application": "public/js/leave_application_approval.js",
	"Mobile App Permission": "public/js/mobile_app_permission.js",
	"Expense Claim": "public/js/expense_claim_mobile_approval.js",
}
doctype_list_js = {"Expense Claim": "public/js/expense_claim_list.js"}
permission_query_conditions = {
	"Attendance Session": "erpnext_mobile_app.api.flexible_attendance.session_query_condition",
	"Flexible Attendance Action": "erpnext_mobile_app.api.flexible_attendance.session_query_condition",
	"Attendance Correction Request": "erpnext_mobile_app.api.flexible_attendance.correction_query_condition",
}
has_permission = {
	"Attendance Session": "erpnext_mobile_app.api.flexible_attendance.session_has_permission",
	"Flexible Attendance Action": "erpnext_mobile_app.api.flexible_attendance.session_has_permission",
	"Attendance Correction Request": "erpnext_mobile_app.api.flexible_attendance.correction_has_permission",
}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "erpnext_mobile_app/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "erpnext_mobile_app.utils.jinja_methods",
# 	"filters": "erpnext_mobile_app.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "erpnext_mobile_app.install.before_install"
# after_install = "erpnext_mobile_app.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "erpnext_mobile_app.uninstall.before_uninstall"
# after_uninstall = "erpnext_mobile_app.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "erpnext_mobile_app.utils.before_app_install"
# after_app_install = "erpnext_mobile_app.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "erpnext_mobile_app.utils.before_app_uninstall"
# after_app_uninstall = "erpnext_mobile_app.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "erpnext_mobile_app.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Mobile Attendance Log": {
		"after_insert": "erpnext_mobile_app.working_policy.engine.process_daily_attendance_for_log",
	}
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"hourly": [
		"erpnext_mobile_app.working_policy.engine.process_pending_daily_attendance",
	],
}

# Testing
# -------

# before_tests = "erpnext_mobile_app.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "erpnext_mobile_app.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "erpnext_mobile_app.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["erpnext_mobile_app.utils.before_request"]
# after_request = ["erpnext_mobile_app.utils.after_request"]

# Job Events
# ----------
# before_job = ["erpnext_mobile_app.utils.before_job"]
# after_job = ["erpnext_mobile_app.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"erpnext_mobile_app.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

# Keep installed mobile clients working after the app package rename.
override_whitelisted_methods = {
    "karmavitta.api.flexible_attendance.get_my_flexible_attendance": "erpnext_mobile_app.api.flexible_attendance.get_my_flexible_attendance",
    "karmavitta.api.flexible_attendance.act_on_my_attendance": "erpnext_mobile_app.api.flexible_attendance.act_on_my_attendance",
    "karmavitta.api.flexible_attendance.request_attendance_correction": "erpnext_mobile_app.api.flexible_attendance.request_attendance_correction",
    "karmavitta.api.flexible_attendance.get_attendance_management": "erpnext_mobile_app.api.flexible_attendance.get_attendance_management",
    "karmavitta.api.flexible_attendance.get_attendance_management_summary": "erpnext_mobile_app.api.flexible_attendance.get_attendance_management_summary",
    "karmavitta.api.flexible_attendance.get_desk_flexible_attendance": "erpnext_mobile_app.api.flexible_attendance.get_desk_flexible_attendance",
    "karmavitta.api.flexible_attendance.get_attendance_corrections": "erpnext_mobile_app.api.flexible_attendance.get_attendance_corrections",
    "karmavitta.api.flexible_attendance.review_attendance_correction": "erpnext_mobile_app.api.flexible_attendance.review_attendance_correction",
    "karmavitta.api.mobile_leave.get_my_leave_data": "erpnext_mobile_app.api.mobile_leave.get_my_leave_data",
    "karmavitta.api.mobile_leave.apply_for_my_leave": "erpnext_mobile_app.api.mobile_leave.apply_for_my_leave",
    "karmavitta.api.mobile_expenses.get_my_expense_claim_data": "erpnext_mobile_app.api.mobile_expenses.get_my_expense_claim_data",
    "karmavitta.api.mobile_expenses.get_my_expense_claim_setup": "erpnext_mobile_app.api.mobile_expenses.get_my_expense_claim_setup",
    "karmavitta.api.mobile_expenses.get_my_expense_claim_details": "erpnext_mobile_app.api.mobile_expenses.get_my_expense_claim_details",
    "karmavitta.api.mobile_expenses.get_expense_claim_approval_details": "erpnext_mobile_app.api.mobile_expenses.get_expense_claim_approval_details",
    "karmavitta.api.mobile_expenses.decide_expense_claim_approval": "erpnext_mobile_app.api.mobile_expenses.decide_expense_claim_approval",
    "karmavitta.api.mobile_expenses.save_my_expense_claim": "erpnext_mobile_app.api.mobile_expenses.save_my_expense_claim",
    "karmavitta.api.mobile_expenses.get_pending_expense_approvals": "erpnext_mobile_app.api.mobile_expenses.get_pending_expense_approvals",
    "karmavitta.api.mobile_permissions.get_mobile_permission_catalog": "erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_catalog",
    "karmavitta.api.mobile_permissions.get_mobile_permission_matrix": "erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_matrix",
    "karmavitta.api.mobile_permissions.get_mobile_user_summary": "erpnext_mobile_app.api.mobile_permissions.get_mobile_user_summary",
    "karmavitta.api.mobile_permissions.get_mobile_permission_profiles": "erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_profiles",
    "karmavitta.api.mobile_permissions.delete_mobile_permission_profile": "erpnext_mobile_app.api.mobile_permissions.delete_mobile_permission_profile",
    "karmavitta.api.mobile_permissions.get_mobile_permission_version": "erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_version",
    "karmavitta.api.mobile_permissions.get_mobile_permissions": "erpnext_mobile_app.api.mobile_permissions.get_mobile_permissions",
    "karmavitta.api.mobile_permissions.get_mobile_screen_permissions": "erpnext_mobile_app.api.mobile_permissions.get_mobile_screen_permissions",
    "karmavitta.api.mobile_employee_advance.get_my_employee_advance_setup": "erpnext_mobile_app.api.mobile_employee_advance.get_my_employee_advance_setup",
    "karmavitta.api.mobile_employee_advance.get_my_employee_advance_requests": "erpnext_mobile_app.api.mobile_employee_advance.get_my_employee_advance_requests",
    "karmavitta.api.mobile_employee_advance.create_my_employee_advance": "erpnext_mobile_app.api.mobile_employee_advance.create_my_employee_advance",
    "karmavitta.api.mobile.get_config": "erpnext_mobile_app.api.mobile.get_config",
    "karmavitta.api.mobile.get_my_checkin_status": "erpnext_mobile_app.api.mobile.get_my_checkin_status",
    "karmavitta.api.mobile.mark_my_checkin": "erpnext_mobile_app.api.mobile.mark_my_checkin",
    "karmavitta.api.mobile.get_today_logs": "erpnext_mobile_app.api.mobile.get_today_logs",
    "karmavitta.api.mobile.get_today_attendance_summary": "erpnext_mobile_app.api.mobile.get_today_attendance_summary",
    "karmavitta.api.mobile.get_my_attendance_dashboard": "erpnext_mobile_app.api.mobile.get_my_attendance_dashboard",
    "karmavitta.api.mobile.get_my_profile": "erpnext_mobile_app.api.mobile.get_my_profile"
}

# Opt-in Website User self-service, isolated from existing mobile profiles.
get_website_user_home_page = "erpnext_mobile_app.ess.get_website_user_home_page"
before_request = ["erpnext_mobile_app.ess.before_request"]
for _doctype in ("Employee Checkin", "Attendance", "Leave Application", "Expense Claim", "Employee Advance", "ESS Attendance Correction"):
    has_permission[_doctype] = "erpnext_mobile_app.ess.record_permission"
    permission_query_conditions[_doctype] = "erpnext_mobile_app.ess.query_condition"
has_permission["Employee"] = "erpnext_mobile_app.ess.employee_permission"
permission_query_conditions["Employee"] = "erpnext_mobile_app.ess.employee_query"
has_permission["File"] = "erpnext_mobile_app.ess.file_permission"
doc_events = {
    "User": {"validate": "erpnext_mobile_app.ess.guard_user"},
    "Employee Checkin": {"validate": "erpnext_mobile_app.ess.guard_write"},
    "Attendance": {"validate": "erpnext_mobile_app.ess.guard_write"},
    "Leave Application": {"validate": "erpnext_mobile_app.ess.guard_write", "on_update": "erpnext_mobile_app.ess.notify_change"},
    "Expense Claim": {"validate": "erpnext_mobile_app.ess.guard_write", "on_update": "erpnext_mobile_app.ess.notify_change"},
    "Employee Advance": {"validate": "erpnext_mobile_app.ess.guard_write", "before_submit": "erpnext_mobile_app.ess.advance_submission", "on_update": "erpnext_mobile_app.ess.notify_change"},
    "ESS Attendance Correction": {"validate": "erpnext_mobile_app.ess.correction_validate", "on_update": "erpnext_mobile_app.ess.notify_change"},
}
extend_doctype_class = {"Employee": ["erpnext_mobile_app.ess.SelfServiceEmployeeMixin"]}
has_permission["ESS Attendance Correction"] = "erpnext_mobile_app.ess.correction_permission"
permission_query_conditions["ESS Attendance Correction"] = "erpnext_mobile_app.ess.correction_query"
doc_events["Payment Entry"] = {"on_submit": "erpnext_mobile_app.ess.payment_notification", "on_cancel": "erpnext_mobile_app.ess.payment_notification"}

for _doctype, _method in {"Employee Checkin": "checkin_query", "Attendance": "attendance_query", "Leave Application": "leave_query", "Expense Claim": "expense_query", "Employee Advance": "advance_query"}.items():
    permission_query_conditions[_doctype] = "erpnext_mobile_app.ess." + _method

doctype_js["Employee Advance"] = "public/js/ess_advance.js"

doc_events["Journal Entry"] = {"on_submit": "erpnext_mobile_app.ess.payment_notification", "on_cancel": "erpnext_mobile_app.ess.payment_notification"}
