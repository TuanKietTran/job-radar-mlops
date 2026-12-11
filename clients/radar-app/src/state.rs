//! Shared app state for the Project Radar shell.
//! Lists are serde_json::Value: the server payload for that screen,
//! Null until loaded. No mock data, no token or password field;
//! the client crate holds the bearer.
use serde_json::Value;
#[derive(Clone, Copy, Default, PartialEq, Eq)]
pub enum Screen {
    #[default]
    Overview,
    Opportunities,
    Matches,
    Proposals,
    Workflows,
    Agents,
    Profile,
    Inbox,
    Settings,
}
#[derive(Default)]
pub struct State {
    pub screen: Screen,
    pub base_url: String,
    pub connected: bool,
    pub auth_enabled: bool,
    pub status: String,
    pub error: String,
    pub overview: Value,
    pub opportunities: Value,
    pub opportunity: Value,
    pub matches: Value,
    pub proposals: Value,
    pub workflows: Value,
    pub agents: Value,
    pub tasks: Value,
    pub profile: Value,
    pub notifications: Value,
    pub health: Value,
    pub settings: Value,
}
