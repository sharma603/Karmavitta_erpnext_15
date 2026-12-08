// Active workflows retain ERPNext's own transitions, roles and state updates.
frappe.ui.form.on("Leave Application", {
	refresh(frm) {
		if (frappe.model.has_workflow(frm.doctype)) return;
		if (frm.is_new() || frm.doc.docstatus !== 0 || frm.doc.status !== "Open") return;
		const canSubmit = (frm.perm || []).some((permission) => permission.submit);
		const isApprover = frm.doc.leave_approver === frappe.session.user ||
			frappe.session.user === "Administrator" || frappe.user.has_role("HR Manager");
		if (!canSubmit || !isApprover) return;

		const decide = (status) => {
			frappe.confirm(
				status === "Approved" ? __("Approve and submit this Leave Application?") : __("Reject and submit this Leave Application?"),
				async () => {
					if (frm.__leave_decision_in_progress) return;
					frm.__leave_decision_in_progress = true;
					try {
						await frm.set_value("status", status);
						await frm.save("Submit");
					} finally {
						frm.__leave_decision_in_progress = false;
					}
				},
			);
		};
		frm.add_custom_button(__("Approve Leave"), () => decide("Approved"), __("Approval"));
		frm.add_custom_button(__("Reject Leave"), () => decide("Rejected"), __("Approval"));
		frm.page.set_primary_action(__("Approve Leave"), () => decide("Approved"));
	},
});
