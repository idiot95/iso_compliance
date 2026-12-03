# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-007 Rev 02 (3 Dec 2026).

- The Production Lead plans (there is no Production Manager); planning is per
  Sales Order through a Production Plan; the readiness check ERPNext cannot
  enforce is removed.
- FRM-042 Work Order form becomes a controlled document on every site (it
  printed its number before the register held it).
- REG-016 Production Register reads the live Production Register report, with
  on-time delivery against the promised date."""

import json

import frappe

from iso_compliance.seed.controlled_documents import (
	SEED_BATCH,
	_create_document,
	load_seed,
	reseed_sop_text,
)


def execute():
	if not frappe.db.exists("DocType", "Controlled Document"):
		return
	seed = load_seed()
	by_name = {d["name"]: d for d in seed}
	resolve = {d["legacy_document_number"]: d["name"] for d in seed}

	form = "HCCPL/QMS/FRM-042"
	if not frappe.db.exists("Controlled Document", form):
		frappe.flags.in_import = True
		try:
			_create_document(by_name[form], resolve, SEED_BATCH)
		finally:
			frappe.flags.in_import = False

	reg = "HCCPL/QMS/REG-016"
	if frappe.db.exists("Controlled Document", reg) and frappe.db.exists("Report", "Production Register"):
		frappe.db.set_value("Controlled Document", reg, {
			"mapped_report": "Production Register",
			"print_columns": json.dumps(by_name[reg]["print_columns"]),
		}, update_modified=False)

	reseed_sop_text(
		names=["HCCPL/QMS/SOP-007"],
		note="Production Lead plans per Sales Order in a Production Plan; readiness check removed; "
		"Work Order form FRM-042 and Production Register REG-016 cited.",
		commit=False,
	)
