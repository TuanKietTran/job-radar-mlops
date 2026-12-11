//! Opportunities view for Project Radar.
//!
//! Render-only over State.opportunities, State.opportunity and
//! State.matches. No network calls here.
//! GET /api/opportunities returns {items, total}
//! (radar/opportunities/api.py); GET /api/matches/{id} returns
//! {opportunity_id, score, result, scored_at} where result holds the
//! scorer payload {score, components, weights, explanation,
//! confidence, hard_fail} (radar/matching/api.py, store.py, scorer.py).
//! Null means not fetched; an empty list means no opportunities.
//! Only fields present in the payload are shown.

use crate::{components, theme};
use rune::tok::type_;
use rune::{col, text};

fn field<'a>(v: &'a serde_json::Value, key: &str) -> &'a str {
    v.get(key).and_then(|x| x.as_str()).unwrap_or("")
}

fn number(v: &serde_json::Value, key: &str) -> Option<f64> {
    v.get(key).and_then(|x| x.as_f64())
}

fn budget(v: &serde_json::Value) -> String {
    let range = match (number(v, "budget_min"), number(v, "budget_max")) {
        (Some(lo), Some(hi)) if (hi - lo).abs() < 0.5 => format!("{lo:.0}"),
        (Some(lo), Some(hi)) => format!("{lo:.0} - {hi:.0}"),
        (Some(lo), None) => format!("{lo:.0}+"),
        (None, Some(hi)) => format!("up to {hi:.0}"),
        (None, None) => String::new(),
    };
    if range.is_empty() {
        return range;
    }
    let currency = field(v, "currency");
    if currency.is_empty() {
        range
    } else {
        format!("{range} {currency}")
    }
}

fn skills(v: &serde_json::Value) -> String {
    match v.get("skills").and_then(|x| x.as_array()) {
        Some(items) => items.iter().filter_map(|x| x.as_str()).collect::<Vec<_>>().join(", "),
        None => String::new(),
    }
}

fn meta(v: &serde_json::Value) -> String {
    let mut parts: Vec<&str> = Vec::new();
    for key in ["organization", "location", "status"] {
        let item = field(v, key);
        if !item.is_empty() {
            parts.push(item);
        }
    }
    if v.get("remote").and_then(|x| x.as_bool()).unwrap_or(false) {
        parts.push("remote");
    }
    parts.join(" | ")
}

fn list_items<'a>(v: &'a serde_json::Value) -> Vec<&'a serde_json::Value> {
    if let Some(items) = v.as_array() {
        return items.iter().collect();
    }
    if let Some(items) = v.get("items").and_then(|x| x.as_array()) {
        return items.iter().collect();
    }
    Vec::new()
}

fn match_for<'a>(matches: &'a serde_json::Value, opp_id: &str) -> Option<&'a serde_json::Value> {
    if opp_id.is_empty() {
        return None;
    }
    if let Some(items) = matches.as_array() {
        return items.iter().find(|m| field(m, "opportunity_id") == opp_id);
    }
    if field(matches, "opportunity_id") == opp_id {
        return Some(matches);
    }
    None
}

fn explanation(v: &serde_json::Value) -> Option<String> {
    for key in ["explanation", "match_explanation", "summary", "reason"] {
        let item = field(v, key);
        if !item.is_empty() {
            return Some(item.to_string());
        }
        if let Some(result) = v.get("result") {
            let item = field(result, key);
            if !item.is_empty() {
                return Some(item.to_string());
            }
        }
    }
    for source in [v, v.get("result").unwrap_or(&serde_json::Value::Null)] {
        if let Some(items) = source.get("reasons").and_then(|x| x.as_array()) {
            let joined = items.iter().filter_map(|x| x.as_str()).collect::<Vec<_>>().join("; ");
            if !joined.is_empty() {
                return Some(joined);
            }
        }
    }
    None
}

fn match_score(v: &serde_json::Value) -> Option<f64> {
    if let Some(score) = number(v, "score") {
        return Some(score);
    }
    v.get("result").and_then(|r| number(r, "score"))
}

fn card(v: &serde_json::Value, m: Option<&serde_json::Value>) -> rune::El {
    let t = theme::theme();
    let title = field(v, "title");
    let mut c = col().w_full().gap(theme::GAP).padding(12.0).fill(t.card).radius(theme::CARD_RADIUS).border(1.0, t.card_border);
    if !title.is_empty() {
        c = c.child(text(title).font(type_::TITLE).color(t.text));
    }
    let meta_s = meta(v);
    if !meta_s.is_empty() {
        c = c.child(text(meta_s.as_str()).color(t.text_secondary));
    }
    let source = field(v, "source");
    if !source.is_empty() {
        let line = format!("Source: {source}");
        c = c.child(text(line.as_str()).color(t.text));
    }
    let b = budget(v);
    if !b.is_empty() {
        let line = format!("Budget: {b}");
        c = c.child(text(line.as_str()).color(t.text));
    }
    let deadline = field(v, "deadline");
    if !deadline.is_empty() {
        let line = format!("Deadline: {deadline}");
        c = c.child(text(line.as_str()).color(t.text));
    }
    let sk = skills(v);
    if !sk.is_empty() {
        let line = format!("Skills: {sk}");
        c = c.child(text(line.as_str()).color(t.text));
    }
    let desc = field(v, "description");
    if !desc.is_empty() {
        let short: String = desc.chars().take(200).collect();
        let line = if desc.chars().count() > 200 { format!("{short}...") } else { short };
        c = c.child(text(line.as_str()).color(t.text));
    }
    if let Some(mv) = m {
        if let Some(score) = match_score(mv) {
            let line = format!("Match score: {score:.2}");
            c = c.child(text(line.as_str()).color(t.text));
        }
        let scored_at = field(mv, "scored_at");
        let scored_at = if scored_at.is_empty() {
            mv.get("result").map(|r| field(r, "scored_at")).unwrap_or("")
        } else {
            scored_at
        };
        if !scored_at.is_empty() {
            let line = format!("Scored at: {scored_at}");
            c = c.child(text(line.as_str()).color(t.text));
        }
        if let Some(exp) = explanation(mv) {
            let line = format!("Match: {exp}");
            c = c.child(text(line.as_str()).color(t.text));
        }
    }
    c
}

pub fn view(s: &crate::state::State, cx: &mut rune::Cx<crate::state::State>) -> rune::El {
    let _ = cx;
    let t = theme::theme();
    let mut root = col().w_full().h_full().gap(theme::SECTION_GAP).fill(t.bg).padding(12.0).child(components::title("Opportunities"));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }



    if s.opportunity.is_object() && !s.opportunity.as_object().map(|o| o.is_empty()).unwrap_or(true) {
        let opp_id = field(&s.opportunity, "id");
        let m = match_for(&s.matches, opp_id);
        root = root.child(components::section("Detail", card(&s.opportunity, m)));
    }
    let items = list_items(&s.opportunities);
    let total = s.opportunities.get("total").and_then(|x| x.as_u64()).unwrap_or(items.len() as u64);
    if s.opportunities.is_null() {
        root = root.child(components::empty_state("Opportunities not loaded."));
    } else if items.is_empty() {
        root = root.child(components::empty_state("No opportunities."));
    } else {
        let count_s = format!("Showing {} of {} opportunities", items.len().min(50), total);
        root = root.child(text(count_s.as_str()).color(t.text_secondary));
        for opp in items.iter().take(50) {
            let opp_id = field(opp, "id");
            let m = match_for(&s.matches, opp_id);
            root = root.child(card(opp, m));
        }
    }
    root
}
