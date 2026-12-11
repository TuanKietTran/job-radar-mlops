//! radar-abi: versioned native C ABI for Project Radar, app side only.
//!
//! App-side adapter over radar-client. Every call goes through
//! RadarClient, which does blocking HTTP to the Project Radar server.
//! This is NOT a server-side ABI: no database access, no backend,
//! no server, route, or storage is implemented here.
//!
//! Scope: health, session, agents, tasks only. No submission execute
//! or any submission call. No token is ever returned, logged, or put
//! in an error: login returns only the expiry string, the token is
//! held inside RadarClient and persisted by it to the OS keyring.

use radar_client::RadarClient;
use serde_json::Value;
use std::cell::RefCell;
use std::ffi::{CStr, CString};
use std::os::raw::c_char;
use std::sync::Mutex;

pub const RADAR_ABI_VERSION: u32 = 1;
pub const RADAR_OK: i32 = 0;
pub const RADAR_ERR_NULL: i32 = 1;
pub const RADAR_ERR_UTF8: i32 = 2;
pub const RADAR_ERR_CLIENT: i32 = 3;
pub const RADAR_ERR_ARG: i32 = 4;
pub const RADAR_ERR_OFFLINE: i32 = 5;
pub const RADAR_ERR_TIMEOUT: i32 = 6;
pub const RADAR_ERR_UNAUTHORIZED: i32 = 7;
pub const RADAR_ERR_FORBIDDEN: i32 = 8;
pub const RADAR_ERR_NOT_FOUND: i32 = 9;
pub const RADAR_ERR_SERVER: i32 = 10;
pub const RADAR_ERR_KEYRING: i32 = 11;

thread_local! {
    static LAST_ERROR: RefCell<Option<CString>> = const { RefCell::new(None) };
    static LAST_CODE: RefCell<i32> = const { RefCell::new(RADAR_OK) };
}

fn set_code(code: i32) {
    LAST_CODE.with(|c| *c.borrow_mut() = code);
}

fn last_code() -> i32 {
    LAST_CODE.with(|c| *c.borrow())
}

pub fn error_name_str(code: i32) -> &'static str {
    match code {
        RADAR_OK => "ok",
        RADAR_ERR_NULL => "null",
        RADAR_ERR_UTF8 => "utf8",
        RADAR_ERR_CLIENT => "client",
        RADAR_ERR_ARG => "arg",
        RADAR_ERR_OFFLINE => "offline",
        RADAR_ERR_TIMEOUT => "timeout",
        RADAR_ERR_UNAUTHORIZED => "unauthorized",
        RADAR_ERR_FORBIDDEN => "forbidden",
        RADAR_ERR_NOT_FOUND => "not_found",
        RADAR_ERR_SERVER => "server",
        RADAR_ERR_KEYRING => "keyring",
        _ => "unknown",
    }
}

fn set_error(msg: &str) {
    let short: String = msg.chars().take(256).collect();
    LAST_ERROR.with(|e| {
        *e.borrow_mut() = CString::new(short).ok();
    });
}

fn clear_error() {
    LAST_ERROR.with(|e| *e.borrow_mut() = None);
    set_code(RADAR_OK);
}

fn fail_client<E: std::fmt::Display>(e: E) -> i32 {
    set_code(RADAR_ERR_CLIENT);
    set_error(&e.to_string());
    RADAR_ERR_CLIENT
}

fn classify_client_error(e: &radar_client::Error) -> i32 {
    use radar_client::Error as E;
    match e {
        E::Status(code) => match code {
            401 => RADAR_ERR_UNAUTHORIZED,
            403 => RADAR_ERR_FORBIDDEN,
            404 => RADAR_ERR_NOT_FOUND,
            500..=599 => RADAR_ERR_SERVER,
            _ => RADAR_ERR_CLIENT,
        },
        E::Reqwest(e) => {
            if let Some(status) = e.status() {
                return match status.as_u16() {
                    401 => RADAR_ERR_UNAUTHORIZED,
                    403 => RADAR_ERR_FORBIDDEN,
                    404 => RADAR_ERR_NOT_FOUND,
                    500..=599 => RADAR_ERR_SERVER,
                    _ => RADAR_ERR_CLIENT,
                };
            }
            if e.is_connect() {
                RADAR_ERR_OFFLINE
            } else if e.is_timeout() {
                RADAR_ERR_TIMEOUT
            } else {
                RADAR_ERR_CLIENT
            }
        }
        E::Keyring(_) => RADAR_ERR_KEYRING,
        E::InvalidBaseUrl(_) | E::InvalidPath(_) => RADAR_ERR_ARG,
        E::Json(_) => RADAR_ERR_CLIENT,
    }
}

fn fail_client_error(e: radar_client::Error) -> i32 {
    let code = classify_client_error(&e);
    set_code(code);
    set_error(&e.to_string());
    code
}

fn catch_i32<F: FnOnce() -> i32>(f: F) -> i32 {
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)) {
        Ok(v) => v,
        Err(_) => {
            let _ = std::panic::catch_unwind(|| {
                set_code(RADAR_ERR_CLIENT);
                set_error("internal error");
            });
            RADAR_ERR_CLIENT
        }
    }
}

fn catch_u32<F: FnOnce() -> u32>(f: F) -> u32 {
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)) {
        Ok(v) => v,
        Err(_) => 0,
    }
}

fn catch_ptr<T, F: FnOnce() -> *mut T>(f: F) -> *mut T {
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)) {
        Ok(v) => v,
        Err(_) => {
            let _ = std::panic::catch_unwind(|| {
                set_code(RADAR_ERR_CLIENT);
                set_error("internal error");
            });
            std::ptr::null_mut()
        }
    }
}

fn catch_cstr<F: FnOnce() -> *const c_char>(f: F) -> *const c_char {
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)) {
        Ok(v) => v,
        Err(_) => EMPTY_BYTES.as_ptr() as *const c_char,
    }
}

fn catch_void<F: FnOnce()>(f: F) {
    let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(f));
}

unsafe fn c_str_nonempty<'a>(ptr: *const c_char) -> Result<&'a str, i32> {
    if ptr.is_null() {
        set_code(RADAR_ERR_NULL);
        set_error("null pointer");
        return Err(RADAR_ERR_NULL);
    }
    match CStr::from_ptr(ptr).to_str() {
        Ok(s) if !s.is_empty() => Ok(s),
        Ok(_) => {
            set_code(RADAR_ERR_ARG);
            set_error("empty string");
            Err(RADAR_ERR_ARG)
        }
        Err(_) => {
            set_code(RADAR_ERR_UTF8);
            set_error("invalid UTF-8");
            Err(RADAR_ERR_UTF8)
        }
    }
}

fn alloc_out(out: *mut *mut c_char, text: String) -> i32 {
    if out.is_null() {
        set_code(RADAR_ERR_NULL);
        set_error("null out pointer");
        return RADAR_ERR_NULL;
    }
    match CString::new(text) {
        Ok(s) => {
            unsafe { *out = s.into_raw(); }
            clear_error();
            RADAR_OK
        }
        Err(_) => {
            set_code(RADAR_ERR_CLIENT);
            set_error("result contains NUL");
            RADAR_ERR_CLIENT
        }
    }
}

fn json_out(out: *mut *mut c_char, value: Value) -> i32 {
    match serde_json::to_string(&value) {
        Ok(s) => alloc_out(out, s),
        Err(e) => fail_client(e),
    }
}

pub struct RadarHandle {
    client: Mutex<RadarClient>,
}

fn handle_ref<'a>(handle: *mut RadarHandle) -> Result<&'a RadarHandle, i32> {
    if handle.is_null() {
        set_code(RADAR_ERR_NULL);
        set_error("null handle");
        return Err(RADAR_ERR_NULL);
    }
    Ok(unsafe { &*handle })
}

fn make_handle(client: RadarClient) -> *mut RadarHandle {
    clear_error();
    Box::into_raw(Box::new(RadarHandle {
        client: Mutex::new(client),
    }))
}

fn lock_client<'a>(handle: *mut RadarHandle) -> Result<std::sync::MutexGuard<'a, RadarClient>, i32> {
    let h = handle_ref(handle)?;
    match h.client.lock() {
        Ok(g) => Ok(g),
        Err(_) => {
            set_code(RADAR_ERR_CLIENT);
            set_error("client lock poisoned");
            Err(RADAR_ERR_CLIENT)
        }
    }
}

#[no_mangle]
fn radar_abi_version_inner() -> u32 {
    RADAR_ABI_VERSION
}

#[no_mangle]
pub extern "C" fn radar_abi_version() -> u32 {
    catch_u32(radar_abi_version_inner)
}

static VERSION_BYTES: [u8; 6] = [48, 46, 49, 46, 48, 0];
static EMPTY_BYTES: [u8; 1] = [0];

fn radar_abi_version_string_inner() -> *const c_char {
    VERSION_BYTES.as_ptr() as *const c_char
}

#[no_mangle]
pub extern "C" fn radar_abi_version_string() -> *const c_char {
    catch_cstr(radar_abi_version_string_inner)
}

fn radar_last_error_inner() -> *const c_char {
    LAST_ERROR.with(|e| match e.borrow().as_ref() {
        Some(s) => s.as_ptr(),
        None => EMPTY_BYTES.as_ptr() as *const c_char,
    })
}

#[no_mangle]
pub extern "C" fn radar_last_error() -> *const c_char {
    catch_cstr(radar_last_error_inner)
}

fn radar_last_error_code_inner() -> i32 {
    last_code()
}

#[no_mangle]
pub extern "C" fn radar_last_error_code() -> i32 {
    catch_i32(radar_last_error_code_inner)
}

#[no_mangle]
pub extern "C" fn radar_client_new(base_url: *const c_char) -> *mut RadarHandle { catch_ptr(|| radar_client_new_inner(base_url)) } fn radar_client_new_inner(base_url: *const c_char) -> *mut RadarHandle {
    let base = match unsafe { c_str_nonempty(base_url) } {
        Ok(s) => s,
        Err(_) => return std::ptr::null_mut(),
    };
    match RadarClient::new(base) {
        Ok(c) => make_handle(c),
        Err(e) => {
            set_code(classify_client_error(&e));
            set_error(&e.to_string());
            std::ptr::null_mut()
        }
    }
}

#[no_mangle]
pub extern "C" fn radar_client_new_with_token(base_url: *const c_char, token: *const c_char) -> *mut RadarHandle { catch_ptr(|| radar_client_new_with_token_inner(base_url, token)) } fn radar_client_new_with_token_inner(base_url: *const c_char, token: *const c_char) -> *mut RadarHandle {
    let base = match unsafe { c_str_nonempty(base_url) } {
        Ok(s) => s,
        Err(_) => return std::ptr::null_mut(),
    };
    let token = match unsafe { c_str_nonempty(token) } {
        Ok(s) => s,
        Err(_) => return std::ptr::null_mut(),
    };
    match RadarClient::new(base) {
        Ok(c) => make_handle(c.with_token(token)),
        Err(e) => {
            set_code(classify_client_error(&e));
            set_error(&e.to_string());
            std::ptr::null_mut()
        }
    }
}

#[no_mangle]
pub extern "C" fn radar_client_from_keyring(base_url: *const c_char) -> *mut RadarHandle { catch_ptr(|| radar_client_from_keyring_inner(base_url)) } fn radar_client_from_keyring_inner(base_url: *const c_char) -> *mut RadarHandle {
    let base = match unsafe { c_str_nonempty(base_url) } {
        Ok(s) => s,
        Err(_) => return std::ptr::null_mut(),
    };
    match RadarClient::from_keyring(base) {
        Ok(c) => make_handle(c),
        Err(e) => {
            set_code(classify_client_error(&e));
            set_error(&e.to_string());
            std::ptr::null_mut()
        }
    }
}

#[no_mangle]
pub extern "C" fn radar_client_free(handle: *mut RadarHandle) { catch_void(|| radar_client_free_inner(handle)) } fn radar_client_free_inner(handle: *mut RadarHandle) {
    if handle.is_null() {
        return;
    }
    drop(unsafe { Box::from_raw(handle) });
}

#[no_mangle]
pub extern "C" fn radar_string_free(s: *mut c_char) { catch_void(|| radar_string_free_inner(s)) } fn radar_string_free_inner(s: *mut c_char) {
    if s.is_null() {
        return;
    }
    drop(unsafe { CString::from_raw(s) });
}

#[no_mangle]
pub extern "C" fn radar_client_login(handle: *mut RadarHandle, password: *const c_char, expires_at_out: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_login_inner(handle, password, expires_at_out)) } fn radar_client_login_inner(handle: *mut RadarHandle, password: *const c_char, expires_at_out: *mut *mut c_char) -> i32 {
    let password = match unsafe { c_str_nonempty(password) } {
        Ok(s) => s,
        Err(c) => return c,
    };
    let mut client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.login_token(password) {
        Ok(info) => alloc_out(expires_at_out, info.expires_at),
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_logout(handle: *mut RadarHandle) -> i32 { catch_i32(|| radar_client_logout_inner(handle)) } fn radar_client_logout_inner(handle: *mut RadarHandle) -> i32 {
    let mut client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.logout() {
        Ok(_) => {
            clear_error();
            RADAR_OK
        }
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_health(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_health_inner(handle, out_json)) } fn radar_client_health_inner(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 {
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.health() {
        Ok(h) => {
            let v = serde_json::json!({
                "status": h.status,
                "db": h.db,
                "routers_loaded": h.routers_loaded,
                "routers_missing": h.routers_missing,
            });
            json_out(out_json, v)
        }
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_session(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_session_inner(handle, out_json)) } fn radar_client_session_inner(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 {
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.session() {
        Ok(v) => json_out(out_json, v),
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_agents_list(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_agents_list_inner(handle, out_json)) } fn radar_client_agents_list_inner(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 {
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.list_agents() {
        Ok(v) => json_out(out_json, v),
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_agent_get(handle: *mut RadarHandle, id: *const c_char, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_agent_get_inner(handle, id, out_json)) } fn radar_client_agent_get_inner(handle: *mut RadarHandle, id: *const c_char, out_json: *mut *mut c_char) -> i32 {
    let id = match unsafe { c_str_nonempty(id) } {
        Ok(s) => s,
        Err(c) => return c,
    };
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.get_agent(id) {
        Ok(v) => json_out(out_json, v),
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_agents_tree(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_agents_tree_inner(handle, out_json)) } fn radar_client_agents_tree_inner(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 {
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.agents_tree() {
        Ok(v) => json_out(out_json, v),
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_agent_pause(handle: *mut RadarHandle, id: *const c_char) -> i32 { catch_i32(|| radar_client_agent_pause_inner(handle, id)) } fn radar_client_agent_pause_inner(handle: *mut RadarHandle, id: *const c_char) -> i32 {
    let id = match unsafe { c_str_nonempty(id) } {
        Ok(s) => s,
        Err(c) => return c,
    };
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.pause_agent(id) {
        Ok(_) => {
            clear_error();
            RADAR_OK
        }
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_agent_resume(handle: *mut RadarHandle, id: *const c_char) -> i32 { catch_i32(|| radar_client_agent_resume_inner(handle, id)) } fn radar_client_agent_resume_inner(handle: *mut RadarHandle, id: *const c_char) -> i32 {
    let id = match unsafe { c_str_nonempty(id) } {
        Ok(s) => s,
        Err(c) => return c,
    };
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.resume_agent(id) {
        Ok(_) => {
            clear_error();
            RADAR_OK
        }
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_agent_cancel(handle: *mut RadarHandle, id: *const c_char) -> i32 { catch_i32(|| radar_client_agent_cancel_inner(handle, id)) } fn radar_client_agent_cancel_inner(handle: *mut RadarHandle, id: *const c_char) -> i32 {
    let id = match unsafe { c_str_nonempty(id) } {
        Ok(s) => s,
        Err(c) => return c,
    };
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.cancel_agent(id) {
        Ok(_) => {
            clear_error();
            RADAR_OK
        }
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_tasks_list(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_tasks_list_inner(handle, out_json)) } fn radar_client_tasks_list_inner(handle: *mut RadarHandle, out_json: *mut *mut c_char) -> i32 {
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.list_tasks() {
        Ok(v) => json_out(out_json, v),
        Err(e) => fail_client_error(e),
    }
}

#[no_mangle]
pub extern "C" fn radar_client_task_get(handle: *mut RadarHandle, id: *const c_char, out_json: *mut *mut c_char) -> i32 { catch_i32(|| radar_client_task_get_inner(handle, id, out_json)) } fn radar_client_task_get_inner(handle: *mut RadarHandle, id: *const c_char, out_json: *mut *mut c_char) -> i32 {
    let id = match unsafe { c_str_nonempty(id) } {
        Ok(s) => s,
        Err(c) => return c,
    };
    let client = match lock_client(handle) {
        Ok(g) => g,
        Err(c) => return c,
    };
    match client.get_task(id) {
        Ok(v) => json_out(out_json, v),
        Err(e) => fail_client_error(e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::CString;

    fn cstr(s: &str) -> CString {
        CString::new(s).unwrap()
    }

    #[test]
    fn version_is_one() {
        assert_eq!(radar_abi_version(), 1);
        let v = unsafe { CStr::from_ptr(radar_abi_version_string()) };
        assert_eq!(v.to_str().unwrap(), "0.1.0");
    }

    #[test]
    fn invalid_base_url_returns_null() {
        let url = cstr("not-a-url");
        let h = radar_client_new(url.as_ptr());
        assert!(h.is_null());
        let err = unsafe { CStr::from_ptr(radar_last_error()) };
        assert!(!err.to_bytes().is_empty());
    }

    #[test]
    fn null_handle_and_free_are_safe() {
        let mut out: *mut c_char = std::ptr::null_mut();
        assert_eq!(
            radar_client_health(std::ptr::null_mut(), &mut out),
            RADAR_ERR_NULL
        );
        radar_client_free(std::ptr::null_mut());
        radar_string_free(std::ptr::null_mut());
    }
}
