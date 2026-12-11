//! Proposals view for Project Radar.
//!
//! Render-only over State.proposals from GET /api/proposals
//! (radar/proposals/api.py), which returns {'items': [...]} ordered
//! by created_at DESC, limit 50. List rows carry id,
//! opportunity_id, status, current_version, created_at, updated_at
//! (radar/proposals/store.py). The list endpoint does not attach a
//! nested version object, so version detail (sections, pricing,
//! claims) is shown only when one is present on the row.
//! Layout follows design/penpot/radar R05 (Proposal Workshop):
//! a proposals rail, a proposal-detail panel, and a claims-ledger
//! panel. Null means not loaded, an empty list means no proposals.
//! No network calls here, no mock data, and no revise or submit
//! action: the detail panels show only the latest (first) proposal.
//! Statuses: draft, ready, submitted, won, lost, archived.
use crate::{components, theme};
use rune::tok::type_;
use rune::{col, row, text, El};
use serde_json::Value;

const STATUSES: [&str; 6] = ["draft", "ready", "submitted", "won", "lost", "archived"];

fn field<'a>(v: &'a Value, k: &str) -> &'a str {
    v.get(k).and_then(|x| x.as_str()).unwrap_or("")
}

fn scalar(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}

fn items<'a>(v: &'a Value) -> &'a [Value] {
    if let Some(a) = v.as_array() {
        a.as_slice()
    } else if let Some(a) = v.get("items").and_then(|x| x.as_array()) {
        a.as_slice()
    } else {
        &[]
    }
}

fn short_id(id: &str) -> String {
    let n = id.chars().count();
    if n > 8 {
        id.chars().skip(n - 8).collect()
    } else {
        id.to_string()
    }
}

fn version_num(v: &Value) -> u64 {
    v.get("current_version").and_then(|x| x.as_u64()).unwrap_or(0)
}

fn version_obj<'a>(v: &'a Value) -> Option<&'a Value> {
    v.get("version").filter(|x| x.is_object())
}

fn body_snippet(v: &Value, limit: usize) -> Option<String> {
    let body = v.get("version")?.get("body_md")?.as_str()?;
    if body.is_empty() {
        return None;
    }
    let short: String = body.chars().take(limit).collect();
    Some(if body.chars().count() > limit {
        format!("{short}...")
    } else {
        short
    })
}

fn lines_el(lines: &[String], t: &rune::tok::Theme) -> El {
    let mut c = col().gap(theme::GAP);
    for line in lines {
        c = c.child(text(line.as_str()).color(t.text));
    }
    c
}

fn card(v: &Value, t: &rune::tok::Theme) -> El {
    let mut c = col()
        .w_full()
        .gap(theme::GAP)
        .padding(12.0)
        .fill(t.card)
        .radius(theme::CARD_RADIUS)
        .border(1.0, t.card_border);
    let heading = format!("Proposal {}", short_id(field(v, "id")));
    c = c.child(text(heading.as_str()).font(type_::TITLE).color(t.text));
    let mut meta: Vec<String> = Vec::new();
    let status = field(v, "status");
    if !status.is_empty() {
        meta.push(status.to_string());
    }
    meta.push(format!("v{}", version_num(v)));
    let opp = field(v, "opportunity_id");
    if !opp.is_empty() {
        meta.push(format!("opportunity: {opp}"));
    }
    c = c.child(text(meta.join(" · ").as_str()).color(t.text_secondary));
    let mut dates: Vec<String> = Vec::new();
    let created = field(v, "created_at");
    if !created.is_empty() {
        dates.push(format!("created {created}"));
    }
    let updated = field(v, "updated_at");
    if !updated.is_empty() {
        dates.push(format!("updated {updated}"));
    }
    if !dates.is_empty() {
        c = c.child(text(dates.join(" · ").as_str()).color(t.text_secondary));
    }
    if let Some(snippet) = body_snippet(v, 200) {
        c = c.child(text(snippet.as_str()).color(t.text));
    }
    c
}

fn detail_lines(v: &Value) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    let id = field(v, "id");
    if !id.is_empty() {
        lines.push(format!("id: {id}"));
    }
    let status = field(v, "status");
    if !status.is_empty() {
        lines.push(format!("status: {status}"));
    }
    lines.push(format!("version: v{}", version_num(v)));
    let opp = field(v, "opportunity_id");
    if !opp.is_empty() {
        lines.push(format!("opportunity: {opp}"));
    }
    let created = field(v, "created_at");
    if !created.is_empty() {
        lines.push(format!("created: {created}"));
    }
    let updated = field(v, "updated_at");
    if !updated.is_empty() {
        lines.push(format!("updated: {updated}"));
    }
    let Some(ver) = version_obj(v) else {
        lines.push("Version detail not available.".to_string());
        return lines;
    };
    let by = field(ver, "created_by");
    if !by.is_empty() {
        lines.push(format!("version by: {by}"));
    }
    let at = field(ver, "created_at");
    if !at.is_empty() {
        lines.push(format!("version created: {at}"));
    }
    if let Some(sections) = ver.get("sections").and_then(|x| x.as_object()) {
        for (k, val) in sections {
            let sv = scalar(val);
            if !sv.is_empty() {
                lines.push(format!("{k}: {sv}"));
            }
        }
    }
    match ver.get("pricing") {
        Some(Value::Number(n)) => lines.push(format!("pricing: {n}")),
        Some(Value::String(s)) if !s.is_empty() => lines.push(format!("pricing: {s}")),
        Some(Value::Object(o)) => {
            for (k, val) in o {
                let sv = scalar(val);
                if !sv.is_empty() {
                    lines.push(format!("pricing {k}: {sv}"));
                }
            }
        }
        _ => {}
    }
    if let Some(snippet) = body_snippet(v, 200) {
        lines.push(snippet);
    }
    lines
}

fn claim_lines(v: &Value) -> Vec<String> {
    let Some(ver) = version_obj(v) else {
        return vec!["Claims not available.".to_string()];
    };
    let Some(claims) = ver.get("claims").and_then(|x| x.as_array()) else {
        return vec!["Claims not available.".to_string()];
    };
    if claims.is_empty() {
        return vec!["No claims.".to_string()];
    }
    let mut lines: Vec<String> = Vec::new();
    for claim in claims.iter().take(10) {
        match claim {
            Value::String(s) => lines.push(s.clone()),
            Value::Object(o) => {
                let parts: Vec<String> = o
                    .values()
                    .filter_map(|x| {
                        let s = scalar(x);
                        if s.is_empty() {
                            None
                        } else {
                            Some(s)
                        }
                    })
                    .collect();
                if !parts.is_empty() {
                    lines.push(parts.join(" · "));
                }
            }
            _ => {
                let s = scalar(claim);
                if !s.is_empty() {
                    lines.push(s);
                }
            }
        }
    }
    if claims.len() > 10 {
        lines.push(format!("Showing 10 of {} claims", claims.len()));
    }
    if let Some(u) = ver.get("unsupported").and_then(|x| x.as_array()) {
        if !u.is_empty() {
            lines.push(format!("{} unsupported", u.len()));
        }
    }
    lines
}

pub fn view(s: &crate::state::State, cx: &mut rune::Cx<crate::state::State>) -> rune::El {
    let _ = cx;
    let t = theme::theme();
    let mut root = col()
        .w_full()
        .h_full()
        .gap(theme::SECTION_GAP)
        .fill(t.bg)
        .padding(12.0)
        .child(components::title("Proposals"));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }
    if s.proposals.is_null() {
        root = root.child(components::section(
            "Proposals",
            col()
                .gap(theme::GAP)
                .child(text("Proposals not loaded.").color(t.text)),
        ));
        return root;
    }
    let list = items(&s.proposals);
    if list.is_empty() {
        root = root.child(components::section(
            "Proposals",
            col()
                .gap(theme::GAP)
                .child(text("No proposals yet.").color(t.text)),
        ));
        return root;
    }
    let total = s
        .proposals
        .get("total")
        .and_then(|x| x.as_u64())
        .map(|n| n as usize)
        .unwrap_or(list.len());
    let counts: Vec<String> = STATUSES
        .iter()
        .filter_map(|st| {
            let n = list.iter().filter(|v| field(v, "status") == *st).count();
            if n > 0 {
                Some(format!("{st}: {n}"))
            } else {
                None
            }
        })
        .collect();
    let summary = if counts.is_empty() {
        format!("{total} proposals")
    } else {
        format!("{total} proposals · {}", counts.join(" · "))
    };
    root = root.child(text(summary.as_str()).color(t.text_secondary));
    let shown = list.len().min(50);
    let mut list_col = col().grow(1.0).min_w(0.0).gap(theme::GAP);
    for v in list.iter().take(50) {
        list_col = list_col.child(card(v, &t));
    }
    if list.len() > shown {
        let more = format!("Showing {shown} of {total} proposals");
        list_col = list_col.child(text(more.as_str()).color(t.text_secondary));
    }
    let latest = &list[0];
    let detail_col = col()
        .grow(1.0)
        .min_w(0.0)
        .gap(theme::SECTION_GAP)
        .child(components::section(
            "Proposal detail",
            lines_el(&detail_lines(latest), &t),
        ))
        .child(components::section(
            "Claims ledger",
            lines_el(&claim_lines(latest), &t),
        ));
    let panels = row()
        .w_full()
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .gap(theme::SECTION_GAP)
        .child(list_col)
        .child(detail_col);
    root = root.child(panels);
    root
}
