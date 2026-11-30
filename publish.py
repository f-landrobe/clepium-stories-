"""Publica la tanda de stories del día en la página de Facebook y en Instagram de Clepium.

- Las stories salen de stories/storyNN-M.<ext> (NN = tanda, M = orden dentro de la tanda).
  Sirven videos (.mp4, .mov) e imágenes (.jpg; los .png se convierten solos con convert.py a jpg/).
- Recorre las tandas en loop: después de la última vuelve a la primera.
- state.json guarda la última tanda publicada y la fecha, para no repetir en el mismo día.
- Los videos se suben directo desde el repo a Meta (subida por partes); si IG rechaza la subida directa, usa la URL pública del repo.
"""
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import time

import requests

GRAPH_VERSION = "v23.0"
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
TOKEN = os.environ.get("META_TOKEN", "")
PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
IG_ID = os.environ.get("IG_USER_ID", "").strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "")      # lo completa GitHub Actions
BRANCH = os.environ.get("BRANCH", "main")
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
FORCE_TANDA = os.environ.get("FORCE_TANDA", "").strip()
TARGETS = [t.strip() for t in os.environ.get("TARGETS", "fb,ig").split(",") if t.strip()]

ROOT = pathlib.Path(__file__).parent
STORIES_DIR = ROOT / "stories"
JPG_DIR = ROOT / "jpg"
STATE_FILE = ROOT / "state.json"
PATTERN = re.compile(r"story(\d+)-(\d+)\.(mp4|mov|jpe?g)$", re.IGNORECASE)
VIDEO_EXT = {".mp4", ".mov"}
TZ_BA = datetime.timezone(datetime.timedelta(hours=-3))

# Límites de stories por API (Meta puede cambiarlos).
IG_MAX_SECONDS = 60
FB_MAX_SECONDS = 90
MIN_SECONDS = 3


def is_video(f):
    return f.suffix.lower() in VIDEO_EXT


def load_tandas():
    """Videos y JPG de stories/, más los JPG convertidos desde PNG en jpg/."""
    tandas = {}
    seen = set()
    for folder in (STORIES_DIR, JPG_DIR):
        if not folder.exists():
            continue
        for f in folder.iterdir():
            m = PATTERN.match(f.name)
            if not m:
                continue
            key = (int(m[1]), int(m[2]))
            if key in seen:          # si hay dos archivos con el mismo número, gana el de stories/
                continue
            seen.add(key)
            tandas.setdefault(key[0], []).append((key[1], f))
    return {k: [f for _, f in sorted(v)] for k, v in sorted(tandas.items())}


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"last_tanda": None, "last_date": None, "history": []}


def next_tanda(keys, last):
    if last is None:
        return keys[0]
    later = [k for k in keys if k > last]
    return later[0] if later else keys[0]


def duration(f):
    """Duración del video en segundos (None si no hay ffprobe)."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
            capture_output=True, text=True, check=True).stdout.strip()
        return float(out)
    except Exception:
        return None


def api(method, path, token=None, **params):
    params["access_token"] = token or TOKEN
    r = requests.request(method, f"{GRAPH}/{path}", data=params if method == "POST" else None,
                         params=params if method == "GET" else None, timeout=120)
    body = r.json()
    if "error" in body:
        raise RuntimeError(f"{path}: {body['error'].get('message')}")
    return body


def upload_binary(url, f, token):
    """Sube el archivo entero a un endpoint rupload de Meta."""
    data = f.read_bytes()
    r = requests.post(url, data=data, timeout=600, headers={
        "Authorization": f"OAuth {token}",
        "offset": "0",
        "file_size": str(len(data)),
    })
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text}
    if r.status_code >= 400 or "error" in body or "debug_info" in body:
        raise RuntimeError(f"subida de {f.name} falló ({r.status_code}): {body}")
    return body


def public_url(f):
    rel = f.relative_to(ROOT).as_posix()
    return f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{rel}"


_page_token = None


def page_token():
    """Token de la página: lo pide con el del usuario del sistema; si no puede, usa el mismo."""
    global _page_token
    if _page_token is None:
        try:
            _page_token = api("GET", PAGE_ID, fields="access_token").get("access_token") or TOKEN
        except Exception:
            _page_token = TOKEN
    return _page_token


# ---------- Facebook ----------

def publish_fb(f):
    tok = page_token()
    if not is_video(f):
        photo = api("POST", f"{PAGE_ID}/photos", tok, url=public_url(f), published="false")
        return api("POST", f"{PAGE_ID}/photo_stories", tok, photo_id=photo["id"])

    start = api("POST", f"{PAGE_ID}/video_stories", tok, upload_phase="start")
    video_id = start["video_id"]
    upload_url = start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{GRAPH_VERSION}/{video_id}"
    upload_binary(upload_url, f, tok)
    # Meta procesa el video; el "finish" puede fallar si todavía no terminó, así que reintenta.
    last_err = None
    for _ in range(12):  # hasta ~2 minutos
        try:
            return api("POST", f"{PAGE_ID}/video_stories", tok, upload_phase="finish", video_id=video_id)
        except RuntimeError as e:
            last_err = e
            time.sleep(10)
    raise RuntimeError(f"FB no terminó de procesar {f.name}: {last_err}")


# ---------- Instagram ----------

def wait_container(cid, minutes=5):
    for _ in range(minutes * 12):
        status = api("GET", cid, fields="status_code,status").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            detail = api("GET", cid, fields="status").get("status")
            raise RuntimeError(f"contenedor IG {cid} en estado {status}: {detail}")
        time.sleep(5)
    raise RuntimeError(f"contenedor IG {cid} no terminó de procesar")


def ig_video_container(f):
    """Primero intenta subir el archivo directo; si falla, usa la URL pública del repo."""
    try:
        c = api("POST", f"{IG_ID}/media", media_type="STORIES", upload_type="resumable")
        upload_binary(c["uri"], f, TOKEN)
        return c["id"]
    except Exception as e:
        print(f"    (subida directa a IG falló: {e}; pruebo con la URL pública)")
        return api("POST", f"{IG_ID}/media", media_type="STORIES", video_url=public_url(f))["id"]


def publish_ig(f):
    if is_video(f):
        cid = ig_video_container(f)
    else:
        cid = api("POST", f"{IG_ID}/media", image_url=public_url(f), media_type="STORIES")["id"]
    wait_container(cid)
    return api("POST", f"{IG_ID}/media_publish", creation_id=cid)


# ---------- principal ----------

def check_video(f, target):
    """Devuelve un motivo para saltear el video, o None si está bien."""
    d = duration(f)
    if d is None:
        return None
    limit = IG_MAX_SECONDS if target == "ig" else FB_MAX_SECONDS
    if d > limit:
        return f"dura {d:.1f} s y el máximo para {target} es {limit} s"
    if d < MIN_SECONDS:
        return f"dura {d:.1f} s y el mínimo es {MIN_SECONDS} s"
    return None


def main():
    if not DRY_RUN:
        missing = [n for n, v in (("META_TOKEN", TOKEN),
                                  ("FB_PAGE_ID", PAGE_ID if "fb" in TARGETS else "x"),
                                  ("IG_USER_ID", IG_ID if "ig" in TARGETS else "x")) if not v]
        if missing:
            sys.exit(f"Faltan datos: {', '.join(missing)}. Ver README (secreto y variables del repo).")

    tandas = load_tandas()
    if not tandas:
        sys.exit("No hay stories en stories/ (nombres storyNN-M.mp4 / .jpg / .png).")

    state = load_state()
    today = datetime.datetime.now(TZ_BA).date().isoformat()

    if FORCE_TANDA:
        tanda = int(FORCE_TANDA)
        if tanda not in tandas:
            sys.exit(f"La tanda {tanda} no existe. Disponibles: {list(tandas)}")
    else:
        if state.get("last_date") == today:
            print(f"Ya se publicó la tanda {state['last_tanda']} hoy ({today}). Nada que hacer.")
            return
        tanda = next_tanda(list(tandas), state.get("last_tanda"))

    files = tandas[tanda]
    print(f"Tanda {tanda} ({len(files)} archivos) → {', '.join(TARGETS)}{' [SIMULACIÓN]' if DRY_RUN else ''}")

    ok, errors = 0, []
    for f in files:
        for target in TARGETS:
            if is_video(f):
                why = check_video(f, target)
                if why:
                    print(f"  [{target}] {f.name} SALTEADO: {why}")
                    errors.append(f"{target} {f.name}: {why}")
                    continue
            if DRY_RUN:
                tipo = "video" if is_video(f) else "imagen"
                print(f"  [{target}] {f.name} ({tipo}) → se publicaría")
                continue
            try:
                result = publish_fb(f) if target == "fb" else publish_ig(f)
                print(f"  [{target}] {f.name} OK {result}")
                ok += 1
            except Exception as e:  # sigue con el resto aunque falle una
                print(f"  [{target}] {f.name} ERROR {e}")
                errors.append(f"{target} {f.name}: {e}")
            time.sleep(3)

    if not DRY_RUN and ok:
        state["last_tanda"] = tanda
        state["last_date"] = today
        state.setdefault("history", []).append({"date": today, "tanda": tanda, "ok": ok, "errors": len(errors)})
        state["history"] = state["history"][-60:]
        STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n")

    if errors:
        sys.exit("Hubo errores:\n" + "\n".join(errors))


if __name__ == "__main__":
    main()
