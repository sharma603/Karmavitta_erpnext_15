// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.ui.form.on('Attendance Correction Request', {
	refresh: function(frm) {
		if (frm.doc.status === 'Pending' && !frm.is_new()) {
			frm.add_custom_button(__('Approve'), function() {
				frappe.prompt(
					[
						{
							fieldname: 'reason',
							fieldtype: 'Small Text',
							label: __('Approval Note (Optional)')
						}
					],
					function(vals) {
						frappe.call({
							method: 'approve',
							doc: frm.doc,
							args: { reason: vals.reason },
							freeze: true,
							freeze_message: __('Approving correction and recalculating hours...'),
							callback: function(r) {
								frm.reload_doc();
								frappe.show_alert({
									message: __('Attendance correction approved & working hours recalculated'),
									indicator: 'green'
								});
							}
						});
					},
					__('Approve Attendance Correction'),
					__('Approve')
				);
			}).addClass('btn-primary');

			frm.add_custom_button(__('Reject'), function() {
				frappe.prompt(
					[
						{
							fieldname: 'reason',
							fieldtype: 'Small Text',
							label: __('Reason for Rejection'),
							reqd: 1
						}
					],
					function(vals) {
						frappe.call({
							method: 'reject',
							doc: frm.doc,
							args: { reason: vals.reason },
							freeze: true,
							callback: function(r) {
								frm.reload_doc();
								frappe.show_alert({
									message: __('Attendance correction rejected'),
									indicator: 'orange'
								});
							}
						});
					},
					__('Reject Attendance Correction'),
					__('Reject')
				);
			}).addClass('btn-danger');
		} else if (frm.doc.status === 'Approved' && !frm.is_new()) {
			frm.add_custom_button(__('Re-apply to Hours'), function() {
				frappe.call({
					method: 'apply_correction',
					doc: frm.doc,
					freeze: true,
					freeze_message: __('Recalculating attendance session and working hours...'),
					callback: function(r) {
						frm.reload_doc();
						frappe.show_alert({
							message: __('Working hours and attendance recalculated successfully'),
							indicator: 'green'
						});
					}
				});
			});
		}
	}
});
