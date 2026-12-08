import os, uuid, sys, frappe
from pathlib import Path
from frappe.utils import now_datetime, add_days, nowdate
os.chdir(Path(__file__).resolve().parents[3] / 'sites')
frappe.init(site=sys.argv[1] if len(sys.argv) > 1 else 'erp.localhost');frappe.connect();frappe.set_user('Administrator')
from erpnext_mobile_app import ess
checks=[]
def check(name, fn):
    fn();checks.append(name);print('PASS',name)
def denied(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError('Expected PermissionError')
def expect_validation(fn):
    try:fn()
    except frappe.ValidationError:return
    raise AssertionError("Expected ValidationError")
try:
    tag=uuid.uuid4().hex[:10]
    leave_day=add_days(nowdate(),20)
    past_day=add_days(nowdate(),-2)
    users=[]
    for label,roles in [('a',[ess.ROLE]),('b',[ess.ROLE]),('manager',['Employee Manager','Leave Approver','Expense Approver']),('admin',['System Manager','HR Manager','Accounts Manager'])]:
        email=f'ess-{label}-{tag}@example.invalid'
        doc=frappe.get_doc({'doctype':'User','email':email,'first_name':'ESS verification '+label,'enabled':1,'user_type':'Website User' if label in ('a','b') else 'System User','send_welcome_email':0,'roles':[{'role':r} for r in roles]})
        doc.insert(ignore_permissions=True);users.append(email)
    company=frappe.get_all('Company',pluck='name')[0]
    gender=frappe.get_all('Gender',pluck='name')[0]
    employees=[]
    for i,user in enumerate([users[2],users[0],users[1]]):
        doc=frappe.get_doc({'doctype':'Employee','first_name':f'ESS verify {i} {tag}','gender':gender,'date_of_birth':'1990-01-01','date_of_joining':'2020-01-01','company':company,'status':'Active','user_id':user,'leave_approver':users[2],'expense_approver':users[2],'reports_to':employees[0] if employees else None})
        doc.insert(ignore_permissions=True);employees.append(doc.name)
    from erpnext_mobile_app.api.mobile_permissions import _get_mobile_screen_registry
    selected={'module:employee_self_service','ess_enabled','ess_attendance','ess_leave','ess_expenses','ess_advances','action:ess_apply_leave','action:ess_claim_expense','action:ess_request_advance','module:attendance','attendance_hub','correction_request','module:leave','leave','module:hr','expense_claims','expense_claim_new','module:employee_advance','employee_advance_dashboard','employee_advance_requests','employee_advance_new','action:check_in','action:check_out','action:apply_leave'}
    profiles={}
    for user in users[:2]:
        profile=frappe.get_doc({'doctype':'Mobile App Permission','user':user,'applies_to':'User','enabled':1,'screens':[{'screen_name':item['key'],'enabled':int(item['key'] in selected)} for item in _get_mobile_screen_registry()]})
        profile.insert(ignore_permissions=True);profiles[user]=profile.name
    def toggle(feature, value):
        key={'attendance':'ess_attendance','leave':'ess_leave','expenses':'ess_expenses','advances':'ess_advances'}[feature]
        frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':key},'enabled',value)
    frappe.set_user(users[0]);frappe.clear_cache(user=users[0])
    check('Website employee has no Desk access', lambda: (_ for _ in ()).throw(AssertionError()) if frappe.get_doc('User',users[0]).has_desk_access() else None)
    check('Dashboard identity derives from session',lambda: None if ess.dashboard()['employee'].name==employees[1] else (_ for _ in ()).throw(AssertionError()))
    check('Other employee record denied',lambda: denied(lambda:frappe.get_doc('Employee',employees[2]).check_permission('read')))
    check('Checkout without checkin denied', lambda: expect_validation(lambda:ess.checkin('OUT')))
    # Test GPS-disabled configuration without modifying persisted settings.
    from erpnext_mobile_app.mobile_attendance import utils
    settings=utils.get_settings();original=settings.require_gps;settings.require_gps=0
    old_settings=utils.get_settings;utils.get_settings=lambda:settings
    first=ess.checkin('IN');second=ess.checkin('IN')
    check('Retry creates exactly one checkin',lambda: None if first['name']==second['name'] and frappe.db.count('Employee Checkin',{'employee':employees[1]})==1 else (_ for _ in ()).throw(AssertionError()))
    log=frappe.get_doc('Employee Checkin',first['name'])
    check('Checkin allows standard HRMS processing',lambda: None if not log.skip_auto_attendance else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[1])
    check('Second employee cannot read first checkin',lambda:denied(lambda:log.check_permission('read')))
    frappe.set_user('Administrator');toggle('attendance',0)
    frappe.set_user(users[0])
    check('Disabled attendance blocked at API',lambda:denied(lambda:ess.checkin('OUT')))
    check('Disabled attendance blocks direct record read',lambda:denied(lambda:log.check_permission('read')))
    frappe.set_user('Administrator');toggle('attendance',1)
    # Private attachment owned by employee A; B must not read it even when shared.
    claim=frappe.get_doc({'doctype':'Expense Claim','name':'ESS-TEST-'+tag,'employee':employees[1],'company':company,'expense_approver':users[2],'docstatus':0})
    file=frappe.get_doc({'doctype':'File','owner':users[0],'is_private':1,'attached_to_doctype':'Expense Claim','attached_to_name':claim.name})
    # Permission hook uses document lookup, so use the actual checkin as an attachment target.
    file.attached_to_doctype='Employee Checkin';file.attached_to_name=log.name
    frappe.set_user(users[1]);check('Private cross-employee attachment denied',lambda: None if ess.file_permission(file,user=users[1],ptype='read') is False else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[0]);check('Own private attachment allowed',lambda: None if ess.file_permission(file,user=users[0],ptype='read') else (_ for _ in ()).throw(AssertionError()))
    check('Configured leave approver selected',lambda: None if ess.approver(ess.identity(),'leave')==users[2] else (_ for _ in ()).throw(AssertionError()))
    check('Configured expense/advance approver selected',lambda: None if ess.approver(ess.identity(),'expenses')==users[2] else (_ for _ in ()).throw(AssertionError()))
    correction=ess.request_correction(past_day+' 09:00:00',past_day+' 17:00:00','Missed clock')
    check('Correction routed to reporting manager',lambda: None if frappe.db.get_value('ESS Attendance Correction',correction,'approver')==users[2] else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[2]);c=frappe.get_doc('ESS Attendance Correction',correction);c.status='Approved';c.review_comment='Verified';c.save()
    check('Approved correction records checkins without submitting attendance',lambda: None if frappe.db.count('Employee Checkin',{'employee':employees[1]})==3 and frappe.db.count('Attendance',{'employee':employees[1]})==0 else (_ for _ in ()).throw(AssertionError()))
    check('Administrator retains Employee permissions',lambda: None if ess.employee_permission(frappe.get_doc('Employee',employees[1]),user='Administrator',ptype='write') else (_ for _ in ()).throw(AssertionError()))
    # Standard HRMS request integration, using rollback-only accounting setup.
    frappe.set_user('Administrator')
    leave_type = frappe.get_doc({'doctype':'Leave Type','leave_type_name':'ESS LWP '+tag,'is_lwp':1}).insert(ignore_permissions=True)
    holiday = frappe.get_doc({'doctype':'Holiday List','holiday_list_name':'ESS Holidays '+tag,'from_date':add_days(nowdate(),-365),'to_date':add_days(nowdate(),365)}).insert(ignore_permissions=True)
    for employee in employees[1:]:
        assignment=frappe.get_doc({'doctype':'Holiday List Assignment','applicable_for':'Employee','assigned_to':employee,'holiday_list':holiday.name,'from_date':add_days(nowdate(),-365)});assignment.insert(ignore_permissions=True);assignment.submit()
    expense_account=frappe.get_all('Account',filters={'company':company,'root_type':'Expense','is_group':0},pluck='name',limit_page_length=1)[0]
    receivable=frappe.get_all('Account',filters={'company':company,'root_type':'Asset','is_group':0,'account_type':'Receivable'},pluck='name',limit_page_length=1)[0]
    frappe.db.set_value('Company',company,'default_employee_advance_account',receivable)
    expense_type=frappe.get_doc({'doctype':'Expense Claim Type','expense_type':'ESS Expense '+tag,'accounts':[{'company':company,'default_account':expense_account}]}).insert(ignore_permissions=True)
    frappe.set_user(users[0])
    leave=ess.apply_leave(leave_type.name,leave_day,leave_day,'Verification')
    check('Standard leave request is pending and assigned',lambda: None if frappe.db.get_value('Leave Application',leave,['leave_approver','status'])==(users[2],'Open') else (_ for _ in ()).throw(AssertionError()))
    expense=ess.claim_expenses([{'expense_date':nowdate(),'expense_type':expense_type.name,'amount':100,'description':'Verification'}])
    check('Standard expense request is pending and assigned',lambda: None if frappe.db.get_value('Expense Claim',expense,['expense_approver','docstatus'])==(users[2],0) else (_ for _ in ()).throw(AssertionError()))
    import base64
    receipt=ess.upload_receipt(expense,'test-'+tag+'.png',base64.b64encode(tag.encode()).decode())
    check('Receipt stored privately',lambda: None if receipt.startswith('/private/files/') else (_ for _ in ()).throw(AssertionError()))
    advance=ess.request_advance(50,'Verification',add_days(nowdate(),1))
    check('Business advance assigned with salary recovery disabled',lambda: None if frappe.db.get_value('Employee Advance',advance,['ess_approver','repay_unclaimed_amount_from_salary'])==(users[2],0) else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[1])
    for dt,name in [('Expense Claim',expense),('Employee Advance',advance),('Leave Application',leave)]:
        check('Other employee cannot read '+dt,lambda dt=dt,name=name:denied(lambda:frappe.get_doc(dt,name).check_permission('read')))
    check('Private receipt inaccessible to second employee',lambda:denied(lambda:frappe.get_doc('File',{'file_url':receipt}).check_permission('read')))
    frappe.set_user(users[2])
    claim_doc=frappe.get_doc('Expense Claim',expense);claim_doc.approval_status='Approved';claim_doc.payable_account=frappe.get_all('Account',filters={'company':company,'is_group':0,'account_type':'Payable'},pluck='name',limit_page_length=1)[0];claim_doc.submit()
    check('Approval does not mark expense as paid',lambda: None if claim_doc.total_amount_reimbursed==0 and claim_doc.status!='Paid' else (_ for _ in ()).throw(AssertionError()))
    ess.review_advance(advance,'Approved','Verified business purpose');advance_doc=frappe.get_doc('Employee Advance',advance)
    check('Approval does not mark advance as paid',lambda: None if advance_doc.paid_amount==0 and advance_doc.status=='Unpaid' else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[0])
    for feature,action in [('leave',lambda:ess.apply_leave(leave_type.name,add_days(leave_day,2),add_days(leave_day,2),'Disabled')),('expenses',lambda:ess.expense_setup()),('advances',lambda:ess.request_advance(5,'Disabled',add_days(nowdate(),1)))]:
        toggle(feature,0)
        check('Disabled '+feature+' blocked',lambda action=action:denied(action))
        toggle(feature,1)
    from types import SimpleNamespace
    frappe.local.request = SimpleNamespace(path='/api/resource/Employee')
    frappe.local.form_dict = frappe._dict()
    check('Generic resource API denied for portal accounts',lambda:denied(ess.before_request))
    frappe.local.request.path='/'
    frappe.local.form_dict.cmd='frappe.client.get_list'
    check('Legacy command API cannot bypass portal restriction',lambda:denied(ess.before_request))
    frappe.local.form_dict = frappe._dict()
    for method in ['erpnext_mobile_app.api.mobile_permissions.get_mobile_screen_permissions', 'erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_version', 'erpnext_mobile_app.ess.session_context']:
        frappe.local.request.path='/api/method/'+method
        check('Dedicated Android session may call '+method,ess.before_request)
    frappe.local.request = None
    check('Permission-scoped checkin list contains only own data',lambda: None if all(r.employee==employees[1] for r in frappe.get_list('Employee Checkin',fields=['employee'])) else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[3])
    check('Separate admin retains standard Company and Sales Invoice access',lambda: None if frappe.has_permission('Company','read') and frappe.has_permission('Sales Invoice','read') else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user('Administrator')
    shift=frappe.get_doc({'doctype':'Shift Type','name':'ESS Night '+tag,'start_time':'22:00:00','end_time':'06:00:00','determine_check_in_and_check_out':'Strictly based on Log Type in Employee Checkin'}).insert(ignore_permissions=True)
    frappe.db.set_value('Employee',employees[2],'default_shift',shift.name)
    frappe.clear_document_cache('Employee',employees[2])
    frappe.set_user(users[1])
    night=ess.insert(frappe.get_doc({'doctype':'Employee Checkin','employee':employees[2],'time':add_days(nowdate(),-1)+' 23:00:00','log_type':'IN'}))
    check('Standard HRMS resolves overnight shift across dates',lambda: None if night.shift==shift.name and night.shift_end.date()>night.shift_start.date() else (_ for _ in ()).throw(AssertionError()))
    before=frappe.db.count('Employee Checkin',{'employee':employees[2]})
    ess.checkin('OUT')
    check('Checkout pairs with previous-day checkin',lambda: None if frappe.db.count('Employee Checkin',{'employee':employees[2]})==before+1 else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[0])
    rejected=ess.request_advance(25,'Reject verification',add_days(nowdate(),1))
    check('Employee cannot approve own advance',lambda:denied(lambda:ess.review_advance(rejected,'Approved','Self approval')))
    frappe.set_user(users[2]);ess.review_advance(rejected,'Rejected','Business purpose not accepted')
    rejected_doc=frappe.get_doc('Employee Advance',rejected)
    check('Rejected advance remains unpaid and preserves reviewer comments',lambda: None if rejected_doc.ess_decision=='Rejected' and not rejected_doc.paid_amount and frappe.db.exists('Comment',{'reference_doctype':'Employee Advance','reference_name':rejected,'content':'Business purpose not accepted'}) else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[0])
    check('Overlapping leave applications rejected',lambda:expect_validation(lambda:ess.apply_leave(leave_type.name,leave_day,leave_day,'Overlap')))
    frappe.db.set_value('Mobile App Permission',profiles[users[0]],'enabled',0)
    check('Disabled mobile access blocks dashboard and requests',lambda:denied(ess.dashboard))
    frappe.db.set_value('Mobile App Permission',profiles[users[0]],'enabled',1)
    frappe.set_user(users[0])
    from werkzeug.wrappers import Request
    frappe.local.request = Request.from_values('/employee-self-service',base_url='http://erp.localhost')
    frappe.local.session.data.csrf_token = 'verification-token'
    check('Android session supplies its own CSRF token',lambda: None if ess.session_context()['csrf_token']=='verification-token' and ess.session_context()['user']==users[0] else (_ for _ in ()).throw(AssertionError()))
    from frappe.website.serve import get_response_without_exception_handling
    page=get_response_without_exception_handling('employee-self-service')
    check('Employee portal renders through Frappe website engine',lambda: None if page.status_code==200 and b'advance-form' in page.data and b'leave-form' in page.data and b'data-csrf="verification-token"' in page.data else (_ for _ in ()).throw(AssertionError()))
    frappe.local.request = None
    frappe.set_user('Guest');check('Guest cannot access self service',lambda:denied(ess.dashboard))
    frappe.set_user(users[0])
    for key, method in [('action:ess_claim_expense',lambda:ess.claim_expenses([{'expense_date':nowdate(),'expense_type':expense_type.name,'amount':1,'description':'Disabled screen'}])),('ess_advances',lambda:ess.request_advance(1,'Disabled screen',add_days(nowdate(),1))),('ess_attendance',lambda:ess.checkin('IN'))]:
        frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':key},'enabled',0)
        check('Disabled central action '+key+' blocked through API',lambda method=method:denied(method))
        frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':key},'enabled',1)
    frappe.db.set_value('Employee',employees[1],{'ess_enabled':1,'ess_attendance':1,'ess_leave':1,'ess_expenses':1,'ess_advances':1})
    frappe.db.set_value('Mobile App Permission',profiles[users[0]],'enabled',0)
    check('Legacy Employee flags cannot bypass central disabled access',lambda:denied(ess.dashboard))
    frappe.db.set_value('Mobile App Permission',profiles[users[0]],'enabled',1)
    frappe.set_user('Administrator')
    from erpnext_mobile_app.api.mobile_permissions import get_mobile_permission_matrix,get_mobile_user_summary
    check('Admin permission matrix accepts dedicated Website User',lambda: None if get_mobile_permission_matrix(user=users[0])['saved'] else (_ for _ in ()).throw(AssertionError()))
    check('User summary accepts dedicated Website User',lambda: None if get_mobile_user_summary(users[0])['user_type']=='Website User' else (_ for _ in ()).throw(AssertionError()))
    frappe.set_user(users[0])
    for key in ['module:attendance','module:leave','module:hr','module:employee_advance']:
        frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':key},'enabled',0)
    check('Self Service group works without enabling other modules',lambda: None if all(ess.dashboard()['features'].values()) else (_ for _ in ()).throw(AssertionError()))
    check('All enabled Self Service switches unlock every employee action without other modules',lambda: None if all(ess.dashboard()['actions'].values()) else (_ for _ in ()).throw(AssertionError()))
    from erpnext_mobile_app.api.mobile_permissions import get_mobile_screen_permissions
    mobile_config = get_mobile_screen_permissions()['permissions']
    check('Android permission response enables all Self Service features and actions',lambda: None if mobile_config['self_service']['enabled'] and all(mobile_config['self_service']['features'].values()) and all(mobile_config['self_service']['actions'].values()) else (_ for _ in ()).throw(AssertionError()))
    check('Android employee cannot fetch another user permission configuration',lambda:denied(lambda:get_mobile_screen_permissions(user=users[1])))
    from erpnext_mobile_app.api import flexible_attendance as flex
    old_clock = flex._utcnow
    fixed_clock = old_clock()
    flex._utcnow = lambda: fixed_clock
    state = ess.attendance_state()
    check('Self Service attendance initially offers check in',lambda: None if state['next_actions']==['CHECK_IN'] else (_ for _ in ()).throw(AssertionError()))
    check('Self Service clock requires phone coordinates',lambda:expect_validation(lambda:ess.attendance_action('CHECK_IN','missing-gps-'+tag)))
    state = ess.attendance_action('CHECK_IN','clock-in-'+tag,25.2854,51.5310)
    check('Self Service check in starts working session',lambda: None if state['status']=='Working' and state['active_session'] else (_ for _ in ()).throw(AssertionError()))
    duplicate = ess.attendance_action('CHECK_IN','clock-in-'+tag,25.2854,51.5310)
    check('Retried Self Service clock does not duplicate session',lambda: None if duplicate.get('duplicate') and duplicate['active_session']['name']==state['active_session']['name'] else (_ for _ in ()).throw(AssertionError()))
    state = ess.attendance_action('START_BREAK','break-start-'+tag)
    check('Self Service starts break and offers resume',lambda: None if state['status']=='On Break' and 'END_BREAK' in state['next_actions'] else (_ for _ in ()).throw(AssertionError()))
    check('Repeated break start rejected',lambda:expect_validation(lambda:ess.attendance_action('START_BREAK','invalid-break-'+tag)))
    state = ess.attendance_action('END_BREAK','break-end-'+tag)
    check('Self Service resume closes break',lambda: None if state['status']=='Working' and state['active_session']['breaks'][-1]['ended_at'] else (_ for _ in ()).throw(AssertionError()))
    ess.attendance_action('START_BREAK','second-break-'+tag)
    state = ess.attendance_action('CHECK_OUT','clock-out-'+tag,25.2854,51.5310)
    check('Self Service checkout closes active break and session',lambda: None if state['status']=='Checked Out' and not state['active_session'] and state['today']['sessions'][-1]['breaks'][-1]['ended_at'] else (_ for _ in ()).throw(AssertionError()))
    flex._utcnow = old_clock
    toggle('attendance',0)
    check('Disabled Self Service attendance blocks sessions and breaks',lambda:denied(ess.attendance_state))
    check('Disabled Self Service attendance blocks clock actions',lambda:denied(lambda:ess.attendance_action('CHECK_IN','disabled-clock-'+tag,25,51)))
    toggle('attendance',1)
    for key in ['ess_enabled','module:employee_self_service']:
        frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':key},'enabled',0)
        check('Self Service master switch '+key+' blocks portal',lambda:denied(ess.dashboard))
        frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':key},'enabled',1)
    frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':'action:ess_apply_leave'},'enabled',0)
    check('Apply Leave quick action independently blocks creation',lambda:denied(lambda:ess.apply_leave(leave_type.name,add_days(leave_day,3),add_days(leave_day,3),'Disabled shortcut')))
    frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':'action:ess_request_advance'},'enabled',0)
    check('Request Advance shortcut independently blocks creation',lambda:denied(lambda:ess.request_advance(1,'Disabled shortcut',add_days(nowdate(),1))))
    check('Disabled Request Advance shortcut hides portal action',lambda: None if not ess.dashboard()['actions']['request_advance'] else (_ for _ in ()).throw(AssertionError()))
    frappe.db.set_value('Mobile App Permission Screen',{'parent':profiles[users[0]],'screen_name':'action:ess_request_advance'},'enabled',1)
    check('Enabled Request Advance shortcut restores portal action',lambda: None if ess.dashboard()['actions']['request_advance'] else (_ for _ in ()).throw(AssertionError()))
    print('TOTAL'       ,len(checks),'checks passed; all test records will roll back.')
finally:
    if 'old_clock' in globals():flex._utcnow=old_clock
    if 'old_settings' in globals():utils.get_settings=old_settings;settings.require_gps=original
    if 'receipt' in globals():
        from pathlib import Path
        Path(frappe.get_site_path(receipt.lstrip('/'))).unlink(missing_ok=True)
    frappe.db.rollback();frappe.set_user('Administrator');frappe.clear_cache();frappe.destroy()
