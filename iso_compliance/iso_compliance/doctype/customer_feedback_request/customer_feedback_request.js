// SOP-004: one round of customer feedback as a wizard. The form's tabs are the steps, drawn like
// the Techno-Commercial Review's. Once sent, the Customers tab is the tracking screen.
const CFR = "iso_compliance.feedback.";
const CFR_TYPES = { Rating: __("Rating 1 to 6"), "Yes or No": __("Yes or no"), "Choose One": __("Choose one"), Written: __("Written answer") };
const cfr_esc = (s) => frappe.utils.escape_html(String(s == null ? "" : s));
const cfr_open = (frm) => ["Draft", "Scheduled"].includes(frm.doc.status);
const cfr_call = (method, args) => frappe.call({ method: CFR + method, args, type: "POST", freeze: true }).then((r) => r.message);
const CFR_STEPS = ["tab_round", "tab_customers", "tab_questions", "tab_email", "tab_review"];
const cfr_seen = (frm) => (frm.doc.steps_seen || "").split(",").filter(Boolean);
const cfr_choices = (q) => (q.options || "").split("\n").map((c) => c.trim()).filter(Boolean);

frappe.ui.form.on("Customer Feedback Request", {
	setup(frm) {
		cfr_styles();
		$(frm.wrapper).addClass("cfr-form");
	},

	async refresh(frm) {
		const manager = ["System Manager", "Sales Manager"].some((r) => frappe.user.has_role(r));
		if (frm.is_new() && !(frm.doc.questions || []).length && !frm.__cfr_new) {
			frm.__cfr_new = true;
			const { message: start } = await frappe.call(CFR + "new_round");
			frm.clear_table("questions");
			start.questions.forEach((q) => frm.add_child("questions", q));
			if (!frm.doc.message) frm.set_value("message", start.message);
			frm.__cfr_new = false;
		}
		const name = frm.doc.name;
		frm.__cfr = (await frappe.call(CFR + "wizard", { name: frm.is_new() ? null : name })).message;
		if (frm.doc.name !== name) return;
		const open = cfr_open(frm);
		if (!open) frm.disable_form();
		frm.toggle_display("recipients", open && !!frm.doc.supplied_until);
		frm.toggle_display("use_for_later", open);
		if (manager) cfr_buttons(frm);
		frm.add_custom_button(__("See Results"), () => frappe.set_route("query-report", "Customer Feedback Summary", { round: name }));
		cfr_render(frm);
		if (!open && frm.doc.status !== "Cancelled") cfr_track(frm);
		else if (frm.__cfr_step !== name) {
			frm.__cfr_step = name;
			if (!frm.__cfr_moving) cfr_open_on(frm, "tab_round");
		}
	},

	on_tab_change: (frm) => frm.__cfr && cfr_open_on(frm),
	title: (frm) => cfr_render(frm),
	send_on: (frm) => cfr_render(frm),
	kind(frm) {
		frm.set_value("repeat_every", frm.doc.kind === "Planned" ? "Every 6 months" : "Does not repeat");
		frm.set_value("use_for_later", frm.doc.kind === "Planned" ? 1 : 0);
		cfr_render(frm);
	},
	repeat_every: (frm) => cfr_render(frm),
	after_save: (frm) => cfr_render(frm),
});

frappe.ui.form.on("Customer Feedback Recipient", {
	send: (frm) => cfr_render(frm),
	email: (frm) => cfr_render(frm),
});

// ------------------------------------------------------------------ steps

function cfr_steps(frm) {
	const d = frm.doc;
	const ticked = (d.recipients || []).filter((r) => r.send && r.email);
	const next = frm.__cfr && d.kind === "Ad hoc" && d.status === "Draft" ? frm.__cfr.next : null;
	const later = d.send_on && d.send_on > frappe.datetime.get_today();
	const questions = d.questions || [];
	return {
		later,
		next,
		ticked,
		steps: [
			{ tab: "tab_round", label: __("Round"), left: [!d.title && __("a name"), d.kind === "Planned" && !d.send_on && __("the send date")] },
			{ tab: "tab_customers", label: __("Customers"), left: [frm.is_new() && __("save the round"), !frm.is_new() && !ticked.length && (d.supplied_until ? __("a customer with an email address") : __("make the customer list"))] },
			{ tab: "tab_questions", label: __("Questions"), left: [!questions.length && __("at least one question"), questions.some((q) => !(q.question || "").trim()) && __("text for every question")] },
			{ tab: "tab_email", label: __("Email"), left: [!d.subject && __("a subject")] },
			{ tab: "tab_review", label: cfr_open(frm) || d.status === "Cancelled" ? __("Review") : __("Results"), left: [next && !d.next_round && __("what happens to the next planned round"), next && d.next_round === "Other" && !d.next_round_date && __("its new date")] },
		].map((s) => ({ ...s, left: s.left.filter(Boolean) })),
	};
}

function cfr_render(frm) {
	if (!frm.layout || !frm.layout.tabs || !frm.__cfr) return;
	const { steps, next, ticked, later } = cfr_steps(frm);
	const open = cfr_open(frm);
	const seen = cfr_seen(frm);
	const here = frm.layout.tabs.find((t) => t.is_active());
	const ticks = !open || frm.doc.status === "Scheduled";
	const k = steps.findIndex((s) => s.left.length);
	const unseen = ticks ? -1 : steps.findIndex((s) => !seen.includes(s.tab));
	steps.forEach((s, i) => {
		const tab = frm.layout.tabs.find((t) => t.df.fieldname === s.tab);
		if (!tab) return;
		const state = ticks || (seen.includes(s.tab) && !s.left.length && tab !== here) ? "done" : tab === here ? "now" : "todo";
		tab.tab_link.find(".nav-link").removeClass("cfr-step--done cfr-step--now cfr-step--todo").addClass(`cfr-step--${state}`)
			.html(`<span class="cfr-step"><span class="cfr-step__dot">${state === "done" ? "✓" : i + 1}</span>${s.label}</span>`);
	});
	frm.layout.show_message();
	if (open) {
		const line = !frm.__cfr.mailbox
			? [__("The mailbox {0} is not connected to ERPNext yet. Everything can be prepared; sending waits for its Email Account.", [frm.__cfr.no_reply]), "orange"]
			: k >= 0 ? [__("Step {0} of 5 · {1}: still needed: {2}.", [k + 1, steps[k].label, steps[k].left.join(", ")]), "orange"]
			: frm.doc.status === "Scheduled" ? [__("Scheduled. It goes out by itself on {0} at 10.", [frappe.datetime.str_to_user(frm.doc.send_on)]), "blue"]
			: unseen >= 0 && unseen < 4 ? [__("Step {0} of 5 · {1}: not opened yet.", [unseen + 1, steps[unseen].label]), "blue"]
			: [__("Everything is ready. Send it, or schedule it, on the Review step."), "green"];
		frm.layout.show_message(`<div>${line[0]}</div>`, line[1], true);
	}
	cfr_customers(frm);
	cfr_questions(frm);
	cfr_email(frm);
	if (open || frm.doc.status === "Cancelled") cfr_review(frm, { steps, next, ticked, later });
	steps.forEach((s, i) => cfr_nav(frm, s.tab, i, steps));
}

// Opens a step, or notes the one just opened. A step counts as seen once opened; that is kept with the next save.
function cfr_open_on(frm, tab) {
	// selecting the tab that is already open would only scroll the page
	if (tab && !frm.layout.tabs.find((t) => t.df.fieldname === tab).is_active()) frm.layout.select_tab(tab);
	const here = frm.layout.tabs.find((t) => t.is_active());
	if (!here || !cfr_open(frm)) return;
	if (!cfr_seen(frm).includes(here.df.fieldname)) frm.doc.steps_seen = CFR_STEPS.filter((t) => t === here.df.fieldname || cfr_seen(frm).includes(t)).join(",");
	cfr_render(frm);
}

// Back and Next at the foot of each step; Next saves.
function cfr_nav(frm, tab, i, steps) {
	const pane = frm.layout.tabs.find((t) => t.df.fieldname === tab).wrapper;
	if (!cfr_open(frm)) return void pane.find(".cfr-nav").remove();
	// drawn once: leaving a field redraws the step, and a button replaced under the pointer loses its click
	if (pane.find(".cfr-nav").length) return;
	const $nav = $('<div class="cfr-nav"></div>').appendTo(pane);
	const go = (n) => {
		cfr_open_on(frm, steps[n].tab);
		frappe.utils.scroll_to(0);
	};
	if (i) $(`<button class="btn btn-default btn-sm">${__("Back")}</button>`).appendTo($nav).on("click", () => go(i - 1));
	if (i < 4)
		$(`<button class="btn btn-primary btn-sm cfr-next">${__("Next: {0}", [steps[i + 1].label])}</button>`).appendTo($nav).on("click", async () => {
			frm.__cfr_moving = true; // the first save gives the round its name: do not go back to step 1
			frm.dirty(); // the step just seen is saved too
			await frm.save().catch(() => {});
			frm.__cfr_moving = false;
			if (frm.is_dirty() || frm.is_new()) return;
			frm.__cfr_step = frm.doc.name;
			if (i === 0 && !frm.doc.supplied_until) await cfr_list(frm);
			go(i + 1);
		});
}

// ------------------------------------------------------------------ customers

async function cfr_list(frm) {
	await cfr_call("refresh_list", { name: frm.doc.name });
	await frm.reload_doc();
}

function cfr_customers(frm) {
	const $w = frm.get_field("customers_html").$wrapper;
	if (!cfr_open(frm)) return;
	const d = frm.doc;
	if (!d.supplied_until) {
		const when = d.send_on && d.kind === "Planned" ? __("ERPNext makes the list by itself a week before the send date. You can make it now too.") : __("The list holds every customer supplied to since the last round.");
		$w.html(`<p>${when}</p>`);
	} else {
		const rows = d.recipients || [];
		const as = (r) => r.company || r.customer;
		const all = new Set(rows.map(as));
		const reached = new Set(rows.filter((r) => r.send && r.email).map(as));
		const none = [...all].filter((c) => !rows.some((r) => as(r) === c && r.email));
		const together = [...all].map((c) => [c, (rows.find((r) => as(r) === c).covers || "").split("\n").filter(Boolean)]).filter(([c, of]) => of.length > 1);
		const lately = (frm.__cfr.lately || []).filter((e) => rows.some((r) => r.email === e && !r.send));
		const note = (title, text) => `<div class="cfr-note"><b>${title}</b><br>${text}</div>`;
		$w.html(`
			<p>${__("Customers supplied to from {0} to {1}: {2}. {3} will get the email. Every address gets one email.", [
				frappe.datetime.str_to_user(frappe.datetime.add_days(d.supplied_from, 1)), frappe.datetime.str_to_user(d.supplied_until), `<b>${all.size}</b>`, `<b>${reached.size}</b>`])}</p>
			${all.size ? "" : `<p>${__("Nobody has been supplied to since the last round.")}</p>`}
			${together.length ? note(__("Asked as one, with their figures added together"), together.map(([c, of]) => `${cfr_esc(c)}: ${of.map(cfr_esc).join(", ")}`).join("<br>")) : ""}
			${none.length ? note(__("Left out until you add an address below"), `${none.map(cfr_esc).join(", ")}<br><span class="text-muted">${__("They have no address, or only one that another customer in the list has too. If they belong together, give them the same Parent Company.")}</span>`) : ""}
			${lately.length ? note(__("Unticked: another round emailed them in the last 30 days"), lately.map(cfr_esc).join(", ")) : ""}
			${frm.__cfr.stale ? `<div class="cfr-note">${__("Another round was sent after this list was made. Refresh the list and check it again.")}</div>` : ""}`);
	}
	if (frm.is_new() || !frm.__cfr.manager) return;
	$(`<button class="btn btn-default btn-sm cfr-gap">${d.supplied_until ? __("Refresh List") : __("Make the List")}</button>`).appendTo($w).on("click", async () => {
		if (frm.is_dirty()) await frm.save();
		await cfr_list(frm);
		cfr_open_on(frm, "tab_customers");
	});
	$(`<a class="btn btn-default btn-sm cfr-gap" target="_blank" rel="noopener" href="/app/customer">${__("Set Parent Companies")}</a>`).appendTo($w);
	$(`<p class="text-muted">${__("Companies that are managed together, for example Adani: choose the same Parent Company on each Customer, then refresh the list. They are asked as one.")}</p>`).appendTo($w);
}

// ------------------------------------------------------------------ the question builder

function cfr_questions(frm) {
	const $w = frm.get_field("questions_html").$wrapper;
	const qs = frm.doc.questions || [];
	const open = cfr_open(frm) && frm.__cfr.manager;
	if (!open) {
		$w.html(`<div class="cfr-preview">${cfr_page(qs)}</div>`);
		return;
	}
	const card = (q, i) => `
		<div class="cfr-pair" data-name="${cfr_esc(q.name)}">
			<div class="cfr-q">
				<div class="cfr-q__bar">
					<span class="cfr-grip" title="${__("Drag to move")}">${frappe.utils.icon("drag", "sm")}</span>
					<span class="text-muted cfr-q__no">${i + 1}</span>
					<button class="btn btn-xs btn-default" data-do="up" ${i ? "" : "disabled"} aria-label="${__("Move up")}">↑</button>
					<button class="btn btn-xs btn-default" data-do="down" ${i < qs.length - 1 ? "" : "disabled"} aria-label="${__("Move down")}">↓</button>
					<button class="btn btn-xs btn-default" data-do="copy">${__("Copy")}</button>
					<button class="btn btn-xs btn-default" data-do="remove">${__("Delete")}</button>
				</div>
				<input class="form-control" data-f="question" value="${cfr_esc(q.question)}" placeholder="${__("Question the customer sees")}" aria-label="${__("Question")}">
				<div class="cfr-q__two">
					<select class="form-control" data-f="answer_type" aria-label="${__("Answer")}">${Object.entries(CFR_TYPES).map(([v, l]) => `<option value="${v}" ${q.answer_type === v ? "selected" : ""}>${l}</option>`).join("")}</select>
					<div class="cfr-q__ticks">
						<label><input type="checkbox" data-f="required" ${q.required ? "checked" : ""}> ${__("Must answer")}</label>
						${q.answer_type === "Written" ? "" : `<label><input type="checkbox" data-f="comment" ${q.comment ? "checked" : ""}> ${__("Comment box")}</label>`}
					</div>
				</div>
				${q.answer_type === "Choose One" ? `<textarea class="form-control" rows="3" data-f="options" placeholder="${__("Choices, one on each line")}" aria-label="${__("Choices")}">${cfr_esc(q.options)}</textarea>` : ""}
			</div>
			<div class="cfr-see">${cfr_ask(q)}</div>
		</div>`;
	$w.html(`<div class="cfr-pair cfr-pair--head text-muted"><div>${__("Your questions")}</div><div>${__("What the customer sees")}</div></div>
		<div class="cfr-list">${qs.map(card).join("")}</div><button class="btn btn-default btn-sm" data-do="add">${__("Add Question")}</button>`);

	const row = (el) => qs.find((q) => q.name === $(el).closest(".cfr-pair").data("name"));
	const order = (names) => {
		frm.doc.questions = names.map((n) => qs.find((q) => q.name === n));
		frm.doc.questions.forEach((q, i) => (q.idx = i + 1));
		done();
	};
	const done = () => {
		frm.dirty();
		cfr_render(frm);
	};
	$w.off(".cfr");
	// typing changes the preview only: redrawing the cards would take the cursor away
	$w.on("input.cfr", "[data-f]", function () {
		row(this)[this.dataset.f] = this.type === "checkbox" ? (this.checked ? 1 : 0) : this.value;
		frm.dirty();
		$(this).closest(".cfr-pair").find(".cfr-see").html(cfr_ask(row(this)));
	});
	$w.on("change.cfr", "[data-f]", function () {
		if (this.dataset.f === "answer_type") done();
	});
	$w.on("click.cfr", "[data-do]", function () {
		const what = this.dataset.do;
		const names = qs.map((q) => q.name);
		const q = what === "add" ? null : row(this);
		const i = q ? names.indexOf(q.name) : -1;
		if (what === "up" || what === "down") {
			names.splice(i, 1);
			names.splice(i + (what === "up" ? -1 : 1), 0, q.name);
			return order(names);
		}
		if (what === "remove") {
			frappe.model.clear_doc(q.doctype, q.name);
			frm.doc.questions = qs.filter((x) => x !== q);
			frm.doc.questions.forEach((x, n) => (x.idx = n + 1));
			return done();
		}
		const from = q || { question: "", answer_type: "Rating", options: "", required: 1, comment: 1 };
		const added = frm.add_child("questions", {
			question: q ? __("{0} (copy)", [from.question]) : "", answer_type: from.answer_type, options: from.options, required: from.required, comment: from.comment,
		});
		if (q) {
			names.splice(i + 1, 0, added.name);
			frm.doc.questions = names.map((n) => (n === added.name ? added : qs.find((x) => x.name === n)));
			frm.doc.questions.forEach((x, n) => (x.idx = n + 1));
		}
		done();
		frm.get_field("questions_html").$wrapper.find(`[data-name="${added.name}"] [data-f="question"]`).trigger("focus");
	});
	window.Sortable.create($w.find(".cfr-list").get(0), {
		handle: ".cfr-grip",
		animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 150,
		onEnd: () => order($w.find(".cfr-list .cfr-pair").map((n, el) => $(el).data("name")).get()),
	});
}

function cfr_ask(q) {
	const box = (list, tall) => `<div class="cfr-scale ${tall ? "cfr-scale--tall" : ""}">${list.map((c) => `<span>${cfr_esc(c)}</span>`).join("")}</div>`;
	const answer = { Rating: () => box([1, 2, 3, 4, 5, 6]), "Yes or No": () => box([__("Yes"), __("No")]), "Choose One": () => box(cfr_choices(q), true), Written: () => `<div class="cfr-line cfr-line--tall"></div>` }[q.answer_type];
	return `<b>${cfr_esc(q.question) || __("(question)")}</b>${q.required ? "" : ` <small>(${__("optional")})</small>`}${answer ? answer() : ""}${q.comment && q.answer_type !== "Written" ? `<div class="cfr-line">${__("Comment (optional)")}</div>` : ""}`;
}

const cfr_page = (qs) => `<div class="cfr-preview__top">${__("How did we do?")}</div><div class="cfr-preview__in">${qs.map((q) => `<div class="cfr-preview__q">${cfr_ask(q)}</div>`).join("")}</div>`;

// ------------------------------------------------------------------ email and review

function cfr_email(frm) {
	const $w = frm.get_field("email_html").$wrapper.empty();
	if (frm.is_new()) return void $w.html(`<p class="text-muted">${__("Save the round to see the email.")}</p>`);
	const show = async () => {
		if (frm.is_dirty() && cfr_open(frm)) await frm.save();
		const { message: html } = await frappe.call(CFR + "preview", { name: frm.doc.name });
		const logo = "/assets/iso_compliance/images/hcc-wordmark.jpg";
		const d = new frappe.ui.Dialog({ title: __("The Email"), size: "large" });
		$('<iframe class="cfr-mail" sandbox=""></iframe>').attr("title", __("The Email")).attr("srcdoc", html.replace(/embed='[^']*'/, `src='${logo}'`)).appendTo(d.body);
		d.show();
	};
	$(`<button class="btn btn-default btn-sm cfr-gap">${__("See the Email")}</button>`).appendTo($w).on("click", show);
	$(`<a class="btn btn-default btn-sm cfr-gap" target="_blank" rel="noopener" href="/customer-feedback?preview=${encodeURIComponent(frm.doc.name)}">${__("See the Customer's Page")}</a>`).appendTo($w);
	if (cfr_open(frm) && frm.__cfr.manager)
		$(`<button class="btn btn-default btn-sm cfr-gap" ${frm.__cfr.mailbox ? "" : "disabled"}>${__("Send Test to Me")}</button>`).appendTo($w).on("click", async () => {
			if (frm.is_dirty()) await frm.save();
			const to = await cfr_call("send_test", { name: frm.doc.name });
			frappe.show_alert({ message: __("On its way to {0}. ERPNext sends its mail every few minutes.", [cfr_esc(to)]), indicator: "green" });
		});
	$(`<p class="text-muted cfr-gap">${__("The customer's name, its supplies and the first rated question are added to your message.")}</p>`).appendTo($w);
}

function cfr_review(frm, { steps, next, ticked, later }) {
	const $w = frm.get_field("review_html").$wrapper;
	const d = frm.doc;
	const date = (v) => frappe.datetime.str_to_user(v);
	const line = (label, value) => `<tr><td class="text-muted">${label}</td><td>${value}</td></tr>`;
	const repeats = d.kind === "Planned" && d.repeat_every !== "Does not repeat";
	const customers = new Set(ticked.map((r) => r.company || r.customer)).size;
	let ask = "";
	if (next) {
		const months = next.months;
		const from = later ? d.send_on : frappe.datetime.get_today();
		const option = (value, label, help) =>
			`<label class="cfr-option"><input type="radio" name="cfr-next" value="${value}" ${d.next_round === value ? "checked" : ""}><span>${label}<small class="text-muted">${help}</small></span></label>`;
		ask = `<h5>${__("The next planned round is on {0}. Should it move?", [date(next.send_on)])}</h5>
			${option("Keep", __("Keep {0}", [date(next.send_on)]), __("It then asks the customers supplied to between this round and that date."))}
			${option("Move", __("Move it to {0}", [date(frappe.datetime.add_months(from, months))]), __("{0} months after this round. Later rounds follow from there.", [months]))}
			${option("Other", __("Another date"), __("Later rounds follow from it."))}
			<input type="date" class="form-control cfr-date" value="${cfr_esc(d.next_round_date)}" aria-label="${__("New date")}" ${d.next_round === "Other" ? "" : "hidden"}>`;
	}
	$w.html(`<table class="table cfr-review"><tbody>
		${line(__("Round"), `${cfr_esc(d.title)} (${__(d.kind)})`)}
		${line(__("Goes out"), d.sent_on ? date(d.sent_on) : later ? __("{0} at 10", [date(d.send_on)]) : __("when you press Send Now"))}
		${line(__("To"), d.supplied_until ? __("{0} customers, {1} emails", [customers, ticked.length]) : __("the list is made a week before"))}
		${line(__("Questions"), (d.questions || []).length)}
		${line(__("Afterwards"), repeats ? __("The next round is made by itself: {0}", [__(d.repeat_every).toLowerCase()]) : __("Does not repeat"))}
		</tbody></table>${ask}<div class="cfr-send"></div>`);
	$w.off(".cfr").on("change.cfr", "[name=cfr-next]", function () {
		frm.set_value("next_round", this.value).then(() => cfr_render(frm));
	}).on("change.cfr", ".cfr-date", function () {
		frm.set_value("next_round_date", this.value).then(() => cfr_render(frm));
	});
	if (!cfr_open(frm) || !frm.__cfr.manager || frm.is_new()) return;

	const missing = steps.flatMap((s) => s.left);
	const $send = $w.find(".cfr-send");
	if (missing.length) $(`<p class="text-muted">${__("Still needed: {0}.", [missing.join(", ")])}</p>`).appendTo($send);
	const button = (label, primary, off, run) =>
		$(`<button class="btn btn-sm ${primary ? "btn-primary" : "btn-default"}" ${off ? "disabled" : ""}>${label}</button>`).appendTo($send).on("click", async () => {
			if (frm.is_dirty()) await frm.save();
			if (!frm.is_dirty()) run();
		});
	button(__("Send Now"), !later, missing.length || !frm.__cfr.mailbox, () =>
		frappe.confirm(__("Send {0} emails to {1} customers now?", [ticked.length, customers]), async () => {
			const n = await cfr_call("send", { name: frm.doc.name });
			frappe.show_alert({ message: __("{0} emails are on their way, 25 every five minutes.", [n]), indicator: "green" });
			frm.reload_doc();
		}));
	if (d.status === "Draft")
		button(__("Schedule"), later, missing.filter((m) => m !== __("make the customer list")).length || !later, async () => {
			await cfr_call("schedule", { name: frm.doc.name });
			frappe.show_alert({ message: __("Scheduled for {0}.", [date(d.send_on)]), indicator: "green" });
			frm.reload_doc();
		});
	if (!later && d.status === "Draft") $(`<p class="text-muted cfr-gap">${__("To schedule it, choose a later Send On date on the Round step.")}</p>`).appendTo($send);
}

function cfr_buttons(frm) {
	const name = frm.doc.name;
	if (frm.is_new()) return;
	const act = (label, method, ask, say) =>
		frm.add_custom_button(label, () => {
			const run = async () => {
				const r = await cfr_call(method, { name });
				if (say) frappe.show_alert({ message: say(r), indicator: "blue" });
				frm.reload_doc();
			};
			ask ? frappe.confirm(ask, run) : run();
		});
	if (frm.doc.status === "Scheduled") act(__("Back to Draft"), "unschedule");
	if (cfr_open(frm)) act(__("Skip This Round"), "cancel_round", __("Skip {0}? Nobody is emailed. If it repeats, the next one is still made.", [cfr_esc(frm.doc.title).bold()]), (on) => (on ? __("Skipped. The next round is on {0}.", [on]) : __("Skipped.")));
	if (frm.doc.status === "Sending") act(__("Stop Sending"), "stop", __("Take back the emails that have not left yet?"), (n) => __("Stopped. {0} emails held back.", [n]));
	if (frm.doc.status === "Paused") act(__("Resume Sending"), "resume", null, (n) => __("{0} emails are on their way.", [n]));
}

// ------------------------------------------------------------------ tracking, once sent

async function cfr_track(frm) {
	const name = frm.doc.name;
	const { message: p } = await frappe.call(CFR + "progress", { name });
	if (cur_frm !== frm || frm.doc.name !== name) return;
	if (p.status !== frm.doc.status) return void frm.reload_doc();
	cfr_results(frm);
	const done = new Set(p.answered);
	const customers = new Map(p.rows.filter((r) => (r.email && r.status) || done.has(r.customer)).map((r) => [r.company || r.customer, r.customer]));
	const count = (s) => p.rows.filter((r) => r.email && s.includes(r.status)).length;
	const failed = count(["Failed"]);
	const colour = { "To Send": "gray", Queued: "yellow", Sent: "blue", Failed: "red", Answered: "green" };
	const mine = (r) => frm.__cfr.manager || r.assigned_to === frappe.session.user;
	const works = frm.doc.expires_on >= frappe.datetime.get_today();
	const $w = frm.get_field("customers_html").$wrapper;
	$w.html(`
		<div class="cfr-figures">
			<div><b>${count(["Sent", "Answered"])}</b>${__("emails sent")}</div><div><b>${count(["Queued", "To Send"])}</b>${__("waiting to go")}</div>
			<div><b>${failed}</b>${__("failed")}</div><div><b>${[...customers.values()].filter((c) => done.has(c)).length} / ${customers.size}</b>${__("customers answered")}</div>
		</div>
		${failed && frm.__cfr.manager && frm.doc.status !== "Paused" ? `<p><button class="btn btn-default btn-sm" data-act="retry">${__("Send the Failed Ones Again")}</button></p>` : ""}
		<div class="cfr-table">${p.rows.map((r) => `
			<div class="cfr-row" data-row="${cfr_esc(r.name)}">
				<div><b>${cfr_esc(r.company || r.customer)}</b>${r.company && !r.customer.startsWith(r.company) ? `<div>${cfr_esc(r.customer)}</div>` : ""}<div class="text-muted">${cfr_esc(r.email) || __("no address")}</div></div>
				<div>${r.email || r.status === "Answered" ? `<span class="indicator-pill ${colour[r.status]}">${__(r.status)}</span>` : ""}${r.answered_by ? `<div class="text-muted small">${cfr_esc(r.answered_by)}</div>` : ""}${r.error ? `<div class="text-danger small">${cfr_esc(r.error)}</div>` : ""}</div>
				<div class="text-muted">${cfr_esc(frappe.user.full_name(r.assigned_to || ""))}</div>
				<div class="cfr-row__do">${r.quality_feedback ? `<a class="btn btn-default btn-xs" href="/app/quality-feedback/${encodeURIComponent(r.quality_feedback)}">${__("See Answer")}</a>` : ""}
				${r.issue ? `<a class="btn btn-default btn-xs" href="/app/issue/${encodeURIComponent(r.issue)}">${__("Issue")}</a>` : ""}
				${mine(r) && works && p.status !== "Sending" && r.may_follow_up && !done.has(r.customer) ? `<button class="btn btn-default btn-xs" data-act="remind">${__("Follow Up")}</button>` : ""}
				${mine(r) && !done.has(r.customer) ? `<button class="btn btn-default btn-xs" data-act="answer">${__("Enter Answer")}</button>` : ""}</div>
			</div>`).join("")}</div>`);
	$w.off(".cfr").on("click.cfr", "[data-act]", function () {
		const r = p.rows.find((x) => x.name === $(this).closest(".cfr-row").data("row"));
		if (this.dataset.act === "retry") return cfr_call("resume", { name }).then(() => frm.reload_doc());
		this.dataset.act === "remind" ? cfr_remind(frm, r) : cfr_answer(frm, r);
	});
	if (frm.__cfr_opened !== name) {
		frm.__cfr_opened = name;
		cfr_open_on(frm, "tab_customers");
	}
	clearTimeout(frm.__cfr_timer);
	if (frm.doc.status === "Sending") frm.__cfr_timer = setTimeout(() => cur_frm === frm && frm.doc.name === name && cfr_track(frm), 20000);
}

// All answers of the round together. A company counts once, however many of its people answered.
async function cfr_results(frm) {
	const name = frm.doc.name;
	const { message: r } = await frappe.call(CFR + "round_results", { name });
	if (cur_frm !== frm || frm.doc.name !== name) return;
	const $w = frm.get_field("review_html").$wrapper;
	const n = (v) => (v ? v.toFixed(1) : "–");
	const link = (feedback, text) => `<a href="/app/quality-feedback/${encodeURIComponent(feedback)}">${cfr_esc(text)}</a>`;
	const low = (text) => `<span class="indicator-pill red">${text}</span>`;
	const bar = (label, part, value, extra, tip) =>
		`<div class="cfr-bar" title="${cfr_esc(tip)}"><div>${cfr_esc(label)}</div><div class="cfr-bar__line"><span style="width:${Math.round(part * 100)}%"></span></div><b>${value}</b><div>${extra}</div></div>`;
	const asked = (q) => {
		if (q.type === "Rating") return bar(q.question, (q.average || 0) / 6, n(q.average), q.low ? low(__("Low from {0}", [q.low])) : "", __("{0}: average {1} of 6 from {2} customers. {3} rated it 2 or below.", [q.question, n(q.average), q.customers, q.low]));
		if (!q.choices) return "";
		const all = q.choices.reduce((sum, c) => sum + c[1], 0);
		return `<h6>${cfr_esc(q.question)}</h6>${q.choices.map(([c, k]) => bar(c, all ? k / all : 0, k, "", __("{0}: {1} of {2} answers", [c, k, all]))).join("")}`;
	};
	if (!r.answers) return void $w.html(`<p class="text-muted">${__("No answers yet. The averages, every customer's rating and all comments come here as the answers arrive.")}</p>`);
	$w.html(`
		<div class="cfr-figures">
			<div><b>${n(r.average)}</b>${__("average of 6")}</div><div><b>${r.answered} / ${r.asked}</b>${__("customers answered")}</div>
			<div><b>${r.answers}</b>${__("answers from people")}</div><div><b>${r.customers.filter((c) => c.low).length}</b>${__("customers gave a rating of 2 or below")}</div>
		</div>
		<h5>${__("Average for each question")}</h5>
		<div class="cfr-bars">${[...r.questions.filter((q) => q.type === "Rating"), ...r.questions.filter((q) => q.type !== "Rating")].map(asked).join("")}</div>
		<h5>${__("Customers, the least satisfied first")}</h5>
		<div class="cfr-table">${r.customers.map((c) => `<div class="cfr-row cfr-row--result"><div><b>${cfr_esc(c.customer)}</b></div><div><b>${n(c.average)}</b> ${c.low ? low(__("Low")) : ""}</div>
			<div>${c.answers.map((a) => `<div>${link(a.name, a.by)} · ${n(a.average)}${a.phone ? ` · ${__("by phone")}` : ""}${a.other_domain ? ` <span class="indicator-pill orange">${__("Other domain")}</span>` : ""}</div>`).join("")}</div></div>`).join("")}</div>
		<h5>${__("What they said")}</h5>
		<div class="cfr-table">${r.comments.map((c) => `<div class="cfr-row cfr-row--result"><div><b>${cfr_esc(c.customer)}</b><div class="text-muted">${link(c.feedback, c.by)}</div></div><div>${cfr_esc(c.question)}${c.rating ? `: <b>${c.rating}</b>` : ""}</div><div>${cfr_esc(c.text)}</div></div>`).join("") || `<p class="text-muted">${__("No comments.")}</p>`}</div>`);
}

function cfr_remind(frm, r) {
	const d = new frappe.ui.Dialog({
		title: __("Follow Up"),
		fields: [
			{ fieldname: "to", fieldtype: "Data", label: __("To"), read_only: 1, default: r.email },
			{ fieldname: "message", fieldtype: "Text", label: __("Message"), reqd: 1,
				default: __("Dear Customer,\n\nWe wrote to you a few days ago to ask how we are doing. We have not had your answer yet and would value it. It takes about a minute.\n\nRegards,\nHatim Carbon Co. Pvt. Ltd.") },
		],
		primary_action_label: __("Send"),
		primary_action({ message }) {
			d.disable_primary_action();
			cfr_call("remind", { name: frm.doc.name, row: r.name, message }).then(() => {
				d.hide();
				frappe.show_alert({ message: __("On its way to {0}.", [cfr_esc(r.email)]), indicator: "green" });
				cfr_track(frm);
			}).catch(() => d.enable_primary_action());
		},
	});
	d.show();
}

function cfr_answer(frm, r) {
	const fields = (frm.doc.questions || []).flatMap((q, i) => {
		const options = { Rating: ["", 1, 2, 3, 4, 5, 6], "Yes or No": ["", __("Yes"), __("No")], "Choose One": ["", ...cfr_choices(q)] }[q.answer_type];
		const value = { fieldname: `v${i}`, label: q.question, reqd: q.required, ...(options ? { fieldtype: "Select", options: options.map(String) } : { fieldtype: "Small Text" }) };
		return q.comment && q.answer_type !== "Written" ? [value, { fieldname: `c${i}`, fieldtype: "Data", label: __("Comment") }] : [value];
	});
	const d = new frappe.ui.Dialog({
		title: __("Answer from {0}", [r.company || r.customer]),
		fields,
		primary_action_label: __("Save Answer"),
		primary_action(v) {
			d.disable_primary_action();
			const answers = Object.fromEntries(frm.doc.questions.map((q, i) => [q.name, { value: v[`v${i}`] || "", comment: v[`c${i}`] || "" }]));
			cfr_call("enter_answer", { name: frm.doc.name, row: r.name, answers: JSON.stringify(answers) }).then(() => {
				d.hide();
				cfr_track(frm);
			}).catch(() => d.enable_primary_action());
		},
	});
	d.show();
}

function cfr_styles() {
	if (document.getElementById("cfr-styles")) return;
	$("<style>").attr("id", "cfr-styles").text(`
	.cfr-form .cfr-step { display: inline-flex; align-items: center; gap: 6px; padding: 2px 0; }
	.cfr-form .cfr-step__dot { width: 18px; height: 18px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 600; background: var(--gray-200); color: var(--text-muted); }
	.cfr-form .cfr-step--done .cfr-step__dot { background: var(--green-500); color: var(--white); }
	.cfr-form .cfr-step--now .cfr-step { font-weight: 600; color: var(--text-color); }
	.cfr-form .cfr-step--now .cfr-step__dot { background: var(--text-color); color: var(--bg-color); }
	.cfr-form .cfr-step--todo { color: var(--text-muted); }
	.cfr-form .cfr-nav { display: flex; gap: 8px; padding: 15px; border-top: 1px solid var(--border-color); }
	.cfr-form .cfr-next { margin-left: auto; }
	.cfr-form .cfr-gap { margin: 8px 8px 8px 0; }
	.cfr-form .cfr-note { background: var(--subtle-fg); border-radius: var(--border-radius); padding: 10px 12px; margin-bottom: 10px; }
	.cfr-form .cfr-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-bottom: 12px; }
	.cfr-form .cfr-pair--head { margin-bottom: 8px; }
	.cfr-form .cfr-q, .cfr-form .cfr-see { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 12px; }
	.cfr-form .cfr-q { background: var(--card-bg); }
	.cfr-form .cfr-see { background: #fff; color: #1f211d; overflow-wrap: anywhere; }
	.cfr-form .cfr-q__bar { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; }
	.cfr-form .cfr-grip { cursor: grab; padding: 4px; touch-action: none; }
	.cfr-form .cfr-q__no { margin-right: auto; }
	.cfr-form .cfr-q__two { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; margin: 8px 0; align-items: center; }
	.cfr-form .cfr-q__ticks { display: flex; flex-wrap: wrap; gap: 4px 16px; }
	.cfr-form .cfr-q__ticks label { margin: 0; }
	.cfr-form .cfr-preview { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); overflow: hidden; background: #fff; color: #1f211d; max-width: 560px; }
	.cfr-form .cfr-preview__top { background: #456b33; color: #fff; font-size: 18px; font-weight: 600; padding: 14px 16px; }
	.cfr-form .cfr-preview__in { padding: 16px; }
	.cfr-form .cfr-preview__q { margin-bottom: 16px; overflow-wrap: anywhere; }
	.cfr-form .cfr-scale { display: flex; gap: 6px; margin-top: 6px; }
	.cfr-form .cfr-scale span { flex: 1; text-align: center; border: 1px solid #8a8a8a; border-radius: 6px; padding: 6px; }
	.cfr-form .cfr-scale--tall { flex-direction: column; }
	.cfr-form .cfr-scale--tall span { text-align: left; }
	.cfr-form .cfr-line { border: 1px solid #c8c8c8; border-radius: 6px; padding: 6px 8px; margin-top: 6px; color: #5b6157; min-height: 32px; }
	.cfr-form .cfr-line--tall { min-height: 64px; }
	.cfr-mail { width: 100%; height: 70vh; border: 0; background: #fff; }
	.cfr-form .cfr-review td:first-child { width: 30%; }
	.cfr-form .cfr-option { display: flex; gap: 10px; border: 1px solid var(--border-color); border-radius: var(--border-radius); padding: 10px 12px; cursor: pointer; max-width: 560px; }
	.cfr-form .cfr-option small { display: block; }
	.cfr-form .cfr-date { max-width: 220px; margin-bottom: 12px; }
	.cfr-form .cfr-send { margin-top: 16px; }
	.cfr-form .cfr-send .btn { margin-right: 8px; }
	.cfr-form .cfr-figures { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px; margin-bottom: 16px; }
	.cfr-form .cfr-figures b { display: block; font-size: 24px; line-height: 1.2; }
	.cfr-form .cfr-row { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr) minmax(0, 1.5fr) minmax(0, 2fr); gap: 12px; align-items: center; padding: 10px 0; border-top: 1px solid var(--border-color); overflow-wrap: anywhere; }
	.cfr-form .cfr-row--result { grid-template-columns: minmax(0, 2fr) minmax(0, 1.3fr) minmax(0, 3fr); align-items: start; }
	.cfr-form .cfr-bars, .cfr-form .cfr-table { margin-bottom: 24px; }
	.cfr-form .cfr-bars h6 { margin: 16px 0 4px; }
	.cfr-form .cfr-bar { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 4fr) 32px minmax(0, 1.6fr); gap: 12px; align-items: center; min-height: 34px; }
	.cfr-form .cfr-bar__line { height: 10px; background: var(--gray-200); border-radius: 0 4px 4px 0; }
	.cfr-form .cfr-bar__line span { display: block; height: 100%; background: #456b33; border-radius: 0 4px 4px 0; }
	.cfr-form .cfr-row__do { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
	@media (max-width: 767px) {
		.cfr-form .cfr-bar { grid-template-columns: minmax(0, 1fr) 32px; gap: 4px 12px; padding: 6px 0; }
		.cfr-form .cfr-bar__line { grid-row: 2; }
		.cfr-form .cfr-bar > :last-child { grid-column: 1 / -1; }
		.cfr-form .cfr-bar > :last-child:empty { display: none; }
		.cfr-form .cfr-pair, .cfr-form .cfr-row { grid-template-columns: minmax(0, 1fr); }
		.cfr-form .cfr-pair { gap: 8px; margin-bottom: 20px; }
		.cfr-form .cfr-pair--head { display: none; }
		.cfr-form .cfr-q__two { grid-template-columns: minmax(0, 1fr); }
		.cfr-form .cfr-row { gap: 6px; }
		.cfr-form .cfr-row__do { justify-content: flex-start; }
	}`).appendTo("head");
}
