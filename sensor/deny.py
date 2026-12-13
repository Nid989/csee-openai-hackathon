"""Apps and sites the sensor never observes, whatever the user or an env var allows.

Every app is observed since the allowlist was removed (PROGRESS.md, 2026-12-12, @erik). This list
is the floor under that: password managers produce zero events, no screenshot and not even their
name. No setting can switch it off. Secure text fields elsewhere stay unread as before.
"""

from urllib.parse import urlsplit

NEVER_BUNDLE_IDS = frozenset(
    {
        "com.bitwarden.desktop",
        "com.1password.1password",  # 1Password 8
        "com.agilebits.onepassword7",
        "com.apple.keychainaccess",
        "com.apple.Passwords",  # macOS 15+ Passwords app
        "org.keepassxc.keepassxc",
    }
)

# Web vaults of the same managers; a host matches itself and its subdomains.
NEVER_HOSTS = ("bitwarden.com", "bitwarden.eu", "1password.com", "1password.eu")
# Browsers often give AX no URL for a tab; the window title names the vault instead.
NEVER_TITLE_WORDS = ("bitwarden", "1password")


def never_app(bundle_id: str | None) -> bool:
    return bool(bundle_id) and bundle_id in NEVER_BUNDLE_IDS


def never_url(url: str | None) -> bool:
    host = (urlsplit(url or "").hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in NEVER_HOSTS)


def never_title(title: str | None) -> bool:
    t = (title or "").lower()
    return any(w in t for w in NEVER_TITLE_WORDS)
