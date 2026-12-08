frappe.listview_settings['Mobile Attendance Log'] = {
	add_fields: ['log_type', 'break_time', 'working_time', 'verification_status'],
	get_indicator: function (doc) {
		if (doc.log_type === 'IN' || doc.log_type === 'CHECK_IN') {
			return [__('Check In'), 'green', 'log_type,=,IN'];
		} else if (doc.log_type === 'OUT' || doc.log_type === 'CHECK_OUT') {
			return [__('Check Out'), 'red', 'log_type,=,OUT'];
		} else if (doc.log_type === 'START_BREAK') {
			return [__('Break Started'), 'orange', 'log_type,=,START_BREAK'];
		} else if (doc.log_type === 'END_BREAK') {
			return [__('Break Ended'), 'blue', 'log_type,=,END_BREAK'];
		}
		return [__(doc.log_type || 'Unknown'), 'gray', ''];
	},
};
