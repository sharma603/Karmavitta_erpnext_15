# Employee self-service delivery

Implemented in the existing `erpnext_mobile_app` custom app. Core Frappe, ERPNext and HRMS source files were not edited. Existing unrelated work, including the app rename and face-feature removal, was preserved.

## Site inspection — 12 October 2026

The local site `erp.localhost` has Frappe 16.29.0, ERPNext 16.30.0 and HRMS 16.10.0 installed, plus `company_theme` and `erpnext_mobile_app`. System time zone is Asia/Qatar. The workspace also contains the existing React Native client in `Attendance`; this delivery adds a separate responsive website portal and does not build or release a new native client.

There is one existing employee. No active Workflow was present. Company Synergy has QAR currency and a cost center, but no default Employee Advance account. No default outgoing email account is configured. These configuration gaps were left for the responsible administrators; test configuration was rolled back.

## Delivered behavior

- `/employee-self-service`: Home, Attendance, Requests and Profile, with fixed bottom navigation, employee identity/photo, attendance state, leave balances, pending counts, request forms and histories.
- Standard Employee remains the admin employee-management form: name, ID, photo, contact details, company, department, designation, reporting manager, joining date and login link. Access is now controlled centrally in Mobile App Management → Mobile App Permission; legacy Employee access flags are hidden and ignored.
- Dedicated `Mobile Employee Self Service` role has no Desk access. It is deliberately distinct from ERPNext's existing `Employee Self Service` role. A supported Frappe 16 Employee mixin prevents core user synchronization from adding the Desk-enabled Employee role to dedicated portal users.
- Every portal action derives one active Employee from the session. Ambiguous identity, inactive employees and disabled access fail closed. Feature checks apply to reads, writes and private-file access.
- Portal users cannot call generic REST/resource, report or legacy command APIs. Standard document permission hooks also constrain employee and attachment reads. Manager query/document scopes cover their own employees and assigned requests; existing HR/Finance company/User Permission controls remain applicable.
- Employee Checkin inserts use server/site time, per-employee database locking, explicit IN/OUT actions and retry suppression. The standard HRMS controller assigns shifts, including overnight shifts. No immediate Attendance submission is performed by the new portal; recorded check-ins and processed Attendance are displayed separately.
- Location permission is requested only when Mobile App Configuration requires GPS. HRMS `allow_geolocation_tracking` and shift location requirements must agree with that setting. Existing geofence validation is reused, including its strict/soft policy.
- ESS Attendance Correction routes missed IN, OUT or both to the reporting manager. The assigned independent manager records a decision/comment in Desk. Approved corrections create standard check-ins, with duplicate-time checks and an audit trail. Previously processed Attendance is not silently rewritten; HR must handle cancellation/reprocessing when necessary.
- Leave applications use standard HRMS validation, allocations, overlap checks, half days, approvers and leave-ledger processing. Available allocated and unpaid types are shown.
- Expense claims support multiple items in company currency, an assigned Expense Approver, and private PDF/image receipts. Requested, sanctioned and reimbursed amounts are shown separately. Foreign-currency employee expense entry is explicitly blocked and must be handled by Finance in standard Desk until a conversion policy is selected.
- Business advances use standard Employee Advance, company currency/default account, a required date, and the configured Expense Approver. Assigned approvers have Approve/Reject buttons with required comments. Existing active workflows are respected by the review action. Approval/submission does not create payment. Paid, claimed, returned and outstanding amounts come from HRMS.
- Salary recovery is disabled in employee advance APIs. Existing mobile attendance APIs were hardened against another employee ID, missing feature checks, rapid retry flips and midnight sequencing; they now leave attendance processing to HRMS shifts. Existing expense approval APIs reject self-approval.
- Employee status changes create Notification Log entries; email is queued only when a default outgoing account exists. Standard HRMS notifications and ToDo assignments notify approvers. Payment Entry and Journal Entry submission/cancellation also generate employee updates. The portal displays current approval/payment states and reviewer comments. Email delivery itself has not been verified.

## Required configuration and business choices

1. Create dedicated Website User accounts with **only Mobile Employee Self Service** as their application role. Do not add Employee, HR, Finance or other Desk roles. Link each through Employee.user_id. Saving incompatible role combinations is rejected.
2. In Mobile App Permission, select the employee login and enable Mobile App Access. Expand **Mobile Employee Self Service**. Enable its group checkbox and **Enable Self Service**, then choose **Allow Attendance**, **Allow Leave**, **Allow Expense Claims** and **Allow Business Advances**. Its **Apply Leave**, **Expense Claim** and **Request Advance** quick actions independently control request creation and portal shortcuts. Save. Other Attendance/Leave/HR/Advance groups do not need to be enabled for this portal. Profiles saved before this group existed retain their previous mappings until edited; new saves explicitly use the Self Service group. No separate Employee flags are needed.
3. Configure Employee/Department Leave Approver and Expense Approver, and Employee.reports_to with an enabled user. Self-approval is rejected. The Expense Approver is also the business-advance approver in this delivery; select a different routing policy before changing that behavior.
4. Assign HRMS 16 Holiday List Assignments and Leave Allocations. Configure shift assignments/default shifts, auto-attendance settings, processing windows and Last Sync of Checkin. Ensure scheduler/workers operate. Qatar/site time is used consistently; this portal does not implement independently timed companies within one site. A multi-time-zone company requirement needs a shift/time-storage policy before implementation.
5. Finance configures a valid company default employee-advance Receivable account, expense-category accounts, cost center and payable account before approving claims. Finance pays/settles through normal ERPNext accounting documents; employees cannot change these fields.
6. Use standard Workflow configuration for multi-step leave/expense/advance approvals, roles, transitions, conditions and workflow notification settings. No global workflows were enabled automatically because that would change existing approval behavior. Without an active workflow, the standard HRMS leave/expense approval process and the assigned advance review action apply.
7. Configure outgoing email if email notifications are required, and verify recipients/delivery. Use private Employee photos when their visibility must be restricted. Keep private files behind Frappe authorization; never expose the site's private directory through the web server.
8. Serve the portal over HTTPS for browser location capture. Its responsive layout does not enforce native-app-only access. Strict native-only access requires a separately designed gateway/device enrollment and app/device attestation policy, with session/token enforcement on the server. User-Agent or screen-size filtering is insufficient.
9. Salary advances remain a separate business decision. Installed HRMS includes Additional Salary and a business-advance return helper that prepares an Additional Salary document. A salary-advance policy would require explicit HR/Finance authorization, a dedicated receivable/payment process, deduction Salary Component, recovery schedule, applicable payroll dates and review permissions. Do not activate automatic deductions from these expense advances.

## Verification

The saved rollback-only integration suite ran successfully with two temporary Website User employees, a separate assigned manager/approver and a separate System/HR/Accounts Manager account. **71 checks passed**, covering identity, Desk exclusion, cross-employee records/receipts, independent feature and access disabling, duplicate check-in suppression, invalid checkout, overnight shift resolution, standard leave/expense/advance creation and routing, overlapping leave rejection, correction approval, advance review comments/rejection, self-approval rejection, separate approval/payment amounts, generic and legacy API bypass attempts, scoped lists, standard accounting permission smoke checks, Frappe website rendering with an actual CSRF token, Website User matrix/summary support, central action disabling and legacy-flag bypass prevention.

Six pre-existing flexible-attendance calculation tests passed. Python compilation and JavaScript syntax checks passed. The live unauthenticated portal returns a login redirect. After verification, the site still had one employee and zero temporary test users; all fixture accounting configuration and documents were rolled back and the test receipt removed.

This is server integration and template-rendering verification. Physical phone/browser interaction, geolocation hardware, concurrent HTTP stress testing, actual email delivery, multi-step Workflow transitions, payroll recovery and complete ERPNext regression coverage were not performed. Obtain a phone-based acceptance pass after configuring real portal accounts; The Android client now has a native Employee Self Service screen and a standalone debug APK; physical phone acceptance remains required. No iOS build was produced.

Run from the bench directory on a staging copy with ordinary Expense/Receivable/Payable accounts available:

```bash
./env/bin/python apps/erpnext_mobile_app/tests/verify_ess.py erp.localhost
./env/bin/python -m unittest erpnext_mobile_app.api.test_flexible_attendance
```

The integration script changes test company settings only inside its rollback transaction. Do not add commits to it. It reads the site name from its argument and uses generated temporary account names.

## Deployment

Custom fields, the correction DocType, role permissions and the updated central permission form have been installed locally. Public assets are served by the existing custom-app asset symlink. The current development server loads the portal; no production deployment/restart was performed.

For another environment, deploy this custom-app source with the matching installed HRMS version, back up first, and run the normal bench migration/build sequence in a maintenance window:

```bash
bench --site YOUR-SITE backup --with-files
bench --site YOUR-SITE migrate
bench build --app erpnext_mobile_app
bench --site YOUR-SITE clear-cache
bench restart
```

Existing app migration hooks also perform their pre-existing mobile setup. Review those hooks before production migration. Enable a small set of dedicated portal accounts only after configuration and staging verification. Existing native-client users keep their accounts, but legacy mobile check-ins now depend on HRMS auto-attendance processing rather than immediate Attendance upserts; configure shifts/scheduler before switching that behavior in production.

## Rollback

A full pre-change local backup exists under `sites/erp.localhost/private/backups/` with prefix **20261012_102515-erp_localhost**: database SQL gzip, public files tar, private files tar and site configuration JSON. Preserve those files securely; the site configuration contains credentials.

For an additive rollback, first disable the dedicated portal User accounts and their Mobile App Permission access, then revert only this delivery's source changes from a captured deployment version. Remove the custom role's grants before restoring a version without its permission hooks; do not leave enabled users with unguarded read permissions. Keep custom metadata/request records for audit rather than dropping columns/tables. Rebuild, clear cache and restart. Do not uninstall the existing custom app, which contains unrelated mobile functionality.

A full backup restore is appropriate only during a maintenance window when discarding all transactions since the backup is acceptable. Restore the database and both file archives using standard bench restore procedures, then restore the corresponding custom-app source/dependencies and clear caches. Do not perform a full restore over newer live transactions without an explicit recovery decision.

## Android employee self-service

The Android app reads the same Mobile App Permission switches. Dedicated Website User employee logins now accept Frappe's successful `No App` response and obtain the session CSRF token. Enabled employee self-service becomes the employee landing screen. It includes check-in/out with required GPS, attendance history/corrections, leave balances and full/half-day applications, multi-item expense claims, private PDF/image receipt attachments from My Requests, advance requests, approval/payment history, comments and a read-only employee profile. Disabled switches hide features and server checks reject their APIs. Other module groups are not required.

Install the newly built standalone debug APK, then sign out and sign in with the enabled user linked to one active Employee. Configure approvers, leave and accounting settings described above before submitting real requests. The APK includes its JavaScript bundle and does not require Metro. Native route checks have three passing Jest tests; TypeScript compilation passes. Android receipt selection and GPS still need verification on a physical phone.

The Android employee dashboard follows the supplied employee-portal reference: greeting and initials avatar, today's attendance with state-dependent check-in/out buttons, three permission-controlled action tiles, leave-balance summary, recent request badges and fixed Home/Requests/Profile navigation. Tap the attendance card for history/corrections; View all opens the request history. The profile includes Sign Out. Displayed values come from the authenticated employee APIs.

Android self-service attendance now uses Attendance Session with audited request IDs for check-in/out, unpaid break start and resume. Clock-in/out require phone location; break start/resume use server time. All four actions are gated by Allow Attendance, with clock actions additionally checked against their self-service capability. Repeated request IDs are idempotent, and checkout during a break closes the break. Sessions completed within one second remain visible. The older ESS checkin endpoint remains available for the browser portal and creates standard Employee Checkin; the Android flexible session ledger is separate from that HRMS ledger. The integration suite verifies the native session lifecycle and disabling access with rollback-only fixtures.

### Mobile leave workflow approvals

Mobile leave submission now runs the configured employee `Submit for Approval`
transition after creation. Both standard Employee and Mobile Employee Self Service
roles can submit through the Synergy workflow, without granting portal users Desk
roles. The approval inbox lists requests with actions available to the current
user and applies those exact workflow actions rather than setting `status`
directly. HR sees a request after the reporting manager approves it. Final HR
approval submits the Leave Application through HRMS.

Rejection and return for correction require a review reason. Employees can view
that reason, edit their explanation and resubmit returned requests or old Draft
requests from My Requests. The current workflow state is shown in mobile history.
The no-workflow path still requires the assigned independent approver and submit
permission, and submits the approved/rejected request through HRMS.

Rollback-only integration verification:

```sh
./env/bin/python apps/erpnext_mobile_app/tests/verify_leave_workflow.py
```

This test temporarily configures the Synergy workflow and creates temporary
employees and leave requests, then rolls back its database changes.
