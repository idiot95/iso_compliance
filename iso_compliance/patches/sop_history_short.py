# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The SOPs' Change History in short lines, each naming the Document Change Request that
covers it (Abdeali, 26 Dec 2026). Only the wording changes: numbers, dates and authority
stay. The rows are locked on the form, so the old wording is kept in a comment on the SOP.
Safe to run again: a row is found by its old wording."""

import json

import frappe
from frappe.utils import escape_html


def execute():
	with open(frappe.get_app_path("iso_compliance", "seed_data", "sop_history_2026_12_26.json")) as f:
		history = json.load(f)
	for name, entry in history.items():
		request = entry["change_request"]
		if frappe.db.get_value("Document Change Request", request, "controlled_document") != name:
			request = None  # another site, where the number is not this SOP's request
		new = dict(entry["rows"])
		baseline = entry["rows"][0][0]
		old = []
		for row in frappe.get_all("Document Revision", filters={"parenttype": "Controlled Document", "parent": name},
				fields=["name", "revision_number", "description_of_change"], order_by="idx"):
			text = new.get(row.description_of_change)
			if not text:
				continue
			if request and row.description_of_change != baseline:
				text = f"{text} ({request.split('/')[-1]})"
			frappe.db.set_value("Document Revision", row.name, "description_of_change", text, update_modified=False)
			old.append(f"<li>Rev {row.revision_number}: {escape_html(row.description_of_change)}</li>")
		if old:
			frappe.get_doc("Controlled Document", name).add_comment(
				"Comment", f"<p>Change History shortened. The wording before:</p><ul>{''.join(old)}</ul>")
