// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.query_reports['Attendance Exception Report'] = {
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
			fieldname: 'processing_status',
			label: __('Status'),
			fieldtype: 'Select',
			options: '\nIncomplete\nException\nFlagged for Review'
		}
	],

	formatter: function(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);

		if (column.fieldname === 'processing_status') {
			if (data.processing_status === 'Incomplete') {
				return `<span class="indicator-pill orange" style="font-weight: 600;">Incomplete</span>`;
			} else if (data.processing_status === 'Exception' || data.processing_status === 'Flagged for Review') {
				return `<span class="indicator-pill red" style="font-weight: 600;">${data.processing_status}</span>`;
			}
		}

		return value;
	}
};
