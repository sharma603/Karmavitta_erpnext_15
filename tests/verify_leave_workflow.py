"""Rollback-only integration test of mobile leave approvals."""
import os, sys, uuid
from pathlib import Path
import frappe
from frappe.utils import add_days, nowdate
os.chdir(Path(__file__).resolve().parents[3] / 'sites')
frappe.init(site=sys.argv[1] if len(sys.argv)>1 else 'erp.localhost'); frappe.connect(); frappe.set_user('Administrator')
try:
    from company_theme.approvals import configure_mobile_workflow
    from erpnext_mobile_app import ess
    from erpnext_mobile_app.api import mobile_leave as api
    from erpnext_mobile_app.api.mobile_permissions import _get_mobile_screen_registry
    configure_mobile_workflow(activate=True)
    frappe.db.set_value('Workflow','Synergy Leave Approval','send_email_alert',0)
    frappe.db.set_single_value('HR Settings','send_leave_notification',0)
    frappe.clear_cache()
    tag=uuid.uuid4().hex[:8]; users=[]
    for label,roles in [('employee',[ess.ROLE]),('manager',['Leave Approver']),('hr',['HR Manager'])]:
        user=f'wf-{label}-{tag}@example.invalid'
        frappe.get_doc(dict(doctype='User',email=user,first_name=label,enabled=1,user_type='Website User' if label=='employee' else 'System User',send_welcome_email=0,roles=[dict(role=r) for r in roles])).insert(ignore_permissions=True)
        users.append(user)
    company=frappe.db.get_value('Employee','HR-EMP-00001','company'); employees=[]
    for i in [1,0]:
        employee=frappe.get_doc(dict(doctype='Employee',first_name=f'Workflow {i} {tag}',company=company,gender='Male',date_of_birth='1990-01-01',date_of_joining='2020-01-01',status='Active',user_id=users[i],reports_to=employees[0] if employees else None,leave_approver=users[1])).insert(ignore_permissions=True)
        employees.append(employee.name)
    keys={'module:employee_self_service','ess_enabled','ess_leave','action:ess_apply_leave','module:leave','leave','doctype:Leave Application','action:apply_leave','module:approvals','approvals','action:pending_approvals'}
    for user in users:
        frappe.get_doc(dict(doctype='Mobile App Permission',user=user,applies_to='User',enabled=1,screens=[dict(screen_name=item['key'],enabled=int(item['key'] in keys)) for item in _get_mobile_screen_registry()])).insert(ignore_permissions=True)
    lt=frappe.get_doc(dict(doctype='Leave Type',leave_type_name='Workflow LWP '+tag,is_lwp=1)).insert(ignore_permissions=True)
    holiday=frappe.get_doc(dict(doctype='Holiday List',holiday_list_name='Workflow Holidays '+tag,from_date=add_days(nowdate(),-365),to_date=add_days(nowdate(),365))).insert(ignore_permissions=True)
    assignment=frappe.get_doc(dict(doctype='Holiday List Assignment',applicable_for='Employee',assigned_to=employees[1],holiday_list=holiday.name,from_date=add_days(nowdate(),-365))); assignment.insert(ignore_permissions=True); assignment.submit()
    frappe.set_user(users[0]); day=add_days(nowdate(),30)
    result=api.apply_for_my_leave(lt.name,day,day,'Workflow verification',follow_via_email=0); name=result['application']['name']
    assert result['application']['workflow_state']=='Pending Manager Approval',result
    print('PASS portal submission enters manager stage')
    assert api.get_my_leave_data()['applications'][0]['workflow_state']=='Pending Manager Approval'
    print('PASS employee sees workflow stage')
    frappe.set_user(users[2]); assert name not in [r['name'] for r in api.list_pending_leave_approvals()]
    print('PASS HR cannot act before manager')
    frappe.set_user(users[1]); pending=api.list_pending_leave_approvals(); assert name in [r['name'] for r in pending],pending
    result=api.decide_leave_approval(name,'Approve'); assert result['application']['workflow_state']=='Pending HR Approval'
    assert frappe.db.get_value('Leave Application',name,'docstatus')==0
    assert name not in [r['name'] for r in api.list_pending_leave_approvals()]
    print('PASS manager approval advances to HR without submitting')
    try: api.decide_leave_approval(name,'Approve')
    except frappe.PermissionError: print('PASS stale manager action denied')
    else: raise AssertionError('Manager approved HR stage')
    frappe.set_user(users[2]); assert name in [r['name'] for r in api.list_pending_leave_approvals()]
    result=api.decide_leave_approval(name,'Approve'); assert result['application']['workflow_state']=='Approved'
    assert frappe.db.get_value('Leave Application',name,'docstatus')==1
    print('PASS HR final approval submits leave')
    frappe.set_user(users[0]); day=add_days(day,2)
    name=api.apply_for_my_leave(lt.name,day,day,'Needs correction',follow_via_email=0)['application']['name']
    frappe.set_user(users[1])
    try: api.decide_leave_approval(name,'Return for Correction')
    except frappe.ValidationError: print('PASS correction requires review reason')
    else: raise AssertionError('Correction accepted without reason')
    result=api.decide_leave_approval(name,'Return for Correction','Please explain the reason')
    assert result['application']['workflow_state']=='Returned for Correction'
    frappe.set_user(users[0])
    result=api.resubmit_my_leave(name,'Corrected reason')
    assert result['application']['workflow_state']=='Pending Manager Approval'
    print('PASS employee can correct and resubmit')
    frappe.set_user(users[1]); result=api.decide_leave_approval(name,'Reject','Not eligible')
    assert result['application']['workflow_state']=='Rejected'
    assert frappe.db.get_value('Leave Application',name,'docstatus')==1
    print('PASS rejection records reason and final state')

finally:
    frappe.db.rollback(); frappe.set_user('Administrator'); frappe.clear_cache(); frappe.destroy()
