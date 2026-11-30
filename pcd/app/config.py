import os
import secrets
import warnings

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# Secret key handling:
# If SECRET_KEY is set in environment, use it.
# Otherwise, fall back to a cryptographically secure random key and issue a warning.
_env_secret = os.environ.get("SECRET_KEY")
if _env_secret:
    SECRET_KEY = _env_secret
else:
    SECRET_KEY = secrets.token_hex(32)
    warnings.warn(
        "SECRET_KEY environment variable not set! Falling back to a random key. "
        "User sessions will reset on server restart.",
        UserWarning,
        stacklevel=2,
    )

DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "pcd_portal.db"))

REQUIRED_PCD_HOURS = 80
MAX_LOGIN_ATTEMPTS = 5          # failures per (username + IP) pair
MAX_LOGIN_ATTEMPTS_PER_IP = 20   # failures from one IP across all usernames
LOCKOUT_MINUTES = 15
DEFAULT_PAGE_SIZE = 8
