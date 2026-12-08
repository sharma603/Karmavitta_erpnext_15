// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.listview_settings['Daily Attendance Summary'] = {
	add_fields: ['processing_status', 'overtime_approval_status', 'overtime_hours', 'approved_overtime_hours', 'net_working_hours'],
	get_indicator: function (doc) {
		if (doc.processing_status === 'Exception' || doc.processing_status === 'Flagged for Review') {
			return [__(doc.processing_status), 'red', 'processing_status,=,' + doc.processing_status];
		} else if (doc.processing_status === 'Incomplete') {
			return [__('Incomplete'), 'orange', 'processing_status,=,Incomplete'];
		} else if (doc.overtime_approval_status === 'Pending') {
			return [__('Overtime Pending'), 'purple', 'overtime_approval_status,=,Pending'];
		} else if (doc.overtime_approval_status === 'Approved') {
			return [__('OT Approved'), 'green', 'overtime_approval_status,=,Approved'];
		}
		return [__('Processed'), 'blue', 'processing_status,=,Processed'];
	},
	formatters: {
		net_working_hours: function (val) {
			const num = flt(val, 2);
			return `<span style="font-weight: 600; color: #1b2437;">${num.toFixed(2)} hrs</span>`;
		},
		overtime_hours: function (val) {
			const num = flt(val, 2);
			if (num > 0) {
				return `<span style="font-weight: 600; color: #d97706;">${num.toFixed(2)} hrs</span>`;
			}
			return `<span style="color: #98a2b3;">0.00</span>`;
		}
	},
	refresh: function (listview) {
		listview.$page.find('.list-liked-by-me, .like-action, .like-icon, .liked-by, .list-row-like').hide();
	},
	onload: function (listview) {
		// Hide love/heart like icon from list view header and rows
		frappe.dom.set_style(`
			.frappe-list[data-doctype="Daily Attendance Summary"] .list-liked-by-me,
			.frappe-list[data-doctype="Daily Attendance Summary"] .like-action,
			.frappe-list[data-doctype="Daily Attendance Summary"] .like-icon,
			.frappe-list[data-doctype="Daily Attendance Summary"] .liked-by,
			.frappe-list[data-doctype="Daily Attendance Summary"] .list-row-like {
				display: none !important;
			}
		`);

		listview.page.add_inner_button(__('Process Attendance'), function () {
			const d = new frappe.ui.Dialog({
				title: __('Process Attendance from Mobile Logs'),
				fields: [
					{
						fieldname: 'company',
						fieldtype: 'Link',
						options: 'Company',
						label: __('Company'),
						default: frappe.defaults.get_user_default('Company')
					},
					{
						fieldname: 'employee',
						fieldtype: 'Link',
						options: 'Employee',
						label: __('Employee (Optional)')
					},
					{
						fieldname: 'from_date',
						fieldtype: 'Date',
						label: __('From Date'),
						reqd: 1,
						default: frappe.datetime.get_today()
					},
					{
						fieldname: 'to_date',
						fieldtype: 'Date',
						label: __('To Date'),
						reqd: 1,
						default: frappe.datetime.get_today()
					}
				],
				primary_action_label: __('Process'),
				primary_action: function (values) {
					d.hide();
					frappe.call({
						method: 'erpnext_mobile_app.working_policy.engine.reprocess_attendance',
						args: {
							company: values.company,
							employee: values.employee,
							from_date: values.from_date,
							to_date: values.to_date
						},
						freeze: true,
						freeze_message: __('Processing attendance from logs...'),
						callback: function (r) {
							if (!r.exc) {
								frappe.show_alert({
									message: r.message ? r.message.message : __('Processed successfully'),
									indicator: 'green'
								});
								listview.refresh();
							}
						}
					});
				}
			});
			d.show();
		});
	}
};
