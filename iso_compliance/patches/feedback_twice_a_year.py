# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-004 (Abdeali, 26 Dec 2026): customer feedback goes out twice a year, by itself, on a
link open for 30 days that colleagues can also answer on."""

from frappe.utils import now_datetime

from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text


def execute():
	start = now_datetime()
	reseed_sop_text(names=["HCCPL/QMS/SOP-004"], commit=False, note="Customer feedback is asked for twice a year and sent "
		"automatically. Colleagues can answer on the same link, and answers from another email domain are marked.")
	_stamp_authority(start)
