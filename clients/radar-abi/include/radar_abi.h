#ifndef RADAR_ABI_H
#define RADAR_ABI_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define RADAR_ABI_VERSION 1
#define RADAR_OK 0
#define RADAR_ERR_NULL 1
#define RADAR_ERR_UTF8 2
#define RADAR_ERR_CLIENT 3
#define RADAR_ERR_ARG 4
#define RADAR_ERR_OFFLINE 5
#define RADAR_ERR_TIMEOUT 6
#define RADAR_ERR_UNAUTHORIZED 7
#define RADAR_ERR_FORBIDDEN 8
#define RADAR_ERR_NOT_FOUND 9
#define RADAR_ERR_SERVER 10
#define RADAR_ERR_KEYRING 11

/* Contract summary (see README.md for the full contract). Transport: app-side only. Every call does blocking HTTP through radar-client to an already-running Project Radar server. This is not a server-side ABI: no database, backend, server, route, or storage, and no protocol other than that HTTP transport. Handles: opaque, heap-allocated, owned by the caller. Free exactly once with radar_client_free; NULL is safe to free. Double-free and use-after-free are undefined behaviour. Do not free a handle while another thread is using it; there is no reference count. Thread safety: the same handle may be used from several threads; calls are serialised by an internal mutex. A poisoned lock fails with RADAR_ERR_CLIENT. Error state is per-thread: radar_last_error and radar_last_error_code describe the last call on this thread. Returned strings: radar_abi_version_string is static, never free it. radar_last_error is owned by the ABI, never free it, and copy it before the next call on the same thread. Strings written to an out parameter are heap-allocated by the ABI; free each exactly once with radar_string_free, only when the call returned RADAR_OK and the pointer is non-NULL. Initialise out pointers to NULL before the call; on error they are left unchanged. Panics: no panic unwinds across the ABI. An i32 call returns RADAR_ERR_CLIENT, a constructor returns NULL, radar_abi_version returns 0, and radar_abi_version_string / radar_last_error return an empty string. Free functions swallow a panic silently. */

typedef struct RadarHandle RadarHandle;

/* Returns 1. Never fails. On an internal panic returns 0 and sets no error. */
uint32_t radar_abi_version(void);
/* Static string 0.1.0, valid for the life of the process. Never free it. On an internal panic returns an empty string. */
const char *radar_abi_version_string(void);
/* Thread-local message for the last call on this thread, or an empty string when there is no error. Owned by the ABI: never free it, and copy it before the next call on the same thread. Messages are truncated to 256 characters and never contain a token or password. */
const char *radar_last_error(void);
/* Code for the last call on this thread, using the same codes as the i32 calls below. Includes the NULL-returning constructors. */
int32_t radar_last_error_code(void);

/* New handle for base_url, or NULL on error (see radar_last_error). base_url must be a non-empty NUL-terminated UTF-8 string; NULL is code 1, empty is code 4, invalid UTF-8 is code 2. The caller keeps ownership of base_url; the ABI never frees it. */
RadarHandle *radar_client_new(const char *base_url);
/* As radar_client_new, but with a bearer token already held by the caller. token must be non-empty; the token is stored inside the client and is never returned, logged, or put in an error. */
RadarHandle *radar_client_new_with_token(const char *base_url, const char *token);
/* As radar_client_new, loading the stored token from the OS keyring. A keyring failure is code 11. */
RadarHandle *radar_client_from_keyring(const char *base_url);
/* Free a handle exactly once. NULL is safe. Double-free and use-after-free are undefined behaviour. Do not call while another thread is using the handle. */
void radar_client_free(RadarHandle *handle);
/* Free a string returned through an out parameter, exactly once. NULL is safe. Do not use the system free on these strings, and do not free the static version string or the last-error string with this function. */
void radar_string_free(char *s);

/* Log in with password. On success writes the expiry string to *expires_at_out; free it with radar_string_free. The token is held inside the client and persisted by it to the OS keyring; it is never returned. password must be non-empty. On error *expires_at_out is left unchanged. */
int32_t radar_client_login(RadarHandle *handle, const char *password, char **expires_at_out);
/* Log out the handle. No string is returned. */
int32_t radar_client_logout(RadarHandle *handle);
/* Health JSON on success; see the out-parameter rules in the contract above. The JSON is re-serialised from the typed health fields. */
int32_t radar_client_health(RadarHandle *handle, char **out_json);
/* Session JSON on success; see the out-parameter rules in the contract above. */
int32_t radar_client_session(RadarHandle *handle, char **out_json);
/* Agent list JSON on success; see the out-parameter rules in the contract above. */
int32_t radar_client_agents_list(RadarHandle *handle, char **out_json);
/* One agent as JSON on success. id must be non-empty. */
int32_t radar_client_agent_get(RadarHandle *handle, const char *id, char **out_json);
/* Agent tree JSON on success; see the out-parameter rules in the contract above. */
int32_t radar_client_agents_tree(RadarHandle *handle, char **out_json);
/* Pause the agent with this id. id must be non-empty. No string is returned. */
int32_t radar_client_agent_pause(RadarHandle *handle, const char *id);
/* Resume the agent with this id. id must be non-empty. No string is returned. */
int32_t radar_client_agent_resume(RadarHandle *handle, const char *id);
/* Cancel the agent with this id. id must be non-empty. No string is returned. */
int32_t radar_client_agent_cancel(RadarHandle *handle, const char *id);
/* Task list JSON on success; see the out-parameter rules in the contract above. */
int32_t radar_client_tasks_list(RadarHandle *handle, char **out_json);
/* One task as JSON on success. id must be non-empty. */
int32_t radar_client_task_get(RadarHandle *handle, const char *id, char **out_json);

#ifdef __cplusplus
}
#endif

#endif
