async function submitMobileExpenseDecision(frm, approvalStatus) {
	if (frm.__mobile_expense_decision_in_progress) return;
	frm.__mobile_expense_decision_in_progress = true;
	try {
		const rows = frm.doc.expenses || [];
		await Promise.all(
			rows.map((row) =>
				frappe.model.set_value(
					row.doctype,
					row.name,
					"sanctioned_amount",
					approvalStatus === "Approved" ? row.amount : 0,
				),
			),
		);
		await frm.set_value("approval_status", approvalStatus);
		await frm.save("Submit");
	} catch (error) {
		frappe.msgprint({
			title: __("Approval failed"),
			message: error?.message || __("ERPNext could not submit this expense claim."),
		});
	} finally {
		frm.__mobile_expense_decision_in_progress = false;
	}
}

frappe.ui.form.on("Expense Claim", {
	refresh(frm) {
		const isPendingMobileClaim =
			!frm.is_new() &&
			frm.doc.docstatus === 0 &&
			frm.doc.mobile_submitted_for_approval &&
			frm.doc.approval_status === "Draft" &&
			frm.doc.expense_approver === frappe.session.user;
		const canSubmit = (frm.perm || []).some((permission) => permission.submit);

		if (!isPendingMobileClaim || !canSubmit || frappe.model.has_workflow(frm.doctype)) return;

		frm.add_custom_button(
			__("Approve Full Amount"),
			() => {
				frappe.confirm(
					__("Approve the full claimed amount and submit this Expense Claim?"),
					() => submitMobileExpenseDecision(frm, "Approved"),
				);
			},
			__("Approval"),
		);
		frm.add_custom_button(
			__("Reject Claim"),
			() => {
				frappe.confirm(
					__("Reject and submit this Expense Claim?"),
					() => submitMobileExpenseDecision(frm, "Rejected"),
				);
			},
			__("Approval"),
		);
	},
});
