use gpui::{App, Bounds, Context, FocusHandle, KeyBinding, Window, WindowBounds, WindowOptions, actions, div, prelude::*, px, rgb, size};
use gpui_platform::application;
use serde_json::Value;
use std::time::Duration;

actions!(poc, [ShowHealth, ShowAgents, Refresh, FocusNext, FocusPrev, Quit]);

const BASE: &str = "http://127.0.0.1:8814";
const REFUSED: &str = "http://127.0.0.1:9";

#[derive(Clone, Copy, PartialEq, Debug)]
enum View {
    Health,
    Agents,
}

struct Snap {
    health: String,
    session: String,
    auth: String,
    agents: String,
    tasks: String,
    refused: String,
}

fn client() -> reqwest::blocking::Client {
    reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(5))
        .build()
        .expect("reqwest client")
}

fn get(c: &reqwest::blocking::Client, base: &str, path: &str) -> Result<Value, String> {
    let r = c.get(format!("{base}{path}")).send().map_err(|e| e.to_string())?;
    let s = r.status();
    if !s.is_success() {
        return Err(format!("{path} HTTP {s}"));
    }
    r.json().map_err(|e| e.to_string())
}

fn summarize(v: &Value, label: &str) -> String {
    match v.as_array() {
        Some(a) => {
            let first = a.first().map(|x| format!("{x}")).unwrap_or_default();
            format!("{label}: {n} rows, first={first}", n = a.len())
        }
        None => format!("{label}: not an array: {v}"),
    }
}

fn fetch() -> Snap {
    let c = client();
    let health = match get(&c, BASE, "/api/health") {
        Ok(v) => format!("health: {v}"),
        Err(e) => format!("health error: {e}"),
    };
    let session = match get(&c, BASE, "/api/auth/session") {
        Ok(v) => format!("session: {v}"),
        Err(e) => format!("session error: {e}"),
    };
    let auth = match c.post(format!("{BASE}/api/auth/token")).json(&serde_json::json!({})).send() {
        Ok(r) => {
            let s = r.status();
            if s.is_success() {
                match r.json::<Value>() {
                    Ok(v) => format!("auth token: issued={}, expires_at={}", v.get("token").is_some(), v.get("expires_at").map(|x| format!("{x}")).unwrap_or_default()),
                    Err(e) => format!("auth token: HTTP {s}, bad json: {e}"),
                }
            } else {
                format!("auth token: HTTP {s}")
            }
        }
        Err(e) => format!("auth token error: {e}"),
    };
    let agents = match get(&c, BASE, "/api/agents") {
        Ok(v) => summarize(&v, "agents"),
        Err(e) => format!("agents error: {e}"),
    };
    let tasks = match get(&c, BASE, "/api/tasks") {
        Ok(v) => summarize(&v, "tasks"),
        Err(e) => format!("tasks error: {e}"),
    };
    let refused = match get(&c, REFUSED, "/api/health") {
        Ok(v) => format!("refused URL unexpectedly ok: {v}"),
        Err(e) => format!("refused URL error (expected): {e}"),
    };
    Snap { health, session, auth, agents, tasks, refused }
}

struct Poc {
    focus_handle: FocusHandle,
    view: View,
    snap: Snap,
    refreshes: u32,
}

impl Poc {
    fn new(window: &mut Window, cx: &mut Context<Self>, snap: Snap) -> Self {
        let focus_handle = cx.focus_handle();
        window.focus(&focus_handle, cx);
        Self { focus_handle, view: View::Health, snap, refreshes: 0 }
    }
    fn on_show_health(&mut self, _: &ShowHealth, _: &mut Window, cx: &mut Context<Self>) {
        self.view = View::Health;
        cx.notify();
    }
    fn on_show_agents(&mut self, _: &ShowAgents, _: &mut Window, cx: &mut Context<Self>) {
        self.view = View::Agents;
        cx.notify();
    }
    fn on_refresh(&mut self, _: &Refresh, _: &mut Window, cx: &mut Context<Self>) {
        self.snap = fetch();
        self.refreshes += 1;
        cx.notify();
    }
    fn on_next(&mut self, _: &FocusNext, window: &mut Window, cx: &mut Context<Self>) {
        window.focus_next(cx);
    }
    fn on_prev(&mut self, _: &FocusPrev, window: &mut Window, cx: &mut Context<Self>) {
        window.focus_prev(cx);
    }
    fn on_quit(&mut self, _: &Quit, _: &mut Window, cx: &mut Context<Self>) {
        cx.quit();
    }
}

impl Render for Poc {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let tab = |label: &str, active: bool| {
            div()
                .px_3()
                .py_2()
                .rounded_md()
                .bg(if active { rgb(0x2563eb) } else { rgb(0x374151) })
                .text_color(gpui::white())
                .child(label.to_string())
        };
        let health_tab = tab("1 Health", self.view == View::Health);
        let agents_tab = tab("2 Agents", self.view == View::Agents);
        let body = match self.view {
            View::Health => div().flex().flex_col().gap_2()
                .child(self.snap.health.clone())
                .child(self.snap.session.clone())
                .child(self.snap.auth.clone())
                .child(self.snap.refused.clone()),
            View::Agents => div().flex().flex_col().gap_2()
                .child(self.snap.agents.clone())
                .child(self.snap.tasks.clone()),
        };
        div()
            .id("app")
            .track_focus(&self.focus_handle)
            .on_action(cx.listener(Self::on_show_health))
            .on_action(cx.listener(Self::on_show_agents))
            .on_action(cx.listener(Self::on_refresh))
            .on_action(cx.listener(Self::on_next))
            .on_action(cx.listener(Self::on_prev))
            .on_action(cx.listener(Self::on_quit))
            .size_full()
            .flex()
            .flex_col()
            .p_4()
            .gap_3()
            .bg(rgb(0x111827))
            .text_color(gpui::white())
            .child(div().text_xl().child("Project Radar GPUI PoC"))
            .child(format!("base: {BASE}  refreshes: {}", self.refreshes))
            .child(div().flex().gap_2().child(health_tab).child(agents_tab))
            .child(body)
            .child("Keys: 1 health, 2 agents, r refresh, Tab focus next, Shift-Tab prev, Ctrl-Q quit. Layout is size_full, resizes with window.")
    }
}

fn main() {
    application().run(|cx: &mut App| {
        cx.bind_keys([
            KeyBinding::new("1", ShowHealth, None),
            KeyBinding::new("2", ShowAgents, None),
            KeyBinding::new("r", Refresh, None),
            KeyBinding::new("tab", FocusNext, None),
            KeyBinding::new("shift-tab", FocusPrev, None),
            KeyBinding::new("cmd-q", Quit, None),
            KeyBinding::new("ctrl-q", Quit, None),
        ]);
        let snap = fetch();
        let bounds = Bounds::centered(None, size(px(800.), px(600.)), cx);
        cx.open_window(
            WindowOptions { window_bounds: Some(WindowBounds::Windowed(bounds)), ..Default::default() },
            |window, cx| cx.new(|cx| Poc::new(window, cx, snap)),
        )
        .detach();
        cx.activate(true);
    });
}
