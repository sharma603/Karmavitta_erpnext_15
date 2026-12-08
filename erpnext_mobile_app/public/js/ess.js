/* All displayed server values use text nodes. Every action is checked again on the server. */
(() => {
  const root = document.getElementById('ess');
  const el = id => document.getElementById(id);
  let data, expenseTypes = [], busy = false;
  async function api(method, args = {}) {
    const response = await fetch(`/api/method/erpnext_mobile_app.ess.${method}`, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': root.dataset.csrf}, body: JSON.stringify(args)});
    const result = await response.json();
    if (!response.ok || result.exc) throw new Error(result.exception || 'Request failed. Check your configuration or contact HR.');
    return result.message;
  }
  function row(parent, text) { const node = document.createElement('p'); node.className = 'row'; node.textContent = text; parent.append(node); }
  function navigate(page) { ['home','attendance','requests','profile'].forEach(id => { el(id).hidden = id !== page; }); }
  async function perform(fn) {
    if (busy) return;
    busy = true; root.querySelectorAll('button').forEach(b => { b.disabled = true; });
    try { el('notice').textContent = ''; await fn(); await load(); el('notice').textContent = 'Saved successfully.'; }
    catch (error) { el('notice').textContent = error.message; }
    finally { busy = false; root.querySelectorAll('button').forEach(b => { b.disabled = false; }); }
  }
  function formValues(form) { return Object.fromEntries(new FormData(form)); }
  function addExpense() {
    const item = document.createElement('div'); item.className = 'expense-item';
    for (const [name, label, type] of [['expense_date','Date','date'], ['expense_type','Category','select'], ['amount','Amount','number'], ['description','Description','text']]) {
      const wrapper = document.createElement('label'); wrapper.textContent = label;
      const input = document.createElement(type === 'select' ? 'select' : 'input'); input.name = name; input.required = true;
      if (type === 'select') expenseTypes.forEach(t => { const option = document.createElement('option'); option.value = t.name; option.textContent = t.name; input.append(option); });
      else input.type = type;
      if (type === 'number') { input.min = '0.01'; input.step = '0.01'; }
      wrapper.append(input); item.append(wrapper);
    }
    el('expense-items').append(item);
  }
  async function load() {
    data = await api('dashboard');
    el('name').textContent = data.employee.employee_name;
    el('employee-id').textContent = data.employee.name;
    el('designation').textContent = data.employee.designation || '';
    if (data.employee.image) { el('photo').src = data.employee.image; el('photo').hidden = false; }
    el('profile-details').textContent = `${data.employee.employee_name} · ${data.employee.name} · ${data.employee.company} · Time zone: ${data.time_zone}`;
    root.querySelectorAll('[data-feature]').forEach(node => { node.hidden = !data.features[node.dataset.feature]; });
    root.querySelectorAll('[data-capability]').forEach(node => { node.hidden = !data.actions[node.dataset.capability]; });
    el('pending').replaceChildren(); Object.entries(data.pending).forEach(([type,count]) => row(el('pending'), `${type}: ${count} pending`));
    if (data.features.attendance) {
      const todayLogs = data.checkins.filter(log => log.time.startsWith(data.today));
      el('today-state').textContent = `Today: ${todayLogs.filter(log => log.log_type === 'IN').length} check-in(s), ${todayLogs.filter(log => log.log_type === 'OUT').length} check-out(s)`;
      const last = data.checkins[0]; el('checkin-status').textContent = last ? `Last recorded: ${last.log_type} · ${last.time} (${data.time_zone})` : 'No check-ins recorded';
      el('logs').replaceChildren(); data.checkins.forEach(log => row(el('logs'), `${log.time} · ${log.log_type} · ${log.shift || 'No shift assigned'} · ${log.attendance ? 'Processed' : 'Awaiting attendance processing'}`));
      el('processed').replaceChildren(); data.attendance.forEach(a => row(el('processed'), `${a.attendance_date} · ${a.status} · ${a.working_hours || 0} hours · ${a.docstatus === 1 ? 'Submitted' : 'Draft'}`));
      el('corrections').replaceChildren(); (await api('my_corrections')).forEach(c => row(el('corrections'), `${c.name} · ${c.status} · ${c.review_comment || ''}`));
    }
    if (data.features.leave) {
      const balances = data.leave_details.leave_allocation || {};
      el('balances').replaceChildren(); el('leave-types').replaceChildren();
      Object.entries(balances).forEach(([type,value]) => { row(el('balances'), `${type}: ${value.remaining_leaves ?? 0} days`); const option = document.createElement('option'); option.value = type; option.textContent = type; el('leave-types').append(option); });
      (data.leave_details.lwps || []).forEach(type => { const option = document.createElement('option'); option.value = type; option.textContent = `${type} (unpaid)`; el('leave-types').append(option); });
    }
    if (data.features.expenses && !expenseTypes.length) { const setup = await api('expense_setup'); expenseTypes = setup.types; el('expense-currency').textContent = `Currency: ${setup.currency}`; addExpense(); }
    el('request-list').replaceChildren(); (await api('requests')).forEach(r => {
      row(el('request-list'), `${r.doctype} ${r.name} · Approval: ${r.approval}`);
      if (r.requested != null) row(el('request-list'), `Requested: ${r.requested} ${r.currency} · Approved: ${r.approved ?? '—'} · Paid: ${r.paid || 0} · Payment: ${r.payment_status} ${r.settled != null ? `· Settled: ${r.settled} · Outstanding: ${r.outstanding}` : ''}`);
      r.comments.forEach(c => { const parsed = new DOMParser().parseFromString(c.content, 'text/html'); row(el('request-list'), `${c.creation}: ${parsed.body.textContent}`); });
    });
  }
  root.querySelectorAll('[data-nav]').forEach(button => button.addEventListener('click', () => { navigate(button.dataset.nav); if (button.dataset.form) el(button.dataset.form).scrollIntoView({behavior:'smooth',block:'start'}); }));
  root.querySelectorAll('[data-action]').forEach(button => button.addEventListener('click', () => perform(async () => {
    let coords = {};
    if (data.require_gps) {
      const position = await new Promise((resolve,reject) => navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,timeout:15000}));
      coords = {latitude:position.coords.latitude, longitude:position.coords.longitude};
    }
    await api('checkin', {action:button.dataset.action,...coords});
  })));
  el('leave-form').addEventListener('submit', event => { event.preventDefault(); perform(async () => { const values = formValues(event.target); values.half_day = event.target.elements.half_day.checked ? 1 : 0; await api('apply_leave',values); event.target.reset(); }); });
  el('advance-form').addEventListener('submit', event => { event.preventDefault(); perform(async () => { await api('request_advance',formValues(event.target)); event.target.reset(); }); });
  el('correction-form').addEventListener('submit', event => { event.preventDefault(); perform(async () => { await api('request_correction',formValues(event.target)); event.target.reset(); }); });
  el('add-item').addEventListener('click',addExpense);
  let savedClaim;
  el('expense-form').addEventListener('submit', event => { event.preventDefault(); perform(async () => {
    if (!savedClaim) { const items = [...el('expense-items').children].map(item => Object.fromEntries([...item.querySelectorAll('input,select')].map(input => [input.name,input.value]))); savedClaim = await api('claim_expenses',{items:JSON.stringify(items)}); }
    const receipt = el('receipt').files[0];
    if (receipt) { if (receipt.size > 10 * 1024 * 1024) throw new Error(`Claim ${savedClaim} saved. Receipt must be smaller than 10 MB.`); const content = await new Promise((resolve,reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(',')[1]); reader.onerror = reject; reader.readAsDataURL(receipt); }); await api('upload_receipt',{claim:savedClaim,filename:receipt.name,content}); }
    savedClaim = null; el('expense-items').replaceChildren(); addExpense(); el('receipt').value = '';
  }); });
  load().catch(error => { el('notice').textContent = error.message; });
})();
