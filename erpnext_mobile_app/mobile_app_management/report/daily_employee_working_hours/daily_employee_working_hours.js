// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.query_reports['Daily Employee Working Hours'] = {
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
			fieldtype: 'Date',
			default: frappe.datetime.month_start()
		},
		{
			fieldname: 'to_date',
			label: __('To Date'),
			fieldtype: 'Date',
			default: frappe.datetime.get_today()
		},
		{
			fieldname: 'working_policy',
			label: __('Working Policy'),
			fieldtype: 'Link',
			options: 'Working Policy'
		},
		{
			fieldname: 'processing_status',
			label: __('Processing Status'),
			fieldtype: 'Select',
			options: '\nProcessed\nIncomplete\nException\nFlagged for Review'
		}
	],

	formatter: function(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);

		const hour_fields = [
			'gross_working_hours',
			'total_break_hours',
			'net_working_hours',
			'normal_working_hours',
			'overtime_hours',
			'approved_overtime_hours'
		];

		if (hour_fields.includes(column.fieldname) && data && data[column.fieldname] !== undefined && data[column.fieldname] !== null) {
			const dec = parseFloat(data[column.fieldname]) || 0;
			const total_m = Math.round(dec * 60);
			const h = Math.floor(total_m / 60);
			const m = total_m % 60;
			let time_str = "";
			if (h > 0 && m > 0) {
				time_str = `${h} hrs ${m} min`;
			} else if (h > 0) {
				time_str = `${h} hrs`;
			} else {
				time_str = `${m} min`;
			}
			return `<span style="font-weight: 500;">${time_str}</span>`;
		}

		if (column.fieldname === 'processing_status') {
			if (data.processing_status === 'Processed') {
				return `<span class="indicator-pill green" style="font-weight: 600;">Processed</span>`;
			} else if (data.processing_status === 'Incomplete') {
				return `<span class="indicator-pill orange" style="font-weight: 600;">Incomplete</span>`;
			} else if (data.processing_status === 'Exception' || data.processing_status === 'Flagged for Review') {
				return `<span class="indicator-pill red" style="font-weight: 600;">${data.processing_status}</span>`;
			}
		}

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
