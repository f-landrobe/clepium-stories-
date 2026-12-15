"""Publica un video en el feed de Facebook y de Instagram de Clepium (en IG sale como Reel que también aparece en el feed).

- El video va en feed/<nombre>.mp4 y el texto de la publicación en feed/<nombre>.txt.
- Se corre a mano desde GitHub Actions («Publicar en el feed»), indicando el nombre.
- feed/publicados.json guarda qué se publicó y dónde, para no publicar dos veces lo mismo (salvo con FORZAR=1).
"""
import datetime
import json
import os
import sys
import time

import requests

import publish as p   # mismas credenciales, subida y esperas que las stories

NOMBRE = os.environ.get("NOMBRE", "").strip()
FORZAR = os.environ.get("FORZAR", "0") == "1"
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
FEED = p.ROOT / "feed"
REGISTRO = FEED / "publicados.json"


def publicar_ig(video, texto):
    try:
        c = p.api("POST", f"{p.IG_ID}/media", media_type="REELS", upload_type="resumable",
                  share_to_feed="true", caption=texto)
        p.upload_binary(c["uri"], video, p.TOKEN)
        cid = c["id"]
    except Exception as e:
        print(f"    (subida directa a IG falló: {e}; pruebo con la URL pública)")
        cid = p.api("POST", f"{p.IG_ID}/media", media_type="REELS", share_to_feed="true",
                    caption=texto, video_url=p.public_url(video))["id"]
    p.wait_container(cid, minutes=10)
    return p.api("POST", f"{p.IG_ID}/media_publish", creation_id=cid)


def publicar_fb(video, texto):
    tok = p.page_token()
    r = requests.post(f"https://graph-video.facebook.com/{p.GRAPH_VERSION}/{p.PAGE_ID}/videos",
                      data={"access_token": tok, "file_url": p.public_url(video), "description": texto},
                      timeout=600)
    body = r.json()
    if "error" in body:
        raise RuntimeError(f"FB videos: {body['error'].get('message')}")
    return body


def main():
    if not NOMBRE:
        sys.exit("Falta el nombre del video (por ejemplo 01-como-funciona-clepium).")
    video, texto_f = FEED / f"{NOMBRE}.mp4", FEED / f"{NOMBRE}.txt"
    if not video.exists() or not texto_f.exists():
        sys.exit(f"Faltan {video.name} o {texto_f.name} en feed/.")
    texto = texto_f.read_text(encoding="utf-8").strip()
    registro = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}
    hecho = registro.get(NOMBRE, {})
    print(f"{video.name} ({p.duration(video) or '?'} s) → {', '.join(p.TARGETS)}{' [SIMULACIÓN]' if DRY_RUN else ''}")
    print("Texto:\n" + texto + "\n")

    errores = []
    for target in p.TARGETS:
        if target in hecho and not FORZAR:
            print(f"  [{target}] ya publicado el {hecho[target]['fecha']} ({hecho[target]['id']}); se saltea")
            continue
        if DRY_RUN:
            print(f"  [{target}] se publicaría")
            continue
        try:
            res = publicar_fb(video, texto) if target == "fb" else publicar_ig(video, texto)
            print(f"  [{target}] OK {res}")
            hecho[target] = {"fecha": datetime.datetime.now(p.TZ_BA).isoformat(timespec="minutes"),
                             "id": res.get("id")}
        except Exception as e:
            print(f"  [{target}] ERROR {e}")
            errores.append(f"{target}: {e}")
        time.sleep(3)

    if not DRY_RUN and hecho:
        registro[NOMBRE] = hecho
        REGISTRO.write_text(json.dumps(registro, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if errores:
        sys.exit("Hubo errores:\n" + "\n".join(errores))


if __name__ == "__main__":
    main()
