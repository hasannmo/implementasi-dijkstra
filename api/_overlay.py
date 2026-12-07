"""Global admin overlay storage (Upstash Redis REST or local JSON) and HMAC admin auth."""
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_PATH = os.path.join(HERE, "_data", "custom-overlay.json")

OVERLAY_KEY = "dijkstra-its:overlay"
VERSION_KEY = "dijkstra-its:overlay:ver"

ALLOWED_HW = {
    "footway", "path", "pedestrian", "steps", "service",
    "residential", "track", "cycleway", "unclassified",
}
LAT_MIN, LAT_MAX = -7.4, -7.1
LON_MIN, LON_MAX = 112.6, 112.95


def _redis_creds():
    url = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL")
    tok = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN")
    if url and tok:
        return url.rstrip("/"), tok
    return None, None


def storage_mode():
    url, tok = _redis_creds()
    return "redis" if (url and tok) else "local"


def _redis_post(path, payload):
    url, tok = _redis_creds()
    if not url:
        raise RuntimeError("Upstash Redis belum dikonfigurasi.")
    req = urllib.request.Request(
        f"{url}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", errors="replace")[:200]
        raise RuntimeError(f"Upstash Redis HTTP {e.code}: {msg}") from e
    except Exception as e:
        raise RuntimeError(f"Gagal menghubungi Upstash Redis: {e}") from e


def _redis_cmd(*args):
    resp = _redis_post("", list(args))
    if isinstance(resp, dict) and resp.get("error"):
        raise RuntimeError(f"Redis error: {resp['error']}")
    return resp.get("result") if isinstance(resp, dict) else resp


def _redis_pipeline(commands):
    resp = _redis_post("/pipeline", commands)
    if isinstance(resp, list):
        for item in resp:
            if isinstance(item, dict) and item.get("error"):
                raise RuntimeError(f"Redis pipeline error: {item['error']}")
    return resp


# ---------- Overlay Schema & Validation ----------
def empty_overlay():
    return {
        "version": 0,
        "updatedAt": None,
        "customWays": [],
        "customLandmarks": [],
        "landmarkOverrides": {},
    }


def _check_coord(lat, lon):
    la, lo = float(lat), float(lon)
    if not (LAT_MIN <= la <= LAT_MAX and LON_MIN <= lo <= LON_MAX):
        raise ValueError("Koordinat di luar wilayah ITS/Surabaya.")
    return round(la, 6), round(lo, 6)


def validate_overlay(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Format overlay tidak valid.")

    ways_in = raw.get("customWays") or []
    lms_in = raw.get("customLandmarks") or []
    overs_in = raw.get("landmarkOverrides") or {}
    if not isinstance(ways_in, list) or not isinstance(lms_in, list) or not isinstance(overs_in, dict):
        raise ValueError("Struktur field overlay tidak valid.")
    if len(ways_in) > 200:
        raise ValueError("Maksimal 200 jalan kustom.")
    if len(lms_in) > 100:
        raise ValueError("Maksimal 100 lokasi kustom.")

    ways_out = []
    seen_way_ids = set()
    for idx, cw in enumerate(ways_in):
        if not isinstance(cw, dict):
            raise ValueError("Format jalan kustom tidak valid.")
        wid = str(cw.get("id") or f"cw-{idx + 1}").strip()[:48]
        if not wid or wid in seen_way_ids:
            wid = f"cw-{idx + 1}-{int(time.time() * 1000) % 100000}"
        seen_way_ids.add(wid)

        name = str(cw.get("name") or "").strip()[:100]
        hw = str(cw.get("hw") or "footway").strip()
        if hw not in ALLOWED_HW:
            hw = "footway"
        pts_raw = cw.get("points") or []
        if not isinstance(pts_raw, list) or len(pts_raw) < 2 or len(pts_raw) > 500:
            raise ValueError(f"Jalan '{name or wid}' harus memiliki 2 hingga 500 titik.")
        pts = []
        for p in pts_raw:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                raise ValueError("Format koordinat titik jalan tidak valid.")
            la, lo = _check_coord(p[0], p[1])
            pts.append([la, lo])
        ways_out.append({"id": wid, "name": name, "hw": hw, "points": pts})

    lms_out = []
    used_ids = set()
    next_id = 101
    for lm in lms_in:
        if not isinstance(lm, dict):
            raise ValueError("Format lokasi kustom tidak valid.")
        name = str(lm.get("name") or "").strip()[:100]
        if not name:
            raise ValueError("Nama lokasi kustom tidak boleh kosong.")
        la, lo = _check_coord(lm.get("lat"), lm.get("lon"))
        try:
            lid = int(lm.get("id"))
        except (TypeError, ValueError):
            lid = next_id
        if lid < 101 or lid in used_ids:
            while next_id in used_ids:
                next_id += 1
            lid = next_id
        used_ids.add(lid)
        next_id = max(next_id, lid + 1)
        lms_out.append({
            "id": lid,
            "name": name,
            "lat": la,
            "lon": lo,
            "safe": bool(lm.get("safe")),
        })

    overs_out = {}
    valid_builtin = {str(i) for i in range(1, 19)}
    for k, ov in overs_in.items():
        ks = str(k)
        if ks not in valid_builtin or not isinstance(ov, dict):
            continue
        item = {}
        if "lat" in ov and "lon" in ov and ov["lat"] is not None and ov["lon"] is not None:
            la, lo = _check_coord(ov["lat"], ov["lon"])
            item["lat"], item["lon"] = la, lo
        if "safe" in ov and ov["safe"] is not None:
            item["safe"] = bool(ov["safe"])
        if "name" in ov and ov["name"] is not None:
            nm = str(ov["name"]).strip()[:100]
            if not nm:
                raise ValueError("Nama lokasi tidak boleh kosong.")
            item["name"] = nm
        if item:
            overs_out[ks] = item

    return {
        "version": int(raw.get("version") or 0),
        "updatedAt": raw.get("updatedAt"),
        "customWays": ways_out,
        "customLandmarks": lms_out,
        "landmarkOverrides": overs_out,
    }


# ---------- Read / Write ----------
def get_version():
    if storage_mode() == "redis":
        try:
            val = _redis_cmd("GET", VERSION_KEY)
            return str(int(val or 0))
        except Exception:
            return "0"
    if not os.path.exists(LOCAL_PATH):
        return "0"
    st = os.stat(LOCAL_PATH)
    return f"{st.st_mtime_ns}:{st.st_size}"


def load_overlay():
    if storage_mode() == "redis":
        raw_str = _redis_cmd("GET", OVERLAY_KEY)
        if not raw_str:
            return empty_overlay()
        return validate_overlay(json.loads(raw_str))

    if not os.path.exists(LOCAL_PATH):
        return empty_overlay()
    with open(LOCAL_PATH, encoding="utf-8") as f:
        return validate_overlay(json.load(f))


def save_overlay(raw_overlay):
    clean = validate_overlay(raw_overlay)
    mode = storage_mode()
    if mode == "local" and os.environ.get("VERCEL"):
        raise RuntimeError(
            "Penyimpanan global belum dikonfigurasi. Hubungkan Upstash Redis di Vercel Storage "
            "(UPSTASH_REDIS_REST_URL & UPSTASH_REDIS_REST_TOKEN)."
        )

    cur = load_overlay()
    version = int(cur.get("version") or 0) + 1
    clean["version"] = version
    clean["updatedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload_str = json.dumps(clean, separators=(",", ":"))

    if mode == "redis":
        _redis_pipeline([
            ["SET", OVERLAY_KEY, payload_str],
            ["SET", VERSION_KEY, str(version)],
        ])
    else:
        os.makedirs(os.path.dirname(LOCAL_PATH), exist_ok=True)
        tmp = LOCAL_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=2)
        os.replace(tmp, LOCAL_PATH)
    return clean


# ---------- Admin Auth (HMAC-SHA256) ----------
def auth_status():
    env_pw = os.environ.get("ADMIN_PASSWORD")
    is_vercel = bool(os.environ.get("VERCEL"))
    if env_pw:
        return {"authConfigured": True, "defaultLocalPassword": False}
    if is_vercel:
        return {"authConfigured": False, "defaultLocalPassword": False}
    return {"authConfigured": True, "defaultLocalPassword": True}


def _password():
    env_pw = os.environ.get("ADMIN_PASSWORD")
    if env_pw:
        return env_pw
    if os.environ.get("VERCEL"):
        return None
    return "admin123"


def _secret():
    s = os.environ.get("ADMIN_SECRET")
    if s:
        return s
    pw = _password() or ""
    return hashlib.sha256(f"dijkstra-its-admin:{pw}".encode("utf-8")).hexdigest()


def verify_password(candidate):
    pw = _password()
    if not pw:
        return False
    return hmac.compare_digest(str(candidate or ""), pw)


def issue_token(ttl=43200):
    exp = int(time.time()) + ttl
    sig = hmac.new(_secret().encode("utf-8"), str(exp).encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_token(token):
    if not token or "." not in token or not _password():
        return False
    exp_s, sig = token.split(".", 1)
    try:
        if int(exp_s) <= int(time.time()):
            return False
    except ValueError:
        return False
    expected = hmac.new(_secret().encode("utf-8"), exp_s.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def extract_token(headers):
    if not headers:
        return None
    auth = headers.get("Authorization") or ""
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    cookie_hdr = headers.get("Cookie") or ""
    for part in cookie_hdr.split(";"):
        part = part.strip()
        if part.startswith("dijkstra_admin="):
            return part.split("=", 1)[1].strip()
    return None


def is_authenticated(headers):
    return verify_token(extract_token(headers))


def cookie_header(token, max_age=43200, secure=False):
    val = f"dijkstra_admin={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}"
    if secure:
        val += "; Secure"
    return val
