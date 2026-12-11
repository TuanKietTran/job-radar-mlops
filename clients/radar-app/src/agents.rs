//! Agents view for Project Radar.
//!
//! Render-only over State.agents and State.tasks. No network calls here.
//! Payloads from radar/agents/api.py and radar/agents/store.py:
//! GET /api/agents returns a list of {id, role, skills, model,
//! parent_id, status, created_at, updated_at}; GET /api/tasks returns
//! a list of {id, title, skill, status, priority, parent_task_id,
//! agent_id, workflow_id, worker_id, lease_until, attempts,
//! created_at, started_at, finished_at, error}. Null means not
//! fetched; an empty list means no agents or tasks. Only fields present
//! in the payload are shown; meta/input/output are not rendered
//! (arbitrary payloads).

use crate::{components, theme};
use rune::{col, text};
use serde_json::Value;

const MAX_ITEMS: usize = 50;

fn field<'a>(v: &'a Value, key: &str) -> &'a str {
    v.get(key).and_then(|x| x.as_str()).unwrap_or("")
}

fn items<'a>(v: &'a Value) -> Vec<&'a Value> {
    if let Some(a) = v.as_array() {
        return a.iter().collect();
    }
    if let Some(a) = v.get("items").and_then(|x| x.as_array()) {
        return a.iter().collect();
    }
    Vec::new()
}

fn agent_lines(a: &Value) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    let id = field(a, "id");
    if !id.is_empty() {
        lines.push(format!("id: {}", id));
    }
    let role = field(a, "role");
    if !role.is_empty() {
        lines.push(format!("role: {}", role));
    }
    let status = field(a, "status");
    if !status.is_empty() {
        lines.push(format!("status: {}", status));
    }
    let model = field(a, "model");
    if !model.is_empty() {
        lines.push(format!("model: {}", model));
    }
    let parent = field(a, "parent_id");
    if !parent.is_empty() {
        lines.push(format!("parent: {}", parent));
    }
    if let Some(skills) = a.get("skills").and_then(|x| x.as_array()) {
        let joined = skills
            .iter()
            .filter_map(|x| x.as_str())
            .collect::<Vec<_>>()
            .join(", ");
        if !joined.is_empty() {
            lines.push(format!("skills: {}", joined));
        }
    }
    let created = field(a, "created_at");
    if !created.is_empty() {
        lines.push(format!("created_at: {}", created));
    }
    let updated = field(a, "updated_at");
    if !updated.is_empty() {
        lines.push(format!("updated_at: {}", updated));
    }
    lines
}

fn task_lines(task: &Value) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    let id = field(task, "id");
    if !id.is_empty() {
        lines.push(format!("id: {}", id));
    }
    let title = field(task, "title");
    if !title.is_empty() {
        lines.push(format!("title: {}", title));
    }
    let status = field(task, "status");
    if !status.is_empty() {
        lines.push(format!("status: {}", status));
    }
    let skill = field(task, "skill");
    if !skill.is_empty() {
        lines.push(format!("skill: {}", skill));
    }
    if let Some(priority) = task.get("priority").and_then(|x| x.as_i64()) {
        lines.push(format!("priority: {}", priority));
    }
    let agent = field(task, "agent_id");
    if !agent.is_empty() {
        lines.push(format!("agent: {}", agent));
    }
    let parent = field(task, "parent_task_id");
    if !parent.is_empty() {
        lines.push(format!("parent_task: {}", parent));
    }
    let workflow = field(task, "workflow_id");
    if !workflow.is_empty() {
        lines.push(format!("workflow: {}", workflow));
    }
    let worker = field(task, "worker_id");
    if !worker.is_empty() {
        lines.push(format!("worker: {}", worker));
    }
    let lease = field(task, "lease_until");
    if !lease.is_empty() {
        lines.push(format!("lease_until: {}", lease));
    }
    if let Some(attempts) = task.get("attempts").and_then(|x| x.as_u64()) {
        lines.push(format!("attempts: {}", attempts));
    }
    let created = field(task, "created_at");
    if !created.is_empty() {
        lines.push(format!("created_at: {}", created));
    }
    let started = field(task, "started_at");
    if !started.is_empty() {
        lines.push(format!("started_at: {}", started));
    }
    let finished = field(task, "finished_at");
    if !finished.is_empty() {
        lines.push(format!("finished_at: {}", finished));
    }
    let error = field(task, "error");
    if !error.is_empty() {
        lines.push(format!("error: {}", error));
    }
    lines
}

fn items_body(list: &[&Value], lines_for: fn(&Value) -> Vec<String>, noun: &str) -> rune::El {
    let t = theme::theme();
    let total = list.len();
    let shown = total.min(MAX_ITEMS);
    let count = format!("Showing {} of {} {}", shown, total, noun);
    let mut body = col().gap(theme::GAP).child(text(count.as_str()).color(t.text));
    for item in list.iter().take(MAX_ITEMS) {
        let lines = lines_for(item);
        if lines.is_empty() {
            continue;
        }
        let mut card = col().gap(theme::GAP);
        for line in &lines {
            card = card.child(text(line.as_str()).color(t.text));
        }
        body = body.child(card);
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
        .child(components::title("Agents"));
    if !s.error.is_empty() {
        root = root.child(components::error_state(s.error.as_str()));
    } else if !s.status.is_empty() {
        root = root.child(text(s.status.as_str()).color(t.text));
    }
    let agents_body = if s.agents.is_null() {
        text("Agents not fetched.").color(t.text)
    } else {
        let list = items(&s.agents);
        if list.is_empty() {
            text("No agents.").color(t.text)
        } else {
            items_body(&list, agent_lines, "agents")
        }
    };
    root = root.child(components::section("Agents", agents_body));
    let tasks_body = if s.tasks.is_null() {
        text("Tasks not fetched.").color(t.text)
    } else {
        let list = items(&s.tasks);
        if list.is_empty() {
            text("No tasks.").color(t.text)
        } else {
            items_body(&list, task_lines, "tasks")
        }
    };
    root = root.child(components::section("Tasks", tasks_body));
    root
}
