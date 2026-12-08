# ERPNext Mobile App

ERPNext Mobile App manages HR, employee access, multiple roles, and role-based
mobile screens, reports, widgets, and quick actions. Access is constrained by
the user's ERPNext permissions.

## Features

- Mobile App Management: role, user, and company permission profiles.
- Employee Details: employee HR profiles.
- Flexible Attendance: sessions, breaks, actions, and correction requests.
- Mobile Attendance: shared GPS/geofence settings, locations, and attendance logs.
- Mobile APIs: employee check-ins, leave, expenses, employee advances, dashboards,
  and permission configuration.

Face recognition, biometric registration, face templates, and the separate face
service have been removed. Existing employee and flexible attendance pages remain.

## Installation

Requires Frappe, ERPNext, and HRMS version 15 or 16.

```bash
bench --site YOUR-SITE install-app erpnext_mobile_app
bench --site YOUR-SITE migrate
bench build --app erpnext_mobile_app
```

In Desk, open **Mobile App Management** or **Mobile Attendance**.

## Employee self-service portal

The custom app includes `/employee-self-service` for dedicated Website User
accounts with the **Mobile Employee Self Service** role. Configure access and enabled screens in **Mobile App Permission** under
**Mobile App Management**. Separate Employee access flags are not required. See
[configuration, verification, deployment and rollback](docs/EMPLOYEE_SELF_SERVICE.md).
