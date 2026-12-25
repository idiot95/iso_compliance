# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-004 (Abdeali, 25 Dec 2026): the yearly feedback request goes to all customers together
from the no-reply address, to every contact, and the answers are put together."""

from frappe.utils import now_datetime

from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text


def execute():
	start = now_datetime()
	reseed_sop_text(names=["HCCPL/QMS/SOP-004"], commit=False, note="The yearly feedback request goes to all customers "
		"together from the no-reply address, and all answers are put together.")
	_stamp_authority(start)
