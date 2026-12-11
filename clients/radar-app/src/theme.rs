//! Theme for the Project Radar shell: quiet triage console.
//! Dark only, from design/penpot/radar/renderkit.py DARK and
//! build_r00_foundations.py (R00): graphite bg / surface / raised /
//! border, amber accent, semantic good / bad / info. tokens.json
//! is stale and is not used. No separate warning token exists in
//! R00/R01, so warning() is the amber accent; accent_soft() is
//! the raised graphite surface used for secondary controls.
//! Spacing on the 4px scale; card radius 8, control radius 6.
//! No gradients, glows, or emoji labels.
use rune::color::Color;
use rune::tok::Theme;
pub const NAV_WIDTH: f32 = 200.0;
pub const GAP: f32 = 8.0;
pub const SECTION_GAP: f32 = 16.0;
pub const PAGE_PADDING: f32 = 24.0;
pub const CARD_PADDING: f32 = 16.0;
pub const BUTTON_HEIGHT: f32 = 32.0;
pub const BUTTON_RADIUS: f32 = 6.0;
pub const CARD_RADIUS: f32 = 8.0;
pub const PILL_RADIUS: f32 = 999.0;
fn c(s: &str) -> Color {
    rune::color::hex(s).unwrap_or(Color::BLACK)
}
pub fn accent() -> Color {
    c("#E0A43A")
}
pub fn accent_soft() -> Color {
    c("#1E1F22")
}
pub fn raised() -> Color {
    c("#1E1F22")
}
pub fn accent_ink() -> Color {
    c("#1A1406")
}
pub fn good() -> Color {
    c("#6DAE7F")
}
pub fn bad() -> Color {
    c("#D9665B")
}
pub fn warning() -> Color {
    c("#E0A43A")
}
pub fn info() -> Color {
    c("#8FA3B8")
}
pub fn secondary() -> Color {
    c("#B0AFAA")
}
pub fn muted() -> Color {
    c("#7A7974")
}
pub fn theme() -> Theme {
    Theme {
        bg: c("#111213"),
        card: c("#17181A"),
        card_border: c("#2A2B2E"),
        text: c("#E8E7E3"),
        text_secondary: c("#B0AFAA"),
        separator: c("#2A2B2E"),
        control_track: c("#2A2B2E"),
        control_off: c("#2A2B2E"),
        indicator: c("#7A7974"),
        knob: c("#E8E7E3"),
        hover: c("#FFFFFF04"),
        press: c("#FFFFFF08"),
        shadow: c("#0000006B"),
        shadow_soft: c("#00000047"),
        edge: c("#0000004D"),
        knob_shadow: c("#0000004D"),
    }
}
