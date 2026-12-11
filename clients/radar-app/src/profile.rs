//! Profile view for Project Radar.
//!
//! Render-only over State.profile. No network calls here.
use rune::{col, text, tok};
use serde_json::Value;

fn scalar(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}

pub fn view(s: &crate::state::State, cx: &mut rune::Cx<crate::state::State>) -> rune::El {
    let _ = cx;
    let t = tok::theme(true);
    let mut root = col().w_full().h_full().gap(12.0).fill(t.bg).child(text("Profile").color(t.text));
    if !s.status.is_empty() {
        let line = format!("status: {}", s.status);
        root = root.child(text(line.as_str()).color(t.text));
    }
    if !s.error.is_empty() {
        let line = format!("error: {}", s.error);
        root = root.child(text(line.as_str()).color(t.text));
    }
    if let Some(o) = s.profile.as_object() {
        if o.is_empty() {
            root = root.child(text("No profile set").color(t.text));
            return root;
        }
        for (k, val) in o {
            let sv = scalar(val);
            if !sv.is_empty() {
                let line = format!("{}: {}", k, sv);
                root = root.child(text(line.as_str()).color(t.text));
            } else if let Some(a) = val.as_array() {
                let line = format!("{}: {} items", k, a.len());
                root = root.child(text(line.as_str()).color(t.text));
                for item in a.iter().take(10) {
                    if let Some(io) = item.as_object() {
                        let mut parts: Vec<String> = Vec::new();
                        for (ik, iv) in io {
                            let isv = scalar(iv);
                            if !isv.is_empty() {
                                parts.push(format!("{}: {}", ik, isv));
                            }
                        }
                        if !parts.is_empty() {
                            let line = parts.join(" | ");
                            root = root.child(text(line.as_str()).color(t.text));
                        }
                    } else {
                        let line = scalar(item);
                        if !line.is_empty() {
                            root = root.child(text(line.as_str()).color(t.text));
                        }
                    }
                }
            } else if let Some(so) = val.as_object() {
                for (sk, svv) in so {
                    let ssv = scalar(svv);
                    if !ssv.is_empty() {
                        let line = format!("{}.{}: {}", k, sk, ssv);
                        root = root.child(text(line.as_str()).color(t.text));
                    }
                }
            }
        }
        return root;
    }
    let line = scalar(&s.profile);
    if line.is_empty() {
        root = root.child(text("No profile set").color(t.text));
    } else {
        root = root.child(text(line.as_str()).color(t.text));
    }
    root
}
