//! Inbox view for Project Radar.
//!
//! Render-only over State.notifications (GET /api/notifications,
//! radar/notify.py + radar/api/system.py): a bare list of
//! {id, at, kind, title, body, link, read}, newest first, read as
//! 0/1. No network calls here, no mark-read action, link is not
//! rendered, this view has no navigation.
//!
//! R01 layout, same shape as main.rs offline_view: header, separator,
//! a three-cell summary row, then two balanced panels, Notifications
//! and Messages. There is no /api/messages endpoint and no messages
//! payload in State, so the Messages panel never invents records: it
//! states not loaded / not available. Null notifications means not
//! loaded, an empty list means no notifications. Offline is explicit
//! here too: "Offline" plus "Data has not been loaded.", with "—"
//! summary cells.
use crate::{components, theme};
use rune::tok::type_;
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

fn items<'a>(v: &'a Value) -> &'a [Value] {
    if let Some(a) = v.as_array() {
        a.as_slice()
    } else if let Some(a) = v.get("items").and_then(|x| x.as_array()) {
        a.as_slice()
    } else {
        &[]
    }
}

fn is_unread(v: &Value) -> bool {
    match v.get("read") {
        Some(Value::Bool(b)) => !b,
        Some(Value::Number(n)) => n.as_i64() == Some(0),
        Some(Value::String(s)) => s == "0" || s == "false",
        _ => false,
    }
}

fn card(title: &str, body: &str, meta: &str, t: &rune::tok::Theme) -> El {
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
    if !body.is_empty() {
        c = c.child(text(body).color(t.text_secondary));
    }
    if !meta.is_empty() {
        c = c.child(text(meta).color(t.text_secondary));
    }
    c
}

fn notification_card(v: &Value, t: &rune::tok::Theme) -> Option<El> {
    if let Some(o) = v.as_object() {
        let title = field(v, "title");
        let body = field(v, "body");
        let mut meta: Vec<String> = Vec::new();
        let kind = field(v, "kind");
        if !kind.is_empty() {
            meta.push(kind.to_string());
        }
        let at = field(v, "at");
        if !at.is_empty() {
            meta.push(at.to_string());
        }
        if v.get("read").is_some() {
            meta.push(if is_unread(v) { "unread".to_string() } else { "read".to_string() });
        }
        if title.is_empty() && body.is_empty() && meta.is_empty() {
            let mut parts: Vec<String> = Vec::new();
            for (k, val) in o {
                let sv = scalar(val);
                if !sv.is_empty() {
                    parts.push(format!("{}: {}", k, sv));
                }
            }
            if parts.is_empty() {
                return None;
            }
            return Some(card("", &parts.join(" | "), "", t));
        }
        return Some(card(title, body, &meta.join(" \u{00b7} "), t));
    }
    let line = scalar(v);
    if line.is_empty() {
        None
    } else {
        Some(card(&line, "", "", t))
    }
}

fn summary_cell(label: &str, value: &str) -> El {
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

fn summary_row(total: &str, unread: &str, read: &str) -> El {
    row()
        .w_full()
        .min_w(0.0)
        .gap(theme::SECTION_GAP)
        .child(summary_cell("Notifications", total))
        .child(summary_cell("Unread", unread))
        .child(summary_cell("Read", read))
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

fn panels(notifications: El, messages: El) -> El {
    row()
        .w_full()
        .grow(1.0)
        .min_w(0.0)
        .min_h(0.0)
        .gap(theme::SECTION_GAP)
        .child(panel("Notifications", notifications))
        .child(panel("Messages", messages))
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
        .child(components::title("Inbox"))
        .child(col().w_full().h(1.0).fill(t.separator));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }
    if !s.connected {
        root = root.child(text("Offline").color(t.text));
        root = root.child(text("Data has not been loaded.").color(t.text));
        root = root.child(summary_row("—", "—", "—"));
        root = root.child(panels(
            col().gap(theme::GAP).child(text("Data has not been loaded.").color(t.text)),
            col().gap(theme::GAP).child(text("Data has not been loaded.").color(t.text)),
        ));
        return root;
    }
    if s.notifications.is_null() {
        root = root.child(summary_row("—", "—", "—"));
        root = root.child(panels(
            col().gap(theme::GAP).child(text("Notifications not loaded.").color(t.text)),
            col().gap(theme::GAP).child(text("Messages not loaded.").color(t.text)),
        ));
        return root;
    }
    let list = items(&s.notifications);
    let unread = list.iter().filter(|v| is_unread(v)).count();
    let read = list.len() - unread;
    let total = list.len().to_string();
    let unread_s = unread.to_string();
    let read_s = read.to_string();
    root = root.child(summary_row(&total, &unread_s, &read_s));
    let mut notif_body = col().gap(theme::GAP);
    if list.is_empty() {
        notif_body = notif_body.child(text("No notifications.").color(t.text));
    } else {
        let shown = list.len().min(50);
        for v in list.iter().take(50) {
            if let Some(c) = notification_card(v, &t) {
                notif_body = notif_body.child(c);
            }
        }
        if list.len() > shown {
            let more = format!("Showing {} of {} notifications", shown, list.len());
            notif_body = notif_body.child(text(more.as_str()).color(t.text_secondary));
        }
    }
    let messages_body = col()
        .gap(theme::GAP)
        .child(text("Messages not available.").color(t.text));
    root = root.child(panels(notif_body, messages_body));
    root
}
