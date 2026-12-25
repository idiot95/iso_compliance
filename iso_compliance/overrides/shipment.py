# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-010: a Shipment to a customer names its carrier and its docket, LR, airway bill or
bill of lading number (Abdeali, 25 Dec 2026). The number is known once the carrier has the
goods, and the Shipment is made after the Delivery Note, so it is asked for here and copied
back to the Delivery Notes, where the Dispatch Register (REG-024) reads it."""

import frappe
from frappe import _


def _number(doc):
	return doc.get("awb_number") or doc.get("custom_bill_of_lading")


def before_submit(doc, method=None):
	if doc.get("custom_shipment_way") != "Outgoing":
		return
	missing = [label for label, value in ((_("Carrier"), doc.get("carrier")),
		(_("AWB Number (docket, LR or airway bill) or Bill of Lading"), _number(doc))) if not value]
	if missing:
		frappe.throw(_("Fill in: {0} (SOP-010).").format(", ".join(missing)), title=_("Shipment Details Missing"))


def on_submit(doc, method=None):
	if doc.get("custom_shipment_way") != "Outgoing":
		return
	rows = list(doc.get("shipment_delivery_note") or []) + list(doc.get("custom_shipment_box") or [])
	for name in {r.get("delivery_note") for r in rows if r.get("delivery_note")}:
		note = frappe.db.get_value("Delivery Note", name, ["lr_no", "lr_date", "transporter_name"], as_dict=True)
		if note.lr_no:
			continue  # already has its own
		frappe.db.set_value("Delivery Note", name, {"lr_no": _number(doc), "lr_date": doc.get("custom_docket__bl_date") or note.lr_date,
			"transporter_name": note.transporter_name or doc.carrier}, update_modified=False)
