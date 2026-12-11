'''Owner authentication for Project Radar: PBKDF2 password hashes, HMAC-signed session cookies, and the auth API. Stdlib only; no password or token is ever logged.'''
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, time
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
COOKIE_NAME = 'radar_session'
SESSION_MAX_AGE = 7 * 24 * 60 * 60
TOKEN_MAX_AGE = 30 * 24 * 60 * 60
DEFAULT_ITERATIONS = 600000
_SALT_BYTES = 16
_HASH_BYTES = 32
_MIN_ITERATIONS = 1000
_MAX_ITERATIONS = 2000000
_HASH_ENV = 'RADAR_OWNER_PASSWORD_HASH'
_AUTH_ENV = 'RADAR_AUTH'
_SECRET_ENV = 'RADAR_SESSION_SECRET'
PUBLIC_API_PATHS = frozenset({'/api/health', '/api/auth/login', '/api/auth/logout', '/api/auth/session', '/api/auth/token'})
LOGIN_PATH = '/login.html'
_STATIC_PREFIXES = ('/assets/',)
_STATIC_SUFFIXES = ('.css', '.js', '.png', '.jpg', '.jpeg', '.svg', '.ico', '.webp', '.woff', '.woff2', '.map')
def safe_next(value) -> str:
    if not isinstance(value, str) or not value:
        return '/'
    if not value.startswith('/') or value.startswith('//') or chr(92) in value or '://' in value:
        return '/'
    return value
def is_public_browser_path(path: str) -> bool:
    if path == LOGIN_PATH:
        return True
    if path.startswith(_STATIC_PREFIXES):
        return True
    return path.endswith(_STATIC_SUFFIXES)
router = APIRouter(prefix='/api/auth', tags=['auth'])
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')
def _b64d(text: str) -> bytes:
    pad = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + pad).encode('ascii'))
def _parse_hash(encoded: str):
    try:
        parts = encoded.split('$')
        if len(parts) != 4 or parts[0] != 'pbkdf2_sha256':
            return None
        iterations = int(parts[1])
        if iterations < _MIN_ITERATIONS or iterations > _MAX_ITERATIONS:
            return None
        salt = _b64d(parts[2])
        digest = _b64d(parts[3])
        if len(salt) < 8 or len(digest) < 16:
            return None
        return (iterations, salt, digest)
    except Exception:
        return None
def _dummy_check(password: str) -> None:
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), b'radar-dummy-salt', DEFAULT_ITERATIONS, dklen=_HASH_BYTES)
    hmac.compare_digest(digest, bytes(_HASH_BYTES))
def hash_password(password: str) -> str:
    if not isinstance(password, str) or not password:
        raise ValueError('password must be a non-empty string')
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, DEFAULT_ITERATIONS, dklen=_HASH_BYTES)
    return f'pbkdf2_sha256${DEFAULT_ITERATIONS}${_b64e(salt)}${_b64e(digest)}'
def verify_password(password: str, encoded: str) -> bool:
    if not isinstance(password, str) or not password:
        return False
    if not isinstance(encoded, str) or not encoded:
        _dummy_check(password)
        return False
    parsed = _parse_hash(encoded)
    if parsed is None:
        _dummy_check(password)
        return False
    iterations, salt, expected = parsed
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations, dklen=len(expected))
    return hmac.compare_digest(digest, expected)
def auth_disabled() -> bool:
    return os.environ.get(_AUTH_ENV, '').strip().lower() == 'off'
def _configured_hash() -> str | None:
    encoded = os.environ.get(_HASH_ENV, '').strip()
    if not encoded or _parse_hash(encoded) is None:
        return None
    return encoded
def is_configured() -> bool:
    return _configured_hash() is not None
def _signing_key() -> bytes | None:
    secret = os.environ.get(_SECRET_ENV, '').strip()
    if secret:
        return hashlib.sha256(secret.encode('utf-8')).digest()
    encoded = _configured_hash()
    if encoded is None:
        return None
    return hashlib.sha256(('radar-session-v1:' + encoded).encode('utf-8')).digest()
def _is_https(request: Request) -> bool:
    if request.url.scheme == 'https':
        return True
    return request.headers.get('x-forwarded-proto', '').split(',')[0].strip().lower() == 'https'
def create_session_token() -> str | None:
    key = _signing_key()
    if key is None:
        return None
    expiry = int(time.time()) + SESSION_MAX_AGE
    payload = f'v1.{expiry}'
    sig = hmac.new(key, payload.encode('ascii'), hashlib.sha256).digest()
    return _b64e(payload.encode('ascii')) + '.' + _b64e(sig)
def verify_session_token(token: str) -> bool:
    key = _signing_key()
    if key is None or not isinstance(token, str) or not token:
        return False
    try:
        payload_b64, sig_b64 = token.split('.')
        payload = _b64d(payload_b64).decode('ascii')
        sig = _b64d(sig_b64)
    except Exception:
        return False
    parts = payload.split('.')
    if len(parts) != 2 or parts[0] != 'v1':
        return False
    try:
        expiry = int(parts[1])
    except ValueError:
        return False
    if expiry <= int(time.time()):
        return False
    expected = hmac.new(key, payload.encode('ascii'), hashlib.sha256).digest()
    return hmac.compare_digest(sig, expected)
def create_api_token() -> tuple[str, int] | None:
    key = _signing_key()
    if key is None:
        return None
    expires_at = int(time.time()) + TOKEN_MAX_AGE
    payload = json.dumps({'sub': 'owner', 'exp': expires_at}, separators=(',', ':'), sort_keys=True).encode('utf-8')
    payload_b64 = _b64e(payload)
    sig = hmac.new(key, payload_b64.encode('ascii'), hashlib.sha256).digest()
    return (payload_b64 + '.' + _b64e(sig), expires_at)
def verify_api_token(token: str) -> bool:
    key = _signing_key()
    if key is None or not isinstance(token, str) or not token:
        return False
    try:
        payload_b64, sig_b64 = token.split('.')
        payload = _b64d(payload_b64)
        sig = _b64d(sig_b64)
        data = json.loads(payload.decode('utf-8'))
    except Exception:
        return False
    if not isinstance(data, dict) or data.get('sub') != 'owner':
        return False
    try:
        expiry = int(data.get('exp'))
    except (TypeError, ValueError):
        return False
    if expiry <= int(time.time()):
        return False
    expected = hmac.new(key, payload_b64.encode('ascii'), hashlib.sha256).digest()
    return hmac.compare_digest(sig, expected)
def bearer_ok(request: Request) -> bool:
    header = request.headers.get('authorization', '')
    if not header:
        return False
    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        return False
    return verify_api_token(parts[1].strip())
def is_authenticated(request: Request) -> bool:
    if auth_disabled():
        return True
    if not is_configured():
        return False
    if bearer_ok(request):
        return True
    token = request.cookies.get(COOKIE_NAME)
    return verify_session_token(token) if token else False
def _session_status(request: Request) -> dict:
    if auth_disabled():
        return {'authenticated': True, 'auth_enabled': False, 'configured': is_configured()}
    return {'authenticated': is_authenticated(request), 'auth_enabled': True, 'configured': is_configured()}
@router.post('/login')
async def login(request: Request):
    if auth_disabled():
        return JSONResponse({'authenticated': True, 'auth_enabled': False})
    if not is_configured():
        return JSONResponse({'detail': 'authentication not configured'}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({'detail': 'invalid credentials'}, status_code=401)
    password = body.get('password') if isinstance(body, dict) else None
    encoded = _configured_hash()
    if not isinstance(password, str) or not password or encoded is None or not verify_password(password, encoded):
        return JSONResponse({'detail': 'invalid credentials'}, status_code=401)
    token = create_session_token()
    if token is None:
        return JSONResponse({'detail': 'authentication not configured'}, status_code=503)
    redirect = safe_next(body.get('next') if isinstance(body, dict) else None)
    response = JSONResponse({'authenticated': True, 'auth_enabled': True, 'redirect': redirect})
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_MAX_AGE, path='/', httponly=True, samesite='lax', secure=_is_https(request))
    return response
@router.post('/token')
async def token(request: Request):
    if auth_disabled():
        issued = create_api_token()
        if issued is None:
            return JSONResponse({'detail': 'authentication not configured'}, status_code=503)
        api_token, expires_at = issued
        return JSONResponse({'token': api_token, 'expires_at': expires_at})
    if not is_configured():
        return JSONResponse({'detail': 'authentication not configured'}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({'detail': 'invalid credentials'}, status_code=401)
    password = body.get('password') if isinstance(body, dict) else None
    encoded = _configured_hash()
    if not isinstance(password, str) or not password or encoded is None or not verify_password(password, encoded):
        return JSONResponse({'detail': 'invalid credentials'}, status_code=401)
    issued = create_api_token()
    if issued is None:
        return JSONResponse({'detail': 'authentication not configured'}, status_code=503)
    api_token, expires_at = issued
    return JSONResponse({'token': api_token, 'expires_at': expires_at})
@router.post('/logout')
async def logout(request: Request):
    response = JSONResponse({'authenticated': False})
    response.set_cookie(COOKIE_NAME, '', max_age=0, path='/', httponly=True, samesite='lax', secure=_is_https(request))
    return response
@router.get('/session')
async def session(request: Request):
    return _session_status(request)
