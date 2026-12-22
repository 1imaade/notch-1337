"""Unit tests for Chromium DB v24 decryption, Firefox cookie queries, and Attendo/Intra parsers."""

import hashlib
import json
import sqlite3

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from attedno.sync.attendo_client import parse_attendo_profile_html
from attedno.sync.cookies import (
    decrypt_chromium_cookie_value,
    derive_chromium_aes_key,
    load_local_cookies,
    read_chromium_cookies_from_db,
    read_firefox_cookies_from_db,
    save_local_cookies,
)
from attedno.sync.intra_client import parse_intra_profile_html, parse_intra_stats_json


def _encrypt_chromium_v11(plaintext: str, aes_key: bytes, host_key: str, db_version: int) -> bytes:
    raw = plaintext.encode("utf-8")
    if db_version >= 24:
        raw = hashlib.sha256(host_key.encode("utf-8")).digest() + raw
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(raw) + padder.finalize()
    encryptor = Cipher(algorithms.AES(aes_key), modes.CBC(b" " * 16)).encryptor()
    return b"v11" + encryptor.update(padded) + encryptor.finalize()


def test_chromium_db_v24_host_hash_stripping_and_sqlite_read(tmp_path):
    key = derive_chromium_aes_key(b"secret-pass")
    enc_attendo = _encrypt_chromium_v11("tok_abc_123", key, "attendo.1337.ma", db_version=24)
    enc_intra = _encrypt_chromium_v11("intra_xyz_999", key, ".intra.42.fr", db_version=24)

    assert decrypt_chromium_cookie_value(enc_attendo, key, db_version=24) == "tok_abc_123"

    db_path = tmp_path / "Cookies"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO meta (key, value) VALUES ('version', '24')")
    conn.execute(
        "CREATE TABLE cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, last_access_utc INTEGER)"
    )
    conn.execute(
        "INSERT INTO cookies VALUES ('attendo.1337.ma', 'student_token', '', ?, 100)",
        (enc_attendo,),
    )
    conn.execute(
        "INSERT INTO cookies VALUES ('.intra.42.fr', '_intra_42_session_production', '', ?, 100)",
        (enc_intra,),
    )
    conn.commit()
    conn.close()

    pair = read_chromium_cookies_from_db(db_path, key, source_name="chrome")
    assert pair.attendo_token == "tok_abc_123"
    assert pair.intra_session == "intra_xyz_999"
    assert pair.source == "chrome"


def test_firefox_moz_cookies_and_local_webkit_store(tmp_path):
    ff_db = tmp_path / "cookies.sqlite"
    conn = sqlite3.connect(ff_db)
    conn.execute(
        "CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, expiry INTEGER, lastAccessed INTEGER)"
    )
    conn.execute(
        "INSERT INTO moz_cookies VALUES ('attendo.1337.ma', 'student_token', 'ff_tok', 4000000000, 10)"
    )
    conn.execute(
        "INSERT INTO moz_cookies VALUES ('.intra.42.fr', '_intra_42_session_production', 'expired_tok', 100, 10)"
    )
    conn.commit()
    conn.close()

    pair = read_firefox_cookies_from_db(ff_db, now_ts=1_700_000_000.0)
    assert pair.attendo_token == "ff_tok"
    assert pair.intra_session is None

    local_db = tmp_path / "web_cookies.sqlite"
    save_local_cookies(
        {
            "student_token": ("attendo.1337.ma", "wk_tok"),
            "_intra_42_session_production": ("intra.42.fr", "wk_intra"),
        },
        db_path=local_db,
    )
    loaded = load_local_cookies(local_db)
    assert loaded.attendo_token == "wk_tok"
    assert loaded.intra_session == "wk_intra"


def test_parse_attendo_profile_rsc_html():
    payload = json.dumps(
        {
            "login": "iait-lac",
            "todayHoursEstimation": "04:15",
            "todayHours": 4.0,
            "currentPeriod": {
                "weekStart": "2026-12-14",
                "weekEnd": "2026-12-20",
                "total": 14.0,
                "daily": [
                    {"date": "2026-12-14", "hours": 4.0, "counted": True},
                    {"date": "2026-12-15", "hours": 5.0, "counted": True},
                ],
            },
        }
    )
    rsc_str = json.dumps(f"1:{payload}")
    html = f"""
    <html><body>
      <p>Attendance target 30h per counted-day period</p>
      <script>self.__next_f.push([1, {rsc_str}])</script>
    </body></html>
    """
    snap = parse_attendo_profile_html(html, synced_at_ts=12345.0)
    assert snap.login == "iait-lac"
    assert snap.today_estimation == "04:15"
    assert snap.today_hours == 4.0
    assert snap.target_hours == 30.0
    assert snap.week_start == "2026-12-14"
    assert snap.week_end == "2026-12-20"
    assert snap.period_total_hours == 14.0
    assert len(snap.daily) == 2


def test_parse_attendo_prefers_active_period_over_older_first_entry():
    now_dec15 = 1797308000.0  # 2026-12-15 Casablanca
    payload = json.dumps(
        {
            "login": "aait-lac",
            "periods": [
                {
                    "weekStart": "2026-10-19",
                    "weekEnd": "2026-10-28",
                    "total": 33.0,
                    "daily": [{"date": "2026-10-19", "hours": 1.0, "counted": True}],
                },
                {
                    "weekStart": "2026-12-14",
                    "weekEnd": "2026-12-20",
                    "total": 8.0,
                    "daily": [{"date": "2026-12-14", "hours": 8.0, "counted": True}],
                },
            ],
            "todayHours": 0.14,
            "todaySession": {
                "status": "active",
                "additionalHours": 0.10,
                "host": "c2r9p3",
                "observedAt": "2026-12-15T04:13:20.000Z",
            },
            "meals": [
                {"date": "2026-12-14", "breakfast": False, "lunch": True, "dinner": False},
                {"date": "2026-12-15", "breakfast": False, "lunch": False, "dinner": False},
            ],
        }
    )
    html = f"<script>self.__next_f.push([1, {json.dumps('1:' + payload)}])</script>"
    snap = parse_attendo_profile_html(html, synced_at_ts=now_dec15)
    assert snap.week_start == "2026-12-14"
    assert snap.week_end == "2026-12-20"
    assert snap.period_total_hours == 8.0
    assert snap.today_session_active is True
    assert snap.today_additional_hours == 0.10
    assert snap.today_session_host == "c2r9p3"
    assert snap.meal_badged_dates == ("2026-12-14",)
    assert len(snap.all_daily) == 2


def test_parse_intra_stats_json():
    snap = parse_intra_stats_json(
        "iait-lac",
        json.dumps({"2026-12-14": "04:30:15", "2026-12-13": "06:00:00"}),
        synced_at_ts=999.0,
    )
    assert snap.login == "iait-lac"
    assert snap.daily_seconds["2026-12-14"] == 4 * 3600 + 30 * 60 + 15
    assert snap.daily_seconds["2026-12-13"] == 6 * 3600


def test_parse_intra_profile_html():
    html = """
    <html><body>
      <span class="login" data-login="aait-lac">aait-lac</span>
      <span class="name">Imad Ait Lachgar</span>
      <div class="user-profile-picture" style="background-image: url(https://cdn.intra.42.fr/users/1234/medium_aait-lac.jpg)"></div>
      <div class="on-progress">level 7 - 42%</div>
      <div class="user-infos"><span>Pool</span><span>Sep 2024</span></div>
      <div class="user-location">e2r4p12</div>
      <a href="/campus/55">1337 Benguerir</a>
    </body></html>
    """
    prof = parse_intra_profile_html("", html)
    assert prof.login == "aait-lac"
    assert prof.display_name == "Imad Ait Lachgar"
    assert prof.avatar_url == "https://cdn.intra.42.fr/users/1234/medium_aait-lac.jpg"
    assert prof.level == 7.42
    assert prof.cohort == "Sep 2024"
    assert prof.campus == "1337 Benguerir"
    assert prof.location == "e2r4p12"

    offline_prof = parse_intra_profile_html("aait-lac", '<div class="user-location">Unavailable</div>')
    assert offline_prof.location == ""


def test_parse_attendo_extracts_campus_name_cohort_and_avatar():
    for campus_name in ("Rabat", "Benguerir", "Khouribga", "Tetouan"):
        payload = json.dumps(
            {
                "student": {
                    "login": "other-user",
                    "name": "Other Student",
                    "promoYear": 2026,
                    "img": "https://cdn.intra.42.fr/users/abc/small_other-user.jpg",
                    "campus": {"id": "1", "name": campus_name, "logtimeToClaim": 30},
                    "level": 3.45,
                },
                "current": {
                    "weekStart": "2026-12-11",
                    "weekEnd": "2026-12-18",
                    "total": 10.0,
                    "daily": [{"date": "2026-12-11", "hours": 5.0, "counted": True}],
                },
            }
        )
        html = f"<script>self.__next_f.push([1, {json.dumps('1:' + payload)}])</script>"
        snap = parse_attendo_profile_html(html, synced_at_ts=1797319378.0)
        assert snap.display_name == "Other Student"
        assert snap.cohort == "Promo 2026"
        assert snap.campus == f"1337 {campus_name}"
        assert snap.level == 3.45
        assert snap.avatar_url == "https://cdn.intra.42.fr/users/abc/small_other-user.jpg"


def test_parse_attendo_structured_student_ignores_earlier_login_noise():
    payload = json.dumps(
        {
            "adminNotification": {"login": "staff-admin", "level": 99.0},
            "student": {
                "login": "real-student",
                "name": "Real Student",
                "promoYear": 2025,
                "img": "https://cdn.intra.42.fr/users/xyz/real.jpg",
                "campus": {"id": "2", "name": "Tetouan", "logtimeToClaim": 30},
                "level": 4.21,
            },
            "current": {
                "weekStart": "2026-12-14",
                "weekEnd": "2026-12-20",
                "total": 12.0,
                "daily": [{"date": "2026-12-14", "hours": 6.0, "counted": True}],
            },
        }
    )
    html = f"<script>self.__next_f.push([1, {json.dumps('1:' + payload)}])</script>"
    snap = parse_attendo_profile_html(html, synced_at_ts=1797319378.0)
    assert snap.login == "real-student"
    assert snap.display_name == "Real Student"
    assert snap.campus == "1337 Tetouan"
    assert snap.level == 4.21


def test_chromium_expired_cookie_skipped_and_webkit_db_0600(tmp_path):
    import os
    import sqlite3
    from attedno.sync.cookies import (
        derive_chromium_aes_key,
        read_chromium_cookies_from_db,
        save_local_cookies,
    )

    wk_db = tmp_path / "sub" / "web_cookies.sqlite"
    save_local_cookies({"student_token": ("attendo.1337.ma", "tok123")}, db_path=wk_db)
    assert (wk_db.stat().st_mode & 0o777) == 0o600

    cr_db = tmp_path / "Cookies"
    conn = sqlite3.connect(cr_db)
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO meta VALUES ('version', '24')")
    conn.execute(
        "CREATE TABLE cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, expires_utc INTEGER, last_access_utc INTEGER)"
    )
    now_unix = 1797319378.0
    expired_win = int((now_unix - 100 + 11644473600.0) * 1_000_000)
    valid_win = int((now_unix + 3600 + 11644473600.0) * 1_000_000)
    conn.execute(
        "INSERT INTO cookies VALUES ('attendo.1337.ma', 'student_token', 'expired_tok', X'', ?, 200)",
        (expired_win,),
    )
    conn.execute(
        "INSERT INTO cookies VALUES ('attendo.1337.ma', 'student_token', 'fresh_tok', X'', ?, 100)",
        (valid_win,),
    )
    conn.commit()
    conn.close()

    pair = read_chromium_cookies_from_db(cr_db, derive_chromium_aes_key(b"peanuts"), now_ts=now_unix)
    assert pair.attendo_token == "fresh_tok"
