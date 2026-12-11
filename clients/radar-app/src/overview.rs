//! Overview view for Project Radar.
//!
//! Render-only over State.overview (GET /api/overview).
//! No network calls here. R01 layout: header, three stat cells
//! (Opportunities, Awaiting your approval, Submissions), then Fit scope (counts plus recent opportunities) and
//! Needs you (pending approvals plus open challenges) panels,
//! followed by Running agents and Policy panels. Null means not
//! fetched; the null state still renders the full dashboard shape
//! with "—" stat cells and "No overview loaded yet." panel notes.
//! No stat is invented: only counts and lists the server returns.
//! Offline and unfetched are distinct: when not connected the
//! unloaded panels read "Data has not been loaded.", when connected
//! but unfetched they read "No overview loaded yet." Loaded data
//! is still shown when present, even while offline.
use crate::{components, theme};
use rune::{col, row, text, El};
use serde_json::Value;

fn scalar(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}

fn field<'a>(v: &'a Value, k: &str) -> &'a str {
    v.get(k).and_then(|x| x.as_str()).unwrap_or("")
}

fn count_lines(counts: &Value) -> Vec<String> {
    let mut out = Vec::new();
    for k in ["opportunities", "agents", "tasks", "proposals", "submissions", "matches", "unread_notifications"] {
        let line = match counts.get(k) {
            Some(Value::Number(n)) => format!("{}: {}", k, n),
            Some(v) => {
                let s = scalar(v);
                if s.is_empty() { format!("{}: unknown", k) } else { format!("{}: {}", k, s) }
            }
            None => format!("{}: unknown", k),
        };
        out.push(line);
    }
    out
}

fn item_lines(v: Option<&Value>, keys: &[&str], empty: &str, missing: &str) -> Vec<String> {
    match v {
        Some(Value::Array(a)) => {
            if a.is_empty() {
                return vec![empty.to_string()];
            }
            let mut out = Vec::new();
            for item in a.iter().take(50) {
                let mut parts: Vec<String> = Vec::new();
                for k in keys {
                    let f = field(item, k);
                    if !f.is_empty() {
                        parts.push(f.to_string());
                    }
                }
                if !parts.is_empty() {
                    out.push(parts.join(" | "));
                }
            }
            if out.is_empty() { vec![empty.to_string()] } else { out }
        }
        _ => vec![missing.to_string()],
    }
}

fn stat_cell(label: &str, value: &str) -> El {
    let t = theme::theme();
    col()
        .grow(1.0)
        .min_w(0.0)
        .min_h(72.0)
        .gap(theme::GAP)
        .padding(16.0)
        .fill(t.card)
        .radius(theme::CARD_RADIUS)
        .border(1.0, t.card_border)
        .child(text(label).color(t.text_secondary))
        .child(text(value).color(t.text))
}

fn summary_row(opportunities: &str, approvals: &str, submissions: &str) -> El {
    row()
        .w_full()
        .min_w(0.0)
        .gap(theme::SECTION_GAP)
        .child(stat_cell("Opportunities", opportunities))
        .child(stat_cell("Awaiting your approval", approvals))
        .child(stat_cell("Submissions", submissions))
}

fn panel(label: &str, body: El) -> El {
    let t = theme::theme();
    col()
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .gap(theme::GAP)
        .padding(16.0)
        .fill(t.card)
        .radius(theme::CARD_RADIUS)
        .border(1.0, t.card_border)
        .child(components::section(label, body))
}

fn panel_row(left: El, right: El) -> El {
    row()
        .w_full()
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .gap(theme::SECTION_GAP)
        .child(left)
        .child(right)
}

fn lines_body(lines: &[String]) -> El {
    let t = theme::theme();
    let mut c = col().gap(theme::GAP);
    for line in lines {
        c = c.child(text(line.as_str()).color(t.text));
    }
    c
}

fn note_body(note: &str) -> El {
    let t = theme::theme();
    col().gap(theme::GAP).child(text(note).color(t.text_secondary))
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
        .child(components::title("Overview"))
        .child(col().w_full().h(1.0).fill(t.separator));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }
    let o = s.overview.as_object();
    let (opp_stat, approval_stat, submit_stat) = match o {
        Some(o) => {
            let num = |key: &str| {
                o.get("counts")
                    .and_then(|c| c.get(key))
                    .map(|v| scalar(v))
                    .filter(|v| !v.is_empty())
                    .unwrap_or_else(|| "—".to_string())
            };
            let approvals = match o.get("pending_approvals") {
                Some(Value::Array(a)) => a.len().to_string(),
                _ => "—".to_string(),
            };
            (num("opportunities"), approvals, num("submissions"))
        }
        None => ("—".to_string(), "—".to_string(), "—".to_string()),
    };
    root = root.child(summary_row(&opp_stat, &approval_stat, &submit_stat));
    match o {
        Some(o) => {
            let counts = match o.get("counts") {
                Some(c) if c.is_object() => count_lines(c),
                _ => vec!["Counts not available.".to_string()],
            };
            let opps = item_lines(o.get("opportunities"), &["title", "organization", "category", "status"], "No opportunities.", "Recent opportunities not available.");
            let fit = col()
                .gap(theme::SECTION_GAP)
                .child(components::section("Counts", lines_body(&counts)))
                .child(components::section("Recent opportunities", lines_body(&opps)));
            let approvals = o.get("pending_approvals");
            let challenges = o.get("open_challenges");
            let needs_available = matches!(approvals, Some(Value::Array(_))) || matches!(challenges, Some(Value::Array(_)));
            let mut needs: Vec<String> = Vec::new();
            if !needs_available {
                needs.push("Needs you not available.".to_string());
            } else {
                needs.extend(item_lines(approvals, &["id", "subject_type", "subject_id", "status"], "", ""));
                needs.extend(item_lines(challenges, &["id", "submission_id", "kind", "status"], "", ""));
                needs.retain(|l| !l.is_empty());
                if needs.is_empty() {
                    needs.push("Nothing needs you yet.".to_string());
                }
            }
            let needs_panel = panel("Needs you", lines_body(&needs));
            root = root.child(panel_row(panel("Fit scope", fit), needs_panel));
            let agents = item_lines(o.get("running_agents"), &["id", "role", "status"], "No running agents.", "Running agents not available.");
            let policy = match o.get("policy_mode") {
                Some(Value::String(p)) => format!("policy_mode: {}", p),
                _ => "Policy mode not available.".to_string(),
            };
            root = root.child(panel_row(
                panel("Running agents", lines_body(&agents)),
                panel("Policy", lines_body(&[policy])),
            ));
        }
        None => {
            let note_text = if s.connected {
                "No overview loaded yet."
            } else {
                "Data has not been loaded."
            };
            root = root.child(panel_row(
                panel("Fit scope", note_body(note_text)),
                panel("Needs you", note_body(note_text)),
            ));
            root = root.child(panel_row(
                panel("Running agents", note_body(note_text)),
                panel("Policy", note_body(note_text)),
            ));
        }
    }
    root
}
