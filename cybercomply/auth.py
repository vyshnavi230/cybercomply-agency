"""Signed-cookie sessions and role permissions for the three accounts."""
import hashlib
import hmac
import time

from . import config

PERMISSIONS = {
    "owner":   {"view", "chat", "assign", "export", "manage"},
    "user":    {"view", "chat", "assign"},
    "auditor": {"view", "chat", "export"},      # read-only: chat cannot create tasks
}
_attempts = {}


def login(username, password, ip="?"):
    now = time.time()
    recent = [t for t in _attempts.get(ip, []) if now - t < 60]
    if len(recent) >= 8:
        return None, "Too many attempts. Wait a minute and try again."
    _attempts[ip] = recent + [now]
    for u in config.USERS:
        # compare both fields without short-circuiting on the first mismatch
        ok_user = hmac.compare_digest(u["username"].encode(), (username or "").encode())
        ok_pw = hmac.compare_digest(u["password"].encode(), (password or "").encode())
        if ok_user and ok_pw:
            return u, None
    return None, "Wrong username or password."


def _sig(payload):
    return hmac.new(config.SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_cookie(user):
    exp = int(time.time() + config.SESSION_HOURS * 3600)
    payload = f"{user['username']}|{exp}"
    return f"{payload}|{_sig(payload)}"


def user_from_cookie(value):
    try:
        username, exp, sig = value.split("|")
        if not hmac.compare_digest(sig, _sig(f"{username}|{exp}")) or int(exp) < time.time():
            return None
    except Exception:
        return None
    for u in config.USERS:
        if u["username"] == username:
            return u
    return None


def can(user, perm):
    return bool(user) and perm in PERMISSIONS.get(user["role"], set())


def public(user):
    return {"username": user["username"], "role": user["role"], "display": user["display"],
            "permissions": sorted(PERMISSIONS[user["role"]])}
