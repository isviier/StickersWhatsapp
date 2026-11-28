"""Convierte videos cortos en stickers animados para WhatsApp."""
import io
import json
import subprocess
import tempfile
import wave
import zipfile
from pathlib import Path

import streamlit as st
from PIL import Image
from streamlit_cropper import st_cropper

LADO = 512                      # tamaño exigido por WhatsApp
PESO_MAX = 500_000              # bytes por sticker animado
DURACION = 10.0                 # todos los stickers duran 10 segundos
TIPOS_VIDEO = ["mp4", "mov", "webm", "mkv", "avi", "m4v", "3gp"]
MIN_PACK, MAX_PACK = 3, 30
VISTA_ANCHO, VISTA_ALTO = 320, 440   # tamaño del editor (cabe en un celular)
# (fps, calidad, resolución interna): de mejor a más comprimido
INTENTOS = [(15, 70, 512), (15, 50, 512), (12, 45, 512), (12, 30, 512), (10, 25, 512),
            (8, 20, 512), (8, 8, 512), (6, 3, 512), (8, 10, 320), (6, 5, 256),
            (5, 0, 192), (4, 0, 128), (3, 0, 96)]
# corrige videos con píxeles no cuadrados
PIXEL_CUADRADO = "scale=w='trunc(iw*if(gt(sar,0),sar,1)/2)*2':h=ih,setsar=1"


# Pantalla de carga con porcentaje real (se ejecuta en el navegador).
# Las etiquetas van como \x3C porque Streamlit descarta scripts con HTML literal.
CARGA_ESPACIAL = r'''
<span></span>
<script>
(() => {
  if (window.__cargaEspacial) return;
  window.__cargaEspacial = true;

  const css = document.createElement("style");
  css.textContent = `
  #ce{position:fixed;inset:0;z-index:1000000;display:none;flex-direction:column;align-items:center;
    justify-content:center;gap:18px;padding:24px;color:#fff;font-family:system-ui,sans-serif;
    background:radial-gradient(circle at 50% 42%,#241456 0%,#0a0724 48%,#02010a 100%);
    opacity:0;transition:opacity .35s;overflow:hidden}
  #ce.on{opacity:1}
  #ce canvas{position:absolute;inset:0;width:100%;height:100%}
  #ce>*:not(canvas){position:relative}
  #ce .orbe{width:min(68vw,40vh,300px);aspect-ratio:1;display:grid;place-items:center}
  #ce .orbe>*{grid-area:1/1}
  #ce svg{width:100%;height:100%;overflow:visible}
  #ce .halo{width:70%;height:70%;border-radius:50%;filter:blur(28px);opacity:.75;
    background:conic-gradient(#00f0ff,#7b5cff,#ff2bd6,#00f0ff);animation:ce-giro 3s linear infinite}
  #ce .arco{filter:drop-shadow(0 0 8px #00e5ff) drop-shadow(0 0 18px #b14bff)}
  #ce .anillo{transform-origin:120px 120px;animation:ce-giro 14s linear infinite}
  #ce .anillo2{transform-origin:120px 120px;animation:ce-giro 6s linear infinite reverse}
  #ce .num{font-size:clamp(46px,15vw,72px);font-weight:800;font-variant-numeric:tabular-nums;
    text-shadow:0 0 12px #00e5ff,0 0 36px #7b5cff}
  #ce .num small{font-size:.4em;opacity:.8;margin-left:2px}
  #ce .fase{font-size:15px;font-weight:700;letter-spacing:.22em;text-transform:uppercase;
    text-align:center;color:#9ff6ff;text-shadow:0 0 10px #00cfff}
  #ce .pista{width:min(84vw,420px);height:14px;border-radius:20px;background:#ffffff14;
    border:1px solid #ffffff33;box-shadow:0 0 24px #7b5cff55}
  #ce .barra{height:100%;width:0;border-radius:20px;position:relative;
    background:linear-gradient(90deg,#00f0ff,#7b5cff,#ff2bd6,#00f0ff);background-size:200% 100%;
    animation:ce-flujo 1.4s linear infinite;box-shadow:0 0 16px #00e5ff,0 0 32px #ff2bd6}
  #ce .barra::after{content:"";position:absolute;right:-9px;top:50%;width:20px;height:20px;
    margin-top:-10px;border-radius:50%;background:#fff;box-shadow:0 0 14px 5px #fff,0 0 40px 14px #00e5ff}
  #ce .info{font-size:13px;opacity:.75;text-align:center;max-width:84vw;overflow:hidden;
    text-overflow:ellipsis;white-space:nowrap}
  #ce button[hidden]{display:none}
  #ce button{background:none;border:1px solid #ffffff44;color:#fff;border-radius:20px;
    padding:6px 16px;font-size:12px;cursor:pointer;opacity:.7}
  #ce.listo .halo{animation:ce-estallido .8s ease-out forwards}
  #ce.listo .fase{color:#7dffb2;text-shadow:0 0 14px #00ff85}
  #ce.error .fase{color:#ff8a8a;text-shadow:0 0 14px #ff2b2b}
  @keyframes ce-giro{to{transform:rotate(360deg)}}
  @keyframes ce-flujo{to{background-position:-200% 0}}
  @keyframes ce-estallido{to{transform:scale(3.2);opacity:0}}
  @media (prefers-reduced-motion:reduce){#ce *,#ce *::after{animation:none!important}}`;
  document.head.appendChild(css);

  const ce = document.createElement("div");
  ce.id = "ce";
  ce.innerHTML = `\x3Ccanvas>\x3C/canvas>
   \x3Cdiv class="orbe" role="progressbar" aria-label="Carga del archivo" aria-valuemin="0" aria-valuemax="100">
    \x3Cdiv class="halo">\x3C/div>
    \x3Csvg viewBox="0 0 240 240">
     \x3Cdefs>\x3ClinearGradient id="ce-g" x1="0" y1="0" x2="1" y2="1">
       \x3Cstop offset="0" stop-color="#00f0ff"/>\x3Cstop offset=".55" stop-color="#7b5cff"/>
       \x3Cstop offset="1" stop-color="#ff2bd6"/>\x3C/linearGradient>\x3C/defs>
     \x3Ccircle cx="120" cy="120" r="92" fill="#05031acc" stroke="#ffffff1f" stroke-width="12"/>
     \x3Ccircle class="arco" cx="120" cy="120" r="92" fill="none" stroke="url(#ce-g)" stroke-width="12"
       stroke-linecap="round" transform="rotate(-90 120 120)" stroke-dasharray="578.05" stroke-dashoffset="578.05"/>
     \x3Cg class="anillo">\x3Ccircle cx="120" cy="120" r="110" fill="none" stroke="#7be9ff88" stroke-width="1.5" stroke-dasharray="2 9"/>
       \x3Ccircle cx="120" cy="10" r="5" fill="#fff"/>\x3C/g>
     \x3Cg class="anillo2">\x3Ccircle cx="120" cy="120" r="74" fill="none" stroke="#ff7be688" stroke-width="1.5" stroke-dasharray="40 22"/>
       \x3Ccircle cx="194" cy="120" r="3.5" fill="#ff9dee"/>\x3C/g>
    \x3C/svg>
    \x3Cdiv class="num">\x3Cspan>0\x3C/span>\x3Csmall>%\x3C/small>\x3C/div>
   \x3C/div>
   \x3Cdiv class="fase" aria-live="polite">\x3C/div>
   \x3Cdiv class="pista">\x3Cdiv class="barra">\x3C/div>\x3C/div>
   \x3Cdiv class="info">\x3C/div>
   \x3Cbutton type="button">Ocultar\x3C/button>`;
  document.body.appendChild(ce);

  const $ = s => ce.querySelector(s);
  const lienzo = $("canvas"), ctx = lienzo.getContext("2d");
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const estrellas = Array.from({length: 220}, () => nueva(Math.random()));
  function nueva(z = 1) {
    return {x: Math.random() * 2 - 1, y: Math.random() * 2 - 1, z: Math.max(z, .05),
            c: ["#ffffff", "#8ff4ff", "#c9a6ff", "#ff9dee"][Math.random() * 4 | 0]};
  }

  const subidas = new Map();
  let visible = false, mostrado = 0, desde = 0, final = null, cuadro = 0, reloj = 0, nombre = "";
  let espera = null, relojes = [], intento = 0, aviso = "", ultimo = 0;

  function abrir() {
    clearTimeout(reloj);
    if (visible && !final) return;
    aviso = ""; recargar.hidden = true;
    visible = true; final = null; mostrado = 0; desde = performance.now();
    ce.className = ""; ce.style.display = "flex"; $("button").textContent = "Ocultar";
    requestAnimationFrame(() => ce.classList.add("on"));
    cancelAnimationFrame(cuadro); cuadro = requestAnimationFrame(pintar);
  }
  function cerrar() {
    visible = false; ce.classList.remove("on"); parar();
    reloj = setTimeout(() => { ce.style.display = "none"; cancelAnimationFrame(cuadro); }, 380);
  }
  $("button").onclick = cerrar;
  const recargar = document.createElement("button");
  recargar.type = "button"; recargar.textContent = "Recargar la página"; recargar.hidden = true;
  recargar.onclick = () => location.reload();
  ce.appendChild(recargar);

  function parar() { relojes.forEach(clearTimeout); relojes = []; espera = null; intento = 0; }

  // Fallo conocido de Streamlit en Android: al abrir la galería se corta la conexión
  // y el archivo elegido se pierde. Aquí se vuelve a entregar sin elegirlo otra vez.
  function reintentar(archivo, etiqueta) {
    if (espera !== archivo || final) return;
    const caja = [...document.querySelectorAll('[data-testid="stFileUploader"]')]
      .find(c => rotulo(c) === etiqueta);
    const campo = caja && caja.querySelector('input[type="file"]');
    if (!campo || campo.disabled) return;
    const lista = new DataTransfer();
    lista.items.add(archivo);
    campo.files = lista.files;
    const evento = new Event("change", {bubbles: true});
    evento.esReintento = true;
    intento++;
    campo.dispatchEvent(evento);
  }
  function rotulo(caja) {
    const r = caja && caja.querySelector('[data-testid="stWidgetLabel"]');
    return r ? r.textContent : "";
  }

  function fallo(titulo, ofrecerRecarga) {
    aviso = titulo; final = "error"; ce.classList.add("error");
    $("button").textContent = "Cerrar"; recargar.hidden = !ofrecerRecarga;
  }
  const mb = bytes => (bytes / 1048576).toFixed(1);

  // Reacciona apenas se elige el archivo, antes de que empiece la subida
  document.addEventListener("change", ev => {
    const campo = ev.target;
    if (ev.esReintento) return;
    if (!campo || campo.type !== "file" || !campo.files || !campo.files.length) return;
    const f = campo.files[0];
    const tipos = (campo.accept || "").toLowerCase().split(",").map(t => t.trim()).filter(t => t[0] === ".");
    parar(); subidas.clear(); final = "nuevo"; abrir();
    espera = f; nombre = f.name;
    if (f.size > 200 * 1048576) { fallo("El video pesa más de 200 MB", false); return; }
    if (tipos.length && !tipos.some(t => f.name.toLowerCase().endsWith(t))) {
      fallo("Formato no admitido", false); return;
    }
    const etiqueta = rotulo(campo.closest('[data-testid="stFileUploader"]'));
    relojes = [5, 11, 18, 27, 38].map(seg => setTimeout(() => reintentar(f, etiqueta), seg * 1000));
    relojes.push(setTimeout(() => { if (espera === f) fallo("La subida no arrancó", true); }, 55000));
  }, true);

  function totales() {
    let hecho = 0, total = 0;
    subidas.forEach(s => { hecho += s.hecho; total += s.total; });
    return {hecho, total};
  }

  function estrellasEnMarcha() {
    const w = lienzo.clientWidth, h = lienzo.clientHeight;
    if (lienzo.width !== w || lienzo.height !== h) { lienzo.width = w; lienzo.height = h; }
    ctx.clearRect(0, 0, w, h);
    const vel = quieto ? 0 : .003 + mostrado / 100 * .014 + (final === "listo" ? .04 : 0);
    const r = Math.max(w, h) * .6;
    estrellas.forEach((e, i) => {
      const antes = e.z; e.z -= vel;
      if (e.z <= .05) { estrellas[i] = nueva(); return; }
      const x = w / 2 + e.x / e.z * r * .35, y = h * .42 + e.y / e.z * r * .35;
      const px = w / 2 + e.x / Math.min(antes + vel * 3, 1) * r * .35;
      const py = h * .42 + e.y / Math.min(antes + vel * 3, 1) * r * .35;
      ctx.strokeStyle = e.c; ctx.globalAlpha = 1 - e.z * .8; ctx.lineWidth = (1 - e.z) * 2.4 + .4;
      ctx.lineCap = "round"; ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(x + .1, y); ctx.stroke();
    });
    ctx.globalAlpha = 1;
  }

  function pintar(ahora) {
    const {hecho, total} = totales();
    // 100 % solo cuando el servidor confirma que recibió el archivo
    const meta = final === "listo" ? 100 : total ? Math.min(99, hecho / total * 100) : 0;
    if (final !== "error") mostrado = Math.min(meta, mostrado + Math.max((meta - mostrado) * .12, .25));
    const n = Math.floor(mostrado);
    $(".num span").textContent = n;
    $(".orbe").setAttribute("aria-valuenow", n);
    $(".arco").style.strokeDashoffset = 578.05 * (1 - mostrado / 100);
    $(".barra").style.width = mostrado + "%";
    const detenida = !espera && !final && total && hecho < total && ahora - ultimo > 20000;
    const fase = final === "error" ? aviso || "No se pudo subir" : espera ? (intento ? "Reconectando… reintentando" : "Preparando archivo…")
      : detenida ? "Carga detenida: revisa tu internet" : n >= 100 ? "¡Archivo recibido!"
      : n >= 99 ? "Aterrizando…" : n >= 70 ? "Entrando en órbita"
      : n >= 30 ? "Cruzando la galaxia" : "Encendiendo motores";
    if ($(".fase").textContent !== fase) $(".fase").textContent = fase;
    if (espera) $(".info").textContent = `${nombre} · ${mb(espera.size)} MB`;
    else if (total) $(".info").textContent =
      `${nombre} · ${mb(Math.min(hecho, total))} de ${mb(total)} MB`;
    estrellasEnMarcha();
    if (final === "listo" && n >= 100 && !ce.classList.contains("listo") && ahora - desde > 900) {
      ce.classList.add("listo"); reloj = setTimeout(cerrar, 850);
    }
    cuadro = requestAnimationFrame(pintar);
  }

  // Escucha las subidas de archivos de Streamlit para medir el avance real
  const abrirOriginal = XMLHttpRequest.prototype.open;
  const enviarOriginal = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (metodo, url, ...resto) {
    this.__esSubida = String(metodo).toUpperCase() === "PUT" && String(url).includes("upload_file");
    return abrirOriginal.call(this, metodo, url, ...resto);
  };
  XMLHttpRequest.prototype.send = function (datos) {
    if (this.__esSubida && datos instanceof FormData) {
      const archivo = [...datos.values()].find(v => v instanceof Blob);
      if (!visible || final) subidas.clear();
      parar(); ultimo = performance.now();
      nombre = (archivo && archivo.name) || "archivo";
      const s = {hecho: 0, total: (archivo && archivo.size) || 0};
      subidas.set(this, s);
      this.upload.addEventListener("progress", e => {
        if (e.lengthComputable) { s.hecho = e.loaded; s.total = e.total; ultimo = performance.now(); }
      });
      let cancelada = false;
      this.addEventListener("abort", () => cancelada = true);
      this.addEventListener("loadend", () => {
        if (cancelada) { subidas.delete(this); if (!subidas.size) cerrar(); return; }
        const bien = this.status >= 200 && this.status < 300;
        s.hecho = s.total; s.fin = true;
        if (!bien) {
          final = "error"; ce.classList.add("error"); $("button").textContent = "Cerrar";
          reloj = setTimeout(cerrar, 3500);
        } else if (final !== "error" && [...subidas.values()].every(v => v.fin)) final = "listo";
      });
      abrir();
    }
    return enviarOriginal.call(this, datos);
  };
})();
</script>
'''


def ejecutar(cmd):
    return subprocess.run(cmd, capture_output=True, check=True, timeout=180).stdout


def duracion_video(ruta):
    salida = ejecutar(["ffprobe", "-v", "error", "-show_entries",
                       "format=duration", "-of", "json", ruta])
    try:
        return float(json.loads(salida)["format"]["duration"])
    except (KeyError, ValueError):
        return DURACION


def entrada(ruta, inicio):
    """Entrada de FFmpeg; si no quedan 10 segundos, repite el archivo."""
    if duracion_video(ruta) - inicio < DURACION - 0.05:
        return ["-stream_loop", "-1", "-i", ruta]
    return ["-ss", f"{inicio:.2f}", "-i", ruta]


def extraer_cuadro(ruta, segundo):
    """Devuelve un cuadro del video (FFmpeg ya aplica la rotación del celular)."""
    for t in (segundo, max(segundo - 0.5, 0), 0):
        png = ejecutar(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", ruta,
                        "-frames:v", "1", "-vf", PIXEL_CUADRADO,
                        "-f", "image2pipe", "-c:v", "png", "-"])
        if png:
            return Image.open(io.BytesIO(png)).convert("RGB")
    raise ValueError("No se pudo leer el video.")


def crear_sticker(ruta, inicio, recorte=None, progreso=None):
    """recorte = (x, y, lado) en píxeles del video; None = video completo."""
    with tempfile.TemporaryDirectory() as carpeta:
        salida = Path(carpeta, "sticker.webp")
        i = 0
        while i < len(INTENTOS):
            fps, calidad, res = INTENTOS[i]
            if recorte:
                x, y, lado = recorte
                encuadre = f"crop={lado}:{lado}:{x}:{y},scale={res}:{res}:flags=lanczos,format=rgba"
            else:
                encuadre = (f"scale={res}:{res}:force_original_aspect_ratio=decrease:flags=lanczos,"
                            f"format=rgba,pad={res}:{res}:(ow-iw)/2:(oh-ih)/2:color=black@0")
            if res < LADO:  # menos detalle para que quepa; el tamaño final sigue siendo 512
                encuadre += f",scale={LADO}:{LADO}:flags=bilinear"
            if progreso:
                progreso.progress(i / len(INTENTOS), f"Optimizando: {fps} fps, calidad {calidad}")
            ejecutar(["ffmpeg", "-v", "error", "-y", *entrada(ruta, inicio),
                      "-vf", f"{PIXEL_CUADRADO},fps={fps},"
                             f"tpad=stop_mode=clone:stop_duration={DURACION},"
                             f"trim=duration={DURACION},{encuadre}",
                      "-c:v", "libwebp_anim", "-quality", str(calidad),
                      "-compression_level", "4", "-loop", "0", "-an", str(salida)])
            datos = salida.read_bytes()
            if len(datos) <= PESO_MAX:
                if getattr(Image.open(io.BytesIO(datos)), "n_frames", 1) < 2:
                    raise ValueError("El fragmento no tiene movimiento. Elige otra parte.")
                return datos, fps, calidad
            # si pesa más del doble, saltar un escalón para ahorrar tiempo
            salto = 2 if len(datos) > 2 * PESO_MAX else 1
            i = min(i + salto, len(INTENTOS) - 1) if i < len(INTENTOS) - 1 else i + 1
    raise ValueError("No fue posible bajar de 500 KB. Prueba con otra parte del video.")


def tiene_audio(ruta):
    return bool(ejecutar(["ffprobe", "-v", "error", "-select_streams", "a",
                          "-show_entries", "stream=index", "-of", "csv=p=0", ruta]).strip())


def preparar_audio(ruta):
    """Convierte la pista de audio completa a WAV (hasta 10 minutos).

    aresample respeta los silencios cuando el audio empieza tarde o tiene cortes.
    """
    salida = str(Path(ruta).with_name("pista.wav"))
    ejecutar(["ffmpeg", "-v", "error", "-y", "-i", ruta, "-map", "0:a:0", "-vn",
              "-af", "aresample=async=1:first_pts=0", "-ac", "2", "-ar", "44100",
              "-c:a", "pcm_s16le", "-t", "600", salida])
    return salida


def extraer_audio(pista, inicio):
    """10 segundos en MP3 (liviano para el celular), para escucharlos antes."""
    with tempfile.TemporaryDirectory() as carpeta:
        salida = Path(carpeta, "audio.mp3")
        ejecutar(["ffmpeg", "-v", "error", "-y", *entrada(pista, inicio),
                  "-t", str(DURACION), "-c:a", "libmp3lame", "-b:a", "128k", str(salida)])
        return salida.read_bytes()


def crear_video_sonido(ruta, inicio, recorte, pista, inicio_audio):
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
                  *entrada(ruta, inicio), *entrada(pista, inicio_audio),
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-vf", f"{PIXEL_CUADRADO},fps=24,"
                         f"tpad=stop_mode=clone:stop_duration={DURACION},{encuadre},format=yuv420p",
                  "-af", "apad",
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                  "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "44100",
                  "-t", str(DURACION), "-movflags", "+faststart", str(salida)])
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


def seccion_audio(video_id):
    """Segundo video: solo se usa su audio. Devuelve (pista, inicio, id) o None."""
    archivo = st.file_uploader("Sube el video del que quieres el audio",
                               type=TIPOS_VIDEO, key=f"subir_audio_{video_id}")
    if not archivo:
        return None
    try:
        ruta = guardar_subida(archivo, "audio")
        st.success(f"Video recibido: {archivo.name} ({archivo.size / 1048576:.1f} MB)")
        if not tiene_audio(ruta):
            st.warning("Ese video no tiene audio. Sube otro.")
            return None
        pista = str(Path(ruta).with_name("pista.wav"))
        if st.session_state.get("pista_id") != archivo.file_id:
            with st.spinner("Extrayendo el audio..."):
                preparar_audio(ruta)
            st.session_state.pista_id = archivo.file_id
        with wave.open(pista) as w:
            total = w.getnframes() / w.getframerate()
        if total < 0.1:
            st.warning("La pista de audio de ese video está vacía. Sube otro.")
            return None
        inicio = 0.0
        if total > DURACION + 0.1:
            inicio = st.slider("El audio empieza en (segundos)", 0.0,
                               float(int((total - DURACION) * 10) / 10), 0.0, 0.1,
                               key=f"ini_audio_{archivo.file_id}")
            st.caption(f"Segmento: {inicio:.1f} s a {inicio + DURACION:.1f} s de {total:.1f} s.")
        elif total < DURACION - 0.05:
            st.info(f"El audio dura {total:.1f} s: se repetirá hasta completar 10 s.")
        st.write("🔊 Escucha los 10 segundos elegidos:")
        st.audio(extraer_audio(pista, inicio), format="audio/mpeg")
        return pista, inicio, archivo.file_id
    except subprocess.CalledProcessError as error:
        st.error("No pude extraer el audio de este video.")
        st.code(error.stderr.decode(errors="replace")[-600:])
    except (subprocess.TimeoutExpired, OSError, wave.Error, EOFError) as error:
        st.error(f"No pude extraer el audio de este video ({type(error).__name__}).")
    return None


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
st.html(CARGA_ESPACIAL, unsafe_allow_javascript=True)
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
        if total > DURACION + 0.1:
            inicio = st.slider("Empieza en (segundos)", 0.0,
                               float(int((total - DURACION) * 10) / 10), 0.0, 0.1,
                               key=f"ini_{video_id}")
            st.caption(f"El sticker irá de {inicio:.1f} s a {inicio + DURACION:.1f} s.")
        elif total < DURACION - 0.05:
            st.info(f"Tu video dura {total:.1f} s: se repetirá hasta completar 10 s.")
        else:
            st.caption("Se usará el video completo (10 segundos).")

        st.subheader("3. Ajusta el encuadre")
        modo = st.radio("Formato", ["Recortar cuadrado", "Video completo con bordes"],
                        horizontal=True)
        segundo = inicio
        visible = round(min(DURACION, total - inicio), 1)
        if visible > 0.2:
            avance = st.slider("Revisar otro momento del fragmento", 0.0, float(visible),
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
            st.caption("WhatsApp (beta) podría recortar a 5 segundos los stickers con sonido.")
            audio = seccion_audio(video_id)

        st.subheader("5. Vista previa")
        # Si cambia cualquier ajuste, la vista previa anterior deja de valer
        firma = (video_id, inicio, recorte, con_sonido,
                 audio[1:] if audio else None)
        if st.button("👁️ Generar vista previa", type="primary",
                     disabled=con_sonido and not audio):
            if con_sonido:
                with st.spinner("Uniendo imagen y sonido..."):
                    datos = crear_video_sonido(ruta, inicio, recorte, audio[0], audio[1])
                detalle = f"{len(datos) / 1000:.0f} KB"
            else:
                barra = st.progress(0.0, "Procesando...")
                datos, fps, calidad = crear_sticker(ruta, inicio, recorte, barra)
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
