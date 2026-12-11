//! Workflows view for Project Radar.
//!
//! Render-only over State.workflows. No network calls here.
use rune::{col, text, tok};
use serde_json::Value;

fn f<'a>(v: &'a Value, k: &str) -> &'a str {
    v.get(k).and_then(|x| x.as_str()).unwrap_or("")
}

pub fn view(s: &crate::state::State, cx: &mut rune::Cx<crate::state::State>) -> rune::El {
    let _ = cx;
    let t = tok::theme(true);
    let items: &[Value] = if let Some(a) = s.workflows.as_array() {
        a.as_slice()
    } else if let Some(a) = s.workflows.get("items").and_then(|v| v.as_array()) {
        a.as_slice()
    } else {
        &[]
    };
    let total = s.workflows.get("total").and_then(|v| v.as_u64()).map(|n| n as usize).unwrap_or(items.len());
    let shown = total.min(50);
    let mut root = col().w_full().h_full().gap(12.0).fill(t.bg).child(text("Workflows").color(t.text));
    root = root.child(text("This view does not execute submissions.").color(t.text));
    let conn = if s.connected { "connected" } else { "not connected" };
    let head = format!("{} workflows | {} | {}", total, conn, s.base_url);
    root = root.child(text(head.as_str()).color(t.text));
    if !s.status.is_empty() {
        let line = format!("Status: {}", s.status);
        root = root.child(text(line.as_str()).color(t.text));
    }
    if !s.error.is_empty() {
        let line = format!("Error: {}", s.error);
        root = root.child(text(line.as_str()).color(t.text));
    }
    if !s.connected {
        root = root.child(text("Not connected").color(t.text));
    } else if items.is_empty() {
        root = root.child(text("No workflows").color(t.text));
    }
    for w in items.iter().take(50) {
        let id = f(w, "id");
        let short = if id.len() > 8 { &id[id.len() - 8..] } else { id };
        let line = format!("{} | {} | {} | {}", short, f(w, "kind"), f(w, "status"), f(w, "created_at"));
        root = root.child(text(line.as_str()).color(t.text));
        let line2 = format!("state: {} | error: {} | updated: {}", f(w, "state"), f(w, "error"), f(w, "updated_at"));
        root = root.child(text(line2.as_str()).color(t.text));
        let line3 = match w.get("steps") {
            Some(Value::Array(a)) => format!("steps: {}", a.len()),
            _ => "steps: absent".to_string(),
        };
        root = root.child(text(line3.as_str()).color(t.text));
        let mut shown_ac = false;
        if let Some(list) = w.get("approvals").and_then(|v| v.as_array()) {
            for a in list {
                let line = format!("approval: {} | {}", f(a, "id"), f(a, "status"));
                root = root.child(text(line.as_str()).color(t.text));
                shown_ac = true;
            }
        }
        if let Some(list) = w.get("challenges").and_then(|v| v.as_array()) {
            for c in list {
                let line = format!("challenge: {} | {}", f(c, "id"), f(c, "status"));
                root = root.child(text(line.as_str()).color(t.text));
                shown_ac = true;
            }
        }
        if !shown_ac {
            root = root.child(text("No approvals or challenges").color(t.text));
        }
    }
    if total > shown {
        let line = format!("Showing 50 of {}", total);
        root = root.child(text(line.as_str()).color(t.text));
    }
    root
}
