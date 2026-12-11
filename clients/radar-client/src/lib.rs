//! Typed Rust HTTP client for the Project Radar server.
//! Paths only from live /openapi.json (see routes.rs). Typed methods
//! only where the HTTP method was verified against the server source.
//!
//! GET /api/health, auth POST /api/auth/token + POST /api/auth/logout
//! + GET /api/auth/session, agents POST /{id}/pause|resume|cancel|spawn
//! + GET /{id}/messages, workflows GET list/one + POST run/pause/
//! resume/cancel, proposals GET list/one + GET versions/{n} + POST
//! research/revise/status. List/get helpers below are GET on the
//! verified collection/item paths; action helpers are POST, matching
//! the verified action pattern.
//!
//! Transport rules: plain HTTP only to loopback hosts, HTTPS with
//! normal certificate validation, redirects capped and same-host with
//! no https-to-http downgrade.
//!
//! The bearer token and passwords are never logged: the client Debug
//! impl redacts the token, and errors never carry secrets or response
//! bodies.

pub mod routes;
pub mod token_store;
pub mod types;

use reqwest::redirect::{Attempt, Policy};
use serde_json::Value;
use std::fmt;
use std::net::{Ipv4Addr, Ipv6Addr};
use std::time::Duration;
use url::Host;

#[derive(Debug)]
pub enum Error {
    Reqwest(reqwest::Error),
    Status(u16),
    Json(serde_json::Error),
    Keyring(::keyring::Error),
    InvalidBaseUrl(&'static str),
    InvalidPath(&'static str),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::Reqwest(e) => write!(f, "{e}"),
            Error::Status(code) => write!(f, "HTTP {code}"),
            Error::Json(e) => write!(f, "{e}"),
            Error::Keyring(e) => write!(f, "keyring: {e}"),
            Error::InvalidBaseUrl(reason) => write!(f, "invalid base URL: {reason}"),
            Error::InvalidPath(reason) => write!(f, "invalid request path: {reason}"),
        }
    }
}

impl std::error::Error for Error {}

impl From<reqwest::Error> for Error {
    fn from(e: reqwest::Error) -> Self {
        Error::Reqwest(e.without_url())
    }
}

impl From<serde_json::Error> for Error {
    fn from(e: serde_json::Error) -> Self {
        Error::Json(e)
    }
}

impl From<::keyring::Error> for Error {
    fn from(e: ::keyring::Error) -> Self {
        Error::Keyring(e)
    }
}

pub type Result<T> = std::result::Result<T, Error>;

#[derive(Clone)]
pub struct RadarClient {
    base_url: String,
    token: Option<String>,
    client: reqwest::blocking::Client,
}

impl fmt::Debug for RadarClient {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("RadarClient")
            .field("base_url", &self.base_url)
            .field("token", &self.token.as_ref().map(|_| "[redacted]"))
            .finish_non_exhaustive()
    }
}

fn is_dot_or_dotdot(s: &str) -> bool {
    let b = s.as_bytes();
    (b.len() == 1 && b[0] == 46) || (b.len() == 2 && b[0] == 46 && b[1] == 46)
}

fn percent_decode_once(input: &str) -> Option<String> {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == 37 {
            if i + 2 >= bytes.len() {
                return None;
            }
            let hi = (bytes[i + 1] as char).to_digit(16)?;
            let lo = (bytes[i + 2] as char).to_digit(16)?;
            out.push(((hi << 4) | lo) as u8);
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    String::from_utf8(out).ok()
}

fn validate_request_path(path: &str) -> Result<()> {
    let invalid = || Error::InvalidPath("invalid request path");
    if !path.starts_with('/') {
        return Err(invalid());
    }
    if path.len() > 1 && path.as_bytes()[1] == 47 {
        return Err(invalid());
    }
    if path.bytes().any(|b| b == 92 || b < 32 || b == 127) {
        return Err(invalid());
    }
    if path.contains('?') || path.contains('#') || path.contains(':') || path.contains(' ') {
        return Err(invalid());
    }
    let trimmed = if path.len() > 1 { path.strip_suffix('/').unwrap_or(path) } else { path };
    if trimmed.is_empty() {
        return Err(invalid());
    }
    for (i, segment) in trimmed.split('/').enumerate() {
        if i == 0 {
            continue;
        }
        if segment.is_empty() {
            return Err(invalid());
        }
        if is_dot_or_dotdot(segment) {
            return Err(invalid());
        }
        if segment.contains('%') {
            let mut current = segment.to_string();
            for _ in 0..4 {
                if !current.contains('%') {
                    break;
                }
                match percent_decode_once(&current) {
                    Some(decoded) => current = decoded,
                    None => return Err(invalid()),
                }
                if is_dot_or_dotdot(&current) || current.bytes().any(|b| b == 47 || b == 92 || b == 63 || b == 35 || b == 58) {
                    return Err(invalid());
                }
            }
            if current.is_empty() || is_dot_or_dotdot(&current) {
                return Err(invalid());
            }
        }
    }
    Ok(())
}

fn validate_id(id: &str) -> Result<()> {
    if id.is_empty() || is_dot_or_dotdot(id) {
        return Err(Error::InvalidPath("invalid route id"));
    }
    if id.bytes().any(|b| b == 47 || b == 92 || b == 63 || b == 35 || b == 58 || b == 37 || b <= 32 || b == 127) {
        return Err(Error::InvalidPath("invalid route id"));
    }
    Ok(())
}

fn validate_base_url(base_url: &str) -> Result<()> {
    let url = reqwest::Url::parse(base_url)
        .map_err(|_| Error::InvalidBaseUrl("must be an absolute http(s) URL"))?;
    if !url.username().is_empty() || url.password().is_some() {
        return Err(Error::InvalidBaseUrl("must not contain credentials"));
    }
    if url.query().is_some() || url.fragment().is_some() {
        return Err(Error::InvalidBaseUrl("must not contain query or fragment"));
    }
    match url.scheme() {
        "https" => Ok(()),
        "http" => {
            let allowed = match url.host() {
                Some(Host::Ipv4(ip)) => ip == Ipv4Addr::new(127, 0, 0, 1),
                Some(Host::Ipv6(ip)) => ip == Ipv6Addr::LOCALHOST,
                _ => false,
            };
            if allowed {
                Ok(())
            } else {
                Err(Error::InvalidBaseUrl(
                    "plain http is only allowed for 127.0.0.1 or ::1",
                ))
            }
        }
        _ => Err(Error::InvalidBaseUrl("scheme must be http or https")),
    }
}

fn redirect_policy() -> Policy {
    Policy::custom(|attempt: Attempt| {
        let url = attempt.url();
        let previous = attempt.previous();
        if previous.len() >= 5 {
            return attempt.stop();
        }
        if let Some(prev) = previous.last() {
            if prev.scheme() != url.scheme()
                || prev.host_str() != url.host_str()
                || prev.port() != url.port()
            {
                return attempt.stop();
            }
        }
        attempt.follow()
    })
}

impl RadarClient {
    pub fn new(base_url: impl Into<String>) -> Result<Self> {
        let base_url = base_url.into().trim_end_matches('/').to_string();
        validate_base_url(&base_url)?;
        let client = reqwest::blocking::Client::builder()
            .redirect(redirect_policy())
            .connect_timeout(Duration::from_secs(10))
            .timeout(Duration::from_secs(30))
            .build()?;
        Ok(Self {
            base_url,
            token: None,
            client,
        })
    }

    pub fn with_token(mut self, token: impl Into<String>) -> Self {
        self.token = Some(token.into());
        self
    }

    pub fn from_keyring(base_url: impl Into<String>) -> Result<Self> {
        let mut client = Self::new(base_url)?;
        match token_store::load_token() {
            Ok(token) => client.token = Some(token),
            Err(::keyring::Error::NoEntry) => {}
            Err(e) => return Err(e.into()),
        }
        Ok(client)
    }

    fn url(&self, path: &str) -> Result<String> {
        validate_request_path(path)?;
        Ok(format!("{}{}", self.base_url, path))
    }

    fn auth(&self, b: reqwest::blocking::RequestBuilder) -> reqwest::blocking::RequestBuilder {
        match &self.token {
            Some(t) => b.bearer_auth(t),
            None => b,
        }
    }

    pub fn get_json(&self, path: &str) -> Result<Value> {
        let r = self.auth(self.client.get(self.url(path)?)).send()?;
        Self::json(r)
    }

    pub fn post_json(&self, path: &str, body: &Value) -> Result<Value> {
        let r = self
            .auth(self.client.post(self.url(path)?).json(body))
            .send()?;
        Self::json(r)
    }

    pub fn post_empty(&self, path: &str) -> Result<Value> {
        let r = self.auth(self.client.post(self.url(path)?)).send()?;
        Self::json(r)
    }

    fn post_json_unauth(&self, path: &str, body: &Value) -> Result<Value> {
        let r = self.client.post(self.url(path)?).json(body).send()?;
        Self::json(r)
    }

    fn json(r: reqwest::blocking::Response) -> Result<Value> {
        let status = r.status();
        if !status.is_success() {
            // Error bodies are discarded, never surfaced or logged.
            return Err(Error::Status(status.as_u16()));
        }
        let text = r.text()?;
        Ok(serde_json::from_str(&text)?)
    }

    pub fn health(&self) -> Result<types::Health> {
        let v = self.get_json(routes::HEALTH)?;
        Ok(serde_json::from_value(v)?)
    }

    /// Token login: POST /api/auth/token with the owner password.
    /// The password is sent only in the request body and is never
    /// stored, logged, or included in any error. On success the token
    /// is held by the client and saved to the OS keyring. If saving
    /// to the keyring fails, the error is returned but the token is
    /// still held in memory, so the session stays usable for this
    /// client even though it was not persisted.
    pub fn login_token(&mut self, password: &str) -> Result<types::TokenInfo> {
        let body = serde_json::json!({ "password": password });
        let v = self.post_json_unauth(routes::AUTH_TOKEN, &body)?;
        let types::TokenResponse { token, expires_at } = serde_json::from_value(v)?;
        self.token = Some(token.clone());
        token_store::save_token(&token)?;
        Ok(types::TokenInfo { expires_at })
    }

    /// Logout: POST /api/auth/logout, then drop the token locally and
    /// from the keyring even if the server call fails. A missing
    /// keyring entry is already cleared. Any other keyring failure is
    /// returned, even if the server call also failed, because the
    /// persisted token may still be present.
    pub fn logout(&mut self) -> Result<Value> {
        let res = self.post_empty(routes::AUTH_LOGOUT);
        self.token = None;
        match token_store::clear_token() {
            Ok(()) | Err(::keyring::Error::NoEntry) => res,
            Err(e) => Err(e.into()),
        }
    }

    pub fn session(&self) -> Result<Value> {
        self.get_json(routes::AUTH_SESSION)
    }

    pub fn list_opportunities(&self) -> Result<Value> {
        self.get_json(routes::OPPORTUNITIES)
    }
    pub fn get_opportunity(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::opportunity(id))
    }
    pub fn list_agents(&self) -> Result<Value> {
        self.get_json(routes::AGENTS)
    }
    pub fn get_agent(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::agent(id))
    }
    pub fn agents_tree(&self) -> Result<Value> {
        self.get_json(routes::AGENTS_TREE)
    }
    pub fn create_agent(&self, body: &Value) -> Result<Value> {
        self.post_json(routes::AGENTS, body)
    }
    pub fn pause_agent(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::agent_pause(id))
    }
    pub fn resume_agent(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::agent_resume(id))
    }
    pub fn cancel_agent(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::agent_cancel(id))
    }
    pub fn spawn_agent(&self, id: &str, body: &Value) -> Result<Value> {
        validate_id(id)?;
        self.post_json(&routes::agent_spawn(id), body)
    }
    pub fn agent_messages(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::agent_messages(id))
    }
    pub fn agents_usage(&self) -> Result<Value> {
        self.get_json(routes::AGENTS_USAGE)
    }
    pub fn agents_runtime(&self) -> Result<Value> {
        self.get_json(routes::AGENTS_RUNTIME)
    }
    pub fn agents_tools(&self) -> Result<Value> {
        self.get_json(routes::AGENTS_TOOLS)
    }
    pub fn agents_runtime_tick(&self, body: &Value) -> Result<Value> {
        self.post_json(routes::AGENTS_RUNTIME_TICK, body)
    }
    pub fn list_tasks(&self) -> Result<Value> {
        self.get_json(routes::TASKS)
    }
    pub fn get_task(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::task(id))
    }
    pub fn list_submissions(&self) -> Result<Value> {
        self.get_json(routes::SUBMISSIONS)
    }
    pub fn get_submission(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::submission(id))
    }
    pub fn preview_submission(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::submission_preview(id))
    }
    pub fn cancel_submission(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::submission_cancel(id))
    }
    pub fn get_profile(&self) -> Result<Value> {
        self.get_json(routes::PROFILE)
    }
    pub fn list_notifications(&self) -> Result<Value> {
        self.get_json(routes::NOTIFICATIONS)
    }
    pub fn list_matches(&self) -> Result<Value> {
        self.get_json(routes::MATCHES)
    }
    pub fn get_match(&self, opp_id: &str) -> Result<Value> {
        validate_id(opp_id)?;
        self.get_json(&routes::match_(opp_id))
    }
    pub fn rank_matches(&self, body: &Value) -> Result<Value> {
        self.post_json(routes::MATCHES_RANK, body)
    }
    pub fn list_sources(&self) -> Result<Value> {
        self.get_json(routes::SOURCES)
    }
    pub fn get_source(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::source(id))
    }
    pub fn list_workflows(&self) -> Result<Value> {
        self.get_json(routes::WORKFLOWS)
    }
    pub fn get_workflow(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::workflow(id))
    }
    pub fn run_workflow(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::workflow_run(id))
    }
    pub fn pause_workflow(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::workflow_pause(id))
    }
    pub fn resume_workflow(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::workflow_resume(id))
    }
    pub fn cancel_workflow(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.post_empty(&routes::workflow_cancel(id))
    }
    pub fn list_proposals(&self) -> Result<Value> {
        self.get_json(routes::PROPOSALS)
    }
    pub fn get_proposal(&self, id: &str) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::proposal(id))
    }
    pub fn research_proposal(&self, opp_id: &str) -> Result<Value> {
        validate_id(opp_id)?;
        self.post_empty(&routes::proposal_research(opp_id))
    }
    pub fn revise_proposal(&self, id: &str, body: &Value) -> Result<Value> {
        validate_id(id)?;
        self.post_json(&routes::proposal_revise(id), body)
    }
    pub fn proposal_status(&self, id: &str, body: &Value) -> Result<Value> {
        validate_id(id)?;
        self.post_json(&routes::proposal_status(id), body)
    }
    pub fn proposal_version(&self, id: &str, n: u32) -> Result<Value> {
        validate_id(id)?;
        self.get_json(&routes::proposal_version(id, n))
    }
}
