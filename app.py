import io
import os
import re
import hmac
import time
import uuid
import logging
import tempfile
import threading
from datetime import datetime, timezone

from flask import Flask, render_template, request, jsonify, abort, send_file
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix
from PIL import Image, ImageOps, UnidentifiedImageError
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or os.urandom(32)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
# CSS, JS e imagens ficam 1 dia no cache do celular; o ?v= muda a cada deploy
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 24 * 3600
app.jinja_env.globals["v"] = (os.getenv("RENDER_GIT_COMMIT") or str(int(time.time())))[:10]
logging.basicConfig(level=logging.INFO)
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

# ---------- Google Drive ----------
# Uma conexão com o Drive por thread, reaproveitada entre pedidos: evita pedir
# um token novo ao Google a cada foto. O token é renovado sozinho quando expira.
_local = threading.local()

def drive_service():
    service = getattr(_local, "drive", None)
    if service is not None:
        return service
    keys = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID")
    missing = [key for key in keys if not os.getenv(key)]
    if missing:
        raise RuntimeError("Configuração incompleta: " + ", ".join(missing))
    credentials = Credentials(None,
        refresh_token=os.environ["GOOGLE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        scopes=SCOPES)
    credentials.refresh(GoogleRequest())
    service = build("drive", "v3", credentials=credentials, cache_discovery=False)
    _local.drive = service
    return service

def reset_drive():
    """Descarta a conexão desta thread depois de um erro; a próxima é criada do zero."""
    _local.drive = None

# ---------- Processamento de imagem ----------
# O celular já reduz a foto antes de enviar (static/app.js). O servidor só
# reprocessa o que chegar grande, e no máximo PROCESSAMENTOS fotos ao mesmo
# tempo por processo, para não estourar a memória nem a CPU do Render.
ALLOWED_FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}  # MPO = JPEG de algumas câmeras de celular
MAX_LADO = 2560
PASSA_DIRETO_BYTES = 4 * 1024 * 1024
PROCESSAMENTOS = threading.BoundedSemaphore(int(os.getenv("MAX_PROCESSAMENTOS", "1")))

class Ocupado(Exception):
    """Servidor no limite de fotos sendo processadas ao mesmo tempo."""

try:  # devolve ao sistema a memória que sobrou depois de processar uma foto (Linux)
    import ctypes
    _malloc_trim = ctypes.CDLL("libc.so.6").malloc_trim
except (OSError, AttributeError):
    _malloc_trim = None

def reduzir(raw, lado, quality):
    """Abre a imagem já em escala reduzida (draft) e devolve um JPEG de até `lado` px."""
    if not PROCESSAMENTOS.acquire(timeout=20):
        raise Ocupado()
    try:
        image = Image.open(io.BytesIO(raw))
        image.draft("RGB", (lado, lado))
        ImageOps.exif_transpose(image, in_place=True)
        image.thumbnail((lado, lado), Image.Resampling.LANCZOS)
        if image.mode != "RGB":
            image = image.convert("RGB")
        output = io.BytesIO()
        image.save(output, "JPEG", quality=quality, optimize=True, progressive=True)
        image.close()
        output.seek(0)
        return output
    finally:
        PROCESSAMENTOS.release()
        if _malloc_trim:
            _malloc_trim(0)

def prepare_photo(upload):
    raw = upload.read()
    try:
        image = Image.open(io.BytesIO(raw))
        if image.format not in ALLOWED_FORMATS:
            raise ValueError("Formato não aceito.")
        width, height = image.size
        if width * height > 60_000_000:
            raise ValueError("Imagem grande demais.")
        image.verify()
        # Já chegou reduzida pelo celular: vai para o Drive como está, sem gastar CPU
        if image.format == "JPEG" and max(width, height) <= MAX_LADO and len(raw) <= PASSA_DIRETO_BYTES:
            return io.BytesIO(raw)
        return reduzir(raw, MAX_LADO, 86)
    except Ocupado:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Imagem inválida. Envie JPG, PNG ou WebP.") from exc

COUPLE_PHOTOS_DIR = os.path.join(app.static_folder, "casal")

def couple_photos():
    """Fotos do casal em static/casal (até 2). Sem fotos, a galeria não aparece."""
    try:
        files = sorted(os.listdir(COUPLE_PHOTOS_DIR))
    except OSError:
        return []
    photos = [f for f in files if f.lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "webp")]
    return ["casal/" + f for f in photos[:2]]

@app.get("/")
def home():
    couple = os.getenv("COUPLE_NAMES", "Danilo & Júlia")
    return render_template("index.html",
        couple=couple,
        couple_alt=couple.replace("&", "e"),
        photos=couple_photos(),
        date=os.getenv("WEDDING_DATE", "13 de dezembro de 2026"),
        heading=os.getenv("WEDDING_HEADING", "Ajude a gente a guardar este dia"))

@app.post("/enviar")
def enviar():
    photos = request.files.getlist("fotos")
    if len(photos) != 1:
        return jsonify(error="Envie uma foto por vez."), 400
    try:
        data = prepare_photo(photos[0])
    except Ocupado:
        return jsonify(error="Muita gente enviando agora. Tente de novo em alguns segundos.", ocupado=True), 503
    except ValueError as exc:
        return jsonify(error=str(exc), enviados=0), 400
    try:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        name = f"{timestamp}_{uuid.uuid4().hex[:10]}.jpg"
        metadata = {"name": name,
                    "parents": [os.environ["GOOGLE_DRIVE_FOLDER_ID"]],
                    "description": "Foto enviada pelo álbum do casamento"}
        media = MediaIoBaseUpload(data, mimetype="image/jpeg", resumable=False)
        # num_retries: tenta de novo sozinho se o Drive pedir para esperar (muitos envios juntos)
        drive_service().files().create(body=metadata, media_body=media, fields="id",
                                       supportsAllDrives=True).execute(num_retries=3)
        return jsonify(ok=True, enviados=1)
    except Exception:
        reset_drive()
        app.logger.exception("Falha no envio ao Google Drive")
        return jsonify(error="Não foi possível concluir o envio. Tente novamente.", enviados=0), 502

# ---------- Painel: telão que passa as fotos enviadas ----------
# A lista de fotos vem do Drive e fica em cache por 30 s (uma consulta por vez).
# Cada foto é baixada uma única vez, reduzida para 1920 px e guardada em disco;
# a TV também guarda no próprio cache. Para tirar uma foto do painel, apague-a
# da pasta no Drive.

PAINEL_CACHE_DIR = os.path.join(tempfile.gettempdir(), "painel-cache")
PAINEL_MAX_CACHE = 800
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")
_painel = {"fotos": [], "ids": set(), "quando": 0.0}
_painel_lista_lock = threading.Lock()

def painel_autorizado():
    """Se PAINEL_CHAVE estiver definida, o painel só abre com ?chave=<valor>."""
    chave = os.getenv("PAINEL_CHAVE")
    return not chave or hmac.compare_digest(request.args.get("chave", ""), chave)

def painel_fotos(forcar=False):
    """Fotos da pasta do Drive, da mais nova para a mais antiga."""
    def recente():
        idade = time.time() - _painel["quando"]
        return idade < 30 and not (forcar and idade > 5)
    if recente():
        return _painel["fotos"]
    with _painel_lista_lock:
        if recente():  # outra thread acabou de atualizar
            return _painel["fotos"]
        folder = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "")
        query = f"'{folder}' in parents and trashed = false and mimeType contains 'image/'"
        fotos, token = [], None
        try:
            files = drive_service().files()
            while True:
                resp = files.list(q=query, orderBy="createdTime desc", pageSize=1000, pageToken=token,
                                  fields="nextPageToken, files(id, createdTime)",
                                  supportsAllDrives=True, includeItemsFromAllDrives=True).execute(num_retries=2)
                fotos += [{"id": f["id"], "t": f.get("createdTime", "")} for f in resp.get("files", [])]
                token = resp.get("nextPageToken")
                if not token or len(fotos) >= 5000:
                    break
        except Exception:
            reset_drive()
            _painel["quando"] = time.time() - 20  # espera uns segundos antes de tentar o Drive de novo
            raise
        _painel.update(fotos=fotos, ids={f["id"] for f in fotos}, quando=time.time())
        return fotos

def limpar_cache_painel():
    try:
        nomes = [os.path.join(PAINEL_CACHE_DIR, n) for n in os.listdir(PAINEL_CACHE_DIR) if n.endswith(".jpg")]
        if len(nomes) > PAINEL_MAX_CACHE:
            nomes.sort(key=os.path.getmtime)
            for nome in nomes[:len(nomes) - PAINEL_MAX_CACHE + 100]:
                os.remove(nome)
    except OSError:
        pass

@app.get("/painel")
def painel():
    if not painel_autorizado():
        abort(403)
    couple = os.getenv("COUPLE_NAMES", "Danilo & Júlia")
    photos = couple_photos()
    return render_template("painel.html",
        couple=couple,
        couple_alt=couple.replace("&", "e"),
        couple_photo=photos[0] if photos else None,
        date=os.getenv("WEDDING_DATE", "13 de dezembro de 2026"),
        site=request.host,
        chave=request.args.get("chave", ""))

@app.get("/painel/fotos.json")
def painel_lista():
    if not painel_autorizado():
        abort(403)
    try:
        fotos = painel_fotos()
    except Exception:
        app.logger.exception("Falha ao listar fotos do Drive para o painel")
        if not _painel["fotos"]:
            return jsonify(error="Não deu para ler as fotos do Drive."), 503
        fotos = _painel["fotos"]
    response = jsonify(fotos=fotos)
    response.headers["Cache-Control"] = "no-store"
    return response

@app.get("/painel/foto/<file_id>")
def painel_foto(file_id):
    if not painel_autorizado() or not FILE_ID.match(file_id):
        abort(404)
    path = os.path.join(PAINEL_CACHE_DIR, file_id + ".jpg")
    if not os.path.exists(path):
        try:
            if file_id not in _painel["ids"]:
                painel_fotos(forcar=True)
            if file_id not in _painel["ids"]:
                abort(404)
            raw = drive_service().files().get_media(fileId=file_id, supportsAllDrives=True).execute(num_retries=2)
            output = reduzir(raw, 1920, 82)
            os.makedirs(PAINEL_CACHE_DIR, exist_ok=True)
            tmp = f"{path}.{uuid.uuid4().hex}.tmp"
            with open(tmp, "wb") as f:
                f.write(output.getbuffer())
            os.replace(tmp, path)
            limpar_cache_painel()
        except HTTPException:
            raise
        except Ocupado:
            abort(503)
        except Exception:
            reset_drive()
            app.logger.exception("Falha ao baixar foto %s para o painel", file_id)
            abort(502)
    return send_file(path, mimetype="image/jpeg", max_age=7 * 24 * 3600)

@app.get("/saude")
def saude():
    return jsonify(status="ok")

@app.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return jsonify(error="Foto grande demais (limite de 16 MB)."), 413

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", 5000)))
