# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-013 Rev 05 (Abdeali, 25 Dec 2026): an NCR needs no approval; the Managing Director
decides the disposition only for scrap, a concession or a Critical issue. REG-009 names
its approval column to match."""

from frappe.utils import now_datetime

from iso_compliance.patches import register_fixes_2026_12_25
from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text


def execute():
	start = now_datetime()
	reseed_sop_text(names=["HCCPL/QMS/SOP-013"], commit=False, note="The NCR needs no approval. The Engineer decides the "
		"disposition; the Managing Director decides it for scrap, a concession or a Critical issue.")
	register_fixes_2026_12_25.execute()  # writes only what differs from the seed
	_stamp_authority(start)
