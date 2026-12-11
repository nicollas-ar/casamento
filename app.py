import io
import os
import re
import hmac
import time
import uuid
import logging
import tempfile
from datetime import datetime, timezone

from flask import Flask, render_template, request, jsonify, abort, send_file
from werkzeug.exceptions import RequestEntityTooLarge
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
logging.basicConfig(level=logging.INFO)
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

def drive_service():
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
    return build("drive", "v3", credentials=credentials, cache_discovery=False)

ALLOWED_FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}  # MPO = JPEG de algumas câmeras de celular

def prepare_photo(upload):
    try:
        image = Image.open(upload.stream)
        if image.format not in ALLOWED_FORMATS:
            raise ValueError("Formato não aceito.")
        image.verify()
        upload.stream.seek(0)
        image = ImageOps.exif_transpose(Image.open(upload.stream))
        if image.width * image.height > 60_000_000:
            raise ValueError("Imagem grande demais.")
        image.thumbnail((4000, 4000), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.convert("RGB").save(output, "JPEG", quality=90, optimize=True)
        output.seek(0)
        return output
    except (UnidentifiedImageError, OSError, ValueError) as exc:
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
    sent = 0
    try:
        service = drive_service()
        for photo in photos:
            data = prepare_photo(photo)
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            name = f"{timestamp}_{uuid.uuid4().hex[:10]}.jpg"
            metadata = {"name": name,
                        "parents": [os.environ["GOOGLE_DRIVE_FOLDER_ID"]],
                        "description": "Foto enviada pelo álbum do casamento"}
            media = MediaIoBaseUpload(data, mimetype="image/jpeg", resumable=False)
            service.files().create(body=metadata, media_body=media, fields="id", supportsAllDrives=True).execute()
            sent += 1
        return jsonify(ok=True, enviados=sent)
    except ValueError as exc:
        return jsonify(error=str(exc), enviados=sent), 400
    except Exception:
        app.logger.exception("Falha no envio ao Google Drive")
        return jsonify(error="Não foi possível concluir o envio. Tente novamente.", enviados=sent), 502

# ---------- Painel: telão que passa as fotos enviadas ----------
# A lista de fotos vem do Drive e fica em cache por 30 s. Cada foto é baixada
# uma única vez, reduzida para 1920 px e guardada em disco; a TV também guarda
# no próprio cache. Para tirar uma foto do painel, apague-a da pasta no Drive.

PAINEL_CACHE_DIR = os.path.join(tempfile.gettempdir(), "painel-cache")
PAINEL_MAX_CACHE = 800
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")
_painel = {"service": None, "fotos": [], "ids": set(), "quando": 0.0}

def painel_autorizado():
    """Se PAINEL_CHAVE estiver definida, o painel só abre com ?chave=<valor>."""
    chave = os.getenv("PAINEL_CHAVE")
    return not chave or hmac.compare_digest(request.args.get("chave", ""), chave)

def painel_service():
    if _painel["service"] is None:
        _painel["service"] = drive_service()
    return _painel["service"]

def painel_fotos(forcar=False):
    """Fotos da pasta do Drive, da mais nova para a mais antiga."""
    idade = time.time() - _painel["quando"]
    if idade < 30 and not (forcar and idade > 5):
        return _painel["fotos"]
    folder = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "")
    query = f"'{folder}' in parents and trashed = false and mimeType contains 'image/'"
    fotos, token = [], None
    try:
        files = painel_service().files()
        while True:
            resp = files.list(q=query, orderBy="createdTime desc", pageSize=1000, pageToken=token,
                              fields="nextPageToken, files(id, createdTime)",
                              supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
            fotos += [{"id": f["id"], "t": f.get("createdTime", "")} for f in resp.get("files", [])]
            token = resp.get("nextPageToken")
            if not token or len(fotos) >= 5000:
                break
    except Exception:
        _painel["service"] = None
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
            data = painel_service().files().get_media(fileId=file_id, supportsAllDrives=True).execute()
            image = Image.open(io.BytesIO(data))
            image.draft("RGB", (1920, 1920))
            image = ImageOps.exif_transpose(image)
            image.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            os.makedirs(PAINEL_CACHE_DIR, exist_ok=True)
            tmp = f"{path}.{uuid.uuid4().hex}.tmp"
            image.convert("RGB").save(tmp, "JPEG", quality=82, optimize=True, progressive=True)
            os.replace(tmp, path)
            limpar_cache_painel()
        except Exception as exc:
            if getattr(exc, "code", None) == 404:
                raise
            _painel["service"] = None
            app.logger.exception("Falha ao baixar foto %s para o painel", file_id)
            abort(502)
    return send_file(path, mimetype="image/jpeg", max_age=7 * 24 * 3600)

@app.get("/saude")
def saude():
    return jsonify(status="ok")

@app.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return jsonify(error="Limite de 16 MB por envio. Escolha menos fotos."), 413

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", 5000)))
