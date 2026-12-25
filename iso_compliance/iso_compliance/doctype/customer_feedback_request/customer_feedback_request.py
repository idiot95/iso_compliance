# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from iso_compliance.utils import close_tasks


class CustomerFeedbackRequest(Document):
	def on_update(self):
		if self.status in ("Answered", "Skipped"):
			close_tasks(self.doctype, self.name)
