// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.ui.form.on('Daily Attendance Summary', {
	refresh: function(frm) {
		// Hide like / heart action in form sidebar
		if (frm.sidebar && frm.sidebar.wrapper) {
			frm.sidebar.wrapper.find('.liked-by, .like-action, .like-icon').hide();
		}

		// Button to Reprocess
		frm.add_custom_button(__('Reprocess'), function() {
			frappe.call({
				method: 'reprocess',
				doc: frm.doc,
				freeze: true,
				freeze_message: __('Recalculating attendance from logs...'),
				callback: function(r) {
					frm.reload_doc();
					frappe.show_alert({message: __('Summary reprocessed successfully'), indicator: 'green'});
				}
			});
		}, __('Actions'));

		// Overtime Approval buttons
		if (frm.doc.overtime_hours > 0) {
			if (frm.doc.overtime_approval_status !== 'Approved') {
				frm.add_custom_button(__('Approve Overtime'), function() {
					let d = new frappe.ui.Dialog({
						title: __('Approve Overtime'),
						fields: [
							{
								fieldname: 'hours',
								fieldtype: 'Float',
								label: __('Approved Hours'),
								default: frm.doc.overtime_hours,
								reqd: 1
							},
							{
								fieldname: 'remarks',
								fieldtype: 'Small Text',
								label: __('Remarks')
							}
						],
						primary_action_label: __('Approve'),
						primary_action: function(vals) {
							d.hide();
							frappe.call({
								method: 'approve_overtime',
								doc: frm.doc,
								args: {
									approved_hours: vals.hours,
									remarks: vals.remarks
								},
								freeze: true,
								callback: function() {
									frm.reload_doc();
								}
							});
						}
					});
					d.show();
				}, __('Overtime'));
			}

			if (frm.doc.overtime_approval_status !== 'Rejected') {
				frm.add_custom_button(__('Reject Overtime'), function() {
					frappe.prompt(
						[
							{
								fieldname: 'remarks',
								fieldtype: 'Small Text',
								label: __('Reason for Rejection'),
								reqd: 1
							}
						],
						function(vals) {
							frappe.call({
								method: 'reject_overtime',
								doc: frm.doc,
								args: {
									remarks: vals.remarks
								},
								freeze: true,
								callback: function() {
									frm.reload_doc();
								}
							});
						},
						__('Reject Overtime'),
						__('Reject')
					);
				}, __('Overtime'));
			}
		}
	}
});
