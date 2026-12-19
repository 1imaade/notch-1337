"""Read-only Firefox/Chromium cookie decryption and local WebKit cookie store."""

from __future__ import annotations

import configparser
import hashlib
import os
import shutil
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from ..constants import xdg_data_dir
from ..models import BrowserChoice

TARGET_DOMAINS = ("attendo.1337.ma", "intra.42.fr")
NEEDED_COOKIES = {
    "attendo": ("student_token",),
    "intra": ("_intra_42_session_production",),
}


@dataclass(frozen=True)
class CookiePair:
    attendo_token: str | None = None
    intra_session: str | None = None
    source: str = ""


def web_cookie_db_path() -> Path:
    return xdg_data_dir() / "web_cookies.sqlite"


def save_local_cookies(cookies: dict[str, tuple[str, str]], db_path: Path | None = None) -> None:
    """Persist harvested cookies (name -> (domain, value)) in local SQLite store with 0600 permissions."""
    path = db_path or web_cookie_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cookies (
                domain TEXT NOT NULL,
                name TEXT NOT NULL,
                value TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (domain, name)
            )
            """
        )
        now = time.time()
        for name, (domain, value) in cookies.items():
            conn.execute(
                """
                INSERT INTO cookies (domain, name, value, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(domain, name) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (domain, name, value, now),
            )
        conn.commit()
    finally:
        conn.close()
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_local_cookies(db_path: Path | None = None) -> CookiePair:
    """Read tokens saved by the built-in WebKit2 sign-in window."""
    path = db_path or web_cookie_db_path()
    if not path.exists():
        return CookiePair()
    try:
        if (path.stat().st_mode & 0o077) != 0:
            os.chmod(path, 0o600)
    except OSError:
        pass
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    attendo_token: str | None = None
    intra_session: str | None = None
    try:
        rows = conn.execute("SELECT domain, name, value FROM cookies").fetchall()
        for domain, name, value in rows:
            if "attendo.1337.ma" in domain and name == "student_token" and value:
                attendo_token = value
            elif "intra.42.fr" in domain and name == "_intra_42_session_production" and value:
                intra_session = value
    except sqlite3.Error:
        return CookiePair()
    finally:
        conn.close()
    src = "webkit" if (attendo_token or intra_session) else ""
    return CookiePair(attendo_token=attendo_token, intra_session=intra_session, source=src)


def _open_sqlite_readonly_copy(db_path: Path) -> tuple[sqlite3.Connection, Path | None]:
    """Open SQLite read-only, copying DB + WAL/SHM to a temp dir if locked by a live browser."""
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return conn, None
    except sqlite3.Error:
        tmp_dir = Path(tempfile.mkdtemp(prefix="attedno-cookies-"))
        dst = tmp_dir / db_path.name
        shutil.copy2(db_path, dst)
        for suffix in ("-wal", "-shm"):
            side = Path(str(db_path) + suffix)
            if side.exists():
                shutil.copy2(side, Path(str(dst) + suffix))
        conn = sqlite3.connect(f"file:{dst}?mode=ro", uri=True, timeout=1.0)
        return conn, tmp_dir


def _cleanup_tmp(tmp_dir: Path | None) -> None:
    if tmp_dir and tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _firefox_roots(preference: BrowserChoice) -> list[tuple[str, Path]]:
    home = Path.home()
    xdg_cfg = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
    mapping: list[tuple[str, Path]] = [
        ("firefox", home / ".mozilla" / "firefox"),
        ("firefox", xdg_cfg / "mozilla" / "firefox"),
        ("firefox", home / "snap" / "firefox" / "common" / ".mozilla" / "firefox"),
        ("firefox", home / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox"),
        ("zen", home / ".zen"),
        ("zen", home / ".var" / "app" / "io.github.zen_browser.zen" / ".zen"),
        ("firefox", home / ".librewolf"),
        ("firefox", home / ".floorp"),
        ("firefox", home / ".waterfox"),
    ]
    if preference in ("firefox", "zen"):
        return [(kind, root) for kind, root in mapping if kind == preference or preference == "firefox"]
    return mapping


def _find_firefox_cookie_dbs(preference: BrowserChoice) -> list[tuple[str, Path]]:
    results: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for kind, root in _firefox_roots(preference):
        if not root.exists():
            continue
        ini = root / "profiles.ini"
        if ini.exists():
            cp = configparser.ConfigParser()
            try:
                cp.read(ini, encoding="utf-8")
                for sec in cp.sections():
                    path_val = cp.get(sec, "Path", fallback="")
                    if not path_val:
                        continue
                    is_rel = cp.get(sec, "IsRelative", fallback="1") == "1"
                    prof_dir = (root / path_val) if is_rel else Path(path_val)
                    cookie_db = prof_dir / "cookies.sqlite"
                    if cookie_db.exists() and cookie_db not in seen:
                        seen.add(cookie_db)
                        results.append((kind, cookie_db))
            except (configparser.Error, OSError):
                pass
        for cookie_db in root.glob("*.default*/cookies.sqlite"):
            if cookie_db not in seen:
                seen.add(cookie_db)
                results.append((kind, cookie_db))
    return results


def read_firefox_cookies_from_db(db_path: Path, now_ts: float | None = None) -> CookiePair:
    """Query moz_cookies read-only for attendo and intra tokens."""
    now = time.time() if now_ts is None else now_ts
    conn, tmp_dir = _open_sqlite_readonly_copy(db_path)
    attendo_token: str | None = None
    intra_session: str | None = None
    try:
        rows = conn.execute(
            """
            SELECT host, name, value, expiry
            FROM moz_cookies
            WHERE (host LIKE '%attendo.1337.ma' OR host LIKE '%intra.42.fr')
              AND name IN ('student_token', '_intra_42_session_production')
            ORDER BY lastAccessed DESC
            """
        ).fetchall()
        for host, name, value, expiry in rows:
            if expiry and float(expiry) > 0 and float(expiry) < now:
                continue
            if "attendo.1337.ma" in host and name == "student_token" and not attendo_token and value:
                attendo_token = str(value)
            elif (
                "intra.42.fr" in host
                and name == "_intra_42_session_production"
                and not intra_session
                and value
            ):
                intra_session = str(value)
    except sqlite3.Error:
        return CookiePair()
    finally:
        conn.close()
        _cleanup_tmp(tmp_dir)
    return CookiePair(attendo_token=attendo_token, intra_session=intra_session, source="firefox")


def _get_chromium_secret(app_names: tuple[str, ...]) -> bytes:
    """Query GNOME Keyring / SecretService for Chromium safe-storage password, else b'peanuts'."""
    try:
        import secretstorage

        conn = secretstorage.dbus_init()
        collection = secretstorage.get_default_collection(conn)
        if collection.is_locked():
            collection.unlock()
        for item in collection.get_all_items():
            attrs = item.get_attributes()
            label = item.get_label() or ""
            app = attrs.get("application", "")
            if label in app_names or app in app_names or any(a.lower() in label.lower() for a in app_names):
                secret = item.get_secret()
                if secret:
                    return secret
    except Exception:
        pass
    return b"peanuts"


def derive_chromium_aes_key(secret: bytes) -> bytes:
    """Derive 16-byte AES-128-CBC key using Chromium's PBKDF2-HMAC-SHA1 scheme."""
    return hashlib.pbkdf2_hmac("sha1", secret, b"saltysalt", 1, dklen=16)


def decrypt_chromium_cookie_value(
    encrypted_value: bytes,
    aes_key: bytes,
    db_version: int = 24,
) -> str | None:
    """Decrypt Chromium v10/v11 cookie value, handling DB v24+ 32-byte host-hash prefix."""
    if not encrypted_value:
        return None
    if encrypted_value[:3] not in (b"v10", b"v11"):
        try:
            text = encrypted_value.decode("utf-8")
            return text if text.isprintable() else None
        except UnicodeDecodeError:
            return None

    ciphertext = encrypted_value[3:]
    if not ciphertext or len(ciphertext) % 16 != 0:
        return None
    try:
        from cryptography.hazmat.primitives import padding as sym_padding
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        iv = b" " * 16  # 0x20 * 16
        decryptor = Cipher(algorithms.AES(aes_key), modes.CBC(iv)).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        unpadder = sym_padding.PKCS7(128).unpadder()
        plain = unpadder.update(padded) + unpadder.finalize()
    except Exception:
        return None

    # Chromium >= 130 (meta version >= 24) prepends SHA-256(host_key) (32 bytes)
    if db_version >= 24 and len(plain) > 32:
        plain = plain[32:]

    try:
        decoded = plain.decode("utf-8")
    except UnicodeDecodeError:
        return None

    if not decoded or any(ord(ch) < 32 or ord(ch) > 126 for ch in decoded):
        return None
    return decoded


def _chromium_roots(preference: BrowserChoice) -> list[tuple[str, Path, tuple[str, ...]]]:
    home = Path.home()
    xdg_cfg = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
    entries: list[tuple[str, Path, tuple[str, ...]]] = [
        ("brave", xdg_cfg / "BraveSoftware" / "Brave-Browser", ("Brave Safe Storage", "brave")),
        ("chrome", xdg_cfg / "google-chrome", ("Chrome Safe Storage", "chrome")),
        ("chromium", xdg_cfg / "chromium", ("Chromium Safe Storage", "chromium")),
        ("chromium", home / "snap" / "chromium" / "common" / "chromium", ("Chromium Safe Storage", "chromium")),
        ("chromium", xdg_cfg / "vivaldi", ("Vivaldi Safe Storage", "Chrome Safe Storage", "vivaldi")),
        ("chromium", xdg_cfg / "opera", ("Opera Safe Storage", "Chrome Safe Storage", "opera")),
        ("chromium", xdg_cfg / "microsoft-edge", ("Microsoft Edge Safe Storage", "edge")),
    ]
    if preference in ("brave", "chrome", "chromium"):
        return [e for e in entries if e[0] == preference]
    return entries


def read_chromium_cookies_from_db(
    db_path: Path,
    aes_key: bytes,
    source_name: str = "chromium",
    now_ts: float | None = None,
) -> CookiePair:
    """Read and decrypt non-expired Chromium Cookies SQLite DB for attendo and intra tokens."""
    now = time.time() if now_ts is None else now_ts
    conn, tmp_dir = _open_sqlite_readonly_copy(db_path)
    attendo_token: str | None = None
    intra_session: str | None = None
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'version'").fetchone()
        db_version = int(row[0]) if row and str(row[0]).isdigit() else 20

        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(cookies)").fetchall()}
        has_expiry = "expires_utc" in cols
        select_cols = (
            "host_key, name, value, encrypted_value, expires_utc"
            if has_expiry
            else "host_key, name, value, encrypted_value, 0 AS expires_utc"
        )
        rows = conn.execute(
            f"""
            SELECT {select_cols}
            FROM cookies
            WHERE (host_key LIKE '%attendo.1337.ma' OR host_key LIKE '%intra.42.fr')
              AND name IN ('student_token', '_intra_42_session_production')
            ORDER BY last_access_utc DESC
            """
        ).fetchall()
        for host_key, name, plain_val, enc_val, expires_utc in rows:
            if expires_utc and int(expires_utc) > 0:
                unix_exp = (float(expires_utc) / 1_000_000.0) - 11644473600.0
                if unix_exp < now:
                    continue
            val = plain_val if plain_val else decrypt_chromium_cookie_value(bytes(enc_val or b""), aes_key, db_version)
            if not val:
                continue
            if "attendo.1337.ma" in host_key and name == "student_token" and not attendo_token:
                attendo_token = val
            elif "intra.42.fr" in host_key and name == "_intra_42_session_production" and not intra_session:
                intra_session = val
    except sqlite3.Error:
        return CookiePair()
    finally:
        conn.close()
        _cleanup_tmp(tmp_dir)
    return CookiePair(attendo_token=attendo_token, intra_session=intra_session, source=source_name)


def extract_portal_cookies(
    preference: BrowserChoice = "auto",
    *,
    include_webkit: bool = True,
) -> CookiePair:
    """Resolve Attendo & Intra session cookies from WebKit store, Firefox, or Chromium."""
    attendo_tok: str | None = None
    intra_tok: str | None = None
    sources: list[str] = []

    if include_webkit and preference in ("auto", "webkit"):
        wk = load_local_cookies()
        if wk.attendo_token:
            attendo_tok = wk.attendo_token
            sources.append("webkit")
        if wk.intra_session:
            intra_tok = wk.intra_session
            if "webkit" not in sources:
                sources.append("webkit")
        if preference == "webkit" or (attendo_tok and intra_tok):
            return CookiePair(attendo_tok, intra_tok, "+".join(sources))

    if preference in ("auto", "firefox", "zen"):
        for kind, db_path in _find_firefox_cookie_dbs(preference):
            pair = read_firefox_cookies_from_db(db_path)
            if pair.attendo_token and not attendo_tok:
                attendo_tok = pair.attendo_token
                sources.append(kind)
            if pair.intra_session and not intra_tok:
                intra_tok = pair.intra_session
                if kind not in sources:
                    sources.append(kind)
            if attendo_tok and intra_tok:
                return CookiePair(attendo_tok, intra_tok, "+".join(sources))

    if preference in ("auto", "chrome", "brave", "chromium"):
        for kind, root, secret_names in _chromium_roots(preference):
            if not root.exists():
                continue
            profile_dirs = [root / "Default", *sorted(root.glob("Profile *"))]
            existing_dbs = [p / "Cookies" for p in profile_dirs if (p / "Cookies").exists()]
            if not existing_dbs:
                continue
            secret = _get_chromium_secret(secret_names)
            aes_key = derive_chromium_aes_key(secret)
            for db_path in existing_dbs:
                pair = read_chromium_cookies_from_db(db_path, aes_key, source_name=kind)
                if pair.attendo_token and not attendo_tok:
                    attendo_tok = pair.attendo_token
                    sources.append(kind)
                if pair.intra_session and not intra_tok:
                    intra_tok = pair.intra_session
                    if kind not in sources:
                        sources.append(kind)
                if attendo_tok and intra_tok:
                    return CookiePair(attendo_tok, intra_tok, "+".join(sources))

    return CookiePair(attendo_tok, intra_tok, "+".join(dict.fromkeys(sources)))
