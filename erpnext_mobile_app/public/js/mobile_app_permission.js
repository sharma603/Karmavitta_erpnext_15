const CATALOG_METHOD = 'erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_catalog';
const MATRIX_METHOD = 'erpnext_mobile_app.api.mobile_permissions.get_mobile_permission_matrix';
const USER_METHOD = 'erpnext_mobile_app.api.mobile_permissions.get_mobile_user_summary';
const CHILD_FIELD = 'screens';

function escapeHtml(value) {
	return String(value || '').replace(/[&<>"']/g, character => ({
		'&': '&amp;',
		'<': '&lt;',
		'>': '&gt;',
		'"': '&quot;',
		"'": '&#39;',
	})[character]);
}

function setUserQuery(frm) {
	frm.set_query('user', () => ({
		filters: {enabled: 1, ignore_user_type: 1},
	}));
}

function showUserSummary(frm, user, requestId) {
	const field = frm.fields_dict.user_summary;
	if (!field) return;
	if (!user) {
		field.$wrapper.html('<div class="erpnext_mobile_app-permission-empty">Choose an enabled ERPNext user or Mobile Employee Self Service account to load their roles and mobile screens.</div>');
		return;
	}
	field.$wrapper.html('<div class="erpnext_mobile_app-permission-empty">Loading user details…</div>');
	frappe.call({method: USER_METHOD, args: {user}}).then(response => {
		if (requestId !== frm.__mobileUserRequestId || !frm.fields_dict.user_summary) return;
		const data = response.message || {};
		const assignedRoles = data.roles || [];
		const roleSummary = assignedRoles.length
			? `${assignedRoles.slice(0, 4).map(role => `<span class="erpnext_mobile_app-role-chip">${escapeHtml(role)}</span>`).join('')}${assignedRoles.length > 4 ? `<span class="erpnext_mobile_app-role-more" title="${escapeHtml(assignedRoles.join(', '))}">+${assignedRoles.length - 4} more</span>` : ''}`
			: '<span class="erpnext_mobile_app-no-roles">No roles assigned</span>';
		field.$wrapper.html(`
			<div class="erpnext_mobile_app-user-summary">
				<div class="erpnext_mobile_app-user-avatar">${escapeHtml((data.full_name || user).slice(0, 1).toUpperCase())}</div>
				<div class="erpnext_mobile_app-user-copy">
					<strong>${escapeHtml(data.full_name || user)}</strong>
					<span>${escapeHtml(data.email || user)}</span>
					<div class="erpnext_mobile_app-user-meta"><span class="erpnext_mobile_app-user-status ${data.enabled ? 'is-enabled' : 'is-disabled'}">${data.enabled ? 'Enabled' : 'Disabled'} ERPNext user</span><div class="erpnext_mobile_app-user-roles" aria-label="Assigned ERPNext roles">${roleSummary}</div></div>
				</div>
			</div>`);
	}).catch(() => {
		if (requestId === frm.__mobileUserRequestId) {
			field.$wrapper.html('<div class="erpnext_mobile_app-permission-empty">User details could not be loaded.</div>');
		}
	});
}

function currentValues(frm, catalog, matrix) {
	const values = {};
	const savedRows = frm.doc[CHILD_FIELD] || [];
	for (const item of catalog.screens || []) {
		const row = savedRows.find(entry => entry.screen_name === item.key);
		if (frm.__mobileScreenValues && Object.hasOwn(frm.__mobileScreenValues, item.key)) {
			values[item.key] = Boolean(frm.__mobileScreenValues[item.key]);
		} else if (row) values[item.key] = Boolean(row.enabled);
		else values[item.key] = Boolean(matrix.values?.[item.key]);
	}
	return values;
}

function groupItems(items) {
	const groups = new Map();
	for (const item of items) {
		const key = item.module || 'other_screens';
		if (!groups.has(key)) {
			groups.set(key, {
				key,
				label: item.module_label || 'Other Screens',
				parent: null,
				items: [],
			});
		}
		const group = groups.get(key);
		if (item.kind === 'module') group.parent = item;
		else group.items.push(item);
	}
	return Array.from(groups.values());
}

function renderMatrix(frm, catalog, matrix) {
	const field = frm.fields_dict.screen_access_matrix;
	if (!field) return;
	const wrapper = field.$wrapper;
	wrapper.off('.erpnext_mobile_appMobile');
	const searchText = frm.__mobileSearchText || '';
	const items = catalog.screens || [];
	const values = currentValues(frm, catalog, matrix || {});
	frm.__mobileActionLabels = frm.__mobileActionLabels || {...(matrix.action_labels || {})};
	frm.__mobileActionFieldsAvailable = Boolean(matrix.action_fields_available);
	frm.__mobileScreenCatalog = items;
	frm.__mobileScreenValues = values;
	const groups = groupItems(items);
	if (!frm.__mobileOpenModules) frm.__mobileOpenModules = new Set(['employee_self_service', 'attendance']);

	const markup = groups.map(group => {
		const open = frm.__mobileOpenModules.has(group.key);
		const childEnabled = group.items.filter(item => values[item.key]).length;
		const selected = group.parent ? Boolean(values[group.parent.key]) : childEnabled > 0;
		const partial = childEnabled > 0 && childEnabled < group.items.length;
		const parentControl = group.parent
			? `<label class="erpnext_mobile_app-module-toggle"><input type="checkbox" data-module-parent="${escapeHtml(group.parent.key)}" ${selected ? 'checked' : ''} ${partial ? 'data-partial="1"' : ''}><span>${escapeHtml(group.label)}</span></label>`
			: `<strong class="erpnext_mobile_app-module-title">${escapeHtml(group.label)}</strong>`;
		const entries = group.items.filter(item => !item.legacy).map(item => `
			<div class="erpnext_mobile_app-screen-row" data-screen-label="${escapeHtml(`${item.label} ${group.label}`.toLowerCase())}">
				<span class="erpnext_mobile_app-screen-name">${["action:check_in", "action:check_out"].includes(item.key) ? `<strong>${escapeHtml(item.label)}</strong><br>` : ""}${item.kind === 'quick_action' ? `<input class="erpnext_mobile_app-action-label" aria-label="Quick action label" data-action-label="${escapeHtml(item.key)}" value="${escapeHtml(frm.__mobileActionLabels?.[item.key] || matrix.action_labels?.[item.key] || item.label)}" maxlength="80" ${frm.__mobileActionFieldsAvailable ? '' : 'disabled title="Run Bench Migrate to enable custom labels."'}><input class="erpnext_mobile_app-action-order" aria-label="Quick action display order" data-action-order="${escapeHtml(item.key)}" type="number" min="0" max="9999" value="${escapeHtml(frm.__mobileActionOrders?.[item.key] ?? matrix.action_orders?.[item.key] ?? item.display_order ?? 0)}" ${frm.__mobileActionFieldsAvailable ? '' : 'disabled title="Run Bench Migrate to enable custom order."'}>` : escapeHtml(item.label)}</span>
				<label class="erpnext_mobile_app-switch-wrap">
					<input type="checkbox" class="erpnext_mobile_app-screen-toggle" data-screen-key="${escapeHtml(item.key)}" ${values[item.key] ? 'checked' : ''}>
					<span class="erpnext_mobile_app-switch" aria-hidden="true"></span>
					<span class="erpnext_mobile_app-switch-state">${values[item.key] ? 'ON' : 'OFF'}</span>
				</label>
			</div>`).join('');
		const groupActions = `
			<div class="erpnext_mobile_app-module-actions">
				<button type="button" class="btn btn-xs btn-default" data-group-action="on" data-group="${escapeHtml(group.key)}">Enable screens</button>
				<button type="button" class="btn btn-xs btn-default" data-group-action="off" data-group="${escapeHtml(group.key)}">Disable screens</button>
			</div>`;
		return `
			<section class="erpnext_mobile_app-screen-group ${open ? 'is-open' : ''}" data-group="${escapeHtml(group.key)}">
				<div class="erpnext_mobile_app-group-heading">
					<button type="button" class="erpnext_mobile_app-expand" aria-label="${open ? 'Collapse' : 'Expand'} ${escapeHtml(group.label)}" data-expand-group="${escapeHtml(group.key)}">${open ? '−' : '+'}</button>
					${parentControl}
					${groupActions}
				</div>
				<div class="erpnext_mobile_app-screen-list" ${open ? '' : 'hidden'}>${entries || '<div class="text-muted">No individual screens in this module.</div>'}</div>
			</section>`;
	}).join('');

	wrapper.html(`
		<style>
			.erpnext_mobile_app-permission-empty{padding:14px 16px;border:1px dashed var(--border-color);border-radius:10px;color:var(--text-muted);background:var(--subtle-fg)}
			.erpnext_mobile_app-user-summary{display:flex;align-items:center;gap:12px;padding:14px 16px;background:var(--subtle-fg);border:1px solid var(--border-color);border-radius:10px}
			.erpnext_mobile_app-user-avatar{display:grid;place-items:center;width:42px;height:42px;flex:0 0 42px;border-radius:50%;background:var(--primary);color:#fff;font-size:17px;font-weight:700}
			.erpnext_mobile_app-user-copy{display:flex;flex-direction:column;gap:4px;min-width:0}.erpnext_mobile_app-user-copy strong{font-size:14px}.erpnext_mobile_app-user-copy>span{color:var(--text-muted);font-size:12px;overflow-wrap:anywhere}
			.erpnext_mobile_app-user-meta{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.erpnext_mobile_app-user-status,.erpnext_mobile_app-role-chip,.erpnext_mobile_app-role-more{display:inline-flex;align-items:center;border-radius:999px;padding:3px 8px;background:var(--subtle-fg);color:var(--text-muted);font-size:11px;line-height:1.4}.erpnext_mobile_app-user-status.is-enabled{background:var(--green-100);color:var(--green-700)}.erpnext_mobile_app-user-status.is-disabled{background:var(--red-100);color:var(--red-700)}.erpnext_mobile_app-user-roles{display:flex;align-items:center;gap:5px;flex-wrap:wrap}.erpnext_mobile_app-role-chip{background:var(--blue-50);color:var(--text-color)}.erpnext_mobile_app-role-more{cursor:help}
			.erpnext_mobile_app-screen-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 14px}
			.erpnext_mobile_app-screen-search{min-width:min(100%,320px);flex:1}.erpnext_mobile_app-screen-actions{display:flex;gap:7px;flex-wrap:wrap}
			.erpnext_mobile_app-screen-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,430px),1fr));gap:12px;align-items:start}
			.erpnext_mobile_app-screen-group{border:1px solid var(--border-color);border-radius:10px;background:var(--card-bg);overflow:hidden}
			.erpnext_mobile_app-group-heading{display:flex;align-items:center;gap:9px;min-height:48px;padding:7px 10px;background:var(--subtle-fg)}
			.erpnext_mobile_app-expand{width:27px;height:27px;border:0;border-radius:6px;background:var(--card-bg);color:var(--text-color);font-size:18px;line-height:1;cursor:pointer}
			.erpnext_mobile_app-module-toggle{display:flex;align-items:center;gap:8px;flex:1;margin:0;font-weight:650;cursor:pointer}.erpnext_mobile_app-module-toggle input{accent-color:var(--primary)}
			.erpnext_mobile_app-module-title{flex:1}.erpnext_mobile_app-module-actions{display:flex;gap:5px}.erpnext_mobile_app-module-actions .btn{padding:3px 7px}
			.erpnext_mobile_app-screen-list{padding:4px 12px 9px}.erpnext_mobile_app-screen-row{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:39px;border-bottom:1px solid var(--border-color);margin:0;font-weight:400}.erpnext_mobile_app-screen-row:last-child{border-bottom:0}
			.erpnext_mobile_app-screen-name{overflow-wrap:anywhere;display:flex;gap:6px;align-items:center}.erpnext_mobile_app-action-label{min-width:130px;max-width:210px;padding:5px 8px;border:1px solid var(--border-color);border-radius:6px;background:var(--card-bg);color:var(--text-color)}.erpnext_mobile_app-action-order{width:64px;padding:5px;border:1px solid var(--border-color);border-radius:6px;background:var(--card-bg);color:var(--text-color)}.erpnext_mobile_app-switch-wrap{display:flex;align-items:center;gap:7px;flex:0 0 auto}.erpnext_mobile_app-screen-toggle{position:absolute;opacity:0;width:1px;height:1px}.erpnext_mobile_app-switch{width:36px;height:20px;border-radius:99px;background:var(--border-color);position:relative;transition:background .15s;cursor:pointer}.erpnext_mobile_app-switch:after{content:'';position:absolute;top:3px;left:3px;width:14px;height:14px;border-radius:50%;background:white;box-shadow:0 1px 3px #0003;transition:transform .15s}.erpnext_mobile_app-screen-toggle:checked+.erpnext_mobile_app-switch{background:var(--primary)}.erpnext_mobile_app-screen-toggle:checked+.erpnext_mobile_app-switch:after{transform:translateX(16px)}.erpnext_mobile_app-switch-state{width:26px;font-size:10px;color:var(--text-muted);font-weight:600}
			.erpnext_mobile_app-save-bar{display:flex;justify-content:flex-end;gap:8px;margin-top:16px;padding-top:14px;border-top:1px solid var(--border-color)}.erpnext_mobile_app-unsaved{margin-right:auto;align-self:center;color:var(--orange-600);font-size:12px}
		</style>
		<div class="erpnext_mobile_app-screen-toolbar">
			${frm.__mobileActionFieldsAvailable ? '' : '<div class="alert alert-warning" style="width:100%;margin-bottom:8px">Quick Action access can be saved now. Run Bench Migrate to enable custom action names and ordering.</div>'}
			<input type="search" class="form-control erpnext_mobile_app-screen-search" value="${escapeHtml(searchText)}" placeholder="Search screens…" aria-label="Search screens">
			<div class="erpnext_mobile_app-screen-actions">
				<button type="button" class="btn btn-xs btn-default" data-bulk="modules-on">Enable All Modules</button>
				<button type="button" class="btn btn-xs btn-default" data-bulk="modules-off">Disable All Modules</button>
				<button type="button" class="btn btn-xs btn-default" data-bulk="actions-on">Enable All Quick Actions</button>
				<button type="button" class="btn btn-xs btn-default" data-bulk="actions-off">Disable All Quick Actions</button>
				<button type="button" class="btn btn-xs btn-default" data-expand="all">Expand All</button>
				<button type="button" class="btn btn-xs btn-default" data-expand="none">Collapse All</button>
			</div>
		</div>
		<div class="erpnext_mobile_app-screen-grid">${markup}</div>
		<div class="erpnext_mobile_app-save-bar"><span class="erpnext_mobile_app-unsaved" ${frm.__mobileDirty ? '' : 'hidden'}>Unsaved changes</span>
			<button type="button" class="btn btn-default" data-form-action="cancel">Cancel</button>
			<button type="button" class="btn btn-default" data-form-action="continue">Save and Continue</button>
			<button type="button" class="btn btn-primary" data-form-action="save">Save</button>
		</div>`);

		wrapper.find('.erpnext_mobile_app-module-toggle input[data-partial="1"]').prop('indeterminate', true);
		wrapper.find('.erpnext_mobile_app-action-label').on('change.erpnext_mobile_appMobile', function () {
			frm.__mobileActionLabels = frm.__mobileActionLabels || {};
			frm.__mobileActionLabels[this.dataset.actionLabel] = this.value.trim();
			markDirty(frm, wrapper);
		});
		wrapper.find('.erpnext_mobile_app-action-order').on('change.erpnext_mobile_appMobile', function () {
			frm.__mobileActionOrders = frm.__mobileActionOrders || {};
			frm.__mobileActionOrders[this.dataset.actionOrder] = Math.max(0, Math.min(9999, Number(this.value) || 0));
			markDirty(frm, wrapper);
		});
	wrapper.on('change.erpnext_mobile_appMobile', '.erpnext_mobile_app-screen-search', function () {
		const query = this.value.trim().toLowerCase();
		const matchingGroups = new Set();
		wrapper.find('.erpnext_mobile_app-screen-row').each(function () {
			const matches = !query || this.dataset.screenLabel.includes(query);
			$(this).toggle(matches);
			if (query && matches) matchingGroups.add(this.closest('.erpnext_mobile_app-screen-group').dataset.group);
		});
		wrapper.find('.erpnext_mobile_app-screen-group').each(function () {
			const groupKey = this.dataset.group;
			const hasMatch = !query || matchingGroups.has(groupKey);
			$(this).toggle(hasMatch);
			const expandForSearch = Boolean(query && matchingGroups.has(groupKey));
			$(this).find('.erpnext_mobile_app-screen-list').prop('hidden', query ? !expandForSearch : !frm.__mobileOpenModules.has(groupKey));
			$(this).toggleClass('is-open', query ? expandForSearch : frm.__mobileOpenModules.has(groupKey));
		});
	});
	wrapper.find('.erpnext_mobile_app-screen-search').on('input.erpnext_mobile_appMobile', function () {
		frm.__mobileSearchText = this.value.trim().toLowerCase();
		$(this).trigger('change');
	});
	if (searchText) wrapper.find('.erpnext_mobile_app-screen-search').trigger('change');
	wrapper.on('click.erpnext_mobile_appMobile', '[data-expand-group]', function () {
		const key = this.dataset.expandGroup;
		if (frm.__mobileOpenModules.has(key)) frm.__mobileOpenModules.delete(key);
		else frm.__mobileOpenModules.add(key);
		renderMatrix(frm, {screens: items}, {values});
	});
	wrapper.on('click.erpnext_mobile_appMobile', '[data-expand]', function () {
		frm.__mobileOpenModules = this.dataset.expand === 'all'
			? new Set(groups.map(group => group.key))
			: new Set();
		renderMatrix(frm, {screens: items}, {values});
	});
	wrapper.on('change.erpnext_mobile_appMobile', '.erpnext_mobile_app-module-toggle input', function () {
		const group = groups.find(entry => entry.parent?.key === this.dataset.moduleParent);
		if (!group) return;
		const checked = this.checked;
		values[group.parent.key] = checked;
		markDirty(frm, wrapper);
		renderMatrix(frm, {screens: items}, {values});
	});
	wrapper.on('change.erpnext_mobile_appMobile', '.erpnext_mobile_app-screen-toggle', function () {
		const key = this.dataset.screenKey;
		values[key] = this.checked;
		const item = items.find(entry => entry.key === key);
		const group = groups.find(entry => entry.key === item?.module);
		if (this.checked && group?.parent) values[group.parent.key] = true;
		if (this.checked && (item?.kind === 'doctype' || item?.kind === 'report')) {
			const entryRoute = group?.items.find(entry => entry.module_route);
			if (entryRoute) values[entryRoute.key] = true;
		}
		markDirty(frm, wrapper);
		renderMatrix(frm, {screens: items}, {values});
	});
	wrapper.on('click.erpnext_mobile_appMobile', '[data-group-action]', function () {
		const group = groups.find(entry => entry.key === this.dataset.group);
		if (!group) return;
		const enabled = this.dataset.groupAction === 'on';
		for (const item of group.items) if (item.kind !== 'quick_action') values[item.key] = enabled;
		markDirty(frm, wrapper);
		renderMatrix(frm, {screens: items}, {values});
	});
	wrapper.on('click.erpnext_mobile_appMobile', '[data-bulk]', function () {
		const mode = this.dataset.bulk;
		const enabled = mode.endsWith('on');
		for (const item of items) {
			if (mode.startsWith('modules') && item.kind === 'module') values[item.key] = enabled;
			if (mode.startsWith('actions') && item.kind === 'quick_action' && !item.legacy) values[item.key] = enabled;
		}
		markDirty(frm, wrapper);
		renderMatrix(frm, {screens: items}, {values});
	});
	wrapper.on('click.erpnext_mobile_appMobile', '[data-form-action]', function () {
		const action = this.dataset.formAction;
		if (action === 'cancel') return frappe.set_route('mobile-app-permissions');
		frm.save().then(() => {
			if (action === 'continue') frappe.new_doc('Mobile App Permission');
		});
	});
}

function markDirty(frm, wrapper) {
	frm.__mobileDirty = true;
	frm.dirty();
	wrapper.find('.erpnext_mobile_app-unsaved').prop('hidden', false);
}

function loadMatrix(frm) {
	const field = frm.fields_dict.screen_access_matrix;
	if (!field) return;
	const user = frm.doc.user;
	if (!user) {
		field.$wrapper.html('<div class="erpnext_mobile_app-permission-empty">Select a user above to load the mobile app screens available in this app.</div>');
		return;
	}
	field.$wrapper.html('<div class="erpnext_mobile_app-permission-empty">Loading registered mobile screens…</div>');
	const requestId = (frm.__mobileMatrixRequestId || 0) + 1;
	frm.__mobileMatrixRequestId = requestId;
	showUserSummary(frm, user, (frm.__mobileUserRequestId = (frm.__mobileUserRequestId || 0) + 1));
	const args = {user};
	if (!frm.is_new()) args.profile_name = frm.doc.name;
	Promise.all([
		frappe.call({method: CATALOG_METHOD}),
		frappe.call({method: MATRIX_METHOD, args}),
	]).then(([catalogResponse, matrixResponse]) => {
		if (requestId !== frm.__mobileMatrixRequestId || !frm.fields_dict.screen_access_matrix) return;
		const catalog = catalogResponse.message || {screens: []};
		const matrix = matrixResponse.message || {values: {}};
		if (frm.is_new() && matrix.profile_name) {
			frappe.show_alert({message: __('A permission record already exists for this user. Opening it so you can update it.'), indicator: 'blue'});
			return frappe.set_route('Form', 'Mobile App Permission', matrix.profile_name);
		}
		renderMatrix(frm, catalog, matrix);
	}).catch(() => {
		if (requestId === frm.__mobileMatrixRequestId) {
			field.$wrapper.html('<div class="erpnext_mobile_app-permission-empty">Could not load registered screens. Check your connection and try again.</div>');
		}
	});
}

function persistScreens(frm) {
	if (!frm.doc.user) frappe.throw(__('Select an ERPNext User before saving.'));
	if (!frm.__mobileScreenCatalog?.length) frappe.throw(__('Load the mobile app screens before saving.'));
	// New screen profiles apply to the selected ERPNext user across companies.
	frm.doc.applies_to = 'User';
	frm.doc.role = null;
	frm.doc.company = null;
	frm.clear_table(CHILD_FIELD);
	frm.__mobileScreenCatalog.forEach((item, index) => {
		const row = frm.add_child(CHILD_FIELD);
		row.screen_name = item.key;
		row.screen_label = item.label;
		row.module = item.module_label;
		row.enabled = frm.__mobileScreenValues?.[item.key] ? 1 : 0;
		row.sort_order = index;
		if (frm.__mobileActionFieldsAvailable) {
			row.custom_label = item.kind === 'quick_action' ? (frm.__mobileActionLabels?.[item.key] || '') : '';
			row.display_order = item.kind === 'quick_action' ? (frm.__mobileActionOrders?.[item.key] ?? item.display_order ?? index) : 0;
		}
	});
}

frappe.ui.form.on('Mobile App Permission', {
	setup(frm) {
		setUserQuery(frm);
	},
	refresh(frm) {
		frm.set_intro(__('These permissions also control the Employee Self Service portal. Enable the module and its required screens/actions, then Save. Employee checkboxes are no longer required.'));
		frm.add_custom_button(__('Open Employee Self Service'), () => window.open('/employee-self-service', '_blank', 'noopener'));
		setUserQuery(frm);
		loadMatrix(frm);
		if (frm.is_new()) {
			frm.page.set_secondary_action(__('Cancel'), () => frappe.set_route('mobile-app-permissions'));
		}
	},
	user(frm) {
		frm.__mobileScreenCatalog = null;
		frm.__mobileScreenValues = null;
		frm.__mobileActionLabels = null;
		frm.__mobileActionOrders = null;
		frm.__mobileDirty = false;
		loadMatrix(frm);
	},
	validate(frm) {
		persistScreens(frm);
	},
	after_save(frm) {
		frm.__mobileDirty = false;
		frm.__mobileScreenValues = null;
		frm.__mobileActionLabels = null;
		frm.__mobileActionOrders = null;
	},
});
