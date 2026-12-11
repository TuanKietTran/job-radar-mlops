//! Matches view for Project Radar.
//!
//! Render-only over State.matches. No network calls here.
//! Payloads from radar/matching/api.py, radar/matching/store.py and
//! radar/matching/scorer.py: GET /api/matches returns a list of
//! {opportunity_id, score, result, scored_at}; GET /api/matches/{id}
//! returns one such object; POST /api/matches/rank returns the same
//! entries plus title, category and status. result holds score,
//! components, weights, explanation, confidence and hard_fail.
//! Null means not fetched; an empty list or object means no matches.
//! Only fields present in the payload are shown. Offline is explicit:
//! "Offline" plus "Data has not been loaded." when not connected.
//! This file is not wired into main.rs; dispatch stays with
//! opportunities::view until a Matches screen is added there.

use crate::{components, theme};
use rune::tok::type_;
use rune::{col, row, text, El};
use serde_json::Value;

const MAX_MATCHES: usize = 50;

fn field<'a>(v: &'a Value, key: &str) -> &'a str {
    v.get(key).and_then(|x| x.as_str()).unwrap_or("")
}

fn number(v: &Value, key: &str) -> Option<f64> {
    v.get(key).and_then(|x| x.as_f64())
}

fn result<'a>(v: &'a Value) -> &'a Value {
    v.get("result").unwrap_or(v)
}

fn score(v: &Value) -> Option<f64> {
    number(v, "score").or_else(|| number(result(v), "score"))
}

fn items<'a>(v: &'a Value) -> Vec<&'a Value> {
    if let Some(a) = v.as_array() {
        return a.iter().collect();
    }
    if let Some(a) = v.get("items").and_then(|x| x.as_array()) {
        return a.iter().collect();
    }
    if let Some(o) = v.as_object() {
        if o.is_empty() {
            return Vec::new();
        }
        return vec![v];
    }
    Vec::new()
}

fn string_list(v: &Value, key: &str) -> Vec<String> {
    for source in [v, result(v)] {
        if let Some(a) = source.get(key).and_then(|x| x.as_array()) {
            let lines: Vec<String> = a
                .iter()
                .filter_map(|x| x.as_str().map(|s| s.to_string()))
                .collect();
            if !lines.is_empty() {
                return lines;
            }
        }
    }
    Vec::new()
}

fn explanation_lines(v: &Value) -> Vec<String> {
    let lines = string_list(v, "explanation");
    if !lines.is_empty() {
        return lines;
    }
    for source in [v, result(v)] {
        if let Some(s) = source.get("explanation").and_then(|x| x.as_str()) {
            if !s.is_empty() {
                return vec![s.to_string()];
            }
        }
    }
    string_list(v, "reasons")
}

fn component_lines(v: &Value) -> Vec<String> {
    let mut out = Vec::new();
    let comp = result(v)
        .get("components")
        .or_else(|| v.get("components"));
    if let Some(o) = comp.and_then(|x| x.as_object()) {
        for key in [
            "skills",
            "semantic",
            "experience",
            "budget",
            "deadline",
            "complexity",
            "history",
        ] {
            if let Some(n) = o.get(key).and_then(|x| x.as_f64()) {
                out.push(format!("{}: {:.2}", key, n));
            }
        }
    }
    out
}

fn match_lines(m: &Value) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    let title = field(m, "title");
    if !title.is_empty() {
        lines.push(format!("Title: {}", title));
    }
    let opp = field(m, "opportunity_id");
    if !opp.is_empty() {
        lines.push(format!("Opportunity: {}", opp));
    }
    let category = field(m, "category");
    if !category.is_empty() {
        lines.push(format!("Category: {}", category));
    }
    let status = field(m, "status");
    if !status.is_empty() {
        lines.push(format!("Status: {}", status));
    }
    if let Some(s) = score(m) {
        lines.push(format!("Score: {}", s));
    }
    let scored_at = field(m, "scored_at");
    if !scored_at.is_empty() {
        lines.push(format!("Scored at: {}", scored_at));
    }
    if let Some(c) = number(result(m), "confidence") {
        lines.push(format!("Confidence: {}", c));
    }
    for fail in string_list(m, "hard_fail") {
        lines.push(format!("Hard fail: {}", fail));
    }
    lines.extend(component_lines(m));
    lines.extend(explanation_lines(m));
    lines
}

fn match_card(m: &Value, t: &rune::tok::Theme) -> Option<El> {
    let lines = match_lines(m);
    if lines.is_empty() {
        return None;
    }
    let title = field(m, "title");
    let mut c = col()
        .w_full()
        .gap(theme::GAP)
        .padding(12.0)
        .fill(t.card)
        .radius(theme::CARD_RADIUS)
        .border(1.0, t.card_border);
    if !title.is_empty() {
        c = c.child(text(title).font(type_::TITLE).color(t.text));
    }
    for line in &lines {
        if line.starts_with("Title: ") {
            continue;
        }
        c = c.child(text(line.as_str()).color(t.text_secondary));
    }
    Some(c)
}

pub fn view(s: &crate::state::State, cx: &mut rune::Cx<crate::state::State>) -> rune::El {
    let _ = cx;
    let t = theme::theme();
    let mut root = col()
        .w_full()
        .h_full()
        .gap(theme::SECTION_GAP)
        .fill(t.bg)
        .padding(24.0)
        .child(components::title("Matches"))
        .child(col().w_full().h(1.0).fill(t.separator));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }
    if !s.connected {
        root = root.child(text("Offline").color(t.text));
        root = root.child(text("Data has not been loaded.").color(t.text_secondary));
        root = root.child(components::empty_state("Matches not loaded."));
        return root;
    }
    if s.matches.is_null() {
        root = root.child(components::empty_state("Matches not fetched."));
        return root;
    }
    if !s.matches.is_array() && !s.matches.is_object() {
        root = root.child(components::empty_state("Matches unavailable."));
        return root;
    }
    let list = items(&s.matches);
    if list.is_empty() {
        root = root.child(components::empty_state("No matches."));
        return root;
    }
    let total = list.len();
    let mut cards: Vec<El> = Vec::new();
    for m in list.iter().take(MAX_MATCHES) {
        if let Some(c) = match_card(m, &t) {
            cards.push(c);
        }
    }
    if cards.is_empty() {
        root = root.child(components::empty_state("Matches unavailable."));
        return root;
    }
    let count = format!("Showing {} of {} matches", cards.len(), total);
    root = root.child(text(count.as_str()).color(t.text_secondary));
    for c in cards {
        root = root.child(c);
    }
    root
}
