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
                           type=["mp4", "mov", "webm", "mkv", "avi", "m4v", "3gp", "gif"])

if archivo:
    if st.session_state.get("video_id") != archivo.file_id:
        carpeta = tempfile.TemporaryDirectory()
        ruta = Path(carpeta.name, "video" + Path(archivo.name).suffix.lower())
        ruta.write_bytes(archivo.getvalue())
        st.session_state.update(video_id=archivo.file_id, carpeta=carpeta, ruta=str(ruta))
    ruta, video_id = st.session_state.ruta, st.session_state.video_id

    try:
        total = duracion_video(ruta)
        st.subheader("2. Elige el fragmento")
        inicio = 0.0
        if total > 1:
            inicio = st.slider("Empieza en (segundos)", 0.0, round(total - 0.5, 1), 0.0, 0.1,
                               key=f"ini_{video_id}")
        maximo = round(min(DURACION_MAX, total - inicio), 1)
        duracion = maximo
        if maximo > 0.5:
            duracion = st.slider("Duración (segundos)", 0.5, maximo, min(4.0, maximo), 0.1,
                                 key=f"dur_{video_id}")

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

        lleno = len(st.session_state.stickers) >= MAX_PACK
        if st.button("✨ Crear sticker", type="primary", disabled=lleno):
            barra = st.progress(0.0, "Procesando...")
            datos, fps, calidad = crear_sticker(ruta, inicio, duracion, recorte, barra)
            barra.empty()
            st.session_state.stickers.append(datos)
            st.success(f"Sticker agregado: {len(datos) / 1000:.0f} KB, {fps} fps.")
    except (subprocess.SubprocessError, ValueError, OSError) as error:
        st.error(str(error) if isinstance(error, ValueError)
                 else "FFmpeg no pudo procesar este video.")

stickers = st.session_state.stickers
if stickers:
    st.divider()
    st.subheader(f"4. Tu paquete ({len(stickers)}/{MAX_PACK})")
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
