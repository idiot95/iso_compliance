// An Issue raised through Report Issue is laid out as steps, using the form's own
// parts and nothing drawn by hand:
//   - the first tab is the Overview: Frappe's form dashboard carries a progress
//     bar and one indicator per step (who, and when), above what was reported;
//   - each step is one of the form's own tabs, marked with an icon: a tick once
//     filed, a pencil on the current one;
//   - the line above the tabs (the form's own message) says whose turn it is;
//   - what was answered at each filed step is a card in the form's own timeline
//     (engine.timeline), next to the emails, so the history reads in one place.
// The answers are the Issue's own fields and Save is Frappe's own. The dark
// button files the step and hands the Issue on (iso_compliance/issues/engine.py).
// An Issue typed in by hand or received by email keeps the plain form.

frappe.provide("iso_compliance.issue_steps");

(function () {
	const st = iso_compliance.issue_steps;
	const ENGINE = "iso_compliance.issues.engine.";
	const MAIL = "iso_compliance.issues.mail.";
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

	// Standard Issue fields that say nothing about a reported issue.
	st.NOISE = ["priority", "issue_split_from", "service_level_section", "response", "additional_info",
		"section_break_19", "custom_sales_order", "custom_root_cause"];

	st.styles = function () {
		if (document.getElementById("ri-form-styles")) return;
		const css = `
	.ri-form .form-tabs .ri-step { display: inline-flex; align-items: center; gap: 6px; }
	.ri-form .form-tabs .ri-step .icon { width: 15px; height: 15px; stroke-width: 2.75; }
	.ri-form .form-tabs .ri-step--done .icon { stroke: var(--green-600); }
	.ri-form .form-tabs .ri-step--now .icon { stroke: var(--orange-600); }
	.ri-form .form-tabs .ri-step--now { font-weight: 600; color: var(--text-color); }
	.ri-form .form-tabs .ri-step--todo { color: var(--text-muted); }
	.ri-plain .form-tabs-list { display: none; }
	.ri-form .ri-pane--todo .form-section:not(:first-child) { display: none; }
	/* a named group is one block: no line between its rows, one line under it */
	.ri-form .ri-pane .form-section.ri-joined { border-bottom: 0; }
	.ri-form .ri-pane .form-section.ri-headless > .section-body { padding-top: 0; }
	.ri-form .ri-pane .form-section:first-child > .section-body { padding-top: 12px; }
	.ri-form .ri-pane .form-section { padding-bottom: 6px; }
	.ri-form .ri-pane .form-section .section-head { font-size: var(--text-lg); font-weight: 600; color: var(--text-color);
		padding-top: 18px; }
	.ri-form .ri-tip { display: inline-flex; align-items: center; justify-content: center; width: 15px; height: 15px; margin-left: 5px;
		border-radius: 50%; border: 1px solid var(--gray-500); color: var(--text-muted); font-size: 10px; font-weight: 600;
		line-height: 1; cursor: help; vertical-align: 1px; }
	.ri-form .ri-tip:hover, .ri-form .ri-tip:focus { color: var(--text-color); border-color: var(--text-color); outline: none; }
	.ri-form .page-head .standard-actions .btn { white-space: nowrap; flex-shrink: 0; }
	.ri-form .page-head .title-area { min-width: 0; }
	.ri-form .ri-guide { font-size: var(--text-sm); color: var(--text-muted); line-height: 1.7; }
	.ri-form .ri-guide b { color: var(--text-color); font-weight: 500; }
	/* the one line that opens a step: icon and fact, icon and fact */
	/* who has the step (or filed it) and when: small, at the right, out of the way of the questions */
	.ri-form .ri-facts { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 4px 18px; font-size: var(--text-sm); color: var(--text-muted); }
	.ri-form .ri-facts span { display: inline-flex; align-items: center; gap: 5px; }
	.ri-iconbtn { display: inline-flex; align-items: center; gap: 6px; }
	.ri-iconbtn .icon { stroke-width: 2.25; }
	.ri-form .ri-facts b { font-weight: 500; color: var(--text-color); }
	/* Overview: one row per step */
	.ri-form .ri-steps { margin: 0 -4px; }
	.ri-form .ri-steps__row { display: flex; align-items: center; gap: 12px; padding: 9px 4px; border-top: 1px solid var(--border-color); }
	.ri-form .ri-steps__row:first-child { border-top: 0; }
	.ri-form .ri-steps__row[data-tab] { cursor: pointer; }
	.ri-form .ri-steps__row[data-tab]:hover { background: var(--subtle-fg); border-radius: var(--border-radius); }
	.ri-form .ri-steps__mark { width: 22px; height: 22px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
		flex-shrink: 0; background: var(--gray-100); color: var(--text-muted); font-size: var(--text-xs); font-weight: 600; }
	.ri-form .ri-steps__mark .icon { width: 13px; height: 13px; stroke-width: 3; }
	.ri-form .ri-steps__row--done .ri-steps__mark { background: var(--green-100); }
	.ri-form .ri-steps__row--done .ri-steps__mark .icon { stroke: var(--green-700); }
	.ri-form .ri-steps__row--now .ri-steps__mark { background: var(--orange-100); }
	.ri-form .ri-steps__row--now .ri-steps__mark .icon { stroke: var(--orange-700); }
	.ri-form .ri-steps__row--late .ri-steps__mark { background: var(--red-100); }
	.ri-form .ri-steps__row--late .ri-steps__mark .icon { stroke: var(--red-700); }
	.ri-form .ri-steps__name { flex: 0 0 30%; min-width: 0; font-weight: 500; color: var(--text-color); }
	.ri-form .ri-steps__row--todo .ri-steps__name { font-weight: 400; color: var(--text-muted); }
	.ri-form .ri-steps__who { flex: 1; min-width: 0; display: flex; align-items: center; gap: 6px; font-size: var(--text-sm);
		color: var(--text-color); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
	.ri-form .ri-steps__who.text-muted { color: var(--text-muted); }
	.ri-form .ri-steps__when { flex-shrink: 0; font-size: var(--text-sm); color: var(--text-muted); white-space: nowrap; }
	.ri-form .ri-steps__row--late .ri-steps__when { color: var(--red-600); font-weight: 500; }
	.ri-form .ri-steps__act { flex-shrink: 0; width: 64px; text-align: right; }
	@media (max-width: 767px) {
		.ri-form .ri-steps__row { flex-wrap: wrap; row-gap: 2px; }
		.ri-form .ri-steps__name { flex: 1 1 auto; }
		.ri-form .ri-steps__who { flex: 1 0 100%; order: 3; padding-left: 34px; }
		.ri-form .ri-steps__act { width: auto; }
	}
	.ri-form .ri-note, .ri-mail .ri-note { font-size: var(--text-sm); color: var(--text-muted); }
	.ri-form .ri-note, .ri-mail .ri-note { margin: 4px 0 0; }
	.ri-form .control-label.ri-reqd::after { content: " *"; color: var(--red-500); }
	.ri-form .ri-card, .ri-mail .ri-card { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 10px 12px;
		margin-bottom: 8px; display: flex; justify-content: space-between; gap: 12px; align-items: center; }
	.ri-form .ri-card--on, .ri-mail .ri-card--on { border-color: var(--text-color); }
	.ri-card .ri-card__sub { font-size: var(--text-sm); color: var(--text-muted); overflow-wrap: anywhere; }
	.ri-mail .ri-thread-tools { display: flex; gap: 8px; margin: 8px 0; flex-wrap: wrap; }
	.ri-mail .ri-thread-tools input { max-width: 320px; }
	.ri-email__title { font-size: var(--text-base); font-weight: 600; color: var(--text-color); overflow-wrap: anywhere; }
	.ri-email__sub { font-size: var(--text-sm); color: var(--text-muted); overflow-wrap: anywhere; margin-top: 2px; }
	.ri-email__tools { display: flex; gap: 8px; flex-shrink: 0; flex-wrap: wrap; justify-content: flex-end; }
	.ri-mail .ri-thread { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); overflow: hidden; margin-bottom: 12px; }
	.ri-mail .ri-thread--on { border-color: var(--text-color); }
	.ri-mail .ri-thread__head { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 12px;
		background: var(--subtle-fg); }
	.ri-mail .ri-thread__list { max-height: 170px; overflow-y: auto; }
	.ri-mail .ri-thread__count, .ri-mail .ri-thread__none { padding: 6px 12px; font-size: var(--text-sm); color: var(--text-muted);
		border-top: 1px solid var(--border-color); }
	.ri-mail .ri-msg { padding: 8px 12px; border-top: 1px solid var(--border-color); font-size: var(--text-sm); }
	.ri-mail .ri-msg__top { display: flex; justify-content: space-between; gap: 8px; color: var(--text-color); }
	.ri-mail .ri-msg__top span { color: var(--text-muted); white-space: nowrap; }
	.ri-mail .ri-msg__text { color: var(--text-muted); overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 2;
		-webkit-box-orient: vertical; overflow: hidden; }
	.ri-mail .ri-sign { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap;
		font-size: var(--text-sm); color: var(--text-muted); margin: -4px 0 12px; }
	.ri-mail .ri-docs { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); overflow: hidden; margin-bottom: 12px; }
	.ri-mail .ri-docs__head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; padding: 10px 12px;
		background: var(--subtle-fg); }
	.ri-mail .ri-docs__head span { font-size: var(--text-sm); color: var(--text-muted); }
	.ri-mail .ri-doc { display: flex; align-items: center; gap: 10px; padding: 10px 12px; margin: 0; border-top: 1px solid var(--border-color);
		cursor: pointer; font-weight: 400; }
	.ri-mail .ri-doc input { margin: 0; flex-shrink: 0; }
	.ri-mail .ri-doc__main { flex: 1; min-width: 0; }
	.ri-mail .ri-doc__name { font-weight: 500; color: var(--text-color); }
	.ri-mail .ri-doc__sub { font-size: var(--text-sm); color: var(--text-muted); }
	.ri-mail .ri-doc--off { cursor: default; }
	.ri-mail .ri-doc--off .ri-doc__name { color: var(--text-muted); }
	.ri-mail .ri-doc--on { background: var(--subtle-accent); }
	.ri-mail .ri-pv { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); overflow: hidden; }
	.ri-mail .ri-pv__head { display: flex; justify-content: space-between; gap: 8px; padding: 8px 12px; font-size: var(--text-sm);
		background: var(--subtle-fg); border-bottom: 1px solid var(--border-color); overflow-wrap: anywhere; }
	.ri-mail .ri-pv__frame { width: 100%; height: 440px; border: 0; background: var(--white); display: block; }
	@media (min-width: 992px) {
		.ri-mail .form-section .form-column:first-child:not(:last-child) { flex: 0 0 56%; max-width: 56%; }
		.ri-mail .form-section .form-column:last-child:not(:first-child) { flex: 0 0 44%; max-width: 44%; }
	}
	.ri-form table.ri-actions { width: 100%; font-size: var(--text-sm); }
	.ri-form table.ri-actions th { color: var(--text-muted); font-weight: 500; padding: 6px 8px; background: var(--subtle-fg); }
	.ri-form table.ri-actions td { padding: 8px; border-top: 1px solid var(--border-color); vertical-align: middle; }
	`;
		$("<style>").attr("id", "ri-form-styles").text(css).appendTo("head");
	};

	st.plain = function (frm) {
		$(frm.wrapper).removeClass("ri-form").addClass("ri-plain");
	};

	st.icon = (name) => frappe.utils.icon(name, "sm");
	st.day = (v) => (v ? moment(v).format("D MMM") : "");

	// a tab's label: a tick once filed, a pencil on the current step
	st.mark = function ($link, state, label) {
		const icon = state === "done" ? st.icon("check") : state === "now" ? st.icon("pencil") : "";
		$link.removeClass("ri-step--done ri-step--now ri-step--todo").addClass(`ri-step--${state}`)
			.html(`<span class="ri-step">${icon}${esc(label)}</span>`);
	};

	// The Overview: the form's own dashboard. A progress bar for the route, then
	// one row per step: done, current or to come; who did it, has it or will
	// get it; when. The Issue Owner assigns any step from its row, ahead of time.
	st.overview = function (frm, state) {
		const dash = frm.dashboard;
		const steps = state.steps.filter((s) => s.key !== "closed");
		const cur = steps.find((s) => s.status === "current");
		const late = cur && cur.due && moment(cur.due).isBefore(moment(), "day");
		dash.progress_area.body.empty();
		dash._progress_map = {};
		dash.stats_area_row.empty();
		dash.stats_area.hide();
		dash.add_progress(__("Progress"), steps.map((s) => ({
			title: __(s.label), width: 100 / steps.length + "%",
			progress_class: s.status === "done" ? "progress-bar-success" : s.status !== "current" ? "bg-transparent"
				: late ? "progress-bar-danger" : "progress-bar-warning",
		})), cur ? __("Step {0} of {1}: {2}", [cur.idx, state.total, __(cur.label)]) : __("All {0} steps are done", [state.total]));

		const person = (user, name) => (user ? `${frappe.avatar(user, "avatar-xs")}<span>${esc(name)}</span>` : `<span>${esc(name)}</span>`);
		const rows = steps.map((s) => {
			const now = s.status === "current";
			const kind = s.status === "done" ? "done" : now ? (late ? "late" : "now") : "todo";
			const mark = s.status === "done" ? st.icon("check") : now ? st.icon("pencil") : s.idx;
			const who = s.status === "done" ? person(s.by_user, s.by)
				: now ? person((s.owners || [])[0], s.owner_names)
				: s.plan ? person(s.plan_user, s.plan) : `<span>${esc(__(s.owner_label || ""))}</span>`;
			const when = s.status === "done" ? st.day(s.on) : now && s.due ? __("due {0}", [st.day(s.due)]) : "";
			const act = s.kind ? `<button type="button" class="btn btn-default btn-xs ri-assign" data-key="${s.key}">${
				now || s.plan ? __("Change") : __("Assign")}</button>` : "";
			return `<div class="ri-steps__row ri-steps__row--${kind}" ${s.tab ? `data-tab="${s.tab}"` : ""}>
				<span class="ri-steps__mark">${mark}</span>
				<span class="ri-steps__name">${esc(s.key === "log" ? __("Reported") : __(s.label))}</span>
				<span class="ri-steps__who ${s.status === "pending" && !s.plan ? "text-muted" : ""}">${who}</span>
				<span class="ri-steps__when">${esc(when)}</span>
				<span class="ri-steps__act">${act}</span></div>`;
		}).join("");
		dash.parent.find(".ri-steps-section").remove();
		const $body = dash.add_section(`<div class="ri-steps">${rows}</div>`, __("Steps"), "custom ri-steps-section");
		// straight under the progress bar, above the Connections
		$body.closest(".form-dashboard-section").insertAfter(dash.progress_area.body.closest(".form-dashboard-section"));
		$body.find(".ri-steps__row[data-tab]").on("click", (e) => {
			if (!$(e.target).closest(".ri-assign").length) frm.layout.select_tab($(e.currentTarget).data("tab"));
		});
		$body.find(".ri-assign").on("click", (e) => st.assign(frm, state, steps.find((s) => s.key === $(e.currentTarget).data("key"))));
	};

	// A step's rows are separate form sections (three fields to a row): draw one
	// line under the whole named group, not one under every row.
	st.join_sections = function (frm) {
		const shown = (el) => el.style.display !== "none" && !el.classList.contains("hide-control");
		$(frm.wrapper).find(".ri-pane .form-section").each((i, el) => {
			const next = $(el).nextAll(".form-section").filter((j, x) => shown(x)).first();
			el.classList.toggle("ri-headless", !el.querySelector(".section-head"));
			el.classList.toggle("ri-joined", !!next.length && !next.find(".section-head").length);
		});
	};

	// Pick the person for a step from its row on the Overview.
	st.assign = async function (frm, state, s) {
		const now = s.status === "current";
		const value = now ? (s.owners || [])[0] : s.plan_user;
		const note = [__("Usually {0}. Type a name, designation or department.", [__(s.owner_label)]),
			now ? __("They get the step now.") : __("They get it when the Issue reaches it, and keep this kind of step on this Issue.")];
		if (state.reassign && state.reassign.whole && now) note.push(__("This is the Issue Owner's own step: whoever takes it becomes the Issue Owner."));
		const user = await st.pick(__("Assign {0}", [__(s.label)]), state.people[s.kind] || [], value, __("Assign"), note.join(" "));
		if (!user || user === value) return;
		if (frm.is_dirty()) await frm.save();
		await frappe.xcall(ENGINE + "assign", { issue: frm.doc.name, step: s.key, user }, "POST", { freeze: true });
		frappe.show_alert({ message: __("{0} will be done by {1}", [__(s.label),
			((state.people[s.kind] || []).find((o) => o.value === user) || {}).label || user]), indicator: "green" });
		frm.__ri_opened = null;
		frm.reload_doc();
	};

	st.tip = function (frm, fieldname, text) {
		const field = frm.fields_dict[fieldname];
		if (!field || !text) return;
		const $label = field.$wrapper.find(".control-label").first();
		if (!$label.length) return;
		field.$wrapper.find(".ri-tip").remove();
		// hover on a desktop, tap on a phone
		$('<span class="ri-tip" tabindex="0" role="button">i</span>')
			.attr("title", __(text)).attr("aria-label", __(text))
			.insertAfter($label)
			.tooltip({ trigger: "hover focus", placement: "top", container: "body" });
	};

	st.render = function (frm, state) {
		if (!frm.layout || !frm.layout.tabs) return;
		st.styles();
		$(frm.wrapper).addClass("ri-form").removeClass("ri-plain");
		frm.layout.show_message();
		frm.layout.show_message(`<div>${esc(state.headline.text)}</div>`, state.headline.color, true);
		frm.toggle_display(st.NOISE, false);
		// ERPNext's own Close and Create > Task would step around the route.
		frm.remove_custom_button(__("Close"));
		frm.remove_custom_button(__("Reopen"));
		frm.remove_custom_button(__("Task"), __("Create"));
		const guide = frm.fields_dict.custom_disposition_help;
		if (guide) guide.$wrapper.addClass("ri-guide");

		const cur = state.steps.find((s) => s.key === state.current);
		const mine = state.can_act && cur ? cur : null;
		const open_fields = mine ? mine.fields.map((f) => f.fieldname) : [];

		// who may type where: only the current step, only its owner
		state.all_fields.forEach((fn) => {
			const field = frm.fields_dict[fn];
			if (!field) return;
			frm.set_df_property(fn, "read_only", open_fields.includes(fn) ? 0 : 1);
			field.$wrapper.find(".control-label").removeClass("ri-reqd");
		});
		if (mine) {
			mine.fields.forEach((f) => {
				const field = frm.fields_dict[f.fieldname];
				const must = f.reqd || (f.must && frappe.utils.eval(f.must.replace(/^eval:/, ""), { doc: frm.doc }));
				if (field && must) field.$wrapper.find(".control-label").addClass("ri-reqd");
			});
			if (state.ca_forced) {
				["custom_ca_needed", "custom_ca_reason"].forEach((fn) => frm.set_df_property(fn, "read_only", 1));
			}
		}
		// an (i) beside every step field: what it is, and where it shows or what it changes
		state.steps.forEach((s) => s.fields.forEach((f) => st.tip(frm, f.fieldname, f.tip)));

		// what was reported is fixed once it is reported
		["subject", "status", "customer", "issue_type", "description", "custom_severity", "custom_batch", "custom_qty_affected"]
			.forEach((fn) => frm.set_df_property(fn, "read_only", 1));

		// the tabs
		frm.layout.tabs[0].tab_link.find(".nav-link").html(`<span class="ri-step">${st.icon("list")}${__("Overview")}</span>`);
		st.overview(frm, state);
		state.steps.forEach((s) => {
			if (!s.tab) return;
			const tab = frm.layout.tabs.find((t) => t.df.fieldname === s.tab);
			if (!tab) return;
			const tab_state = s.status === "done" ? "done" : s.status === "current" ? "now" : "todo";
			st.mark(tab.tab_link.find(".nav-link"), tab_state, __(s.label));

			// the person once the step has one, the role until then
			const whose = s.owner_names ? `${s.owner_names}${s.owner_label ? ` (${__(s.owner_label)})` : ""}` : __("the {0}", [__(s.owner_label || "owner")]);
			const $intro = frm.fields_dict[s.intro] && frm.fields_dict[s.intro].$wrapper;
			if (!$intro) return;
			// a step that has not started shows what it is, not an empty form
			tab.wrapper.addClass("ri-pane").toggleClass("ri-pane--todo", tab_state === "todo");
			const fact = (icon, text) => (text ? `<span>${st.icon(icon)}${text}</span>` : "");
			const facts = tab_state === "done"
				? fact("check", `<b>${esc(s.by || "")}</b>`) + fact("calendar", esc(st.day(s.on)))
				: tab_state === "now"
					? fact("user", `<b>${esc(whose)}</b>`) + fact("calendar", s.due ? esc(__("due {0}", [st.day(s.due)])) : "")
					: fact("user", esc(whose)) + fact("clock", esc(__("opens when the Issue reaches this step")));
			const notes = [];
			if (s.help && tab_state !== "done") notes.push(esc(__(s.help)));
			if (tab_state === "now" && state.ca_forced) notes.push(__("Corrective Action Needed is set to Yes for you: {0}", [esc(state.ca_forced)]));
			$intro.html(`<div class="ri-facts">${facts}</div>${notes.map((n) => `<p class="ri-note">${n}</p>`).join("")}`);
			if (st.MAILS[s.key]) st.mail_line(frm, state, s, tab_state, $intro);
			if (s === mine && s.create) {
				$(`<button type="button" class="btn btn-default btn-sm" style="margin-top:8px">${__("Create {0}", [__(s.create)])}</button>`)
					.appendTo($intro)
					.on("click", () => frappe.new_doc(s.create, { supplier: frm.doc.custom_supplier, asset: frm.doc.custom_asset, failure_date: frm.doc.creation }));
			}
		});

		// The actions table is ERPNext's own child table: name its first column
		// for what it holds here, and leave out the notes column.
		const grid = frm.fields_dict.custom_actions && frm.fields_dict.custom_actions.grid;
		if (grid && !grid.__ri) {
			grid.__ri = true;
			grid.update_docfield_property("problem", "label", __("Action"));
			grid.update_docfield_property("resolution", "in_list_view", 0);
			grid.update_docfield_property("problem", "columns", 4);
			grid.reset_grid && grid.reset_grid();
		}

		// on the NCR and the RCA and CAPA step the customer can be emailed, with the reports
		frm.remove_custom_button(__("Email Customer"));
		if (mine && state.complaint && state.mail_steps.includes(mine.key)) {
			frm.add_custom_button(__("Email Customer"), () => st.compose(frm, state, mine.key))
				.prepend(st.icon("send")).addClass("ri-iconbtn");
		}

		// the Issue Owner can give the current step to someone else who can do it
		frm.remove_custom_button(__("Reassign"));
		if (state.reassign && state.reassign.options.length) {
			frm.add_custom_button(__("Reassign"), () => st.reassign(frm, state.reassign, cur));
		}
		st.actions(frm, state, "custom_actions_html");
		st.actions(frm, state, "custom_check_actions_html");

		// The dark button files the step (saving first); Save, or Ctrl+S, keeps
		// what is typed. Frappe swaps in its own Save as soon as the form is edited,
		// so the buttons are put back after every edit.
		st.join_sections(frm);
		frm.__ri_buttons = () => {
			if (!frm.doc.custom_steps) return;
			if (mine) {
				// an email step is written and sent in the Email Customer popup
				if (st.MAILS[mine.key]) frm.page.set_primary_action(__("Write Email"), () => st.compose(frm, state, mine.key));
				else frm.page.set_primary_action(__(mine.action || "Done"), () => st.file(frm, mine));
				frm.page.set_secondary_action(__("Save"), () => frm.save());
			} else {
				frm.page.clear_primary_action();
				frm.page.clear_secondary_action();
			}
		};
		frm.__ri_buttons();
		if (!frm.__ri_bound) {
			frm.__ri_bound = true;
			// an answer that shows or hides a field moves where a group's line goes
			$(frm.wrapper).on("dirty", () => setTimeout(() => { frm.__ri_buttons && frm.__ri_buttons(); st.join_sections(frm); }, 0));
		}

		// Opens on the current step the first time this Issue is shown.
		if (frm.__ri_opened !== frm.doc.name + ":" + state.current) {
			frm.__ri_opened = frm.doc.name + ":" + state.current;
			const last = state.steps.filter((s) => s.tab).pop();
			// whoever has the step lands on its questions; everyone else on the Overview
			frm.layout.select_tab(mine && cur.tab ? cur.tab : frm.layout.tabs[0].df.fieldname);
		}
	};

	st.file = async function (frm, step) {
		if (frm.is_dirty()) await frm.save();
		if (frm.is_dirty()) return; // the save was refused
		// the first time a kind of step comes up, the person filing picks who gets it
		const h = await frappe.xcall(ENGINE + "handover", { issue: frm.doc.name, step: step.key });
		let assignee = null;
		if (h && h.ask) {
			assignee = await st.pick(__("Who does the next step: {0}?", [__(h.step)]), h.options, h.default, __(step.action || "Done"),
				__("Usually {0}.", [__(h.kind)]) + " " + (h.copied ? __("They are copied (CC) on this email, so they are on the customer's thread.")
					: __("They keep this kind of step on this Issue.")));
			if (!assignee) return;
		}
		const r = await frappe.xcall(ENGINE + "complete_step", { issue: frm.doc.name, step: step.key, assignee }, "POST", { freeze: true });
		st.sent_alert(r && r.mail, r.owner ? __("Handed over: {0} is now with {1}", [__(r.step), r.owner_name || r.owner]) : __("Issue closed"));
		frm.__ri_opened = null;
		frm.reload_doc();
	};

	// One question: which person. Resolves to the user picked, or null if closed.
	st.pick = function (title, options, value, action, note) {
		return new Promise((resolve) => {
			let picked = null;
			const d = new frappe.ui.Dialog({
				title,
				// everyone with a login; type to search by name, designation or department
				fields: [{ fieldname: "user", fieldtype: "Autocomplete", label: __("Assign To"), reqd: 1, options, default: value,
					description: note }],
				primary_action_label: action,
				primary_action(values) { picked = values.user; d.hide(); },
			});
			d.onhide = () => resolve(picked);
			d.show();
		});
	};

	st.reassign = async function (frm, info, cur) {
		const now = cur && cur.owners && cur.owners[0];
		const user = await st.pick(__("Reassign {0}", [__(info.step)]), info.options, now, __("Reassign"),
			__("Usually {0}.", [__(info.kind)]) + (info.whole ? " " + __("This is the Issue Owner's own step: whoever takes it becomes the Issue Owner.") : ""));
		if (!user || user === now) return;
		if (frm.is_dirty()) await frm.save();
		await frappe.xcall(ENGINE + "reassign", { issue: frm.doc.name, user }, "POST", { freeze: true });
		frappe.show_alert({ message: __("{0} is now with {1}", [__(info.step), (info.options.find((o) => o.value === user) || {}).label || user]), indicator: "green" });
		frm.__ri_opened = null;
		frm.reload_doc();
	};

	// ------------------------------------------------------ email the customer
	// Every email to the customer is written in one popup (st.compose), laid out
	// like the Shipment's Email Dispatch Documents: the thread and the message on
	// the left, the reports to attach on the right. Email Reply and Outcome are
	// emails, so sending files the step; on the NCR and the RCA and CAPA tab the
	// email is optional and files nothing.
	st.MAILS = {
		email: { to: "custom_reply_to", cc: "custom_reply_cc", attachment: "custom_reply_attachment", message: "custom_reply_message" },
		outcome: { cc: "custom_outcome_cc", attachment: "custom_outcome_attachment", message: "custom_outcome_message" },
	};
	// reports ticked when the popup opens (those not filled yet stay unticked)
	st.TICKED = { email: [], ncr: ["ncr"], rca: ["rca", "capa"], outcome: ["ncr", "rca", "capa"] };

	st.file_name = (url) => decodeURIComponent(String(url || "").split("/").pop());

	// Which thread the email goes into, or how it goes when there is none.
	st.route = function (frm, state) {
		const d = frm.doc;
		const m = state.mail;
		if (d.custom_thread_conversation) {
			return { title: __("Reply in “{0}”", [d.custom_thread_subject || __("(no subject)")]),
				sub: __("To everyone on the thread: {0}", [d.custom_thread_people || d.custom_customer_email || ""]) };
		}
		const to = d.custom_reply_to || d.custom_customer_email || __("the customer's contact");
		if (m.outlook) return { title: __("New email"), sub: m.connected ? __("To {0}", [to]) : __("Connect Outlook to reply in the customer's own thread.") };
		return { title: __("New email to {0}", [to]),
			sub: m.outgoing ? __("Sent from the site's own email account: Outlook is not set up here.")
				: __("This site cannot send email: the message is recorded on the Issue, not sent.") };
	};

	st.connect = function (frm, state, $w) {
		if (!state.mail.outlook || state.mail.connected) return;
		$(`<button type="button" class="btn btn-default btn-sm">${__("Connect Outlook")}</button>`).appendTo($w)
			.on("click", async () => { window.location = await frappe.xcall(MAIL + "connect_url", { issue: frm.doc.name }); });
	};

	// Email Reply and Outcome have no questions on the tab: the email is written
	// in the popup, and once sent it is in the timeline below like any email.
	st.mail_line = function (frm, state, step, tab_state, $intro) {
		const map = st.MAILS[step.key];
		const mine = state.can_act && state.current === step.key;
		const written = !!$("<div>").html(frm.doc[map.message] || "").text().trim();
		const text = tab_state === "done" ? __("Sent. The email is under Activity, below.")
			: tab_state === "todo" ? ""
			: written ? __("A draft is saved. Open it to finish and send.")
			: __("This step is an email to the customer, in their own thread.");
		if (text) $intro.append(`<p class="ri-note">${text}</p>`);
		if (!mine) return;
		const $row = $(`<div class="ri-email__tools" style="justify-content:flex-start; margin-top:10px"></div>`).appendTo($intro);
		$(`<button type="button" class="btn btn-primary btn-sm ri-iconbtn">${st.icon("send")}${written ? __("Open Email") : __("Write Email")}</button>`)
			.appendTo($row).on("click", () => st.compose(frm, state, step.key));
		st.connect(frm, state, $row);
	};

	st.sent_alert = function (mail, text) {
		const how = !mail ? "" : mail.via === "outlook" ? __("Sent in the customer's Outlook thread.")
			: mail.via === "frappe" ? __("Emailed from the site's own email account.")
			: __("Recorded on the Issue, not emailed: this site cannot send email.");
		const files = mail && (mail.attached || []).length ? __("Attached: {0}.", [mail.attached.join(", ")]) : "";
		frappe.show_alert({ message: [how, files, text].filter(Boolean).join(" "), indicator: mail && !mail.sent ? "orange" : "green" }, 8);
	};

	st.compose = async function (frm, state, key) {
		if (frm.is_dirty()) await frm.save();
		if (frm.is_dirty()) return; // the save was refused
		const doc = frm.doc;
		const m = state.mail;
		const map = st.MAILS[key];
		const step = state.steps.find((s) => s.key === key);
		// sending Email Reply or Outcome files the step, so it also says who is next
		const h = map ? await frappe.xcall(ENGINE + "handover", { issue: doc.name, step: key, check: 0 }) : null;
		const reports = state.documents || [];
		const draft = (frm.__ri_draft || {})[key] || {};
		const ticked = draft.docs || st.TICKED[key] || [];
		const two = reports.some((x) => x.available);
		let sign = await frappe.xcall(MAIL + "signature");
		const signed = (html) => (sign ? `${html || ""}<br><div class="ri-signature">${sign}</div>` : html || "");
		const blank = (html) => !$("<div>").html(html || "").text().trim();

		const fields = [
			{ fieldtype: "HTML", fieldname: "convo" },
			{ fieldtype: "HTML", fieldname: "threads" },
			{ fieldtype: "Data", fieldname: "to", label: __("To"), default: map && map.to ? doc[map.to] : "", hidden: 1,
				description: __("The customer's email address. Only a new email needs it.") },
			{ fieldtype: "Data", fieldname: "cc", label: __("CC"), default: map ? doc[map.cc] : draft.cc,
				description: h && h.ask && h.copied ? __("Whoever you assign the next step to is copied for you.") : "" },
			{ fieldtype: "Text Editor", fieldname: "message", label: __("Message"), reqd: 1,
				default: blank(map ? doc[map.message] : draft.message) ? signed("") : map ? doc[map.message] : draft.message },
			{ fieldtype: "HTML", fieldname: "sign" },
			{ fieldtype: "Attach", fieldname: "attachment", label: __("Attach a file"),
				default: map ? doc[map.attachment] : draft.attachment },
		];
		if (h && h.ask) {
			fields.push({ fieldtype: "Autocomplete", fieldname: "assignee", label: __("After sending, assign {0} to", [__(h.step)]), reqd: 1,
				options: h.options, default: h.default,
				description: __("Usually {0}. They keep this kind of step on this Issue.", [__(h.kind)]) });
		}
		if (two) fields.push({ fieldtype: "Column Break" }, { fieldtype: "HTML", fieldname: "docs" }, { fieldtype: "HTML", fieldname: "preview" });

		const picked = () => (two ? d.fields_dict.docs.$wrapper.find("input:checked").map((i, el) => $(el).data("key")).get() : []);
		const keep = async (v) => {
			if (!map) {
				frm.__ri_draft = Object.assign(frm.__ri_draft || {}, { [key]: { cc: v.cc, message: v.message, attachment: v.attachment, docs: picked() } });
				return true;
			}
			Object.entries(map).forEach(([k, fn]) => { frm.doc[fn] = v[k] || ""; });
			frm.dirty();
			await frm.save();
			return !frm.is_dirty();
		};
		const d = new frappe.ui.Dialog({
			title: doc.customer ? __("Email Customer: {0}", [doc.customer_name || doc.customer]) : __("Email Customer"),
			size: two ? "extra-large" : "large",
			fields,
			primary_action_label: map ? __(step.action) : __("Send Email"),
			async primary_action(v) {
				if (!doc.custom_thread_conversation && key === "email" && m.connected && !v.to) {
					frappe.msgprint(__("Pick the customer's email thread, or enter To for a new email."));
					return;
				}
				const docs = JSON.stringify(picked());
				d.get_primary_btn().prop("disabled", true);
				try {
					if (map) {
						if (!(await keep(v))) return;
						const r = await frappe.xcall(ENGINE + "complete_step",
							{ issue: doc.name, step: key, assignee: v.assignee || null, docs }, "POST", { freeze: true, freeze_message: __("Sending...") });
						st.sent_alert(r.mail, r.owner ? __("Handed over: {0} is now with {1}", [__(r.step), r.owner_name || r.owner]) : __("Issue closed"));
						frm.__ri_opened = null;
					} else {
						const r = await frappe.xcall(ENGINE + "send_mail", { issue: doc.name, step: key, message: v.message, cc: v.cc || null,
							docs, attachment: v.attachment || null }, "POST", { freeze: true, freeze_message: __("Sending...") });
						st.sent_alert(r, "");
						if (frm.__ri_draft) delete frm.__ri_draft[key];
					}
					d.sent = true;
					d.hide();
					frm.reload_doc();
				} finally {
					d.get_primary_btn().prop("disabled", false);
				}
			},
		});
		if (map) d.set_secondary_action_label(__("Save Draft")), d.set_secondary_action(async () => { if (await keep(d.get_values(true))) d.hide(); });
		d.$wrapper.addClass("ri-mail");
		// on the optional emails, closing keeps what was typed until the page reloads
		if (!map) d.onhide = () => { if (!d.sent) keep(d.get_values(true)); };

		// your own signature, saved once for every email box (the User's Email Signature)
		const signature = () => {
			const $w = d.fields_dict.sign.$wrapper.html(`<div class="ri-sign"><span>${sign ? __("Your signature is added to a new message.") : __("No signature saved yet.")}</span>
				<span class="ri-email__tools"></span></div>`);
			const $tools = $w.find(".ri-email__tools");
			if (sign) {
				$(`<button type="button" class="btn btn-default btn-xs">${__("Insert Signature")}</button>`).appendTo($tools)
					.on("click", () => d.set_value("message", signed(d.get_value("message"))));
			}
			$(`<button type="button" class="btn btn-default btn-xs">${sign ? __("Edit Signature") : __("Add Signature")}</button>`).appendTo($tools)
				.on("click", () => {
					const e = new frappe.ui.Dialog({
						title: __("Your email signature"),
						fields: [{ fieldtype: "Text Editor", fieldname: "html", default: sign,
							description: __("Saved on your user. Used in every email box in the ERP that adds a signature.") }],
						primary_action_label: __("Save"),
						async primary_action(v) {
							const had = !sign;
							sign = await frappe.xcall(MAIL + "signature", { html: v.html || "" });
							e.hide();
							signature();
							if (had && sign && blank(d.get_value("message"))) d.set_value("message", signed(""));
							frappe.show_alert({ message: __("Signature saved"), indicator: "green" });
						},
					});
					e.show();
				});
		};
		// the head of the popup: the thread this email goes into, and what was said so far
		const convo = () => {
			const route = st.route(frm, state);
			const can_pick = key === "email" && m.connected;
			const $w = d.fields_dict.convo.$wrapper.html(`<div class="ri-thread ${doc.custom_thread_conversation ? "ri-thread--on" : ""}">
				<div class="ri-thread__head"><div><div class="ri-email__title">${esc(route.title)}</div>
					<div class="ri-email__sub">${esc(route.sub)}</div></div><div class="ri-email__tools"></div></div>
				<div class="ri-thread__list"></div></div>`);
			frappe.xcall(MAIL + "thread", { issue: doc.name }).then((t) => {
				const rows = (t && t.messages) || [];
				const $list = $w.find(".ri-thread__list");
				if (!rows.length) {
					$list.html(`<div class="ri-thread__none">${__("No emails on this thread yet.")}</div>`);
					return;
				}
				$list.html(`<div class="ri-thread__count">${rows.length === 1 ? __("1 email so far") : __("{0} emails so far", [rows.length])}
					${t.source === "issue" ? " · " + __("recorded on this Issue") : ""}</div>` + rows.map((x) => `<div class="ri-msg">
					<div class="ri-msg__top"><b>${esc(x.from)}</b><span>${esc(frappe.datetime.str_to_user(x.on))}${x.files ? " · " + __("with attachments") : ""}</span></div>
					<div class="ri-msg__text">${esc(x.preview)}</div></div>`).join(""));
				$list.scrollTop($list.get(0).scrollHeight);
			});
			const $tools = $w.find(".ri-email__tools");
			st.connect(frm, state, $tools);
			if (can_pick) {
				$(`<button type="button" class="btn btn-default btn-xs">${doc.custom_thread_conversation ? __("Change") : __("Find the thread")}</button>`)
					.appendTo($tools).on("click", () => search());
			}
			d.set_df_property("to", "hidden", key === "email" && !doc.custom_thread_conversation && (m.connected || !m.outlook) ? 0 : 1);
		};
		const $pick = d.fields_dict.threads.$wrapper;
		const choose = async (thread) => {
			const values = await frappe.xcall(MAIL + "choose_thread", { issue: doc.name, thread: thread ? JSON.stringify(thread) : null });
			Object.assign(frm.doc, values);
			$pick.empty();
			convo();
		};
		const search = async (query) => {
			$pick.html(`<p class="ri-note">${__("Looking in Outlook...")}</p>`);
			let r;
			try {
				r = await frappe.xcall(MAIL + "find_threads", { issue: doc.name, query: query || null });
			} catch {
				$pick.html(`<p class="ri-note">${__("Outlook could not be searched.")}</p>`);
				return;
			}
			const cards = r.threads.map((t, i) => `<div class="ri-card"><div><div><b>${esc(t.subject)}</b> <span class="text-muted">· ${esc(t.from_name)} · ${esc(frappe.datetime.str_to_user(t.received).slice(0, 10))}</span></div>
				<div class="ri-card__sub">${esc(t.preview)}</div></div>
				<button type="button" class="btn btn-default btn-xs ri-pick" data-i="${i}">${__("Reply here")}</button></div>`).join("");
			$pick.html(`<div class="ri-thread-tools"><input type="text" class="form-control input-sm" placeholder="${__("Search Outlook: subject, sender or PO number")}" value="${esc(query || "")}">
				<button type="button" class="btn btn-default btn-sm ri-search">${__("Search")}</button>
				<button type="button" class="btn btn-default btn-sm ri-new">${__("New email instead")}</button></div>
				${cards || `<p class="ri-note">${__("No conversation found for {0}.", [esc(r.searched_for.join(", "))])}</p>`}`);
			$pick.find(".ri-search").on("click", () => search($pick.find("input").val().trim()));
			$pick.find("input").on("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); search(e.target.value.trim()); } });
			$pick.find(".ri-new").on("click", () => choose(null));
			$pick.find(".ri-pick").on("click", (e) => choose(r.threads[cint($(e.currentTarget).data("i"))]));
		};

		if (two) {
			const url = (x) => "/printview?doctype=Issue&name=" + encodeURIComponent(doc.name) + "&format="
				+ encodeURIComponent(state.report_format) + "&parts=" + x.key + "&no_letterhead=0";
			const $docs = d.fields_dict.docs.$wrapper.html(`<div class="ri-docs"><div class="ri-docs__head"><b>${__("Attach reports")}</b>
				<span>${__("Each goes as its own PDF.")}</span></div>
				${reports.map((x) => `<label class="ri-doc ${x.available ? "" : "ri-doc--off"}">
					<input type="checkbox" data-key="${x.key}" ${x.available && ticked.includes(x.key) ? "checked" : ""} ${x.available ? "" : "disabled"}>
					<div class="ri-doc__main"><div class="ri-doc__name">${esc(x.label)}</div><div class="ri-doc__sub">${esc(x.about)}</div></div>
					${x.available ? `<button type="button" class="btn btn-default btn-xs ri-doc__view" data-key="${x.key}">${__("Preview")}</button>`
						: `<span class="indicator-pill gray">${__("Not filled yet")}</span>`}</label>`).join("")}</div>`);
			const $pv = d.fields_dict.preview.$wrapper;
			const show = (x) => {
				$docs.find(".ri-doc").removeClass("ri-doc--on").filter((i, el) => $(el).find("input").data("key") === x.key).addClass("ri-doc--on");
				$pv.html(`<div class="ri-pv"><div class="ri-pv__head"><b>${esc(x.file)}</b>
					<a href="${esc(url(x))}" target="_blank" rel="noopener">${__("Open in new tab")} ↗</a></div>
					<iframe class="ri-pv__frame" src="${esc(url(x))}"></iframe></div>`);
			};
			$docs.find(".ri-doc__view").on("click", (e) => { e.preventDefault(); show(reports.find((x) => x.key === $(e.currentTarget).data("key"))); });
			const first = reports.find((x) => x.available && ticked.includes(x.key)) || reports.find((x) => x.available);
			if (first) show(first);
		}
		d.show();
		convo();
		signature();
		if (key === "email" && m.connected && !doc.custom_thread_conversation && !doc.custom_reply_to) search();
	};

	// ------------------------------------------------- the corrective actions
	st.actions = function (frm, state, fieldname) {
		const field = frm.fields_dict[fieldname];
		if (!field) return;
		const rows = frm.doc.custom_actions || [];
		if (!rows.length) {
			field.$wrapper.html(`<p class="ri-note">${__("No actions yet. They are listed at RCA and CAPA.")}</p>`);
			return;
		}
		const cur = state.steps.find((s) => s.key === state.current);
		const body = rows.map((r) => {
			const may = r.status !== "Completed" && (r.responsible === frappe.session.user || (state.can_act && cur));
			return `<tr><td>${r.idx}</td><td>${esc($("<div>").html(r.problem || "").text())}</td>
				<td>${esc(frappe.user.full_name(r.responsible))}</td><td>${esc(frappe.datetime.str_to_user(r.completion_by) || "")}</td>
				<td>${r.status === "Completed" ? `<span class="indicator-pill green">${__("Completed")}</span>`
					: may ? `<button type="button" class="btn btn-default btn-xs ri-done" data-idx="${r.idx}">${__("Mark Completed")}</button>`
					: `<span class="indicator-pill orange">${__("Open")}</span>`}</td></tr>`;
		}).join("");
		field.$wrapper.html(`<table class="ri-actions"><thead><tr><th>${__("No.")}</th><th>${__("Action")}</th><th>${__("Responsible")}</th>
			<th>${__("Completion By")}</th><th>${__("Status")}</th></tr></thead><tbody>${body}</tbody></table>`);
		field.$wrapper.find(".ri-done").on("click", async (e) => {
			if (frm.is_dirty()) await frm.save();
			await frappe.xcall(ENGINE + "mark_action_done", { issue: frm.doc.name, idx: $(e.currentTarget).data("idx") });
			frm.reload_doc();
		});
	};

	frappe.ui.form.on("Issue", {
		refresh(frm) {
			if (frm.is_new() || !frm.doc.custom_steps) return st.plain(frm);
			const name = frm.doc.name;
			frappe.xcall(ENGINE + "get_state", { issue: name }).then((state) => {
				if (state && frm.doc.name === name) st.render(frm, state);
			});
		},
	});
})();
