// Copyright (c) 2026, Synergy and contributors
// For license information, please see license.txt

frappe.ui.form.on('Working Policy', {
	refresh: function(frm) {
		// Set filter on applicable employees to only match the selected company
		if (frm.doc.company) {
			frm.set_query('employee', 'applicable_employees', function() {
				return {
					filters: {
						company: frm.doc.company,
						status: 'Active'
					}
				};
			});
		}
	},
	company: function(frm) {
		if (frm.doc.company) {
			frm.set_query('employee', 'applicable_employees', function() {
				return {
					filters: {
						company: frm.doc.company,
						status: 'Active'
					}
				};
			});
		}
	}
});
