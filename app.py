"""Convierte videos cortos en stickers animados para WhatsApp."""
import io
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

import streamlit as st
from PIL import Image
from streamlit_cropper import st_cropper

LADO = 512                      # tamaño exigido por WhatsApp
PESO_MAX = 500_000              # bytes por sticker animado
DURACION_MAX = 10.0             # segundos
DURACION_SONIDO = 5.0           # límite para stickers con sonido
TIPOS_VIDEO = ["mp4", "mov", "webm", "mkv", "avi", "m4v", "3gp"]
MIN_PACK, MAX_PACK = 3, 30
VISTA_ANCHO, VISTA_ALTO = 320, 440   # tamaño del editor (cabe en un celular)
# (fps, calidad): de mejor a más comprimido
INTENTOS = [(15, 70), (15, 50), (12, 45), (12, 30), (10, 25), (8, 20), (8, 8), (6, 3)]
# corrige videos con píxeles no cuadrados
PIXEL_CUADRADO = "scale=w='trunc(iw*if(gt(sar,0),sar,1)/2)*2':h=ih,setsar=1"


def ejecutar(cmd):
    return subprocess.run(cmd, capture_output=True, check=True, timeout=180).stdout


def duracion_video(ruta):
    salida = ejecutar(["ffprobe", "-v", "error", "-show_entries",
                       "format=duration", "-of", "json", ruta])
    try:
        return float(json.loads(salida)["format"]["duration"])
    except (KeyError, ValueError):
        return DURACION_MAX


def extraer_cuadro(ruta, segundo):
    """Devuelve un cuadro del video (FFmpeg ya aplica la rotación del celular)."""
    for t in (segundo, max(segundo - 0.5, 0), 0):
        png = ejecutar(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", ruta,
                        "-frames:v", "1", "-vf", PIXEL_CUADRADO,
                        "-f", "image2pipe", "-c:v", "png", "-"])
        if png:
            return Image.open(io.BytesIO(png)).convert("RGB")
    raise ValueError("No se pudo leer el video.")


def crear_sticker(ruta, inicio, duracion, recorte=None, progreso=None):
    """recorte = (x, y, lado) en píxeles del video; None = video completo."""
    if recorte:
        x, y, lado = recorte
        encuadre = (f"crop={lado}:{lado}:{x}:{y},"
                    f"scale={LADO}:{LADO}:flags=lanczos,format=rgba")
    else:
        encuadre = (f"scale={LADO}:{LADO}:force_original_aspect_ratio=decrease:flags=lanczos,"
                    f"format=rgba,pad={LADO}:{LADO}:(ow-iw)/2:(oh-ih)/2:color=black@0")

    with tempfile.TemporaryDirectory() as carpeta:
        salida = Path(carpeta, "sticker.webp")
        for i, (fps, calidad) in enumerate(INTENTOS):
            if progreso:
                progreso.progress(i / len(INTENTOS), f"Optimizando: {fps} fps, calidad {calidad}")
            ejecutar(["ffmpeg", "-v", "error", "-y",
                      "-ss", f"{inicio:.2f}", "-t", f"{duracion:.2f}", "-i", ruta,
                      "-vf", f"{PIXEL_CUADRADO},fps={fps},{encuadre}",
                      "-c:v", "libwebp_anim", "-quality", str(calidad),
                      "-compression_level", "4", "-loop", "0", "-an", str(salida)])
            datos = salida.read_bytes()
            if len(datos) <= PESO_MAX:
                if getattr(Image.open(io.BytesIO(datos)), "n_frames", 1) < 2:
                    raise ValueError("El fragmento no tiene movimiento. Elige otra parte.")
                return datos, fps, calidad
    raise ValueError("No baja de 500 KB. Usa una duración más corta.")


def tiene_audio(ruta):
    return bool(ejecutar(["ffprobe", "-v", "error", "-select_streams", "a",
                          "-show_entries", "stream=index", "-of", "csv=p=0", ruta]).strip())


def extraer_audio(ruta, inicio, duracion):
    """Segmento de audio en WAV, para escucharlo antes de usarlo."""
    with tempfile.TemporaryDirectory() as carpeta:
        salida = Path(carpeta, "audio.wav")
        ejecutar(["ffmpeg", "-v", "error", "-y", "-ss", f"{inicio:.2f}", "-i", ruta,
                  "-t", f"{duracion:.2f}", "-map", "0:a:0", "-ac", "2",
                  "-c:a", "pcm_s16le", str(salida)])
        return salida.read_bytes()


def crear_video_sonido(ruta, inicio, duracion, recorte, ruta_audio, inicio_audio):
    """MP4 cuadrado: imagen del primer video y sonido del segundo."""
    if recorte:
        x, y, lado = recorte
        encuadre = f"crop={lado}:{lado}:{x}:{y},scale={LADO}:{LADO}:flags=lanczos"
    else:  # el MP4 no admite transparencia: bordes negros
        encuadre = (f"scale={LADO}:{LADO}:force_original_aspect_ratio=decrease:flags=lanczos,"
                    f"pad={LADO}:{LADO}:(ow-iw)/2:(oh-ih)/2:color=black")
    with tempfile.TemporaryDirectory() as carpeta:
        salida = Path(carpeta, "sticker.mp4")
        ejecutar(["ffmpeg", "-v", "error", "-y",
                  "-ss", f"{inicio:.2f}", "-t", f"{duracion:.2f}", "-i", ruta,
                  "-ss", f"{inicio_audio:.2f}", "-t", f"{duracion:.2f}", "-i", ruta_audio,
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-vf", f"{PIXEL_CUADRADO},fps=24,{encuadre},format=yuv420p",
                  "-af", "apad",  # completa con silencio si el audio es más corto
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                  "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "44100",
                  "-t", f"{duracion:.2f}", "-movflags", "+faststart", str(salida)])
        return salida.read_bytes()


def guardar_subida(archivo, clave):
    """Guarda el archivo subido en una carpeta temporal y devuelve su ruta."""
    if st.session_state.get(f"{clave}_id") != archivo.file_id:
        carpeta = tempfile.TemporaryDirectory()
        ruta = Path(carpeta.name, "video" + Path(archivo.name).suffix.lower())
        ruta.write_bytes(archivo.getvalue())
        st.session_state.update({f"{clave}_id": archivo.file_id,
                                 f"{clave}_carpeta": carpeta, f"{clave}_ruta": str(ruta)})
    return st.session_state[f"{clave}_ruta"]


def seccion_audio(video_id, duracion):
    """Segundo video: solo se usa su audio. Devuelve (ruta, inicio, id) o None."""
    archivo = st.file_uploader("Sube el video del que quieres el audio",
                               type=TIPOS_VIDEO, key=f"subir_audio_{video_id}")
    if not archivo:
        return None
    ruta = guardar_subida(archivo, "audio")
    if not tiene_audio(ruta):
        st.warning("Ese video no tiene audio. Sube otro.")
        return None
    total = duracion_video(ruta)
    inicio = 0.0
    if total > 0.5:
        inicio = st.slider("El audio empieza en (segundos)", 0.0, round(total - 0.5, 1),
                           0.0, 0.1, key=f"ini_audio_{archivo.file_id}")
    fin = min(inicio + duracion, total)
    st.caption(f"Segmento: {inicio:.1f} s a {fin:.1f} s de {total:.1f} s. "
               "Dura lo mismo que el sticker.")
    if total - inicio < duracion - 0.05:
        st.info("Queda poco audio: el final del sticker tendrá silencio.")
    st.write("🔊 Escucha el segmento:")
    st.audio(extraer_audio(ruta, inicio, duracion), format="audio/wav")
    return ruta, inicio, archivo.file_id


def agregar_al_paquete(datos):
    st.session_state.stickers.append(datos)
    st.session_state.previa = None


def crear_paquete(stickers, titulo, autor):
    """Archivo .wastickers: un ZIP con stickers, ícono, título y autor."""
    primero = Image.open(io.BytesIO(stickers[0])).convert("RGBA")
    icono = io.BytesIO()
    primero.resize((96, 96), Image.Resampling.LANCZOS).save(icono, "PNG", optimize=True)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for n, datos in enumerate(stickers, 1):
            z.writestr(f"{n:02d}.webp", datos)
        z.writestr("cover.png", icono.getvalue())
        z.writestr("title.txt", titulo)
        z.writestr("author.txt", autor)
    return buffer.getvalue()


def editor_recorte(cuadro, video_id, segundo):
    """Cuadrado que se arrastra sobre el video. Devuelve (x, y, lado) reales."""
    escala = min(VISTA_ANCHO / cuadro.width, VISTA_ALTO / cuadro.height)
    vista = cuadro.resize((round(cuadro.width * escala), round(cuadro.height * escala)))

    # Cuadrado inicial: el más grande posible, centrado
    if st.session_state.get("recorte_video") != video_id:
        lado = min(vista.size) - 4
        x, y = (vista.width - lado) // 2, (vista.height - lado) // 2
        st.session_state.update(recorte_video=video_id, caja=(x, y, lado),
                                ancla=(x, y, lado), momento=segundo)
    # Al cambiar de momento, conservar el cuadrado donde estaba
    if st.session_state.momento != segundo:
        st.session_state.ancla = st.session_state.caja
        st.session_state.momento = segundo

    ax, ay, al = st.session_state.ancla
    caja = st_cropper(vista, realtime_update=True, box_color="#25D366",
                      aspect_ratio=(1, 1), return_type="box",
                      should_resize_image=False,
                      default_coords=(ax, ax + al, ay, ay + al),
                      key=f"cropper_{video_id}")
    lado_vista = max(20, min(caja["width"], caja["height"], *vista.size))
    xv = min(max(caja["left"], 0), vista.width - lado_vista)
    yv = min(max(caja["top"], 0), vista.height - lado_vista)
    st.session_state.caja = (int(xv), int(yv), int(lado_vista))

    # Si el cuadrado se salió del video, devolverlo al borde
    fuera = abs(xv - caja["left"]) > 3 or abs(yv - caja["top"]) > 3
    if fuera and st.session_state.ancla != st.session_state.caja:
        st.session_state.ancla = st.session_state.caja
        st.rerun()

    lado = min(round(lado_vista / escala), *cuadro.size)
    x = min(round(xv / escala), cuadro.width - lado)
    y = min(round(yv / escala), cuadro.height - lado)
    return x, y, lado


# ---------------- Interfaz ----------------
st.set_page_config(page_title="Video a sticker", page_icon="🎬")
st.title("🎬 Video a sticker de WhatsApp")
st.session_state.setdefault("stickers", [])

archivo = st.file_uploader("1. Sube un video vertical u horizontal",
                           type=TIPOS_VIDEO + ["gif"])

if archivo:
    ruta = guardar_subida(archivo, "video")
    video_id = archivo.file_id
    con_sonido = st.session_state.get(f"sonido_{video_id}", False)

    try:
        total = duracion_video(ruta)
        st.subheader("2. Elige el fragmento")
        inicio = 0.0
        if total > 1:
            inicio = st.slider("Empieza en (segundos)", 0.0, round(total - 0.5, 1), 0.0, 0.1,
                               key=f"ini_{video_id}")
        limite = DURACION_SONIDO if con_sonido else DURACION_MAX
        maximo = round(min(limite, total - inicio), 1)
        duracion = maximo
        if maximo > 0.5:
            anterior = st.session_state.get(f"elegida_{video_id}", 4.0)
            duracion = st.slider("Duración (segundos)", 0.5, maximo,
                                 float(min(anterior, maximo)), 0.1,
                                 key=f"dur_{video_id}_{maximo}")
            st.session_state[f"elegida_{video_id}"] = duracion

        st.subheader("3. Ajusta el encuadre")
        modo = st.radio("Formato", ["Recortar cuadrado", "Video completo con bordes"],
                        horizontal=True)
        segundo = inicio
        if duracion > 0.2:
            avance = st.slider("Revisar otro momento del fragmento", 0.0, float(duracion),
                               0.0, 0.1, key=f"ver_{video_id}")
            segundo = round(inicio + avance, 2)
        cuadro = extraer_cuadro(ruta, min(segundo, max(total - 0.1, 0)))

        recorte = None
        if modo == "Recortar cuadrado":
            st.caption("Toca el cuadro verde y arrástralo. Mueve una esquina para cambiar su tamaño.")
            recorte = editor_recorte(cuadro, video_id, segundo)
            x, y, lado = recorte
            st.write("Así se verá:")
            st.image(cuadro.crop((x, y, x + lado, y + lado)).resize((200, 200)))
        else:
            st.image(cuadro, width=VISTA_ANCHO)

        st.subheader("4. Sonido (opcional)")
        st.toggle("Agregar el audio de otro video", key=f"sonido_{video_id}")
        audio = None
        if con_sonido:
            st.caption(f"Con sonido, el sticker dura máximo {DURACION_SONIDO:.0f} segundos.")
            audio = seccion_audio(video_id, duracion)

        st.subheader("5. Vista previa")
        # Si cambia cualquier ajuste, la vista previa anterior deja de valer
        firma = (video_id, inicio, duracion, recorte, con_sonido,
                 audio[1:] if audio else None)
        if st.button("👁️ Generar vista previa", type="primary",
                     disabled=con_sonido and not audio):
            if con_sonido:
                with st.spinner("Uniendo imagen y sonido..."):
                    datos = crear_video_sonido(ruta, inicio, duracion, recorte,
                                               audio[0], audio[1])
                detalle = f"{len(datos) / 1000:.0f} KB"
            else:
                barra = st.progress(0.0, "Procesando...")
                datos, fps, calidad = crear_sticker(ruta, inicio, duracion, recorte, barra)
                barra.empty()
                detalle = f"{len(datos) / 1000:.0f} KB, {fps} fps"
            st.session_state.previa = dict(firma=firma, datos=datos, detalle=detalle)

        previa = st.session_state.get("previa")
        if previa and previa["firma"] == firma:
            st.caption(previa["detalle"])
            if con_sonido:
                st.video(previa["datos"], format="video/mp4", loop=True, width=300)
                st.download_button("⬇️ Descargar MP4 con sonido", previa["datos"],
                                   "sticker_con_sonido.mp4", "video/mp4", on_click="ignore")
                st.info("En WhatsApp: stickers → **Crear sticker** → elige este MP4 y "
                        "conserva su audio. Los stickers con sonido están en versiones "
                        "beta y quizá aún no te aparezcan.")
            else:
                st.image(previa["datos"], width=256)
                st.button("➕ Agregar al paquete", on_click=agregar_al_paquete,
                          args=(previa["datos"],),
                          disabled=len(st.session_state.stickers) >= MAX_PACK)
        elif previa:
            st.caption("Cambiaste los ajustes. Genera la vista previa otra vez.")
    except (subprocess.SubprocessError, ValueError, OSError) as error:
        st.error(str(error) if isinstance(error, ValueError)
                 else "FFmpeg no pudo procesar este video.")

stickers = st.session_state.stickers
if stickers:
    st.divider()
    st.subheader(f"Tu paquete sin sonido ({len(stickers)}/{MAX_PACK})")
    columnas = st.columns(3)
    for i, datos in enumerate(stickers):
        with columnas[i % 3]:
            st.image(datos, width=100)
            st.download_button("⬇️ WebP", datos, f"sticker_{i + 1:02d}.webp", "image/webp",
                               key=f"bajar_{i}", on_click="ignore")
            st.button("🗑️ Quitar", key=f"quitar_{i}", on_click=stickers.pop, args=(i,))

    titulo = st.text_input("Nombre del paquete", "Mis stickers", max_chars=128).strip()
    autor = st.text_input("Autor", "Yo", max_chars=128).strip()
    if len(stickers) < MIN_PACK:
        st.info(f"Agrega {MIN_PACK - len(stickers)} sticker(s) más para descargar el paquete.")
    elif titulo and autor:
        st.download_button("📦 Descargar paquete .wastickers",
                           crear_paquete(stickers, titulo, autor),
                           "mis_stickers.wastickers", "application/octet-stream",
                           type="primary", on_click="ignore")
    else:
        st.warning("Escribe el nombre del paquete y el autor.")
