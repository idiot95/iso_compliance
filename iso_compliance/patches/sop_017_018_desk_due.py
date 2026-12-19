# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-017 Rev 03 and SOP-018 Rev 02 (19 Dec 2026).

- SOP-017: calibration due shows on the Engineering & Quality desk; the
  certificate is attached to the Asset Maintenance Log and shown on the Asset.
- SOP-018: every "Not yet in ERPNext" is replaced: Machine ID and Asset from the
  Workstation, PM schedule as Asset Maintenance, Machine Maintenance Due on the
  Production desk, Asset Maintenance Log, Asset Repair, Maintenance Register.
  The Production Lead plans and does preventive maintenance (user, 19 Dec 2026)."""

import frappe

from iso_compliance.seed.controlled_documents import reseed_sop_text


def execute():
	if not frappe.db.exists("DocType", "Controlled Document"):
		return
	reseed_sop_text(
		names=["HCCPL/QMS/SOP-017", "HCCPL/QMS/SOP-018"],
		note="Due calibration and machine maintenance shown on the Engineering & Quality and Production desks; "
		"certificate on the Asset Maintenance Log and the Asset; SOP-018 steps point to their ERPNext records.",
		commit=False,
	)
