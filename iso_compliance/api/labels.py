# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Material identification labels: eight or forty to an A4 sheet, or one per
label on a thermal roll. Read in this order (Abdeali, 26-12-2026): the BOM in a
black band, then the item code, the date, the batch with its barcode, and last
the supplier. An item code is a generic shape, the BOM says which product it is.
An item that has BOMs but whose BOM is not known gets an empty box to write it
in; an item without BOMs has its name in the band. Nothing is printed twice.

SOP-006 step 3 asks that accepted material be identified so that identity and
traceability hold through storage and into production. The label is how that
happens physically: it goes on the block or the package at goods-in, before the
inspection is finished, because material waiting to be inspected is exactly when
a mix-up happens. The outgoing label does the same job at dispatch.

**The barcode carries the batch number and nothing else.** ERPNext's own scanner
(`erpnext.stock.utils.scan_barcode`) resolves a scanned string by exact match
against Item Barcode, then Serial No, then Batch -- returning the batch and its
item. A barcode holding a blob of supplier and date text matches none of those
and the scan does nothing at all. Encoding the batch alone means the operator
scans into a Stock Entry and the row fills itself from live data, rather than
from whatever was true when the label was printed. It also keeps the payload at
eleven characters, which is what lets a Code128 scan off a small label.

Drawn as inline SVG from python-barcode's Code128, which is already in the bench venv.
No CDN and no JavaScript, so the sheet prints identically from the browser and
through wkhtmltopdf.

Sheet geometry is in SHEETS: Avery L7165 and its many equivalents (99.1 x 67.7
mm, two across and four down), and the 40-up sheet as stocked: five across and
eight down, 2 mm between labels both ways, 3 mm top and bottom and 4 mm at the sides
(ERPT label paper, 2026-11-13). Print the guides
version on plain paper first and hold it against a label sheet to check the
printer is not scaling the page.

Thermal rolls print one label per page: the page is the label, so the printer
driver only needs the same size set as its paper. Three common roll sizes are
offered; LAYOUTS is the one place to add another.

Besides the receipt and delivery buttons, the Stock Labels page prints for the
stock already on the shelves (`stock_rows`, from the ledger) and answers "what
is this and where should it be" for a scanned label (`lookup`).
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.utils import formatdate

from iso_compliance.overrides.line_bom import FIELD as BOM_FIELD, batch_boms

LOGO = "/assets/iso_compliance/images/hcc-mark.png"
FONTS = "/assets/iso_compliance/fonts"

#: A4 label sheets, in millimetres.
SHEETS = {
	# Avery L7165 and equivalents
	"a4-8": {"label_w": 99.1, "label_h": 67.7, "cols": 2, "rows": 4, "margin_top": 13.1, "margin_side": 4.65, "col_gap": 2.5},
	# 40 to a sheet as stocked: 3 mm top/bottom, 4 mm sides, 2 mm gaps both ways, so
	# (210 - 2 x 4 - 4 x 2) / 5 = 38.8 wide and (297 - 2 x 3 - 7 x 2) / 8 = 34.6 high.
	"a4-40": {"label_w": 38.8, "label_h": 34.6, "cols": 5, "rows": 8, "margin_top": 3, "margin_side": 4,
	          "col_gap": 2, "row_gap": 2},
}

#: What a label can be printed on. "sheet" layouts tile an A4 page; the others
#: are thermal rolls, one label per page of that size.
LAYOUTS = {
	"a4-8": {"label": "A4 sheet, 8 labels (99.1 × 67.7 mm)", "w": 99.1, "h": 67.7, "sheet": True},
	"a4-40": {"label": "A4 sheet, 40 labels (38.8 × 34.6 mm, 2 mm gaps)", "w": 38.8, "h": 34.6, "sheet": True},
	"thermal-100x50": {"label": "Thermal roll, 100 × 50 mm", "w": 100, "h": 50},
	"thermal-75x50": {"label": "Thermal roll, 75 × 50 mm", "w": 75, "h": 50},
	"thermal-50x25": {"label": "Thermal roll, 50 × 25 mm", "w": 50, "h": 25},
}

#: The design of each label, in dots of a 203 dpi thermal printer (8 to the mm).
#: p: padding, g: gap between the rows; band: height of the BOM band, bp: its
#: padding, tag/bom: its type; item, date, batch: type of those; sm: small type.
#: dot: width of the thinnest bar, bc: height of the barcode. "wide" labels set
#: the batch number beside the barcode, the others under it. "foot": where the
#: supplier or customer goes on a narrow label ("row": a line of its own). logo:
#: its height, on dispatch labels.
DOTS = 8
DESIGN = {
	"a4-8": dict(p=32, g=16, band=150, bp=14, tag=28, bom=54, item=66, date=42, batch=80, sm=24, dot=3, bc=104, wide=1, logo=44),
	"a4-40": dict(p=14, g=8, band=78, bp=7, tag=13, bom=23, item=27, date=16, batch=36, sm=13, dot=2, bc=56, foot="row"),
	"thermal-100x50": dict(p=20, g=12, band=108, bp=10, tag=24, bom=44, item=54, date=42, batch=76, sm=23, dot=3, bc=92, wide=1, logo=26),
	"thermal-75x50": dict(p=18, g=11, band=112, bp=9, tag=22, bom=42, item=46, date=32, batch=48, sm=20, dot=3, bc=100, foot="side"),
	"thermal-50x25": dict(p=10, g=6, band=56, bp=5, tag=14, bom=22, item=30, date=22, batch=32, sm=15, dot=2, bc=43),
}
DEFAULT_LAYOUT = "a4-8"

#: Printing more than this in one go is almost always a mistake -- a receipt line
#: can carry 14,000 blocks -- so the dialog asks for confirmation past it.
LABEL_WARN_THRESHOLD = 50

SUPPORTED = {"Purchase Receipt": "incoming", "Delivery Note": "outgoing"}


# ---------------------------------------------------------------------------
# Barcode
# ---------------------------------------------------------------------------


def _bars(value: str) -> str:
	"""The Code128 of `value` as a string of 1 (bar) and 0 (space), one per module."""
	if not value:
		return ""
	try:
		import barcode

		return barcode.get("code128", str(value)).build()[0]
	except Exception:
		# A label without a barcode is still a usable label; a traceback instead
		# of a print sheet is not.
		frappe.log_error(frappe.get_traceback(), "iso_compliance: barcode render failed")
		return ""


def code128_svg(value: str) -> str:
	"""An inline <svg> Code128 of `value`, one unit per module, or "" if it cannot
	be drawn. It fills the box it is put in; the number is set in HTML beside it."""
	bars = _bars(value)
	if not bars:
		return ""
	path = "".join(f"M{m.start()} 0h{len(m.group())}v1h-{len(m.group())}z" for m in re.finditer("1+", bars))
	return (f'<svg viewBox="0 0 {len(bars)} 1" preserveAspectRatio="none" shape-rendering="crispEdges">'
	        f'<path d="{path}"/></svg>')


# ---------------------------------------------------------------------------
# Gathering the rows
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_label_rows(doctype: str, name: str) -> list[dict]:
	"""One row per batch on the document, for the quantity dialog.

	A line with no batch is still offered: item, supplier and date identify the
	material usefully even when nothing tracks it by batch. It simply gets no
	barcode, because there is no batch for a scan to resolve to.
	"""
	if doctype not in SUPPORTED:
		frappe.throw(_("{0} does not carry material labels.").format(doctype))
	frappe.has_permission(doctype, "read", doc=name, throw=True)

	child = "Purchase Receipt Item" if doctype == "Purchase Receipt" else "Delivery Note Item"
	lines = frappe.get_all(
		child,
		filters={"parent": name},
		fields=[
			"name",
			"idx",
			"item_code",
			"item_name",
			"qty",
			"batch_no",
			"serial_and_batch_bundle",
		],
		parent_doctype=doctype,
		order_by="idx",
	)

	bundled = _batches_by_bundle({ln.serial_and_batch_bundle for ln in lines if ln.serial_and_batch_bundle})

	rows = []
	for line in lines:
		batches = []
		if line.batch_no:
			batches.append((line.batch_no, line.qty))
		for batch_no, qty in bundled.get(line.serial_and_batch_bundle, []):
			if batch_no and batch_no not in {b for b, _ in batches}:
				batches.append((batch_no, qty))
		if not batches:
			batches = [(None, line.qty)]

		for batch_no, qty in batches:
			rows.append(
				{
					"idx": line.idx,
					"item_code": line.item_code,
					"item_name": line.item_name or line.item_code,
					"batch_no": batch_no,
					"qty": abs(qty or 0),
					# Never derived from the quantity: on this site a single receipt
					# line has reached 14,137 blocks, and labels go on packages.
					"labels": 1,
				}
			)
	return rows


def _batches_by_bundle(bundles: set[str]) -> dict[str, list[tuple[str, float]]]:
	if not bundles:
		return {}
	out: dict[str, list[tuple[str, float]]] = {}
	for entry in frappe.get_all(
		"Serial and Batch Entry",
		filters={"parent": ("in", bundles)},
		fields=["parent", "batch_no", "qty"],
		parent_doctype="Serial and Batch Bundle",
		limit_page_length=0,
	):
		out.setdefault(entry.parent, []).append((entry.batch_no, entry.qty))
	return out


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


@frappe.whitelist()
def render_sheet(doctype: str, name: str, rows, guides: int | str = 0, layout: str = DEFAULT_LAYOUT) -> str:
	"""The full printable HTML: `rows` repeated by each row's label count."""
	if doctype not in SUPPORTED:
		frappe.throw(_("{0} does not carry material labels.").format(doctype))
	frappe.has_permission(doctype, "read", doc=name, throw=True)

	if isinstance(rows, str):
		rows = frappe.parse_json(rows)
	guides = frappe.utils.cint(guides)

	doc = frappe.get_doc(doctype, name)
	header = _incoming_header(doc) if SUPPORTED[doctype] == "incoming" else _outgoing_header(doc)
	outgoing = SUPPORTED[doctype] == "outgoing"
	so_by_idx = _sales_orders_by_idx(doc) if SUPPORTED[doctype] == "outgoing" else {}
	boms = batch_boms({row.get("batch_no") for row in rows or []})
	line_boms = {line.idx: line.get(BOM_FIELD) for line in doc.get("items") or []}
	# a customer's label never asks for a BOM to be written in
	with_bom = set() if outgoing else _items_with_bom({row.get("item_code") for row in rows or []})

	labels = []
	for row in rows or []:
		count = frappe.utils.cint(row.get("labels"))
		if count < 1:
			continue
		context = dict(header)
		context.update(
			{
				"item_name": row.get("item_name") or row.get("item_code"),
				"item_code": row.get("item_code"),
				"batch_no": row.get("batch_no"),
				"bom": boms.get(row.get("batch_no")) or line_boms.get(frappe.utils.cint(row.get("idx"))),
				"bom_missing": row.get("item_code") in with_bom,
			}
		)
		if so_by_idx:
			context["sales_order"] = so_by_idx.get(frappe.utils.cint(row.get("idx"))) or ""
		html = _label_html(context, layout)
		labels.extend([html] * count)

	if not labels:
		frappe.throw(_("Nothing to print: every line was set to zero labels."))

	return _wrap(labels, layout=layout, guides=guides, title=f"{doctype} {name}")


def _incoming_header(doc) -> dict:
	return {
		"party": doc.get("supplier_name") or doc.get("supplier") or "",
		"fact": (_("Received"), _date(doc.get("posting_date"))),
	}


def _outgoing_header(doc) -> dict:
	# po_no is a Small Text and people paste more than a number into it.
	po = (doc.get("po_no") or "").strip().splitlines()
	return {
		"party": doc.get("customer_name") or doc.get("customer") or "",
		"fact": (_("Customer PO"), po[0]) if po else ("", ""),
		"logo": 1,
	}


def _date(value) -> str:
	return formatdate(value, "dd MMM yyyy") if value else ""


def _items_with_bom(items: set[str]) -> set[str]:
	"""The items a BOM should be known for: those that have an active one."""
	return set(frappe.get_all("BOM", filters={"item": ("in", list(items) or [""]), "docstatus": 1, "is_active": 1},
	                          pluck="item", distinct=True))


def _sales_orders_by_idx(doc) -> dict[int, str]:
	return {row.idx: (row.get("against_sales_order") or "") for row in doc.get("items") or []}


def _label_html(ctx: dict, layout: str = DEFAULT_LAYOUT) -> str:
	"""One label. ctx: item_code, item_name, batch_no, bom, bom_missing, fact
	(label and value: the date, or the customer's PO), party, sales_order, logo."""
	esc = frappe.utils.escape_html
	d = DESIGN.get(layout) or DESIGN[DEFAULT_LAYOUT]
	wide = d.get("wide")
	item, batch, bom = ctx.get("item_code") or "", ctx.get("batch_no") or "", ctx.get("bom") or ""
	name = ctx.get("item_name") or ""
	name = "" if name == item else name

	if bom or ctx.get("bom_missing"):
		# a long BOM number breaks before its drawing number, not inside a name
		at = bom.find(" Drg ")
		text = (f"<span>{esc(bom[:at])}&nbsp;</span><span>{esc(bom[at + 1:])}</span>" if at > 7 else esc(bom))
		band = f'<div class="hcc-band{"" if bom else " hcc-empty"}"><b>{esc(_("BOM"))}</b><div class="hcc-bom" data-fit>{text}</div></div>'
	else:
		band = f'<div class="hcc-band"><b>{esc(_("Item"))}</b><div class="hcc-bom" data-fit>{esc(name or item)}</div></div>'
		name = ""

	label, value = ctx.get("fact") or ("", "")
	if ctx.get("logo") and not wide:
		label = _("PO")  # no room for "Customer PO" beside the number
	fact = f'<div class="hcc-fact"><small>{esc(label)}</small><b data-fit>{esc(value)}</b></div>' if value else ""
	foot = " · ".join(x for x in (ctx.get("sales_order"), ctx.get("party")) if x)
	logo = f'<img class="hcc-logo" src="{LOGO}">' if ctx.get("logo") else ""

	# Without a batch the barcode carries the item code, which every such item holds
	# as an Item Barcode (SOP-006 setup), so the scan still resolves.
	bars, svg = len(_bars(batch or item)), code128_svg(batch or item)
	room = LAYOUTS[layout if layout in LAYOUTS else DEFAULT_LAYOUT]["w"] * DOTS - 2 * d["p"]
	if wide and batch:
		room *= 0.65
	# whole printer dots per bar, as many as fit: a bar of 2.6 dots does not scan
	dot = next((n for n in range(d["dot"], 1, -1) if bars * n <= room), 0)
	width = _dots(bars * dot if dot else room)
	barcode = f'<div class="hcc-bc" style="width:{width}">{svg}</div>' if svg else ""

	if wide:
		series = re.fullmatch(r"([A-Za-z]{1,6}-)(\d{3,6})", batch)  # BATCH- small, its number large
		number = (f"<small>{esc(series[1])}</small><b>{esc(series[2])}</b>" if series else f"<b data-fit>{esc(batch)}</b>") if batch else ""
		return f"""<div class="hcc-label">{band}
  <div class="hcc-row"><div class="hcc-id"><b class="hcc-code">{esc(item)}</b><small>{esc(name)}</small></div>{fact}</div>
  <div class="hcc-row hcc-scan">{barcode}<div class="hcc-batch">{number}</div></div>
  {f'<div class="hcc-row hcc-foot"><small>{esc(foot)}</small>{logo}</div>' if foot or logo else ""}
</div>"""

	side = f"<small>{esc(foot or name)}</small>" if d.get("foot") == "side" else ""
	row = f'<div class="hcc-foot"><small>{esc(foot)}</small></div>' if d.get("foot") == "row" and foot else ""
	last = f'<b class="hcc-batch" data-fit>{esc(batch)}</b>{side}' if batch or side else ""
	return f"""<div class="hcc-label">{band}
  <div class="hcc-row"><b class="hcc-code">{esc(item)}</b>{fact}</div>
  <div class="hcc-scan">{barcode}</div>
  {f'<div class="hcc-row hcc-last">{last}</div>' if last else ""}{row}
</div>"""


def _mm(v: float) -> str:
	return f"{v:.3f}".rstrip("0").rstrip(".")


def _dots(n: float) -> str:
	return f"{_mm(n / DOTS)}mm"


def _wrap(labels: list[str], layout: str = DEFAULT_LAYOUT, guides: int = 0, title: str = "Labels") -> str:
	layout = layout if layout in LAYOUTS else DEFAULT_LAYOUT
	lay, d = LAYOUTS[layout], DESIGN[layout]
	w, h = lay["w"], lay["h"]
	u = {k: _dots(v) for k, v in d.items() if isinstance(v, int)}
	if lay.get("sheet"):
		s = SHEETS[layout]
		per_sheet = s["cols"] * s["rows"]
		pages = []
		for page_start in range(0, len(labels), per_sheet):
			page = labels[page_start : page_start + per_sheet]
			# Every label at a fixed place in mm: printers and wkhtmltopdf ignore
			# flex gaps, so the sheet carries its gaps and margins in the numbers.
			cells = "".join(
				f'<div class="hcc-cell" style="left:{_mm(s["margin_side"] + (i % s["cols"]) * (w + s["col_gap"]))}mm;'
				f'top:{_mm(s["margin_top"] + (i // s["cols"]) * (h + s.get("row_gap", 0)))}mm">{label}</div>'
				for i, label in enumerate(page)
			)
			pages.append(f'<div class="hcc-sheet">{cells}</div>')
		body = "".join(pages)
		page_css = f"""
  @page {{ size: A4; margin: 0; }}
  .hcc-sheet {{
    position: relative; width: 210mm; height: 297mm; overflow: hidden;
    page-break-after: always; break-after: page;
  }}
  .hcc-cell {{ position: absolute; width: {w}mm; height: {h}mm; }}
  .hcc-sheet:last-child {{ page-break-after: auto; break-after: auto; }}"""
	else:
		# a roll: every label is its own page of exactly the label's size
		body = "".join(labels)
		page_css = f"""
  @page {{ size: {w}mm {h}mm; margin: 0; }}
  .hcc-label {{ page-break-after: always; break-after: page; }}
  .hcc-label:last-child {{ page-break-after: auto; break-after: auto; }}"""

	guide_css = (
		".hcc-label{outline:0.2mm dashed #bbb;outline-offset:-0.1mm}" if guides else ""
	)

	return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{frappe.utils.escape_html(title)}</title>
<style>
  @font-face {{ font-family: Arimo; font-weight: 400; src: url({FONTS}/arimo-latin-400-normal.woff2); }}
  @font-face {{ font-family: Arimo; font-weight: 700; src: url({FONTS}/arimo-latin-700-normal.woff2); }}
  html,body {{ margin:0; padding:0; background:#fff; }}
  body {{ font-family: Arimo, Arial, Helvetica, sans-serif; color:#000; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .hcc-label {{
    width: {w}mm; height: {h}mm; box-sizing: border-box; padding: {u["p"]};
    overflow: hidden; display: flex; flex-direction: column; gap: {u["g"]};
  }}
  .hcc-label > * {{ flex: none; }}
  .hcc-label b {{ font-weight: 700; line-height: 1; white-space: nowrap; }}
  .hcc-label small {{ font-size: {u["sm"]}; line-height: 1.15; }}
  .hcc-band {{
    height: {u["band"]}; box-sizing: border-box; padding: {u["bp"]} {_dots(d["bp"] * 2)};
    display: flex; align-items: center; gap: {_dots(d["g"] + 4)}; background: #000; color: #fff;
  }}
  .hcc-empty {{ background: #fff; color: #000; border: 0.4mm solid #000; }}
  .hcc-band > b {{ font-size: {u["tag"]}; }}
  .hcc-bom {{ flex: 1; min-width: 0; max-height: 100%; font-size: {u["bom"]}; font-weight: 700; line-height: 1.08; text-wrap: balance; overflow-wrap: anywhere; }}
  .hcc-bom span {{ display: inline-block; }}
  .hcc-row {{ display: flex; justify-content: space-between; align-items: {"flex-start" if d.get("wide") else "baseline"}; gap: {_dots(d["g"] * (2 if d.get("wide") else 1))}; }}
  .hcc-id {{ flex: 1; min-width: 0; }}
  .hcc-id small {{ display: block; margin-top: {_dots(6)}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .hcc-code {{ font-size: {u["item"]}; }}
  .hcc-fact {{ flex: none; max-width: {52 if d.get("wide") else 53}%; display: flex; {"flex-direction: column; align-items: flex-end; gap: " + _dots(4) if d.get("wide") else "align-items: baseline; gap: " + _dots(5)}; }}
  .hcc-fact small {{ flex: none; white-space: nowrap; }}
  .hcc-fact b {{ font-size: {u["date"]}; max-width: 100%; min-width: 0; overflow: hidden; text-overflow: ellipsis; }}
  .hcc-scan {{ margin-top: auto; {"align-items: center" if d.get("wide") else "display: flex; justify-content: center"}; }}
  .hcc-bc {{ flex: none; height: {u["bc"]}; }}
  .hcc-bc svg {{ display: block; width: 100%; height: 100%; }}
  div.hcc-batch {{ min-width: 0; display: flex; flex-direction: column; align-items: flex-end; }}
  .hcc-batch b, b.hcc-batch {{ font-size: {u["batch"]}; max-width: 100%; }}
  .hcc-last {{ align-items: center; gap: {u["g"]}; }}
  .hcc-last b {{ flex: none; {"max-width: 66%; overflow: hidden;" if d.get("foot") == "side" else ""} }}
  .hcc-last small {{ flex: 1; min-width: 0; text-align: right; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
  .hcc-foot {{ align-items: center; }}
  .hcc-foot small {{ display: block; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .hcc-logo {{ flex: none; height: {u.get("logo", 0)}; width: auto; }}
  {page_css}
  {guide_css}
</style></head>
<body>{body}<script>
  // a long BOM, PO or batch number is set smaller until it fits, then the page prints
  document.fonts.ready.then(() => {{
    document.querySelectorAll("[data-fit]").forEach((el) => {{
      let size = parseFloat(getComputedStyle(el).fontSize);
      const least = size * 0.6;
      const box = el.classList.contains("hcc-bom") ? el.parentElement : el;
      const pad = box === el ? 0 : parseFloat(getComputedStyle(box).paddingTop) * 2;
      const over = () => el.scrollWidth > el.clientWidth + 1 || (pad && el.scrollHeight > box.clientHeight - pad + 1);
      while (size > least && over()) el.style.fontSize = (size -= 0.5) + "px";
    }});
    window.print();
  }});
</script></body></html>"""


# ---------------------------------------------------------------------------
# Stock on the shelves
# ---------------------------------------------------------------------------


@frappe.whitelist()
def layouts() -> list[dict]:
	return [{"value": k, "label": _(v["label"]),
	         "per_sheet": SHEETS[k]["cols"] * SHEETS[k]["rows"] if v.get("sheet") else 0}
	        for k, v in LAYOUTS.items()]


def _batch_balances(warehouse=None, item_code=None, batch_no=None) -> list[dict]:
	"""Batch-wise balance per warehouse from the ledger: bundles for current
	entries, the SLE's own batch_no for entries made before bundles existed."""
	cond, args = ["sle.is_cancelled = 0"], {}
	for field, value in (("warehouse", warehouse), ("item_code", item_code)):
		if value:
			cond.append(f"sle.{field} = %({field})s")
			args[field] = value
	where = " and ".join(cond)
	bcond = " and sbe.batch_no = %(batch_no)s" if batch_no else ""
	lcond = " and sle.batch_no = %(batch_no)s" if batch_no else ""
	args["batch_no"] = batch_no
	return frappe.db.sql(
		f"""select item_code, warehouse, batch_no, sum(qty) as qty from (
			select sle.item_code, sle.warehouse, sbe.batch_no, sbe.qty
			from `tabStock Ledger Entry` sle
			join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
			where {where} and ifnull(sbe.batch_no, '') != ''{bcond}
			union all
			select sle.item_code, sle.warehouse, sle.batch_no, sle.actual_qty
			from `tabStock Ledger Entry` sle
			where {where} and ifnull(sle.serial_and_batch_bundle, '') = '' and ifnull(sle.batch_no, '') != ''{lcond}
		) t group by item_code, warehouse, batch_no having abs(sum(qty)) > 0.0001""",
		args,
		as_dict=True,
	)


@frappe.whitelist()
def stock_rows(warehouse: str | None = None, item_group: str | None = None, item_code: str | None = None) -> list[dict]:
	"""One row per item (and batch) in stock, for labelling what is already on the
	shelves. One label each by default; the count is the operator's."""
	frappe.has_permission("Bin", "read", throw=True)
	items = {
		i.name: i
		for i in frappe.get_all(
			"Item",
			filters={"is_stock_item": 1, "disabled": 0, **({"name": item_code} if item_code else {}),
			         **({"item_group": ("descendants of (inclusive)", item_group)} if item_group else {})},
			fields=["name", "item_name", "has_batch_no", "stock_uom", "item_group"],
			limit_page_length=0,
		)
	}
	if not items:
		return []
	rows = []
	bins = frappe.get_all(
		"Bin",
		filters={"actual_qty": (">", 0), "item_code": ("in", list(items)), **({"warehouse": warehouse} if warehouse else {})},
		fields=["item_code", "warehouse", "actual_qty"],
		limit_page_length=0,
	)
	batched = set()
	for b in bins:
		item = items[b.item_code]
		if item.has_batch_no:
			batched.add((b.item_code, b.warehouse))
			continue
		rows.append({"item_code": b.item_code, "item_name": item.item_name, "batch_no": None, "warehouse": b.warehouse,
		             "qty": b.actual_qty, "uom": item.stock_uom, "labels": 1})
	if batched:
		for r in _batch_balances(warehouse=warehouse, item_code=item_code):
			if (r.item_code, r.warehouse) in batched and r.qty > 0:
				item = items[r.item_code]
				rows.append({"item_code": r.item_code, "item_name": item.item_name, "batch_no": r.batch_no,
				             "warehouse": r.warehouse, "qty": r.qty, "uom": item.stock_uom, "labels": 1})
	boms = batch_boms({r["batch_no"] for r in rows})
	for r in rows:
		r["bom_no"] = boms.get(r["batch_no"])
	rows.sort(key=lambda r: (r["warehouse"], r["item_code"], r["batch_no"] or ""))
	return rows


@frappe.whitelist()
def render_stock(rows, layout: str = DEFAULT_LAYOUT, guides: int | str = 0) -> str:
	"""Labels for stock already on the shelves: rows of item, batch, warehouse, count."""
	frappe.has_permission("Bin", "read", throw=True)
	if isinstance(rows, str):
		rows = frappe.parse_json(rows)
	batches = {
		b.name: b
		for b in frappe.get_all(
			"Batch",
			filters={"name": ("in", [r.get("batch_no") for r in rows if r.get("batch_no")] or [""])},
			fields=["name", "supplier", "manufacturing_date", "creation", "reference_doctype", "reference_name", BOM_FIELD],
		)
	}
	receipts = _receipts({b.reference_name for b in batches.values() if b.reference_doctype == "Purchase Receipt"})
	with_bom = _items_with_bom({r.get("item_code") for r in rows or []})
	made_entries = set(frappe.get_all("Stock Entry", pluck="name", filters={
		"purpose": ("in", ("Manufacture", "Repack")),
		"name": ("in", [b.reference_name for b in batches.values() if b.reference_doctype == "Stock Entry"] or [""])}))
	suppliers = {}
	labels = []
	for row in rows or []:
		count = frappe.utils.cint(row.get("labels"))
		if count < 1 or not row.get("item_code"):
			continue
		batch = batches.get(row.get("batch_no"))
		receipt = receipts.get(batch.reference_name) if batch and batch.reference_doctype == "Purchase Receipt" else None
		supplier = (receipt and receipt.supplier) or (batch and batch.supplier)
		if supplier and supplier not in suppliers:
			suppliers[supplier] = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
		made = batch and (batch.reference_doctype == "Work Order" or batch.reference_name in made_entries)
		context = {
			"item_name": row.get("item_name") or frappe.db.get_value("Item", row["item_code"], "item_name"),
			"item_code": row["item_code"],
			"batch_no": row.get("batch_no"),
			"bom": batch and batch.get(BOM_FIELD),
			"bom_missing": row["item_code"] in with_bom,
			"party": suppliers.get(supplier, ""),
			# the date of receipt for a bought-in batch, else when the batch was made
			"fact": (_("Made") if made else _("Received"),
			         _date(receipt.posting_date if receipt else (batch.manufacturing_date or batch.creation)) if batch else ""),
		}
		labels.extend([_label_html(context, layout)] * count)
	if not labels:
		frappe.throw(_("Nothing to print: every line was set to zero labels."))
	return _wrap(labels, layout=layout, guides=guides, title=_("Stock labels"))


def _receipts(names: set[str]) -> dict:
	"""Posting date and supplier of the receipts batches came in on."""
	if not names:
		return {}
	return {
		r.name: r
		for r in frappe.get_all("Purchase Receipt", filters={"name": ("in", list(names))},
		                        fields=["name", "supplier", "posting_date"])
	}


# ---------------------------------------------------------------------------
# Scan: what is this, where is it, where should it be
# ---------------------------------------------------------------------------


@frappe.whitelist()
def lookup(code: str) -> dict:
	"""Everything Stores needs from one scanned label."""
	from erpnext.stock.utils import scan_barcode

	frappe.has_permission("Bin", "read", throw=True)
	code = (code or "").strip()
	if not code:
		return {}
	hit = scan_barcode(code) or {}
	item_code, batch_no = hit.get("item_code"), hit.get("batch_no")
	if not item_code and frappe.db.exists("Item", code):
		item_code = code
	if not item_code:
		return {"found": False, "code": code}

	item = frappe.db.get_value("Item", item_code, ["item_name", "item_group", "stock_uom", "has_batch_no", "image"], as_dict=True)
	company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	# where it lives: the item's default warehouse, else its group's, else the site's
	home = frappe.db.get_value("Item Default", {"parent": item_code, "company": company}, "default_warehouse")
	if not home:
		home = frappe.db.get_value("Item Default", {"parent": item.item_group, "parenttype": "Item Group", "company": company},
		                           "default_warehouse")
	if not home:
		home = frappe.db.get_single_value("Stock Settings", "default_warehouse")

	if batch_no:
		where = [{"warehouse": r.warehouse, "qty": r.qty} for r in _batch_balances(item_code=item_code, batch_no=batch_no)]
	else:
		where = [{"warehouse": b.warehouse, "qty": b.actual_qty}
		         for b in frappe.get_all("Bin", filters={"item_code": item_code, "actual_qty": ("!=", 0)},
		                                 fields=["warehouse", "actual_qty"], order_by="actual_qty desc")]

	# stock waiting in Inspection Required belongs where its inspection sends it
	from iso_compliance.overrides.inspection_flow import _is_inspection_warehouse

	inspection = []
	if any(_is_inspection_warehouse(w["warehouse"]) for w in where):
		inspection = _waiting_lots(item_code, batch_no)
	batch = frappe.db.get_value("Batch", batch_no, ["supplier", "manufacturing_date", "expiry_date", "reference_doctype",
	                                                  "reference_name", BOM_FIELD], as_dict=True) if batch_no else None
	return {
		"found": True,
		"code": code,
		"item_code": item_code,
		"item_name": item.item_name,
		"item_group": item.item_group,
		"uom": item.stock_uom,
		"batch_no": batch_no,
		"batch": batch,
		"home": home,
		"where": where,
		"inspection": inspection,
	}


def _waiting_lots(item_code, batch_no) -> list[dict]:
	"""Receipts and Manufacture entries holding this item in Inspection Required,
	with where each lot goes and how far it has got: not inspected, inspection
	started, or inspected with its transfer drafted but not yet posted."""
	from iso_compliance.overrides.inspection_flow import _is_inspection_warehouse, _row_batch, waiting

	parents = set()
	for dt, child, field in (("Purchase Receipt", "Purchase Receipt Item", "warehouse"),
	                         ("Stock Entry", "Stock Entry Detail", "t_warehouse")):
		for r in frappe.get_all(child, filters={"item_code": item_code, "docstatus": 1, field: ("like", "Inspection Required%")},
		                        fields=["parent", field], order_by="creation desc", limit=50):
			if _is_inspection_warehouse(r.get(field)):
				parents.add((dt, child, r.parent))
	out = []
	for dt, child, name in sorted(parents):
		for r in waiting(dt, name):
			if r["item_code"] != item_code:
				continue
			if batch_no:
				src = frappe.db.get_value(child, r["row"], ["batch_no", "serial_and_batch_bundle"], as_dict=True)
				if _row_batch(src) != batch_no:
					continue
			transfer = r["inspection"] and frappe.db.get_value("Quality Inspection", r["inspection"], "custom_transfer_entry")
			if r["state"] == "done" and (not transfer or frappe.db.get_value("Stock Entry", transfer, "docstatus") == 1):
				continue  # released and moved
			out.append(dict(r, reference_type=dt, reference_name=name, transfer=transfer))
	return out
