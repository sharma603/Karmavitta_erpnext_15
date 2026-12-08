// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.query_reports['Monthly Employee Working Hours'] = {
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
			default: frappe.datetime.month_end()
		}
	],

	formatter: function(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		const hour_fields = [
			'total_gross',
			'total_break',
			'total_net',
			'total_normal',
			'total_overtime',
			'total_approved_overtime',
			'avg_daily_hours'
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

		return value;
	}
};
