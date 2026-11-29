"""Reusable pieces: theme, KPI tiles, offer cards, the 10-stage pipeline.

Offer text is untrusted: it is only ever shown with `ui.label` (plain text, never HTML or
Markdown), and URLs are shown as text, not as links.
"""
from nicegui import ui

CSS = """
body { background: #f5f6fb; }
.body--dark body, body.body--dark { background: #0f1220; }
.hero { background: linear-gradient(120deg, #4f46e5 0%, #7c3aed 55%, #db2777 100%); }
.glass { border-radius: 18px; box-shadow: 0 8px 30px rgba(30, 27, 75, .08); }
.offer-card { border-radius: 16px; transition: transform .15s, box-shadow .15s; }
.offer-card:hover { transform: translateY(-2px); box-shadow: 0 12px 32px rgba(79, 70, 229, .16); }
.blocked { border-left: 5px solid #ef4444; }
.letter { white-space: pre-wrap; font-family: Georgia, 'Times New Roman', serif; line-height: 1.7; }
.nicegui-log, .nicegui-log * { white-space: pre-wrap !important; word-break: break-word; }
.sidebar { background: #fff; }
.body--dark .sidebar { background: #151933; }
.banner { background: #eef2ff; }
.body--dark .banner { background: #1e1b4b; }
.body--dark .q-expansion-item, .body--dark .text-grey-8 { color: #e5e7eb !important; }
.mono { font-family: ui-monospace, Consolas, monospace; font-size: 12px; }
.chip { border-radius: 999px; padding: 2px 10px; font-size: 12px; background: #eef2ff; color: #4338ca; }
.body--dark .chip { background: #312e81; color: #e0e7ff; }
"""

STAGES = [("upload", "Upload", "upload_file"), ("profile", "Profile", "badge"),
          ("find_offers", "Find offers", "travel_explore"), ("security", "Security", "shield"),
          ("rank", "Rank", "leaderboard"), ("show_batch", "Show batch", "view_carousel"),
          ("user_decides", "You decide", "how_to_vote"), ("cover_letter", "Cover letter", "edit_note"),
          ("review", "Review", "fact_check"), ("apply", "Apply", "send")]


def score_color(score: int) -> str:
    return "positive" if score >= 70 else "warning" if score >= 40 else "negative"


def kpi(icon: str, label: str, value, color: str = "primary") -> None:
    with ui.card().classes("glass p-4 min-w-[170px] flex-1"):
        with ui.row().classes("items-center gap-3 no-wrap"):
            ui.icon(icon, size="28px").classes(f"text-{color} rounded-xl p-2").style(
                "background: rgba(99, 102, 241, .10)")
            with ui.column().classes("gap-0"):
                ui.label(str(value)).classes("text-2xl font-bold")
                ui.label(label).classes("text-xs text-grey-6 uppercase tracking-wide")


def offer_card(offer, ranked=None, position: int = 0):
    """One offer: title, company, location, score ring, reason, description on click.
    Returns the card so callers can add controls inside it."""
    card = ui.card().classes("offer-card w-full p-5")
    with card:
        with ui.row().classes("w-full items-start no-wrap gap-4"):
            if ranked is not None:
                with ui.circular_progress(value=ranked.score, max=100, show_value=False,
                                          size="64px", color=score_color(ranked.score)):
                    ui.label(str(ranked.score)).classes("text-lg font-bold")
            with ui.column().classes("gap-1 flex-1"):
                prefix = f"#{position}  " if position else ""
                ui.label(prefix + offer.title).classes("text-lg font-semibold leading-tight")
                with ui.row().classes("gap-4 text-grey-7 text-sm"):
                    with ui.row().classes("items-center gap-1"):
                        ui.icon("business", size="16px")
                        ui.label(offer.company or "Company not given")
                    with ui.row().classes("items-center gap-1"):
                        ui.icon("place", size="16px")
                        ui.label(offer.location or "Location not given")
                    ui.label(offer.source).classes("chip")
        if ranked is not None and ranked.reason:
            with ui.row().classes("items-start gap-2 no-wrap text-sm"):
                ui.icon("auto_awesome", size="18px").classes("text-primary")
                ui.label(ranked.reason)
        if offer.description:
            with ui.expansion("Description", icon="description").classes("w-full text-sm"):
                ui.label(offer.description).classes("whitespace-pre-wrap text-grey-8")
        ui.label(offer.url).classes("mono text-grey-5 break-all")  # text, not a link
    return card


def blocked_card(offer, verdict) -> None:
    with ui.card().classes("offer-card blocked w-full p-4"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("gpp_bad", size="22px").classes("text-negative")
            ui.label(offer.title if offer else verdict.offer_id).classes("font-semibold")
            if offer:
                ui.label(offer.company).classes("text-grey-6 text-sm")
        for reason in verdict.reasons:
            with ui.row().classes("items-start gap-2 no-wrap text-sm"):
                ui.icon("chevron_right", size="16px").classes("text-negative")
                ui.label(reason)


def stage_status(session) -> dict[str, str]:
    """Each stage -> "done" | "active" | "todo", from where the run is."""
    if session.state is None:
        current = "upload"
    elif session.stage:
        current = session.stage
    else:
        current = None  # run ended: everything done
    names = [name for name, _, _ in STAGES]
    if session.busy and session.state is None:
        current = "find_offers"
    index = names.index(current) if current in names else len(names)
    return {n: "done" if i < index else "active" if i == index else "todo"
            for i, n in enumerate(names)}


def pipeline(session) -> None:
    """The 10 stages as a vertical timeline in the sidebar."""
    status = stage_status(session)
    for number, (name, label, icon) in enumerate(STAGES, start=1):
        state = status[name]
        color = {"done": "positive", "active": "primary", "todo": "grey-5"}[state]
        with ui.row().classes("items-center gap-3 no-wrap py-1"):
            with ui.element("div").classes(
                    f"rounded-full w-8 h-8 flex items-center justify-center bg-{color} text-white"):
                ui.icon("check" if state == "done" else icon, size="16px")
            with ui.column().classes("gap-0"):
                ui.label(f"{number}. {label}").classes(
                    "text-sm " + ("font-bold text-primary" if state == "active" else ""))
                if state == "active":
                    ui.label("working..." if session.busy else "waiting for you").classes(
                        "text-xs text-grey-6")
