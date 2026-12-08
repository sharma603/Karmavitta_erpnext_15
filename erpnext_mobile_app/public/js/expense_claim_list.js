frappe.listview_settings["Expense Claim"] = {
	add_fields: ["company", "expense_approver", "approval_status", "mobile_submitted_for_approval"],
	onload(listview) {
		listview.page.add_inner_button(__("My Pending Mobile Approvals"), async () => {
			listview.filter_area.clear_filters();
			await listview.filter_area.add_filters([
				["Expense Claim", "expense_approver", "=", frappe.session.user],
				["Expense Claim", "docstatus", "=", "0"],
				["Expense Claim", "approval_status", "=", "Draft"],
				["Expense Claim", "mobile_submitted_for_approval", "=", "1"],
			]);
			listview.refresh();
		});
	},
};
