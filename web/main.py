"""NiceGUI entry point. Run: python -m web.main  (then open http://localhost:8080)

One `Page` per browser tab: it holds the tab's graph run (web/session.py), draws the
layout (header, stage sidebar, live log) and redraws the main view after each step.
"""
import logging
from dataclasses import dataclass
from pathlib import Path

from nicegui import run, ui

from app.uploads import UploadError, save_upload
from core.config import PROVIDERS, ConfigError, get_settings, key_status
from core.state import initial_state
from web import views
from web.components import CSS, pipeline
from web.session import Session

logger = logging.getLogger(__name__)  # full error details for the terminal
SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "resume_alice.txt"
VIEWS = {"Start": ("rocket_launch", views.start), "Offers": ("work", views.offers),
         "Decide": ("how_to_vote", views.decide), "Review": ("fact_check", views.review),
         "Tracker": ("insights", views.tracker)}
NEXT_VIEW = {"user_decides": "Decide", "review": "Review", None: "Tracker"}


@dataclass
class Form:
    file_name: str = ""
    resume_path: str = ""
    locations: str = ""
    search_mode: str = "stub"
    demo: bool = True
    provider: str = ""


class Page:
    def __init__(self):
        self.session = Session()
        self.form = Form(provider=get_settings(dry=True).llm_provider)
        self.view = "Start"

    # --- layout ---
    def build(self) -> None:
        ui.add_css(CSS)
        ui.colors(primary="#4f46e5", secondary="#7c3aed", accent="#db2777")
        dark = ui.dark_mode()
        with ui.header().classes("hero items-center px-6 py-3 gap-4"):
            ui.icon("auto_awesome", size="30px")
            with ui.column().classes("gap-0"):
                ui.label("Internship Copilot").classes("text-xl font-bold")
                ui.label("Find, rank and apply, safely and only with your approval") \
                    .classes("text-xs opacity-80")
            ui.space()
            self.provider_area()
            ui.button(icon="dark_mode", on_click=dark.toggle).props("flat round color=white")
            log_button = ui.button(icon="terminal").props("flat round color=white").tooltip("Live log")
        with ui.left_drawer(value=True).classes("p-4 sidebar") \
                .props("width=230 behavior=desktop bordered"):
            ui.label("Workflow").classes("text-xs uppercase tracking-wide text-grey-6 mb-2")
            self.sidebar = ui.column().classes("gap-0")
        with ui.right_drawer(value=False).classes("p-3 bg-[#0b0e1a]") \
                .props("width=320 behavior=desktop") as log_drawer:
            with ui.row().classes("items-center gap-2 text-white"):
                ui.icon("terminal")
                ui.label("Live log").classes("font-semibold")
            self.log = ui.log(max_lines=300).classes("w-full h-[85vh] mono text-green-3 bg-transparent")
        log_button.on_click(log_drawer.toggle)
        ui.timer(0.3, self.drain_log)
        self.tabs = ui.row().classes("w-full max-w-[1100px] gap-2 mb-2")
        self.content = ui.column().classes("w-full max-w-[1100px] gap-4")
        ui.context.client.on_disconnect(self.session.close)
        self.redraw()

    @ui.refreshable_method
    def provider_area(self) -> None:
        """Run settings in one dropdown: provider, how to find offers, demo mode.
        Locked once a run exists, so one set of settings is used from start to end."""
        locked = self.session.state is not None or self.session.busy
        f = self.form
        with ui.button(self.summary(), icon="tune").props("flat no-caps color=white") as button:
            with ui.menu().props("anchor='bottom right' self='top right'"), \
                    ui.column().classes("p-4 gap-3 min-w-[320px]"):
                if locked:
                    ui.label("Locked for this run. Click Start over to change.") \
                        .classes("text-sm text-grey-7")
                ui.label("Model provider").classes("text-xs uppercase text-grey-6")
                keys = key_status(get_settings(dry=True))
                ui.toggle({p: f"{name} {'✓' if keys[p] else '(no key)'}"
                           for p, name in PROVIDERS.items()},
                          on_change=self.show_summary) \
                    .bind_value(f, "provider").props(f"no-caps spread {'disable' if locked else ''}")
                ui.label("How to find offers").classes("text-xs uppercase text-grey-6")
                with ui.column().classes("gap-0"):
                    ui.radio(views.SEARCH_MODES, on_change=self.on_search_mode) \
                        .bind_value(f, "search_mode").props("disable" if locked else "")
                ui.separator()
                ui.switch("Demo mode", on_change=self.on_demo).bind_value(f, "demo") \
                    .props("disable" if locked else "")
                ui.label("No API calls: sample profile, offline checks and scores, "
                         "emails only prepared. AI-driven search needs demo mode off.") \
                    .classes("text-xs text-grey-6 max-w-[290px]")
        self.settings_button = button
        if locked:
            ui.button("Start over", icon="restart_alt", on_click=self.start_over) \
                .props("flat no-caps color=white")

    def summary(self) -> str:
        f = self.form
        return f"{PROVIDERS[f.provider]} · {views.SEARCH_MODES[f.search_mode]}" \
            + (" · Demo" if f.demo else "")

    def show_summary(self) -> None:
        self.settings_button.text = self.summary()

    def on_demo(self) -> None:
        """Demo mode makes no API calls, so it cannot use the AI-driven search."""
        if self.form.demo and self.form.search_mode == "agent":
            self.form.search_mode = "stub"
            ui.notify("Demo mode: switched to sample offers (AI-driven search calls the API).")
        self.show_summary()

    def on_search_mode(self) -> None:
        if self.form.search_mode == "agent" and self.form.demo:
            self.form.demo = False
            ui.notify("AI-driven search calls the API, so demo mode is now off.")
        self.show_summary()

    def redraw(self) -> None:
        self.sidebar.clear()
        with self.sidebar:
            pipeline(self.session)
        self.tabs.clear()
        with self.tabs:
            for name, (icon, _) in VIEWS.items():
                ui.button(name, icon=icon, on_click=lambda n=name: self.show(n)) \
                    .props(f"no-caps rounded {'unelevated color=primary' if name == self.view else 'flat'}")
        self.content.clear()
        with self.content:
            if self.session.busy:
                with ui.column().classes("w-full items-center py-20 gap-4"):
                    ui.spinner("dots", size="64px", color="primary")
                    ui.label("Working... follow each step in the live log.").classes("text-lg")
            else:
                VIEWS[self.view][1](self)
        self.provider_area.refresh()

    def show(self, view: str) -> None:
        self.session.user(f"opened view {view}")
        self.view = view
        self.redraw()

    def drain_log(self) -> None:
        while self.session.lines:
            owner, message = self.session.lines.popleft()
            self.log.push(f"[{owner}] {message}")

    # --- actions ---
    async def on_upload(self, e) -> None:
        try:
            path = save_upload(e.file.name, await e.file.read())
        except UploadError as err:
            ui.notify(str(err), type="negative")
            return
        self.form.file_name, self.form.resume_path = e.file.name, str(path)
        self.session.user(f"uploaded resume '{e.file.name}'")

    def use_sample(self) -> None:
        self.form.file_name, self.form.resume_path = SAMPLE.name + " (sample)", str(SAMPLE)
        self.session.user("chose the sample resume")

    async def start_run(self) -> None:
        if not self.form.resume_path:
            ui.notify("Choose a resume first.", type="warning")
            return
        f = self.form
        locations = [loc.strip() for loc in f.locations.split(",") if loc.strip()]
        self.session.user(f"started: locations={locations}, search={f.search_mode}, demo={f.demo}")
        self.session.reset()
        state = initial_state(resume_path=f.resume_path, location_preferences=locations,
                              use_llm=not f.demo, llm_provider=f.provider,
                              search_mode=f.search_mode, security_dry_run=f.demo,
                              rank_dry_run=f.demo,  # demo mode never sends mail
                              send_dry_run=f.demo or not get_settings(dry=True).send_emails)
        await self.step(self.session.start, state)

    async def resume(self, answer: dict) -> None:
        self.session.user(f"answered {self.session.stage}: "
                          + ", ".join(f"{k}={len(v) if isinstance(v, list) else v}"
                                      for k, v in answer.items()))
        await self.step(self.session.resume, answer)

    async def step(self, work, value) -> None:
        """Run the graph in a worker thread, then open the view of the next pause."""
        self.session.busy = True
        self.redraw()
        try:
            await run.io_bound(work, value)
        except ConfigError as e:
            ui.notify(f"Configuration problem: {e}", type="negative", multi_line=True)
        except (OSError, ValueError) as e:
            ui.notify(f"Could not read the resume: {e}", type="negative")
        except Exception:
            logger.exception("Workflow step failed")
            ui.notify("Unexpected error. Details are in the terminal.", type="negative")
        finally:
            self.session.busy = False
        if self.session.state:
            first = self.view == "Start"
            self.view = "Offers" if first else NEXT_VIEW.get(self.session.stage, "Tracker")
            if self.session.state.get("stop_reason") == "llm_error":
                ui.notify("The model stopped (it may be busy). Try again in a minute.",
                          type="negative")
        self.redraw()

    def start_over(self) -> None:
        self.session.user("clicked Start over")
        self.session.reset()
        self.view = "Start"
        self.redraw()


@ui.page("/")
def index() -> None:
    Page().build()


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(title="Internship Copilot", port=8080, reload=False, show=False, favicon="✨")
