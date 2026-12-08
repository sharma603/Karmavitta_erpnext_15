// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.query_reports['Employee Overtime Report'] = {
	filters: [
		{
			fieldname: 'company',
			label: __('Company'),
			fieldtype: 'Link',
			options: 'Company',
			default: frappe.defaults.get_user_default('Company')
		},
		{
			fieldname: 'employee',
			label: __('Employee'),
			fieldtype: 'Link',
			options: 'Employee'
		},
		{
			fieldname: 'from_date',
			label: __('From Date'),
			fieldtype: 'Date'
		},
		{
			fieldname: 'to_date',
			label: __('To Date'),
			fieldtype: 'Date'
		},
		{
			fieldname: 'approval_status',
			label: __('Approval Status'),
			fieldtype: 'Select',
			options: '\nPending\nApproved\nRejected'
		}
	],

	formatter: function(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);

		if (column.fieldname === 'overtime_approval_status') {
			if (data.overtime_approval_status === 'Pending') {
				return `<span class="indicator-pill orange" style="font-weight: 600;">Pending</span>`;
			} else if (data.overtime_approval_status === 'Approved') {
				return `<span class="indicator-pill green" style="font-weight: 600;">Approved</span>`;
			} else if (data.overtime_approval_status === 'Rejected') {
				return `<span class="indicator-pill red" style="font-weight: 600;">Rejected</span>`;
			}
		}

		return value;
	}
};
