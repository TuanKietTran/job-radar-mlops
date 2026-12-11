//! Project Radar product app shell (Rune).
//! Window, persistent left nav, and dispatch to the feature views.
//! Dispatch is unconditional: every view renders only what State
//! holds, with Null meaning not loaded / not fetched and an empty
//! payload meaning none, so offline the shell shows the real
//! unloaded state instead of placeholder counts. R01 shell header:
//! no per-screen title (each page renders its own, so the title
//! is not duplicated); one subtitle line drawn only from real
//! state, then a 1px rule; content below it uses 24px padding
//! and 12px section gaps, and the left nav is a surface panel
//! with an 8px inset. Offline the subtitle reads "Offline - Data
//! has not been loaded." No network runs here, no data is
//! invented, and no server address or setup wording is shown.
//! Matches is its own screen rendering State.matches; opportunities
//! still pairs State.matches with each opportunity via match_for.
#![forbid(unsafe_code)]
mod agents;
mod components;
mod inbox;
mod matches;
mod nav;
mod opportunities;
mod overview;
mod profile;
mod proposals;
mod settings;
mod state;
mod theme;
mod workflows;
use rune::{col, row, text, AppSpec, Cx, El};
use state::{Screen, State};
fn content(s: &State, cx: &mut Cx<State>) -> El {
    match s.screen {
        Screen::Overview => overview::view(s, &mut *cx),
        Screen::Opportunities => opportunities::view(s, &mut *cx),
        Screen::Matches => matches::view(s, &mut *cx),
        Screen::Proposals => proposals::view(s, &mut *cx),
        Screen::Workflows => workflows::view(s, &mut *cx),
        Screen::Agents => agents::view(s, &mut *cx),
        Screen::Profile => profile::view(s, &mut *cx),
        Screen::Inbox => inbox::view(s, &mut *cx),
        Screen::Settings => settings::view(s, &mut *cx),
    }
}
fn header(s: &State) -> El {
    let t = theme::theme();
    let mut h = col().w_full().gap(theme::GAP);
    if !s.connected {
        h = h.child(text("Offline - Data has not been loaded.").color(t.text_secondary));
    } else if !s.error.is_empty() {
        h = h.child(text(s.error.as_str()).color(theme::bad()));
    } else if !s.status.is_empty() {
        h = h.child(text(s.status.as_str()).color(t.text_secondary));
    }
    h.child(col().w_full().h(1.0).fill(t.separator))
}
fn shell_body(s: &State, cx: &mut Cx<State>) -> El {
    let t = theme::theme();
    col().grow(1.0).min_w(0.0).min_h(0.0).h_full().gap(theme::SECTION_GAP).padding(24.0).fill(t.bg).child(header(s)).child(col().grow(1.0).min_w(0.0).min_h(0.0).child(content(s, cx)))
}
pub fn view(s: &State, cx: &mut Cx<State>) -> El {
    let t = theme::theme();
    row().w_full().h_full().gap(theme::SECTION_GAP).fill(t.bg).child(col().h_full().gap(theme::GAP).padding(8.0).fill(t.card).child(nav::nav(s, &mut *cx))).child(shell_body(s, cx))
}
fn init() -> State {
    State::default()
}
fn main() {
    rune::run(AppSpec::<State> { ..AppSpec::new("Project Radar", (1024.0, 640.0), init, view) });
}
