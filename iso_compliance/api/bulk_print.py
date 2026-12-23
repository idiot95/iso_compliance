# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Print the controlled document set as one PDF, each document at its current revision.

"Latest version" is not a version-history lookup: a Controlled Document record *is*
the current revision, and superseded editions are separate records marked as such.
So the current set is simply the documents that are not superseded or obsolete, and
the Change History sheet inside each one carries the editions that came before it.

Ordering is explicit everywhere. Frappe v16 defaults list ordering to `creation`,
which would put a compiled QMS manual in the order someone happened to type it in.
"""

import frappe
from frappe import _

#: Documents in these states are not part of the current controlled set.
RETIRED_STATES = ("Superseded", "Obsolete")

PRINT_FORMAT = "Controlled Document"

#: Above this many documents the compile is enqueued instead of run in the web
#: process. Each document is rendered by its own headless Chrome, and those browser
#: trees accumulate for the life of the process: compiling the full 93-document set
#: in one web request took the container from 130 MB to over 4 GB and did not finish.
#: A worker doing the same job is recycled afterwards and cannot take the site down
#: with it.
ASYNC_THRESHOLD = 25


def get_current_documents(
	document_type: str | None = None,
	include_retired: bool = False,
	include_drafts: bool = True,
) -> list[str]:
	"""Return controlled document numbers in document-number order."""
	filters = {}
	if document_type:
		filters["document_type"] = document_type
	if not include_retired:
		filters["workflow_state"] = ("not in", RETIRED_STATES)
	if not include_drafts:
		filters["workflow_state"] = ("=", "Active")

	return frappe.get_all(
		"Controlled Document",
		filters=filters,
		pluck="name",
		# Explicit. Never rely on the framework default for an evidentiary compile.
		order_by="document_type asc, name asc",
		limit_page_length=0,
	)


@frappe.whitelist()
def print_all(
	document_type: str | None = None,
	include_retired: int | str = 0,
	include_drafts: int | str = 1,
	letterhead: str | None = None,
):
	"""Stream one PDF of every current controlled document of one type.

	Called from Print > Set by Type, or directly:
	    /api/method/iso_compliance.api.bulk_print.print_all?document_type=SOP
	"""
	frappe.has_permission("Controlled Document", "print", throw=True)
	_require_type(document_type)

	names = get_current_documents(
		document_type=document_type,
		include_retired=bool(int(include_retired)),
		include_drafts=bool(int(include_drafts)),
	)
	if not names:
		frappe.throw(_("No controlled documents matched."), title=_("Nothing to Print"))

	if len(names) > ASYNC_THRESHOLD:
		frappe.throw(
			_(
				"{0} documents is too many to compile in one request. Use "
				"{1} to run it in the background, or compile one document type at a time."
			).format(len(names), frappe.bold("Queue Controlled Set")),
			title=_("Compile in the Background"),
		)

	from frappe.utils.print_format import _download_multi_pdf

	return _download_multi_pdf(
		doctype={"Controlled Document": names},
		name=_filename(document_type),
		format=PRINT_FORMAT,
		letterhead=letterhead,
	)


def _require_type(document_type):
	"""The whole QMS in one PDF took too long (Abdeali, 23 Dec 2026): one type, or one SOP's pack."""
	if not document_type:
		frappe.throw(_("Choose a document type, or print one SOP with its related documents."),
			title=_("Document Type Missing"))


@frappe.whitelist()
def queue_print_all(
	document_type: str | None = None,
	include_retired: int | str = 0,
	include_drafts: int | str = 1,
	letterhead: str | None = None,
):
	"""Compile the set in a background worker and publish a download link when done."""
	frappe.has_permission("Controlled Document", "print", throw=True)
	_require_type(document_type)

	names = get_current_documents(
		document_type=document_type,
		include_retired=bool(int(include_retired)),
		include_drafts=bool(int(include_drafts)),
	)
	if not names:
		frappe.throw(_("No controlled documents matched."), title=_("Nothing to Print"))

	from frappe.utils.print_format import download_multi_pdf_async

	result = download_multi_pdf_async(
		doctype={"Controlled Document": names},
		name=_filename(document_type),
		format=PRINT_FORMAT,
		letterhead=letterhead,
	)
	result["count"] = len(names)
	return result


#: The documents a procedure's pack carries besides the procedure itself.
PACK_TYPES = ("WI", "FRM", "REG")


def get_pack(name: str) -> list[str]:
	"""A document and what hangs off it, in print order.

	The document first; then the work instructions, forms and registers it
	references or generates; then the work instructions that name it as their
	parent, with the forms and registers those generate. Other SOPs, the manual
	and policies are not pulled in: they print as their own packs. Retired
	documents are left out. Ordering is explicit (WI, FRM, REG, then number).
	"""
	def linked(doc_names):
		out = set()
		for child, field in (("Document Link Item", "document"), ("Document Reference", "linked_document")):
			out.update(frappe.get_all(child, filters={"parenttype": "Controlled Document", "parent": ("in", doc_names),
				field: ("is", "set")}, pluck=field))
		return out

	wis = {p for p in frappe.get_all("Document Reference", filters={"parenttype": "Controlled Document",
		"linked_document": name}, pluck="parent") if p.split("/")[-1].startswith("WI-")}
	members = linked([name]) | wis
	members |= linked([n for n in members if n.split("/")[-1].startswith("WI-")] or ["-"])
	members.discard(name)
	if not members:
		return [name]
	rows = frappe.get_all("Controlled Document", filters={"name": ("in", list(members)),
		"document_type": ("in", PACK_TYPES), "workflow_state": ("not in", RETIRED_STATES)},
		fields=["name", "document_type"], order_by="name asc", limit_page_length=0)
	rows.sort(key=lambda r: (PACK_TYPES.index(r.document_type), r.name))
	return [name] + [r.name for r in rows]


@frappe.whitelist()
def preview_pack(name: str):
	"""What print_pack would produce, without building the PDF."""
	frappe.has_permission("Controlled Document", "print", doc=name, throw=True)
	names = get_pack(name)
	return {"count": len(names), "documents": names}


@frappe.whitelist()
def print_pack(name: str, letterhead: str | None = None):
	"""One PDF: the document and its related WIs, forms and registers."""
	frappe.has_permission("Controlled Document", "print", doc=name, throw=True)
	names = get_pack(name)
	pack = {"doctype": {"Controlled Document": names}, "name": f"{name.split('/')[-1]}-pack-"
		+ frappe.utils.now_datetime().strftime("%Y-%m-%d"), "format": PRINT_FORMAT, "letterhead": letterhead}
	if len(names) > ASYNC_THRESHOLD:
		from frappe.utils.print_format import download_multi_pdf_async

		result = download_multi_pdf_async(**pack)
		result["count"] = len(names)
		return result

	from frappe.utils.print_format import _download_multi_pdf

	return _download_multi_pdf(**pack)


def _filename(document_type: str | None) -> str:
	stamp = frappe.utils.now_datetime().strftime("%Y-%m-%d")
	scope = document_type or "QMS"
	return f"HCCPL-{scope}-Controlled-Documents-{stamp}"


@frappe.whitelist()
def preview_selection(document_type: str | None = None, include_retired: int | str = 0):
	"""What print_all would produce, without building the PDF."""
	names = get_current_documents(
		document_type=document_type, include_retired=bool(int(include_retired))
	)
	rows = frappe.get_all(
		"Controlled Document",
		filters={"name": ("in", names)} if names else {"name": ("is", "not set")},
		fields=["name", "title", "document_type", "issue_number", "revision_number", "workflow_state"],
		order_by="document_type asc, name asc",
		limit_page_length=0,
	)
	return {"count": len(rows), "documents": rows}
