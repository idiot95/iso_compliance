# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Security check (Abdeali, 26 Dec 2026). Files marked public opened for anyone who had their
address: customers' POs and drawings among them. They become private: signed-in people who may
read the document still open them. Pictures of the site itself (logos, user photos, workstation
pictures) stay public. Also: no code details in error messages, and no script open to guests."""

import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

import frappe

SITE_PICTURES = ("User", "Letter Head", "FCRM Settings", "Workstation", "Website Settings", "Navbar Settings")
HOLDS_ADDRESS = ("Data", "Attach", "Attach Image", "Long Text", "Text", "Small Text", "Text Editor", "HTML Editor")


def execute():
	frappe.db.set_single_value("System Settings", "allow_error_traceback", 0)
	for script in frappe.get_all("Server Script", filters={"script_type": "API", "allow_guest": 1}, pluck="name"):
		frappe.db.set_value("Server Script", script, "allow_guest", 0)

	rows = frappe.get_all("File", filters={"is_private": 0, "is_folder": 0, "file_url": ["like", "/files/%"]},
		fields=["file_url", "attached_to_doctype"], limit_page_length=0)
	keep = {r.file_url for r in rows if r.attached_to_doctype in SITE_PICTURES}
	shown = "".join(str(v) for dt, field in (("Print Format", "html"), ("Letter Head", "content"), ("Letter Head", "footer"), ("Email Template", "response"))
		for v in frappe.get_all(dt, pluck=field) if v)
	moved, missing = {}, []
	for url in sorted({r.file_url for r in rows} - keep):
		if url in shown:
			continue
		new = _move(url)
		if new:
			moved[url] = new
			frappe.db.set_value("File", {"file_url": url}, {"file_url": new, "is_private": 1}, update_modified=False)
		else:
			missing.append(url)
	doctypes = {r.attached_to_doctype for r in rows if r.attached_to_doctype and r.attached_to_doctype not in SITE_PICTURES} | {
		"Quality Inspection", "Quality Inspection Template"}
	changed = sum(_repoint(dt, moved) for dt in sorted(doctypes) if frappe.db.exists("DocType", dt))
	print(f"private files: {len(moved)} moved, {changed} fields updated, {len(keep)} site pictures kept, {len(missing)} not on disk: {missing[:10]}")


def _move(url):
	"""The file's new address, or None if it is not on disk."""
	name = url.split("/files/", 1)[1]
	source = Path(frappe.get_site_path("public", "files", name))
	if not source.is_file():
		return None
	target = Path(frappe.get_site_path("private", "files", name))
	if target.exists():  # another file has the name
		target = target.with_name(f"{target.stem}-{frappe.generate_hash(length=6)}{target.suffix}")
	target.parent.mkdir(parents=True, exist_ok=True)
	shutil.move(source, target)
	frappe.db.after_rollback.add(lambda: shutil.move(target, source))
	return url.replace("/files/" + name, "/private/files/" + target.name) if "/" not in name else f"/private/files/{Path(name).with_name(target.name)}"


def _repoint(doctype, moved):
	"""Every field of the doctype and its tables that holds an old address."""
	changed = 0
	meta = frappe.get_meta(doctype)
	for m in [meta, *(frappe.get_meta(t.options) for t in meta.get_table_fields())]:
		if m.issingle or m.get("is_virtual"):
			continue
		for field in (f.fieldname for f in m.fields if f.fieldtype in HOLDS_ADDRESS and not f.get("is_virtual")):
			for row in frappe.get_all(m.name, filters={field: ["like", "%/files/%"]}, fields=["name", field], limit_page_length=0):
				old = row[field]
				new = _replace(old, moved)
				if new != old:
					frappe.db.set_value(m.name, row.name, field, new, update_modified=False)
					changed += 1
	return changed


def _replace(text, moved):
	"""As written, inside JSON, or inside an HTML link."""
	for old, new in moved.items():
		for form in dict.fromkeys((str, lambda u: json.dumps(u)[1:-1], quote)):
			if form(old) in text:
				text = re.sub("(?<!/private)" + re.escape(form(old)), lambda _m: form(new), text)
	return text
