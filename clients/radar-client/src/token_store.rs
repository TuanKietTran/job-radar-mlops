//! OS keyring storage for the Radar bearer token.
//!
//! Service `project-radar`, account `bearer-token`. The token value is
//! never logged, printed, or included in any error message here.

pub const SERVICE: &str = "project-radar";
pub const USER: &str = "bearer-token";

pub fn save_token(token: &str) -> Result<(), keyring::Error> {
    keyring::Entry::new(SERVICE, USER)?.set_password(token)
}

pub fn load_token() -> Result<String, keyring::Error> {
    keyring::Entry::new(SERVICE, USER)?.get_password()
}

pub fn clear_token() -> Result<(), keyring::Error> {
    keyring::Entry::new(SERVICE, USER)?.delete_credential()
}
