# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The long answer boxes of an Issue's steps (NCR findings, containment, cause,
RCA, effectiveness evidence...) become rich text editors, with their copies on
the Non Conformance and Quality Action forms (Abdeali, 01-12-2026).

Frappe refuses Small Text -> Text Editor on a Custom Field, so the type is set
here first; ensure_issue_setup and the fixtures then find nothing to change.
Small Text and Text Editor both hold any text, so the values stay as they are."""

import frappe

FIELDS = {
	"Issue": ("custom_findings", "custom_containment", "custom_probable_cause", "custom_fix_cause",
	          "custom_correction", "custom_ca_reason", "custom_recheck_findings",
	          "custom_effectiveness_evidence", "custom_risk_controls"),
	"Non Conformance": ("custom_findings", "custom_containment", "custom_probable_cause"),
	"Quality Action": ("custom_effectiveness_evidence", "custom_root_cause"),
}


def execute():
	for doctype, fieldnames in FIELDS.items():
		changed = False
		for fieldname in fieldnames:
			name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname, "fieldtype": "Small Text"})
			if name:
				frappe.db.set_value("Custom Field", name, "fieldtype", "Text Editor", update_modified=False)
				changed = True
		if changed:
			frappe.clear_cache(doctype=doctype)
			frappe.db.updatedb(doctype)
