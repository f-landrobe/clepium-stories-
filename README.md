# Clepium – stories automáticas

Publica todos los días a las 12:00 (Buenos Aires) una tanda de stories en la página de Facebook y en Instagram de Clepium.

## Cómo funciona

- Las stories van en `stories/` con el formato `storyNN-M.png` o `storyNN-M.mp4` (NN = tanda, M = orden). Sirven imágenes (.png, .jpg) y videos (.mp4, .mov).
- Videos: Instagram acepta de 3 a 60 s y Facebook hasta 90 s; si un video no entra, se saltea y la corrida queda en rojo. Se suben directo a Meta.
- Desde el 2/12/2026 se publican solo los videos animados: uno por día, en loop. Tandas 4 a 11: primera tanda (27/11). Tandas 12 a 16: tanda con personajes de diciembre (02 clínica, 04 datos para cotizar, 06 después de la ficha, 07 reintegro del pediatra, 08 cada cuánto cambiar), sumadas el 15/12.
- Las imágenes de antes quedaron guardadas en `archivo/` (no se publican). Para volver a usarlas, se mueven de nuevo a `stories/`.
- Cada día publica la tanda siguiente; después de la última vuelve a la primera.
- Para sumar tandas, subí `story13-1.png`, `story13-2.png`, etc. a `stories/` y entran solas al loop.
- `convert.py` pasa los PNG a JPG (Instagram solo acepta JPEG) y se corre solo en cada ejecución.
- `state.json` guarda qué tanda salió por última vez. Si querés reiniciar el ciclo, borralo.

## Puesta en marcha (una sola vez)

1. Creá un repo **público** en GitHub (por ejemplo `clepium-stories`) y subí todo este contenido.
2. Subí los PNG a la carpeta `stories/` (desde la web: entrás a `stories/` → *Add file* → *Upload files*).
3. En el repo: *Settings* → *Secrets and variables* → *Actions* → *New repository secret*:
   - Nombre: `META_TOKEN`
   - Valor: el token del usuario del sistema (con `pages_manage_posts`, `instagram_basic` e `instagram_content_publish`).

## Probar o publicar a mano

*Actions* → *Publicar stories* → *Run workflow*:

- `dry_run = 1`: simula, no publica nada.
- `tanda`: fuerza una tanda puntual (dejalo vacío para la que toca).
- `targets`: `fb,ig`, `fb` o `ig`.

## Notas

- GitHub puede demorar el disparo programado entre unos minutos y media hora en horas pico.
- Si una imagen falla, sigue con el resto y la ejecución queda marcada en rojo con el detalle del error.

## Feed (publicaciones a mano)

- Los videos de feed van en `feed/<nombre>.mp4` con su texto en `feed/<nombre>.txt`.
- Se publican desde Actions → «Publicar en el feed» → Run workflow, con el nombre sin extensión. En Instagram sale como Reel compartido al feed; en Facebook, como video de la página.
- `feed/publicados.json` registra qué salió y dónde; no se publica dos veces lo mismo salvo con `forzar = 1`.
