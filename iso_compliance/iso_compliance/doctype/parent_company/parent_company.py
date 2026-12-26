# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ParentCompany(Document):
	"""Customers that are managed together, for example Adani. Set on Customer > Parent Company."""
