# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-007 Rev 02 (3 Dec 2026): the Production Lead plans (there is no
Production Manager), and the readiness check ERPNext cannot enforce is removed."""

from iso_compliance.seed.controlled_documents import reseed_sop_text


def execute():
	reseed_sop_text(
		names=["HCCPL/QMS/SOP-007"],
		note="Production Lead plans and schedules; readiness check step removed.",
		commit=False,
	)
