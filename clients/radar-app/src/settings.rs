//! Settings view for Project Radar.
//!
//! Render-only over State.settings and State.health. No network calls here.
//! Layout follows design/penpot/radar R14 (Settings-States): a Health
//! panel and a settings panel, plus a short connection summary. No panel
//! invents values: a payload that is Null was not fetched, an empty payload
//! has no entries, and arrays are shown only as a count.
//!
//! Secret-bearing values are never rendered: a key whose name suggests a
//! token, password, API key or credential is shown as [redacted] at any
//! nesting depth, its whole subtree hidden, and array items are shown only
//! as a count, never by value. Credentials embedded in a displayed URL
//! (userinfo, secret query params) are stripped the same way.
//!
//! The server address is not shown and cannot be edited here: there is no
//! TextEdit field in State, and applying a new address would need a
//! reconnect path in main.rs (network).
use crate::{components, theme};
use rune::{col, text};
use serde_json::Value;

const REDACTED: &str = "[redacted]";
const MAX_LINES: usize = 50;

fn is_secret_key(key: &str) -> bool {
    let k = key.to_lowercase();
    k.contains("token")
        || k.contains("password")
        || k.contains("passwd")
        || k.contains("pass")
        || k.contains("pwd")
        || k.contains("secret")
        || k.contains("credential")
        || k.contains("bearer")
        || k.contains("auth")
        || k.contains("apikey")
        || k.contains("api_key")
        || k.contains("api-key")
        || k.contains("private")
        || k.contains("access_key")
        || k.contains("session")
        || k.contains("cookie")
        || k.contains("hash")
        || k.contains("salt")
        || k.contains("otp")
        || k.contains("encrypt")
        || k.contains("signing")
        || k == "key"
        || k.ends_with("_key")
        || k.ends_with("-key")
        || k == "pin"
        || k.ends_with("_pin")
        || k.ends_with("-pin")
}

fn sanitize_url_value(s: &str) -> String {
    let mut out = s.to_string();
    if let Some(scheme) = out.find("://") {
        let rest_start = scheme + 3;
        let rest = out[rest_start..].to_string();
        let auth_end = rest
            .find(|c| c == '/' || c == '?' || c == '#')
            .unwrap_or(rest.len());
        if let Some(at) = rest[..auth_end].find('@') {
            out = format!("{}://{}", &out[..scheme], &rest[at + 1..]);
        }
    }
    if let Some(q) = out.find('?') {
        let (head, query) = out.split_at(q);
        let mut parts: Vec<String> = Vec::new();
        for pair in query[1..].split('&') {
            match pair.split_once('=') {
                Some((k, _)) if is_secret_key(k) => {
                    parts.push(format!("{}={}", k, REDACTED));
                }
                _ => parts.push(pair.to_string()),
            }
        }
        out = format!("{}?{}", head, parts.join("&"));
    }
    out
}

fn scalar(v: &Value) -> String {
    match v {
        Value::String(s) => sanitize_url_value(s),
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}

fn collect_lines(path: &str, v: &Value, out: &mut Vec<String>) {
    match v {
        Value::Object(o) => {
            if o.is_empty() {
                if !path.is_empty() {
                    out.push(format!("{}: (empty)", path));
                }
            } else {
                for (k, val) in o {
                    let child = if path.is_empty() {
                        k.clone()
                    } else {
                        format!("{}.{}", path, k)
                    };
                    if is_secret_key(k) {
                        out.push(format!("{}: {}", child, REDACTED));
                    } else {
                        collect_lines(&child, val, out);
                    }
                }
            }
        }
        Value::Array(a) => {
            out.push(format!("{}: {} items", path, a.len()));
        }
        Value::String(_) | Value::Number(_) | Value::Bool(_) => {
            let sv = scalar(v);
            if !sv.is_empty() {
                out.push(format!("{}: {}", path, sv));
            }
        }
        Value::Null => {}
    }
}

fn section_lines(v: &Value, not_fetched: &str, empty: &str, name: &str) -> Vec<String> {
    if v.is_null() {
        return vec![not_fetched.to_string()];
    }
    if let Some(o) = v.as_object() {
        if o.is_empty() {
            return vec![empty.to_string()];
        }
        let mut out = Vec::new();
        collect_lines("", v, &mut out);
        if out.is_empty() {
            return vec![empty.to_string()];
        }
        return out;
    }
    if let Some(a) = v.as_array() {
        if a.is_empty() {
            return vec![empty.to_string()];
        }
        return vec![format!("{}: {} items", name, a.len())];
    }
    match v {
        Value::String(_) => vec![format!("{}: {}", name, REDACTED)],
        _ => {
            let sv = scalar(v);
            if sv.is_empty() {
                vec![empty.to_string()]
            } else {
                vec![format!("{}: {}", name, sv)]
            }
        }
    }
}

fn lines_el(lines: &[String], t: &rune::tok::Theme) -> rune::El {
    let mut body = col().gap(theme::GAP);
    let shown = lines.len().min(MAX_LINES);
    for line in &lines[..shown] {
        body = body.child(text(line.as_str()).color(t.text));
    }
    if lines.len() > shown {
        let more = format!("Showing {} of {} lines", shown, lines.len());
        body = body.child(text(more.as_str()).color(t.text));
    }
    body
}

pub fn view(s: &crate::state::State, cx: &mut rune::Cx<crate::state::State>) -> rune::El {
    let _ = cx;
    let t = theme::theme();
    let mut root = col()
        .w_full()
        .h_full()
        .gap(theme::SECTION_GAP)
        .fill(t.bg)
        .child(components::title("Settings"));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }
    let connection = vec![
        format!("connected: {}", s.connected),
        format!("auth_enabled: {}", s.auth_enabled),
    ];
    root = root.child(components::section(
        "Connection",
        lines_el(&connection, &t),
    ));
    let health = section_lines(&s.health, "Health not fetched.", "No health data.", "health");
    root = root.child(components::section("Health", lines_el(&health, &t)));
    let settings = section_lines(
        &s.settings,
        "Settings not fetched.",
        "No settings.",
        "settings",
    );
    root = root.child(components::section("Settings", lines_el(&settings, &t)));
    root
}
