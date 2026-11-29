"""The five views of the main area: Start, Offers, Decide, Review, Tracker.

Each view only draws. Actions call back into `page` (web/main.py), which runs the graph.
"""
from nicegui import ui

from core.config import get_settings
from web.components import blocked_card, kpi, offer_card

SEARCH_MODES = {"stub": "Sample offers", "scrape": "Job sites", "agent": "AI-driven search"}
DECISIONS = {"selected": ("Apply", "send", "positive"), "declined": ("Decline", "close", "grey"),
             "dismissed": ("Dismiss", "visibility_off", "grey")}


def empty(icon: str, text: str) -> None:
    with ui.column().classes("w-full items-center py-16 text-grey-6"):
        ui.icon(icon, size="64px")
        ui.label(text).classes("text-lg")


def start(page) -> None:
    """Upload a resume (or use a sample), choose where and how to search, then go."""
    form = page.form
    with ui.row().classes("w-full gap-6 items-stretch"):
        with ui.card().classes("glass p-6 flex-1 min-w-[320px]"):
            ui.label("1. Your resume").classes("text-lg font-semibold")
            ui.upload(label="Drop a PDF or TXT (max 5 MB)", auto_upload=True,
                      max_file_size=5 * 1024 * 1024, on_upload=page.on_upload) \
                .props("accept=.pdf,.txt flat bordered color=primary").classes("w-full")
            ui.label().bind_text_from(form, "file_name",
                                      lambda n: f"Selected: {n}" if n else "No file yet") \
                .classes("text-sm text-grey-7")
            ui.button("Use a sample resume", icon="person", on_click=page.use_sample) \
                .props("flat no-caps")
        with ui.card().classes("glass p-6 flex-1 min-w-[320px]"):
            ui.label("2. Your search").classes("text-lg font-semibold")
            ui.input("Where do you want to work?", placeholder="Lyon, Remote") \
                .bind_value(form, "locations").props("outlined").classes("w-full")
            ui.label("Model, offer search and demo mode are in Run settings (top right).") \
                .classes("text-sm text-grey-7 mt-2")
    with ui.row().classes("w-full justify-end mt-4"):
        ui.button("Build my profile and find offers", icon="rocket_launch",
                  on_click=page.start_run).props("size=lg unelevated no-caps") \
            .classes("hero text-white px-6 rounded-xl")


def profile_panel(state: dict) -> None:
    profile = state.get("profile")
    if not profile:
        return
    with ui.card().classes("glass w-full p-5"):
        with ui.row().classes("items-center gap-4"):
            ui.avatar("".join(w[0] for w in profile.name.split()[:2]).upper() or "?",
                      color="primary", text_color="white", size="52px")
            with ui.column().classes("gap-0"):
                ui.label(profile.name).classes("text-xl font-bold")
                ui.label(profile.email).classes("text-grey-6")
        with ui.row().classes("gap-2 mt-2"):
            for skill in profile.skills[:14]:
                ui.label(skill).classes("chip")
        with ui.expansion("Full profile", icon="person_search").classes("w-full"):
            for label, items in [("Target roles", profile.target_roles),
                                 ("Education", profile.education),
                                 ("Experience", profile.experience),
                                 ("Languages", profile.languages),
                                 ("Locations", profile.location_preferences)]:
                ui.label(label).classes("font-semibold mt-2")
                for item in items or ["none"]:
                    ui.label(f"• {item}").classes("text-sm")


def offers(page) -> None:
    state = page.session.state
    if not state:
        return empty("travel_explore", "Build your profile first.")
    ranked, quarantined = state.get("ranked", []), state.get("quarantined", [])
    with ui.row().classes("w-full gap-4"):
        kpi("travel_explore", "Offers found", len(state.get("offers", [])))
        kpi("verified_user", "Passed security", len(state.get("safe_offers", [])), "positive")
        kpi("gpp_bad", "Quarantined", len(quarantined), "negative")
        kpi("star", "Best match", max((r.score for r in ranked), default="-"), "warning")
    profile_panel(state)
    if page.session.stage == "user_decides":
        with ui.card().classes("w-full p-4 banner"):
            with ui.row().classes("items-center w-full"):
                ui.icon("how_to_vote", size="24px").classes("text-primary")
                ui.label("Your offers are ranked. Choose which ones to apply to.").classes("flex-1")
                ui.button("Decide now", icon="arrow_forward", on_click=lambda: page.show("Decide")) \
                    .props("unelevated no-caps color=primary")
    ui.label(f"Ranked for you ({len(ranked)})").classes("text-xl font-semibold mt-2")
    for position, item in enumerate(ranked, start=1):
        offer_card(item.offer, item, position)
    if not ranked:
        empty("search_off", "No safe offers found. Try other locations.")
    if quarantined:
        by_id = {o.id: o for o in state.get("offers", [])}
        with ui.row().classes("items-center gap-2 mt-4"):
            ui.icon("security", size="26px").classes("text-negative")
            ui.label(f"Trapped offers quarantined ({len(quarantined)})").classes("text-xl font-semibold")
        ui.label("These offers tried prompt injection, suspicious links or asked for personal "
                 "data. They never reach the ranking or the cover letter.").classes("text-grey-7")
        for verdict in quarantined:
            blocked_card(by_id.get(verdict.offer_id), verdict)


def decide(page) -> None:
    session = page.session
    if session.stage != "user_decides":
        return empty("hourglass_empty", "Nothing to decide right now.")
    batch = session.state.get("current_batch", [])
    choices = {item.offer.id: None for item in batch}
    ui.label("Pick an action for each offer, then choose what to do next.").classes("text-grey-7")
    for position, item in enumerate(batch, start=1):
        with offer_card(item.offer, item, position):
            ui.toggle({k: label for k, (label, _, _) in DECISIONS.items()},
                      on_change=lambda e, oid=item.offer.id: choices.__setitem__(oid, e.value)) \
                .props("no-caps rounded toggle-color=primary")
    if not batch:
        empty("inbox", "No more offers in this list. Find other offers or finish.")

    def answer(action: str) -> dict:
        return {key: [oid for oid, c in choices.items() if c == key] for key in DECISIONS} \
            | {"action": action}
    with ui.row().classes("w-full justify-end gap-3 mt-2"):
        ui.button("Done", icon="flag", on_click=lambda: page.resume(answer("done"))) \
            .props("outline no-caps")
        ui.button("Find other offers", icon="travel_explore",
                  on_click=lambda: page.resume(answer("find_others"))).props("outline no-caps")
        ui.button("Show next offers", icon="arrow_forward",
                  on_click=lambda: page.resume(answer("next"))).props("unelevated no-caps color=primary")


def review(page) -> None:
    session = page.session
    if session.stage != "review":
        return empty("hourglass_empty", "No letter to review right now.")
    offer = session.state["current_offer"]
    report = session.state.get("cover_letter_reports", {}).get(offer.id, {})
    passed = report.get("passed")
    with ui.row().classes("w-full gap-6 items-start"):
        with ui.card().classes("glass p-8 flex-[2] min-w-[360px]"):
            ui.label(f"{offer.title} · {offer.company}").classes("text-sm text-grey-6")
            ui.label(session.pending["letter"]).classes("letter text-base mt-2")  # plain text
        with ui.column().classes("flex-1 min-w-[260px] gap-4"):
            with ui.card().classes("glass p-5 w-full"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("verified" if passed else "report", size="28px") \
                        .classes("text-positive" if passed else "text-negative")
                    ui.label("Fact check passed" if passed else "Fact check failed") \
                        .classes("text-lg font-semibold")
                ui.label("Every claim is backed by your resume." if passed else
                         "This letter cannot be sent. Write it again or cancel.") \
                    .classes("text-sm text-grey-7")
                for claim in report.get("unsupported", []):
                    ui.label(f"• {claim}").classes("text-sm text-negative")
            ui.button("Confirm and send to test inbox", icon="send",
                      on_click=lambda: page.resume({"decision": "confirm"})) \
                .props(f"unelevated no-caps color=positive {'' if passed else 'disable'}") \
                .classes("w-full")
            ui.button("Write it again", icon="refresh",
                      on_click=lambda: page.resume({"decision": "edit"})) \
                .props("outline no-caps").classes("w-full")
            ui.button("Cancel this offer", icon="block",
                      on_click=lambda: page.resume({"decision": "cancel"})) \
                .props("flat no-caps color=negative").classes("w-full")


def tracker(page) -> None:
    state = page.session.state
    if not state:
        return empty("insights", "Nothing tracked yet.")
    test_mode = state.get("send_dry_run", True)
    with ui.row().classes("w-full gap-4"):
        kpi("travel_explore", "Offers found", len(state.get("offers", [])))
        kpi("gpp_bad", "Blocked", len(state.get("quarantined", [])), "negative")
        kpi("leaderboard", "Ranked", len(state.get("ranked", [])), "warning")
        kpi("mark_email_read", "Prepared" if test_mode else "Sent",
            state.get("applications_sent", 0), "positive")
    ui.label("Test mode: emails are prepared but not sent." if test_mode else
             f"Emails go only to the test inbox ({get_settings(dry=True).test_inbox}).") \
        .classes("text-sm text-grey-7")
    offers_by_id = {o.id: o for o in state.get("offers", [])}
    rows = [{"offer": offers_by_id[a.offer_id].title if a.offer_id in offers_by_id else a.offer_id,
             "company": offers_by_id[a.offer_id].company if a.offer_id in offers_by_id else "",
             "status": ("prepared" if test_mode else "sent") if a.status.value == "applied"
             else a.status.value,
             "date": a.sent_at.strftime("%Y-%m-%d %H:%M") if a.sent_at else ""}
            for a in state.get("applications", [])]
    columns = [{"name": k, "label": k.capitalize(), "field": k, "align": "left"}
               for k in ("offer", "company", "status", "date")]
    if rows:
        ui.table(columns=columns, rows=rows).classes("w-full glass")
    else:
        empty("outbox", "No applications yet.")
    if not page.session.stage:
        ui.label(f"Run finished. Stop reason: {state.get('stop_reason')}").classes("text-grey-6")
    for error in state.get("errors", []):
        ui.label(error).classes("mono text-negative")
