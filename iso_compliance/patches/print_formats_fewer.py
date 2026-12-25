# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Fewer print formats (Abdeali, 25-12-2026). Certificates print from the Quality
Inspection ("(QI)" formats, which the dispatch email uses), so their Delivery Note
copies go; the inspection record prints as hcc_erp_edits' HCC Inspection Record, which
now carries the marked drawing, so the Sampling and Inspection Record goes too. The
formats are disabled on the site, not deleted, and stay shipped, so any can be
switched back on in Print Format."""

import frappe

OFF = [
	"Sampling and Inspection Record (QI)",
	"Sampling and Inspection Record",
	"Certificate of Conformity",
	"Test Report 2.2",
	"Material Test Certificate 3.1",
]


def execute():
	# HCC Inspection Record must be there to take over the record and its drawing
	if not frappe.db.exists("Print Format", {"name": "HCC Inspection Record", "disabled": 0}):
		return
	for name in OFF:
		if frappe.db.exists("Print Format", name):
			frappe.db.set_value("Print Format", name, "disabled", 1, update_modified=False)
	frappe.clear_cache(doctype="Quality Inspection")
	frappe.clear_cache(doctype="Delivery Note")
