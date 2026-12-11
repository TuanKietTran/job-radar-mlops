//! Response shapes verified against the live server.

use serde::Deserialize;

#[derive(Clone, Debug, Deserialize)]
pub struct Health {
    pub status: String,
    #[serde(default)]
    pub db: String,
    #[serde(default)]
    pub routers_loaded: Vec<String>,
    #[serde(default)]
    pub routers_missing: Vec<String>,
}

/// Issued API token from POST /api/auth/token. No Debug impl: the
/// token value must never be printed or logged.
#[derive(Deserialize)]
pub struct TokenResponse {
    pub token: String,
    #[serde(default)]
    pub expires_at: String,
}

/// What login returns to the caller: expiry only. The token itself is
/// held by the client and saved to the OS keyring.
#[derive(Clone, Debug, Deserialize)]
pub struct TokenInfo {
    #[serde(default)]
    pub expires_at: String,
}
