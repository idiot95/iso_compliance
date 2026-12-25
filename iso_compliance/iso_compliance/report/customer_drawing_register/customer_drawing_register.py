# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-026, the Customer Drawing Register, read from the drawings attached to
Quality Inspection Templates (the inspection plans).

One row per drawing file: two plans that carry the same file are one drawing,
and their part numbers share the row. A one-off plan reuses another plan's
drawing, so it adds nothing here. The revision date is the day the file was
attached; status is Superseded once every plan on it points to a successor,
Active once a plan on it is locked, Draft before that.
"""

import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"label": _("Drawing No."), "fieldname": "drawing_no", "fieldtype": "Data", "width": 170},
		{"label": _("Rev."), "fieldname": "revision", "fieldtype": "Data", "width": 70},
		{"label": _("Part No."), "fieldname": "items", "fieldtype": "Data", "width": 130},
		{"label": _("Part Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 240},
		{"label": _("Customer"), "fieldname": "customer", "fieldtype": "Data", "width": 180},
		{"label": _("Source"), "fieldname": "source", "fieldtype": "Data", "width": 90},
		{"label": _("Revision Date"), "fieldname": "revision_date", "fieldtype": "Date", "width": 105},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 90},
		{"label": _("Inspection Plan"), "fieldname": "plan", "fieldtype": "Link", "options": "Quality Inspection Template", "width": 220},
		{"label": _("Remarks"), "fieldname": "remarks", "fieldtype": "Data", "width": 200},
	]


def get_data(filters):
	plans = frappe.get_all(
		"Quality Inspection Template",
		filters={"custom_drawing": ("is", "set"), "custom_one_off": 0},
		fields=["name", "custom_item", "custom_drawing", "custom_drawing_no", "custom_drawing_revision",
			"custom_drawing_source", "custom_customer", "custom_locked", "custom_superseded_by", "modified"],
		# Locked plans first, so the row reads the approved plan's number and revision.
		order_by="custom_locked desc, modified desc",
		limit_page_length=0,
	)
	if not plans:
		return []

	item_name = dict(frappe.get_all("Item", filters={"name": ("in", list({p.custom_item for p in plans if p.custom_item}) or [""])},
		fields=["name", "item_name"], as_list=True))
	attached = {}
	for f in frappe.get_all("File", filters={"attached_to_doctype": "Quality Inspection Template",
			"file_url": ("in", list({p.custom_drawing for p in plans}))},
			fields=["file_url", "creation"], order_by="creation asc", limit_page_length=0):
		attached.setdefault(f.file_url, f.creation)

	drawings = {}
	for p in plans:
		drawings.setdefault(p.custom_drawing, []).append(p)

	out = []
	for url, group in drawings.items():
		head = group[0]
		items = list(dict.fromkeys(p.custom_item for p in group if p.custom_item))
		revisions = list(dict.fromkeys((p.custom_drawing_revision or "").strip() for p in group))
		if all(p.custom_superseded_by for p in group):
			status = "Superseded"
		elif any(p.custom_locked for p in group):
			status = "Active"
		else:
			status = "Draft"
		# Plans that share a file but disagree on its revision need correcting.
		remarks = _("{0} plans give revisions {1}").format(len(group), " / ".join(r or "-" for r in revisions)) if len(revisions) > 1 else ""
		out.append({
			"drawing_no": (head.custom_drawing_no or "").strip(),
			"revision": head.custom_drawing_revision,
			"items": ", ".join(items),
			"item_name": item_name.get(head.custom_item),
			"customer": next((p.custom_customer for p in group if p.custom_customer), None),
			"source": head.custom_drawing_source if head.custom_drawing_source not in (None, "", "None") else None,
			"revision_date": (attached.get(url) or head.modified).date(),
			"status": status,
			"plan": head.name,
			"remarks": remarks,
		})
	out.sort(key=lambda d: d["drawing_no"].lower())
	return out
