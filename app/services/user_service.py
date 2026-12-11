"""
CRYSTAL / ARMATECH ASSOCIATES
User database service — v4 multi-module.

Reads/writes:
  data/Users.json         — user accounts
  data/User_Access.json   — which user can access which module

Note: These files live at data/ root (NOT per-module), because
they are shared across all modules.
"""

import json
import threading
from pathlib import Path
from typing import Optional

from app.services.paths import get_data_root


_USERS_LOCK = threading.RLock()


# ============================================================
# FILE PATHS
# ============================================================

def _users_file() -> Path:
    return get_data_root() / "Users.json"


def _access_file() -> Path:
    return get_data_root() / "User_Access.json"


# ============================================================
# USERS
# ============================================================

def load_users() -> list[dict]:
    """Load all users from Users.json. Returns [] if file missing."""
    p = _users_file()
    if not p.exists():
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("users", [])
    except Exception:
        return []


def save_users(users: list[dict]) -> None:
    """Write all users back to Users.json."""
    p = _users_file()
    with _USERS_LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"users": users}, f, indent=2)


def find_user_by_username(username: str) -> Optional[dict]:
    """Find a single user by username (case-insensitive)."""
    if not username:
        return None
    target = username.strip().lower()
    for u in load_users():
        if u.get("username", "").lower() == target:
            return u
    return None


def find_user_by_id(user_id: str) -> Optional[dict]:
    for u in load_users():
        if u.get("user_id") == user_id:
            return u
    return None


def add_user(user: dict) -> None:
    """Append a new user (assumes user_id is unique)."""
    users = load_users()
    users.append(user)
    save_users(users)


# ============================================================
# PERMISSIONS
# ============================================================

def load_permissions() -> list[dict]:
    p = _access_file()
    if not p.exists():
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("permissions", [])
    except Exception:
        return []


def save_permissions(perms: list[dict]) -> None:
    p = _access_file()
    with _USERS_LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"permissions": perms}, f, indent=2)


def get_user_modules(user_id: str) -> list[str]:
    """Return list of module names this user can access, e.g. ['VMM', 'Crystal']."""
    modules = []
    for p in load_permissions():
        if p.get("user_id") == user_id:
            mod = p.get("module")
            if mod and mod not in modules:
                modules.append(mod)
    return modules


def grant_module(user_id: str, module: str) -> None:
    """Grant a user access to a module (idempotent)."""
    perms = load_permissions()
    for p in perms:
        if p.get("user_id") == user_id and p.get("module") == module:
            return  # already granted
    perms.append({"user_id": user_id, "module": module})
    save_permissions(perms)


def revoke_module(user_id: str, module: str) -> None:
    perms = [p for p in load_permissions()
             if not (p.get("user_id") == user_id and p.get("module") == module)]
    save_permissions(perms)


# ============================================================
# ROLE / ADMIN HELPERS
# ============================================================

def is_admin(user_or_username) -> bool:
    if isinstance(user_or_username, dict):
        return (user_or_username.get("role") or "").lower() == "admin"
    u = find_user_by_username(str(user_or_username))
    return bool(u) and (u.get("role") or "").lower() == "admin"


def get_role(user_id: str) -> str:
    u = find_user_by_id(user_id)
    return (u.get("role") or "user").lower() if u else ""


# ============================================================
# CREATE / UPDATE / DEACTIVATE / PASSWORD
# ============================================================

def _next_user_id() -> str:
    existing = {u.get("user_id", "") for u in load_users()}
    i = 1
    while True:
        candidate = f"U{i:03d}"
        if candidate not in existing:
            return candidate
        i += 1


def create_user(*, username, password, full_name="", role="user",
                modules=None, created_by=""):
    import datetime
    username = (username or "").strip()
    password = (password or "").strip()
    role = (role or "user").strip().lower()

    if not username:
        raise ValueError("Username is required.")
    if not password:
        raise ValueError("Password is required.")
    if role not in ("admin", "user"):
        raise ValueError("Role must be 'admin' or 'user'.")
    if find_user_by_username(username):
        raise ValueError(f"Username '{username}' already exists.")

    # Hash the password with bcrypt
    import bcrypt
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    user_id = _next_user_id()
    user = {
        "user_id":    user_id,
        "username":   username,
        "password":   hashed_password,
        "full_name":  full_name.strip() or username,
        "role":       role,
        "is_active":  True,
        "created_at": datetime.date.today().isoformat(),
        "created_by": created_by,
    }
    add_user(user)
    for mod in (modules or []):
        grant_module(user_id, mod)
    sync_user_to_sheet(user)
    return user


def update_user(user_id, **fields):
    allowed = {"full_name", "role", "is_active", "username", "password"}
    users = load_users()
    found = None
    for u in users:
        if u.get("user_id") == user_id:
            found = u
            break
    if not found:
        raise ValueError(f"User {user_id} not found.")

    if "role" in fields:
        role = (fields["role"] or "user").strip().lower()
        if role not in ("admin", "user"):
            raise ValueError("Role must be 'admin' or 'user'.")
        fields["role"] = role

    if "username" in fields:
        new_name = (fields["username"] or "").strip()
        if not new_name:
            raise ValueError("Username cannot be empty.")
        for u in users:
            if u.get("user_id") != user_id and \
               u.get("username", "").lower() == new_name.lower():
                raise ValueError(f"Username '{new_name}' already in use.")
        fields["username"] = new_name

    for k, v in fields.items():
        if k in allowed:
            if k == "password" and v:
                import bcrypt
                found[k] = bcrypt.hashpw(str(v).encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            else:
                found[k] = v

    save_users(users)
    sync_user_to_sheet(found)
    return found


def deactivate_user(user_id):
    users = load_users()
    target = next((u for u in users if u.get("user_id") == user_id), None)
    if not target:
        raise ValueError(f"User {user_id} not found.")
    if (target.get("role") or "user").lower() == "admin":
        active_admins = [
            u for u in users
            if u.get("is_active", True)
            and (u.get("role") or "").lower() == "admin"
            and u.get("user_id") != user_id
        ]
        if not active_admins:
            raise ValueError("Cannot deactivate the last active admin.")
    target["is_active"] = False
    save_users(users)
    sync_user_to_sheet(target)
    return target


def set_password(user_id, new_password):
    if not (new_password or "").strip():
        raise ValueError("Password cannot be empty.")
    users = load_users()
    found = None
    for u in users:
        if u.get("user_id") == user_id:
            found = u
            break
    if not found:
        raise ValueError(f"User {user_id} not found.")
    found["password"] = new_password.strip()
    save_users(users)
    return found


def set_user_modules(user_id, modules):
    for m in ("VMM", "Crystal"):
        revoke_module(user_id, m)
    for m in modules or []:
        if m in ("VMM", "Crystal"):
            grant_module(user_id, m)


def sync_user_to_sheet(user):
    try:
        import threading
        from app.services.google_sheet_service import send_to_sheet

        payload = {
            key: value for key, value in (user or {}).items()
            if not str(key).startswith("_") and key != "password"
        }
        payload["action"] = "user"
        user_id = payload.get("user_id")

        def _background_sync():
            try:
                if send_to_sheet(payload):
                    _mark_synced(user_id)
            except Exception as e:
                print(f"[sheet-sync] Background error: {e}")

        threading.Thread(target=_background_sync, daemon=True).start()
    except Exception as e:
        print(f"[sheet-sync] Import error: {e}")


def _mark_synced(user_id):
    """Remember that the sheet confirmed this account exists."""
    if not user_id:
        return
    with _USERS_LOCK:
        users = load_users()
        for u in users:
            if u.get("user_id") == user_id:
                if not u.get("_synced"):
                    u["_synced"] = True
                    save_users(users)
                return

def activate_user(user_id):
    """Mark a user active again."""
    users = load_users()
    target = next((u for u in users if u.get("user_id") == user_id), None)
    if not target:
        raise ValueError(f"User {user_id} not found.")
    target["is_active"] = True
    save_users(users)
    sync_user_to_sheet(target)
    return target


def delete_user(user_id, *, by_username=""):
    """Permanently remove a user and all their module permissions.

    Safety checks:
      - Cannot delete the last active admin.
      - Cannot delete yourself.
      - Cannot delete the base U001 'admin' account.
    """
    users = load_users()
    target = next((u for u in users if u.get("user_id") == user_id), None)
    if not target:
        raise ValueError(f"User {user_id} not found.")

    if by_username and target.get("username", "").lower() == by_username.lower():
        raise ValueError("You cannot delete your own account.")

    if target.get("user_id") == "U001":
        raise ValueError("The base admin account (U001) cannot be deleted.")

    if (target.get("role") or "user").lower() == "admin":
        other_admins = [
            u for u in users
            if u.get("user_id") != user_id
            and u.get("is_active", True)
            and (u.get("role") or "").lower() == "admin"
        ]
        if not other_admins:
            raise ValueError("Cannot delete the last active admin.")

    users = [u for u in users if u.get("user_id") != user_id]
    save_users(users)

    perms = [p for p in load_permissions() if p.get("user_id") != user_id]
    save_permissions(perms)

    _push_user_delete(target)
    return target


def _push_user_delete(user):
    """Remove the account from the shared Users sheet as well."""
    try:
        import threading
        from app.services.google_sheet_service import send_to_sheet

        payload = {
            "action": "delete_user",
            "user_id": user.get("user_id"),
            "username": user.get("username"),
        }

        def _background_delete():
            try:
                send_to_sheet(payload)
            except Exception as e:
                print(f"[sheet-sync] Delete push failed: {e}")

        threading.Thread(target=_background_delete, daemon=True).start()
    except Exception as e:
        print(f"[sheet-sync] Delete import error: {e}")


def _sheet_active(value):
    """Sheet 'Active' cell -> True/False, or None when blank/unknown."""
    text = str(value if value is not None else "").strip().lower()
    if not text:
        return None
    if text in ("true", "yes", "y", "1", "active"):
        return True
    if text in ("false", "no", "n", "0", "inactive"):
        return False
    return None


def _can_still_drop(kept_users, candidate):
    """Never remove the base admin or the last active admin."""
    if candidate.get("user_id") == "U001":
        return False
    if (candidate.get("role") or "").lower() != "admin":
        return True
    if not candidate.get("is_active", True):
        return True
    other_admins = [
        u for u in kept_users
        if u.get("user_id") != candidate.get("user_id")
        and u.get("is_active", True)
        and (u.get("role") or "").lower() == "admin"
    ]
    return bool(other_admins)


def _clear_saved_session_if_gone(users):
    """Drop the remembered login on this PC when that user is revoked."""
    try:
        from app.services.session_service import load_session, clear_session
        saved = load_session()
        if not saved:
            return
        name = str(saved.get("username") or "").strip().lower()
        alive = any(
            str(u.get("username") or "").strip().lower() == name
            and u.get("is_active", True)
            for u in users
        )
        if name and not alive:
            clear_session()
            print(f"[user-sync] Saved login for '{name}' cleared (account revoked).")
    except Exception:
        pass


def fetch_users_from_sheet(timeout=10):
    """Fetch users from Google Sheets and update local Users.json.

    The sheet is the master list: an account deleted there is removed
    locally on every PC, so the person can no longer log in. Accounts the
    sheet has never confirmed (created offline, push still pending) are
    kept. Returns True when the sheet answered, False otherwise.
    """
    try:
        import requests
        from app.services.google_sheet_service import WEBHOOK_URL

        response = requests.get(
            WEBHOOK_URL,
            params={"action": "get_users"},
            timeout=timeout
        )

        if response.status_code != 200:
            return False
        data = response.json()
        if not isinstance(data, dict) or data.get("status") != "ok":
            return False
        sheet_users = data.get("users") or []
        if not isinstance(sheet_users, list):
            return False

        with _USERS_LOCK:
            local_users = load_users()
            local_by_id = {
                str(u.get("user_id") or ""): u for u in local_users
                if u.get("user_id")
            }

            merged = []
            sheet_ids = set()
            for su in sheet_users:
                if not isinstance(su, dict):
                    continue
                uid = str(su.get("user_id") or "").strip()
                if not uid:
                    continue
                sheet_ids.add(uid)
                local_user = local_by_id.get(uid)
                if local_user is not None:
                    # Keep the locally held password; take the rest.
                    for key in ("username", "full_name", "role"):
                        value = su.get(key)
                        if value not in (None, ""):
                            local_user[key] = str(value)
                    active = _sheet_active(su.get("active", su.get("is_active")))
                    if active is not None:
                        local_user["is_active"] = active
                    local_user["_synced"] = True
                    merged.append(local_user)
                else:
                    # New account from the sheet: no password yet, so it
                    # cannot log in until an admin sets one here.
                    new_user = {k: v for k, v in su.items()
                                if k not in ("password", "active")}
                    active = _sheet_active(su.get("active", su.get("is_active")))
                    new_user["is_active"] = True if active is None else active
                    new_user["_synced"] = True
                    merged.append(new_user)

            dropped = []
            if sheet_ids:
                # Revocation: drop accounts the sheet used to know but no
                # longer lists. Blank sheet = suspicious, so nothing is
                # dropped in that case.
                for lu in local_users:
                    uid = str(lu.get("user_id") or "")
                    if uid in sheet_ids:
                        continue
                    if not lu.get("_synced"):
                        merged.append(lu)
                        continue
                    if not _can_still_drop(merged, lu):
                        merged.append(lu)
                        continue
                    dropped.append(lu)
            else:
                merged.extend(
                    lu for lu in local_users
                    if str(lu.get("user_id") or "") not in sheet_ids
                )

            if merged:
                save_users(merged)
            if dropped:
                dropped_ids = {u.get("user_id") for u in dropped}
                save_permissions([
                    p for p in load_permissions()
                    if p.get("user_id") not in dropped_ids
                ])
                names = ", ".join(
                    str(u.get("username") or u.get("user_id")) for u in dropped)
                print(f"[user-sync] Access removed (deleted from sheet): {names}")
                _clear_saved_session_if_gone(merged)

        print(f"[user-sync] Fetched {len(sheet_users)} users from Google Sheets.")
        return True
    except Exception as e:
        print(f"[user-sync] Could not fetch users: {e}")

    return False


def refresh_users(timeout=5):
    """Refresh accounts before a login. Best effort — offline keeps the cache."""
    return fetch_users_from_sheet(timeout=timeout)
