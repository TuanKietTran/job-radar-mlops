//! Left navigation for the Project Radar shell.
//! One focusable button per Screen; the active screen uses the
//! accent fill, the rest use the control fill. Buttons only
//! switch State.screen; no network runs here.
use crate::state::{Screen, State};
use crate::theme;
use rune::tok::{self, type_};
use rune::{col, el, text, Cx, El};
fn button(label: &str, key: &str, screen: Screen, s: &State) -> El {
    let t = theme::theme();
    let active = s.screen == screen;
    el().key(key).role("button").label(label).focusable(true).size(theme::NAV_WIDTH - 16.0, theme::BUTTON_HEIGHT).radius(theme::BUTTON_RADIUS).fill(if active { tok::accent(3, true) } else { t.control_off }).on_press(move |s: &mut State| s.screen = screen).child(text(label).color(if active { t.bg } else { t.text }))
}
pub fn nav(s: &State, _: &mut Cx<State>) -> El {
    let t = theme::theme();
    col().gap(theme::GAP).child(text("Project Radar").font(type_::TITLE).color(t.text)).child(button("Overview", "nav-overview", Screen::Overview, s)).child(button("Opportunities", "nav-opportunities", Screen::Opportunities, s)).child(button("Matches", "nav-matches", Screen::Matches, s)).child(button("Proposals", "nav-proposals", Screen::Proposals, s)).child(button("Workflows", "nav-workflows", Screen::Workflows, s)).child(button("Agents", "nav-agents", Screen::Agents, s)).child(button("Profile", "nav-profile", Screen::Profile, s)).child(button("Inbox", "nav-inbox", Screen::Inbox, s)).child(button("Settings", "nav-settings", Screen::Settings, s))
}
