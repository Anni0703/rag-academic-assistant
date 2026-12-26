"""
Reset a staff account's password when it has been forgotten.

    python scripts/reset_password.py            (the "admin" account)
    python scripts/reset_password.py ananya     (another account)

Sets a random temporary password, signs the account out everywhere and makes the
owner choose a new password at the next sign-in. Documents, other accounts and the
question log are not changed. Run it on the computer (or server) where the app runs.
"""
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth  # noqa: E402
from app.database import init_db  # noqa: E402

username = (sys.argv[1] if len(sys.argv) > 1 else "admin").strip().lower()
init_db()
user = next((u for u in auth.list_users() if u["username"].lower() == username), None)
if user is None:
    names = ", ".join(u["username"] for u in auth.list_users()) or "none"
    sys.exit(f"No staff account called '{username}'. Accounts: {names}")

temporary = "Temp-" + secrets.token_hex(4)          # e.g. Temp-3f9a1c2b
auth.update_user(user["id"], password=temporary, active=True)

print()
print(f"  Account            : {user['username']} ({user['role']})")
print(f"  Temporary password : {temporary}")
print()
print("  Sign in with it under Documents; the app will then ask you to choose a new password.")
