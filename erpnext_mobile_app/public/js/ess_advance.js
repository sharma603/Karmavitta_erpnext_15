frappe.ui.form.on('Employee Advance', {
  refresh(frm) {
    if (frm.doc.docstatus || frm.doc.ess_decision !== 'Pending' || frm.doc.ess_approver !== frappe.session.user) return;
    for (const decision of ['Approved', 'Rejected']) {
      frm.add_custom_button(decision === 'Approved' ? __('Approve Request') : __('Reject Request'), () => {
        frappe.prompt({fieldname:'comment',label:__('Review Comment'),fieldtype:'Small Text',reqd:1}, async values => {
          await frappe.call({method:'erpnext_mobile_app.ess.review_advance',args:{name:frm.doc.name,decision,comment:values.comment},freeze:true});
          await frm.reload_doc();
        });
      });
    }
  }
});
