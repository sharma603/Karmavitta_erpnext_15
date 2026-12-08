# Copyright (c) 2026, Synergy and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class WorkingPolicy(Document):
	def validate(self):
		self.validate_hours()
		self.validate_dates()
		self.validate_overlapping_policies()

	def validate_hours(self):
		if flt(self.normal_working_hours) <= 0:
			frappe.throw(_("Normal Working Hours must be greater than 0"))
		if flt(self.overtime_after) < 0:
			frappe.throw(_("Overtime After cannot be negative"))

	def validate_dates(self):
		if self.effective_to and getdate(self.effective_to) < getdate(self.effective_from):
			frappe.throw(_("Effective To date cannot be earlier than Effective From date"))

	def validate_overlapping_policies(self):
		"""Prevent multiple conflicting active policies for the same company and date range."""
		if not self.is_active:
			return

		# Check for company-wide policy collisions (where applicable_employees is empty)
		has_employee_override = bool(self.applicable_employees)
		existing_policies = frappe.get_all(
			"Working Policy",
			filters={
				"name": ["!=", self.name],
				"company": self.company,
				"is_active": 1,
			},
			fields=["name", "policy_name", "effective_from", "effective_to"],
		)

		for other in existing_policies:
			other_doc = frappe.get_doc("Working Policy", other.name)
			other_has_override = bool(other_doc.applicable_employees)

			if not _dates_overlap(
				self.effective_from, self.effective_to, other.effective_from, other.effective_to
			):
				continue

			# If both are company-wide policies, conflict!
			if not has_employee_override and not other_has_override:
				frappe.throw(
					_(
						"Active Company-wide Working Policy '{0}' already exists for company '{1}' within the effective date range ({2} to {3})."
					).format(
						other.policy_name,
						self.company,
						other.effective_from,
						other.effective_to or _("open-ended"),
					)
				)

			# If employee overrides are involved, check if any employee is shared
			if has_employee_override and other_has_override:
				my_emps = {row.employee for row in self.applicable_employees}
				other_emps = {row.employee for row in other_doc.applicable_employees}
				shared = my_emps.intersection(other_emps)
				if shared:
					frappe.throw(
						_(
							"Employee(s) {0} already have an active override in Working Policy '{1}' for the same period."
						).format(", ".join(sorted(shared)), other.policy_name)
					)


def _dates_overlap(start_a, end_a, start_b, end_b) -> bool:
	"""Return True if date range A overlaps with date range B."""
	sa = getdate(start_a)
	ea = getdate(end_a) if end_a else None
	sb = getdate(start_b)
	eb = getdate(end_b) if end_b else None

	# If A starts after B ends
	if eb and sa > eb:
		return False
	# If B starts after A ends
	if ea and sb > ea:
		return False
	return True
