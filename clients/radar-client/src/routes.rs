//! All API paths, exactly as listed by live /openapi.json (99 paths).
//! No path here is invented. Methods are in lib.rs; only methods
//! verified against the live server / earlier source read are typed.

pub const HEALTH: &str = "/api/health";
pub const METRICS: &str = "/api/metrics";
pub const AUDIT: &str = "/api/audit";
pub const NOTIFICATIONS: &str = "/api/notifications";
pub const OVERVIEW: &str = "/api/overview";
pub const ANALYTICS: &str = "/api/analytics";
pub const ANALYTICS_AGENTS: &str = "/api/analytics/agents";
pub const MLOPS: &str = "/api/mlops";
pub const AUTH_LOGIN: &str = "/api/auth/login";
pub const AUTH_LOGOUT: &str = "/api/auth/logout";
pub const AUTH_SESSION: &str = "/api/auth/session";
pub const AUTH_TOKEN: &str = "/api/auth/token";
pub const AGENTS: &str = "/api/agents";
pub const AGENTS_RUNTIME: &str = "/api/agents/runtime";
pub const AGENTS_RUNTIME_TICK: &str = "/api/agents/runtime/tick";
pub const AGENTS_TOOLS: &str = "/api/agents/tools";
pub const AGENTS_TREE: &str = "/api/agents/tree";
pub const AGENTS_USAGE: &str = "/api/agents/usage";
pub const TASKS: &str = "/api/tasks";
pub const TASKS_GRAPH: &str = "/api/tasks/graph";
pub const TASKS_RUN: &str = "/api/tasks/run";
pub const APPROVALS: &str = "/api/approvals";
pub const CHALLENGES: &str = "/api/challenges";
pub const CREDENTIALS: &str = "/api/credentials";
pub const CREDENTIALS_PLATFORMS: &str = "/api/credentials/platforms";
pub const GATEWAY_CONFIG: &str = "/api/gateway/config";
pub const GATEWAY_ROUTES: &str = "/api/gateway/routes";
pub const GATEWAY_TEST: &str = "/api/gateway/test";
pub const GATEWAY_TRACES: &str = "/api/gateway/traces";
pub const MATCHES: &str = "/api/matches";
pub const MATCHES_RANK: &str = "/api/matches/rank";
pub const OPPORTUNITIES: &str = "/api/opportunities";
pub const OPPORTUNITIES_IMPORT: &str = "/api/opportunities/import";
pub const POLICY: &str = "/api/policy";
pub const POLICY_SLASH: &str = "/api/policy/";
pub const POLICY_DECIDE: &str = "/api/policy/decide";
pub const POLICY_MODE: &str = "/api/policy/mode";
pub const POLICY_PAUSE: &str = "/api/policy/pause";
pub const POLICY_RESUME: &str = "/api/policy/resume";
pub const PROFILE: &str = "/api/profile";
pub const PROFILE_FACTS: &str = "/api/profile/facts";
pub const PROFILE_IMPORT: &str = "/api/profile/import";
pub const PROFILE_IMPORT_GITHUB: &str = "/api/profile/import-github";
pub const PROFILE_PORTFOLIO: &str = "/api/profile/portfolio";
pub const PROFILE_VARIANTS: &str = "/api/profile/variants";
pub const PROFILE_VARIANTS_IMPORT: &str = "/api/profile/variants/import";
pub const PROPOSALS: &str = "/api/proposals";
pub const SOURCES: &str = "/api/sources";
pub const SOURCES_KINDS: &str = "/api/sources/kinds";
pub const SUBMISSIONS: &str = "/api/submissions";
pub const WORKFLOWS: &str = "/api/workflows";
pub const AUTOPILOT_PLAN: &str = "/api/autopilot/plan";
pub const AUTOPILOT_RUNS: &str = "/api/autopilot/runs";

pub fn agent(id: &str) -> String {
    format!("{AGENTS}/{id}")
}
pub fn agent_cancel(id: &str) -> String {
    format!("{AGENTS}/{id}/cancel")
}
pub fn agent_messages(id: &str) -> String {
    format!("{AGENTS}/{id}/messages")
}
pub fn agent_pause(id: &str) -> String {
    format!("{AGENTS}/{id}/pause")
}
pub fn agent_resume(id: &str) -> String {
    format!("{AGENTS}/{id}/resume")
}
pub fn agent_spawn(id: &str) -> String {
    format!("{AGENTS}/{id}/spawn")
}
pub fn approval(id: &str) -> String {
    format!("{APPROVALS}/{id}")
}
pub fn approval_approve(id: &str) -> String {
    format!("{APPROVALS}/{id}/approve")
}
pub fn approval_reject(id: &str) -> String {
    format!("{APPROVALS}/{id}/reject")
}
pub fn challenge(id: &str) -> String {
    format!("{CHALLENGES}/{id}")
}
pub fn challenge_resolve(id: &str) -> String {
    format!("{CHALLENGES}/{id}/resolve")
}
pub fn credential(id: &str) -> String {
    format!("{CREDENTIALS}/{id}")
}
pub fn credential_verify(id: &str) -> String {
    format!("{CREDENTIALS}/{id}/verify")
}
pub fn gateway_trace(id: &str) -> String {
    format!("{GATEWAY_TRACES}/{id}")
}
pub fn match_(opp_id: &str) -> String {
    format!("{MATCHES}/{opp_id}")
}
pub fn notification_read(id: &str) -> String {
    format!("/api/notifications/{id}/read")
}
pub fn opportunity(id: &str) -> String {
    format!("{OPPORTUNITIES}/{id}")
}
pub fn opportunity_status(id: &str) -> String {
    format!("{OPPORTUNITIES}/{id}/status")
}
pub fn profile_portfolio_item(id: &str) -> String {
    format!("{PROFILE_PORTFOLIO}/{id}")
}
pub fn profile_variant(id: &str) -> String {
    format!("{PROFILE_VARIANTS}/{id}")
}
pub fn profile_variant_best(opp_id: &str) -> String {
    format!("{PROFILE_VARIANTS}/best/{opp_id}")
}
pub fn proposal(id: &str) -> String {
    format!("{PROPOSALS}/{id}")
}
pub fn proposal_research(opp_id: &str) -> String {
    format!("{PROPOSALS}/research/{opp_id}")
}
pub fn proposal_revise(id: &str) -> String {
    format!("{PROPOSALS}/{id}/revise")
}
pub fn proposal_status(id: &str) -> String {
    format!("{PROPOSALS}/{id}/status")
}
pub fn proposal_versions(id: &str) -> String {
    format!("{PROPOSALS}/{id}/versions")
}
pub fn proposal_version(id: &str, n: u32) -> String {
    format!("{PROPOSALS}/{id}/versions/{n}")
}
pub fn source(id: &str) -> String {
    format!("{SOURCES}/{id}")
}
pub fn source_run(id: &str) -> String {
    format!("{SOURCES}/{id}/run")
}
pub fn submission(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}")
}
pub fn submission_cancel(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}/cancel")
}
pub fn submission_execute(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}/execute")
}
pub fn submission_outcome(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}/outcome")
}
pub fn submission_preview(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}/preview")
}
pub fn submission_reconcile(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}/reconcile")
}
pub fn submission_screenshot(id: &str) -> String {
    format!("{SUBMISSIONS}/{id}/screenshot")
}
pub fn task(id: &str) -> String {
    format!("{TASKS}/{id}")
}
pub fn task_cancel(id: &str) -> String {
    format!("{TASKS}/{id}/cancel")
}
pub fn task_delegate(id: &str) -> String {
    format!("{TASKS}/{id}/delegate")
}
pub fn task_resume(id: &str) -> String {
    format!("{TASKS}/{id}/resume")
}
pub fn task_tool_reconcile(task_id: &str, call_id: &str) -> String {
    format!("{TASKS}/{task_id}/tools/{call_id}/reconcile")
}
pub fn workflow(id: &str) -> String {
    format!("{WORKFLOWS}/{id}")
}
pub fn workflow_cancel(id: &str) -> String {
    format!("{WORKFLOWS}/{id}/cancel")
}
pub fn workflow_pause(id: &str) -> String {
    format!("{WORKFLOWS}/{id}/pause")
}
pub fn workflow_resume(id: &str) -> String {
    format!("{WORKFLOWS}/{id}/resume")
}
pub fn workflow_run(id: &str) -> String {
    format!("{WORKFLOWS}/{id}/run")
}
