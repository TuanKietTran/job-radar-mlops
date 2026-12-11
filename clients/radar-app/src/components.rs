//! Shared shell components: title, card, status banner, and the
//! empty / loading / error states every view reuses.
//! Colours, radii and padding follow design/penpot/radar/tokens.json
//! (R00): card radius 8, card padding 16, neutral-700 border,
//! one blue accent; status uses the semantic colours, never the accent.
//! No network runs here.
use crate::state::State;
use crate::theme;
use rune::tok::type_;
use rune::{col, text, El};
pub fn title(label: &str) -> El {
    let t = theme::theme();
    text(label).font(type_::TITLE).color(t.text)
}
pub fn card(body: El) -> El {
    let t = theme::theme();
    col().w_full().gap(theme::GAP).padding(theme::CARD_PADDING).fill(t.card).radius(theme::CARD_RADIUS).border(1.0, t.card_border).child(body)
}
pub fn status_banner(s: &State) -> El {
    let t = theme::theme();
    let (line, color) = if !s.error.is_empty() { (s.error.as_str(), theme::bad()) } else if !s.status.is_empty() { (s.status.as_str(), t.text) } else if s.connected { ("Connected", theme::good()) } else { ("Not connected", t.text_secondary) };
    col().w_full().gap(theme::GAP).padding(12.0).fill(t.card).radius(theme::CARD_RADIUS).border(1.0, t.card_border).child(text(line).color(color))
}
pub fn empty_state(label: &str) -> El {
    let t = theme::theme();
    col().w_full().gap(theme::GAP).padding(theme::CARD_PADDING).fill(t.card).radius(theme::CARD_RADIUS).border(1.0, t.card_border).child(text(label).color(t.text_secondary))
}
pub fn loading_state() -> El {
    let t = theme::theme();
    col().w_full().gap(theme::GAP).padding(theme::CARD_PADDING).fill(t.card).radius(theme::CARD_RADIUS).border(1.0, t.card_border).child(text("Loading...").color(t.indicator))
}
pub fn error_state(error: &str) -> El {
    let t = theme::theme();
    col().w_full().gap(theme::GAP).padding(12.0).fill(t.card).radius(theme::CARD_RADIUS).border(1.0, theme::bad()).child(text(if error.is_empty() { "Something went wrong." } else { error }).color(theme::bad()))
}
pub fn section(label: &str, body: El) -> El {
    let t = theme::theme();
    col().gap(theme::GAP).child(text(label).color(t.text)).child(col().w_full().h(1.0).fill(t.separator)).child(body)
}
