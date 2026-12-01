# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The 18 SOPs as redrafted on 30 Nov - 1 Dec 2026 (HCCPL_SOP_Redraft_2026-12-01):
shorter, one line per step, and in line with what ERPNext does, Report Issue
included. Written over the site's SOPs from the seed."""

from iso_compliance.seed.controlled_documents import reseed_sop_text


def execute():
	reseed_sop_text(note="Redraft 1 Dec 2026: simpler and shorter, in line with ERPNext (Report Issue for complaints, NCRs and corrective actions).", commit=False)
