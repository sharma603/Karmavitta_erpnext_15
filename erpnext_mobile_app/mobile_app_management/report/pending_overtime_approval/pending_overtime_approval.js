// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.query_reports['Pending Overtime Approval'] = {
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

		if (column.fieldname === 'actions' && data && data.name && data.overtime_approval_status === 'Pending') {
			return `
				<div class="btn-group" role="group" style="display: inline-flex; gap: 4px;">
					<button type="button" class="btn btn-xs btn-primary btn-ot-approve"
						data-name="${frappe.utils.escape_html(data.name)}"
						data-hours="${data.overtime_hours || 0}"
						data-emp="${frappe.utils.escape_html(data.employee_name || data.employee)}"
						style="padding: 2px 8px; font-weight: 500;">
						${__('Approve')}
					</button>
					<button type="button" class="btn btn-xs btn-default text-danger btn-ot-reject"
						data-name="${frappe.utils.escape_html(data.name)}"
						data-emp="${frappe.utils.escape_html(data.employee_name || data.employee)}"
						style="padding: 2px 8px; font-weight: 500;">
						${__('Reject')}
					</button>
				</div>
			`;
		}

		return value;
	},

	onload: function(report) {
		// Bulk approve all filtered pending records
		report.page.add_inner_button(__('Approve All Filtered'), function() {
			const data = report.data || [];
			const pending = data.filter(d => d.name && d.overtime_approval_status === 'Pending');

			if (!pending.length) {
				frappe.msgprint(__('No pending overtime records to approve.'));
				return;
			}

			frappe.confirm(
				__('Are you sure you want to approve overtime for all {0} pending record(s)?', [pending.length]),
				function() {
					const names = pending.map(d => d.name);
					frappe.call({
						method: 'erpnext_mobile_app.working_policy.overtime.bulk_approve_overtime',
						args: {
							summary_names: names,
							remarks: 'Bulk approved from Pending Overtime Approval report'
						},
						freeze: true,
						freeze_message: __('Approving overtime...'),
						callback: function(r) {
							if (!r.exc) {
								frappe.show_alert({
									message: __('Successfully approved {0} overtime records', [r.message.approved_count]),
									indicator: 'green'
								});
								report.refresh();
							}
						}
					});
				}
			);
		});

		// Delegate row-level action clicks
		if (!report.$report_ot_events_bound) {
			report.$report_ot_events_bound = true;

			$(report.wrapper).on('click', '.btn-ot-approve', function(e) {
				e.preventDefault();
				e.stopPropagation();
				const name = $(this).attr('data-name');
				const def_hours = parseFloat($(this).attr('data-hours')) || 0;
				const emp = $(this).attr('data-emp');

				const d = new frappe.ui.Dialog({
					title: __('Approve Overtime - {0}', [emp]),
					fields: [
						{
							label: __('Approved Hours'),
							fieldname: 'approved_hours',
							fieldtype: 'Float',
							reqd: 1,
							default: def_hours
						},
						{
							label: __('Remarks'),
							fieldname: 'remarks',
							fieldtype: 'Small Text'
						}
					],
					primary_action_label: __('Approve'),
					primary_action: function(values) {
						d.hide();
						frappe.call({
							method: 'erpnext_mobile_app.working_policy.overtime.approve_overtime',
							args: {
								summary_name: name,
								approved_hours: values.approved_hours,
								remarks: values.remarks
							},
							freeze: true,
							freeze_message: __('Approving...'),
							callback: function(r) {
								if (!r.exc) {
									frappe.show_alert({
										message: __('Overtime approved for {0} ({1} hrs)', [emp, values.approved_hours]),
										indicator: 'green'
									});
									report.refresh();
								}
							}
						});
					}
				});
				d.show();
			});

			$(report.wrapper).on('click', '.btn-ot-reject', function(e) {
				e.preventDefault();
				e.stopPropagation();
				const name = $(this).attr('data-name');
				const emp = $(this).attr('data-emp');

				frappe.prompt(
					{
						label: __('Rejection Reason / Remarks'),
						fieldname: 'remarks',
						fieldtype: 'Small Text',
						reqd: 1
					},
					function(values) {
						frappe.call({
							method: 'erpnext_mobile_app.working_policy.overtime.reject_overtime',
							args: {
								summary_name: name,
								remarks: values.remarks
							},
							freeze: true,
							freeze_message: __('Rejecting...'),
							callback: function(r) {
								if (!r.exc) {
									frappe.show_alert({
										message: __('Overtime rejected for {0}', [emp]),
										indicator: 'red'
									});
									report.refresh();
								}
							}
						});
					},
					__('Reject Overtime - {0}', [emp]),
					__('Reject')
				);
			});
		}
	}
};
