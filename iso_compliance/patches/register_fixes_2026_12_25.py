# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Register fixes from the register audit of 25 Dec 2026. The seed only creates missing documents,
so this copies each fixed register's data source and print columns from
seed_data/controlled_documents.json onto the site. Only the mapping changes, not the document's text.

- REG-008, REG-009, REG-018: their print columns named Issue / Non Conformance / Quality Action fields,
  but they print from their register report, so every column but Date and Status was dropped. They now
  name the report's columns. REG-009 adds customer or supplier, the MD's approval and the CAR; REG-018
  prints one row per CAR.
- REG-011: Make and Serial No. go (the instrument name carries both); Range and Least Count are filled.
- REG-019, FRM-024: the date is the Meeting Date, not the day the record was made.
- REG-020: machines only; cancelled, scrapped and sold assets and the measuring instruments (REG-011) go.
- REG-026: was a blank static table; it now lists the drawings on the inspection plans.
"""

import json

import frappe

from iso_compliance.seed.controlled_documents import load_seed

REGISTERS = ("REG-008", "REG-009", "REG-011", "REG-018", "REG-019", "REG-020", "REG-026", "FRM-024")
JSON_FIELDS = ("print_columns", "mapped_filters", "static_table")


def execute():
	seed = {d["name"]: d for d in load_seed()}
	for reg in REGISTERS:
		name = f"HCCPL/QMS/{reg}"
		if name not in seed or not frappe.db.exists("Controlled Document", name):
			continue
		entry = seed[name]
		current = frappe.db.get_value(
			"Controlled Document", name, ("mapped_doctype", "mapped_report") + JSON_FIELDS, as_dict=True
		)
		changes = {}
		for field in ("mapped_doctype", "mapped_report"):
			if (current[field] or None) != (entry.get(field) or None):
				changes[field] = entry.get(field)
		for field in JSON_FIELDS:
			want = entry.get(field)
			want = json.loads(want) if isinstance(want, str) else want
			have = json.loads(current[field]) if isinstance(current[field], str) and current[field] else current[field]
			if (have or None) != (want or None):
				changes[field] = json.dumps(want) if want else None
		if changes:
			frappe.db.set_value("Controlled Document", name, changes, update_modified=False)
