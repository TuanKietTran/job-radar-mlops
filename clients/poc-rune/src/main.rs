//! Rune proof of concept for Project Radar: two screens over live server data.
//! Base URL defaults to http://127.0.0.1:8814 (RADAR_URL overrides it).
//! Auth status comes from GET /api/auth/session. The login call
//! (POST /api/auth/login) is not exercised: no password is supplied and this
//! server reports auth disabled. No token or password is stored anywhere,
//! no mock rows, no real submissions.

#![forbid(unsafe_code)]

use radar_client::{RadarClient, routes};

use rune::tok::{self, type_};
use rune::{App, AppSpec, Cx, El, Latest, TextEdit, Tx, col, el, row, text, text_input};
use serde_json::Value;

const DEFAULT_BASE_URL: &str = "http://127.0.0.1:8814";

fn default_base_url() -> String {
    std::env::var("RADAR_URL").unwrap_or_else(|_| DEFAULT_BASE_URL.to_string())
}

#[derive(Clone, Copy, Default, PartialEq, Eq)]
enum Screen {
    #[default]
    Health,
    Agents,
}

struct Payload {
    health: String,
    auth: String,
    agents: String,
    tasks: String,
}

enum Status {
    Idle,
    Loading,
    Ready(Payload),
    Error(String),
}

struct State {
    base_url: TextEdit,
    screen: Screen,
    status: Status,
    latest: Latest<(bool, Result<Payload, String>)>,
}

fn str_field(v: &Value, key: &str) -> String {
    v.get(key).and_then(|x| x.as_str()).unwrap_or("").to_string()
}

fn count_of(v: &Value) -> usize {
    if let Some(a) = v.as_array() {
        return a.len();
    }
    v.get("items").and_then(|x| x.as_array()).map_or(0, |a| a.len())
}

fn first_agent(v: &Value) -> String {
    let items: Vec<Value> = v
        .as_array()
        .cloned()
        .or_else(|| v.get("items").and_then(|x| x.as_array()).cloned())
        .unwrap_or_default();
    match items.first() {
        Some(a) => format!("{} ({})", str_field(a, "role"), str_field(a, "status")),
        None => "none".to_string(),
    }
}

fn fetch_all(base: &str) -> Result<Payload, String> {
    let client = RadarClient::new(base.trim()).map_err(|e| e.to_string())?;
    let health = client
        .get_json(routes::HEALTH)
        .map_err(|e| format!("GET {}: {e}", routes::HEALTH))?;
    let session = client
        .session()
        .map_err(|e| format!("GET {}: {e}", routes::AUTH_SESSION))?;
    let agents = client
        .list_agents()
        .map_err(|e| format!("GET {}: {e}", routes::AGENTS))?;
    let tasks = client
        .list_tasks()
        .map_err(|e| format!("GET {}: {e}", routes::TASKS))?;
    Ok(Payload {
        health: format!("status: {}, version: {}", str_field(&health, "status"), str_field(&health, "version")),
        auth: format!("authenticated: {}, auth enabled: {}", session.get("authenticated").and_then(|x| x.as_bool()).unwrap_or(false), session.get("auth_enabled").and_then(|x| x.as_bool()).unwrap_or(false)),
        agents: format!("agents: {}, first: {}", count_of(&agents), first_agent(&agents)),
        tasks: format!("tasks: {}", count_of(&tasks)),
    })
}

fn refresh(state: &mut State, initial: bool) {
    let base = state.base_url.text.trim().to_owned();
    if base.is_empty() {
        state.status = Status::Error("base URL is empty".to_string());
        return;
    }
    state.status = Status::Loading;
    state.latest.request(base, move |target| (initial, fetch_all(&target)));
}

fn nav_button(label: &str, key: &str, screen: Screen, active: bool, t: &tok::Theme) -> El {
    el().key(key).role("button").label(label).focusable(true).size(140.0, 36.0).radius(8.0).fill(if active { tok::accent(0, true) } else { t.control_off }).on_press(move |s: &mut State| s.screen = screen).child(text(label).color(t.text))
}

fn view(s: &State, _cx: &mut Cx<State>) -> El {
    let t = tok::theme(true);
    let status_line = match &s.status {
        Status::Idle => "Not connected".to_string(),
        Status::Loading => "Loading...".to_string(),
        Status::Ready(p) => p.health.clone(),
        Status::Error(e) => format!("Error: {e}"),
    };
    let detail_lines: Vec<String> = match &s.status {
        Status::Ready(p) => match s.screen {
            Screen::Health => vec![p.auth.clone(), p.tasks.clone()],
            Screen::Agents => vec![p.agents.clone()],
        },
        Status::Error(_) => vec!["Check the base URL and press Refresh.".to_string()],
        _ => vec!["Press Refresh to load live data.".to_string()],
    };
    let mut body = col().gap(8.0);
    body = body.child(text(status_line.as_str()).font(type_::TITLE).color(t.text));
    for line in &detail_lines {
        body = body.child(text(line.as_str()).color(t.text));
    }
    let field = text_input(&s.base_url, type_::BODY).key("base-url").label("Base URL").grow(1.0).h(44.0).on_edit(|s: &mut State| &mut s.base_url).on_submit(|s: &mut State, _| refresh(s, false));
    let refresh_btn = el().key("refresh").role("button").label("Refresh").focusable(true).size(110.0, 44.0).radius(8.0).fill(t.control_off).on_press(|s: &mut State| refresh(s, false)).child(text("Refresh").color(t.text));
    let nav = row().gap(8.0).child(nav_button("Health", "nav-health", Screen::Health, s.screen == Screen::Health, &t)).child(nav_button("Agents", "nav-agents", Screen::Agents, s.screen == Screen::Agents, &t));
    col().w_full().h_full().gap(12.0).fill(t.bg).child(text("Radar PoC").font(type_::TITLE).color(t.text)).child(nav).child(row().w_full().gap(8.0).child(field).child(refresh_btn)).child(body)
}

fn main() {
    let mut spec = AppSpec::new("Radar PoC", (800.0, 560.0), || unreachable!(), view);
    spec.min_size = Some((480.0, 360.0));
    spec.scenes = &[
        ("agents", |s| s.screen = Screen::Agents),
        ("refused", |s| s.base_url = TextEdit::new("http://127.0.0.1:1")),
    ];
    spec.setup = Some(|s: &mut State, waker| s.latest.set_waker(waker));
    spec.poll = Some(|s: &mut State, _, tx: &mut Tx| {
        let Some((initial, res)) = s.latest.take() else { return false };
        s.status = match res {
            Ok(p) => Status::Ready(p),
            Err(e) => Status::Error(e),
        };
        if initial { tx.instant(); }
        true
    });
    let app = App::new(spec);
    let handle = app.handle();
    app.init(move || State {
        base_url: TextEdit::new(&default_base_url()),
        screen: Screen::Health,
        status: Status::Idle,
        latest: Latest::default(),
    })
    .on_ready(move |_| handle.update(|s, tx| { tx.instant(); refresh(s, true); }))
    .run();
}
