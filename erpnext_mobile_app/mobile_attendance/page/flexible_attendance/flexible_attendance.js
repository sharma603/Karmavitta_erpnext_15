frappe.pages["flexible-attendance"].on_page_load = function (wrapper) {
	frappe.flexible_attendance_page = new erpnext_mobile_app.FlexibleAttendancePage(wrapper);
};

frappe.provide("erpnext_mobile_app");

erpnext_mobile_app.FlexibleAttendancePage = class FlexibleAttendancePage {
	constructor(wrapper) {
		this.wrapper = wrapper;
		this.page = frappe.ui.make_app_page({ parent: wrapper, title: __("Attendance Overview"), single_column: true });
		this.$main = $(wrapper).find(".layout-main-section");
		this.$main.html('<div class="kv-flex-attendance"><div class="kv-flex-attendance-content"></div></div>');
		this.$content = this.$main.find(".kv-flex-attendance-content");
		this.page.add_field({ fieldtype: "Date", fieldname: "date_from", label: __("From"), default: frappe.datetime.month_start() });
		this.page.add_field({ fieldtype: "Date", fieldname: "date_to", label: __("To"), default: frappe.datetime.get_today() });
		this.can_filter = ["System Manager", "HR Manager", "HR User", "Employee Manager"].some((role) => frappe.user.has_role(role));
		if (this.can_filter) {
			this.page.add_field({ fieldtype: "Link", fieldname: "employee", label: __("Employee"), options: "Employee" });
			this.page.add_field({ fieldtype: "Link", fieldname: "department", label: __("Department"), options: "Department" });
			this.page.add_field({ fieldtype: "Link", fieldname: "branch", label: __("Branch"), options: "Branch" });
		}
		this.page.add_field({ fieldtype: "Select", fieldname: "status", label: __("Status"), options: ["All", "Working", "On Break", "Completed", "Incomplete", "Review"], default: "All" });
		this.page.set_primary_action(__("Refresh"), () => this.load());
		this.ensure_styles();
		this.$main.on("click", "[data-kv-attendance-open]", (event) => {
			const name = event.currentTarget.dataset.kvAttendanceOpen;
			if (name && this.can_filter) frappe.set_route("Form", "Attendance Session", name);
		});
		this.load();
	}

	ensure_styles() {
		if (document.getElementById("kv-flex-attendance-style")) return;
		const style = document.createElement("style");
		style.id = "kv-flex-attendance-style";
		style.textContent = `
			.kv-flex-attendance{padding:12px 4px 28px}.kv-fa-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:8px 0 18px}.kv-fa-stat{background:#fff;border:1px solid #e5ebf1;border-radius:12px;padding:15px 17px}.kv-fa-label{font-size:11px;color:#6b7c93;font-weight:700}.kv-fa-value{font-size:23px;color:#17324d;font-weight:800;margin-top:5px}.kv-fa-table-wrap{overflow:auto;background:#fff;border:1px solid #e5ebf1;border-radius:12px}.kv-fa-table{width:100%;border-collapse:collapse;min-width:900px}.kv-fa-table th,.kv-fa-table td{padding:12px 11px;border-bottom:1px solid #edf1f5;text-align:left;font-size:12px;white-space:nowrap}.kv-fa-table th{font-size:10px;text-transform:uppercase;letter-spacing:.04em;color:#6b7c93;background:#f8fafc}.kv-fa-status{display:inline-flex;border-radius:99px;padding:4px 9px;font-size:10px;font-weight:700;background:#edf2f7;color:#475569}.kv-fa-status.working{background:#eaf7ef;color:#16835d}.kv-fa-status.break{background:#fff4e5;color:#b45309}.kv-fa-status.review{background:#fff1f2;color:#be3349}.kv-fa-empty{background:#fff;border:1px dashed #d8e0e8;border-radius:12px;padding:34px;text-align:center;color:#6b7c93}.kv-fa-heading{font-size:16px;font-weight:800;color:#17324d;margin:18px 0 10px}.kv-fa-link{color:#0d6efd;cursor:pointer}.kv-fa-hint{color:#718198;font-size:11px;margin:4px 0 12px}`;
		document.head.appendChild(style);
	}

	escape(value) {
		return frappe.utils.escape_html(String(value == null || value === "" ? "—" : value));
	}

	format_location(name, latitude, longitude) {
		const label = name && name !== "Open Location" ? name : __("GPS location");
		const lat = Number(latitude);
		const lng = Number(longitude);
		const valid = latitude != null && longitude != null && String(latitude).trim() !== "" && String(longitude).trim() !== "" && Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180 && !(lat === 0 && lng === 0);
		if (!valid) {
			return `<div>${this.escape(name && name !== "Open Location" ? name : __("Location not recorded"))}</div>`;
		}
		const coordinates = `${lat.toFixed(6)}, ${lng.toFixed(6)}`;
		const url = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${lat},${lng}`)}`;
		return `<div>${this.escape(label)}</div><div class="kv-fa-hint">${this.escape(coordinates)}</div><a class="kv-fa-link" href="${url}" target="_blank" rel="noopener noreferrer">${__("View on map")}</a>`;
	}

	format_duration(seconds) {
		const minutes = Math.floor(Math.max(0, Number(seconds || 0)) / 60);
		return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
	}

	format_time(value, zone) {
		if (!value) return "—";
		try {
			return new Intl.DateTimeFormat(undefined, { timeZone: zone, dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
		} catch (_) { return this.escape(value); }
	}

	load() {
		const args = {
			date_from: this.page.fields_dict.date_from.get_value(),
			date_to: this.page.fields_dict.date_to.get_value(),
			status: this.page.fields_dict.status.get_value() || "All",
		};
		if (this.can_filter) {
			args.employee = this.page.fields_dict.employee.get_value();
			args.department = this.page.fields_dict.department.get_value();
			args.branch = this.page.fields_dict.branch.get_value();
		}
		this.page.set_indicator(__("Loading"), "orange");
		frappe.call({ method: "erpnext_mobile_app.api.flexible_attendance.get_desk_flexible_attendance", args })
			.then((response) => {
				this.page.clear_indicator();
				const result = response.message || {};
				if (!result.success) throw new Error(result.message || __("Unable to load attendance."));
				this.render(result);
			})
			.catch((error) => {
				this.page.clear_indicator();
				this.$content.html(`<div class="kv-fa-empty">${this.escape(error.message || __("Unable to load attendance."))}</div>`);
			});
	}

	render(result) {
		const rows = result.rows || [];
		const total = rows.reduce((sum, row) => sum + (row.check_out ? Number(row.net_working_seconds || 0) : 0), 0);
		const provisional = rows.reduce((sum, row) => sum + Number(row.provisional_seconds || 0), 0);
		const breaks = rows.reduce((sum, row) => sum + Number(row.unpaid_break_seconds || 0), 0);
		const flagged = rows.filter((row) => row.flagged_for_review).length;
		const statusClass = (row) => row.flagged_for_review ? "review" : row.status === "Working" ? "working" : row.status === "On Break" ? "break" : "";
		const table = rows.length ? `<div class="kv-fa-table-wrap"><table class="kv-fa-table"><thead><tr><th>${__("Employee")}</th><th>${__("Check-in")}</th><th>${__("Check-in location")}</th><th>${__("Check-out")}</th><th>${__("Check-out location")}</th><th>${__("Unpaid breaks")}</th><th>${__("Net hours")}</th><th>${__("Status")}</th></tr></thead><tbody>${rows.map((row) => `<tr><td>${this.can_filter ? `<a class="kv-fa-link" data-kv-attendance-open="${this.escape(row.name)}">${this.escape(row.employee_name || row.employee)}</a>` : this.escape(row.employee_name || row.employee)}</td><td>${this.format_time(row.check_in, result.time_zone)}</td><td>${this.format_location(row.check_in_location, row.check_in_latitude, row.check_in_longitude)}</td><td>${this.format_time(row.check_out, result.time_zone)}</td><td>${this.format_location(row.check_out_location, row.check_out_latitude, row.check_out_longitude)}</td><td>${this.format_duration(row.unpaid_break_seconds)}</td><td>${this.format_duration(row.check_out ? row.net_working_seconds : row.provisional_seconds)}${!row.check_out ? ` <small>(${__("provisional")})</small>` : ""}</td><td><span class="kv-fa-status ${statusClass(row)}">${this.escape(row.flagged_for_review ? __("Review needed") : row.status)}</span></td></tr>`).join("")}</tbody></table></div>` : `<div class="kv-fa-empty">${__("No attendance sessions found for this date range.")}</div>`;
		this.$content.html(`
			<div class="kv-fa-hint">${this.can_filter ? __("View sessions for employees within your ERPNext permissions.") : __("Your attendance sessions for the selected period.")} · ${this.escape(result.time_zone || "")}</div>
			<div class="kv-fa-grid">
				<div class="kv-fa-stat"><div class="kv-fa-label">${__("Sessions")}</div><div class="kv-fa-value">${rows.length}</div></div>
				<div class="kv-fa-stat"><div class="kv-fa-label">${__("Finalized hours")}</div><div class="kv-fa-value">${this.format_duration(total)}</div></div>
				<div class="kv-fa-stat"><div class="kv-fa-label">${__("Provisional hours")}</div><div class="kv-fa-value">${this.format_duration(provisional)}</div></div>
				<div class="kv-fa-stat"><div class="kv-fa-label">${__("Unpaid breaks")}</div><div class="kv-fa-value">${this.format_duration(breaks)}</div></div>
				${this.can_filter ? `<div class="kv-fa-stat"><div class="kv-fa-label">${__("Needs review")}</div><div class="kv-fa-value">${flagged}</div></div>` : ""}
			</div>
			<div class="kv-fa-heading">${__("Attendance sessions")}</div>${table}
		`);
	}
};
