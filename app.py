from flask import Flask, render_template, request, redirect, url_for, send_from_directory, flash, session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3, os, shutil, functools

app = Flask(__name__)
app.url_map.strict_slashes = False
app.secret_key = "dev"  

BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE_DIR, "siniestros.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = conn()
    cur = c.cursor()
    # Usuarios
    cur.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT UNIQUE NOT NULL,
            contrasena_hash TEXT NOT NULL
        )
    """)
    # Siniestros
    cur.execute("""
        CREATE TABLE IF NOT EXISTS siniestros (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            lugar TEXT NOT NULL,
            tipo TEXT NOT NULL,
            chasis TEXT NOT NULL
        )
    """)
    # Imágenes
    cur.execute("""
        CREATE TABLE IF NOT EXISTS siniestro_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            siniestro_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            FOREIGN KEY (siniestro_id) REFERENCES siniestros(id) ON DELETE CASCADE
        )
    """)
    c.commit(); c.close()

def allowed_file(filename):
    return "." in filename and filename.rsplit(".",1)[1].lower() in ALLOWED_EXTENSIONS

def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped






# --- Reporte y agregaciones (usar LUGAR como ciudad) ---
TIPOS_SINIESTRO = ["choques", "raspado", "punto de pintura", "abolladura"]
CIUDADES_FIJAS = ["Neuquén", "Cipolletti", "Centenario", "General Roca"]

import re as _re
_TIPO_REGEX = [
    (r"^choque(s)?$", "choques"),
    (r"^colisi[oó]n(es)?$", "choques"),
    (r"^raspad(o|a|os|as)$", "raspado"),
    (r"^punto\s*de\s*pintura$", "punto de pintura"),
    (r"^pintura$", "punto de pintura"),
    (r"^abolladur(a|as)$", "abolladura"),
    (r"^abollad(o|a|os|as)$", "abolladura"),
]
def _normalizar_tipo(v):
    v = (v or "").strip().lower()
    for pat, canon in _TIPO_REGEX:
        if _re.match(pat, v):
            return canon
    return v

def _normalizar_ciudad(v):
    v = (v or "").strip()
    l = v.lower()
    if l in ["nqn", "neuquen", "neuquén"]:
        return "Neuquén"
    if l in ["cipo", "cipolletti"]:
        return "Cipolletti"
    if l in ["centenario"]:
        return "Centenario"
    if l in ["gral roca", "gral. roca", "general roca", "g. roca", "roca"]:
        return "General Roca"
    return v

def _contar_por_ciudad_y_tipo():
    c = conn()
    cur = c.cursor()
    tabla = "siniestros"
    campo_ciudad = "lugar"
    campo_tipo   = "tipo"
    rows = []
    try:
        cur.execute(f"""
            SELECT {campo_ciudad} as ciudad, {campo_tipo} as tipo, COUNT(*) as cantidad
            FROM {tabla}
            GROUP BY {campo_ciudad}, {campo_tipo}
        """ )
        rows = cur.fetchall()
    except Exception:
        rows = []
    c.close()
    return rows

@app.route("/reporte")
@login_required
def reporte():
    c = conn()
    c.row_factory = sqlite3.Row
    rows = c.execute("SELECT lugar, tipo FROM siniestros").fetchall()
    c.close()

    tipos = ["choques", "raspado", "punto de pintura", "abolladura"]
    ciudades = ["Neuquén", "Cipolletti", "Centenario", "General Roca"]

    counts = {t: {city: 0 for city in ciudades} for t in tipos}
    total_por_tipo = {t: 0 for t in tipos}

    for r in rows:
        tipo = (r["tipo"] or "").strip().lower()
        lugar = (r["lugar"] or "").strip()
        if tipo in counts and lugar in counts[tipo]:
            counts[tipo][lugar] += 1
            total_por_tipo[tipo] += 1

    kpis = {}
    for t in tipos:
        city_counts = counts[t]
        if city_counts:
            top_city, top_val = max(city_counts.items(), key=lambda kv: kv[1])
        else:
            top_city, top_val = ("—", 0)
        if top_val == 0:
            top_city = "—"
        kpis[t] = {"top_city": top_city, "count": top_val}

    pie_counts = [total_por_tipo[t] for t in tipos]
    barras_datasets = [
        {"label": city, "data": [counts[t][city] for t in tipos]}
        for city in ciudades
    ]

    return render_template(
        "reporte.html",
        tipos=tipos,
        ciudades=ciudades,
        kpis=kpis,
        pie_counts=pie_counts,
        barras_datasets=barras_datasets,
    )

# ---------- Auth ----------
@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        usuario = request.form.get("usuario","").strip()
        contrasena = request.form.get("contrasena","").strip()
        if not usuario or not contrasena:
            flash("Completá usuario y contraseña.")
            return redirect(request.url)
        c = conn()
        user = c.execute("SELECT * FROM usuarios WHERE usuario=?", (usuario,)).fetchone()
        if user is None:
            # Primera vez: registrar automáticamente
            h = generate_password_hash(contrasena)
            cur = c.execute("INSERT INTO usuarios (usuario, contrasena_hash) VALUES (?,?)", (usuario, h))
            c.commit()
            user_id = cur.lastrowid
            session["user_id"] = user_id
            session["usuario"] = usuario
            c.close()
            flash("Usuario creado y sesión iniciada.")
            return redirect(url_for("index"))
        else:
            if check_password_hash(user["contrasena_hash"], contrasena):
                session["user_id"] = user["id"]
                session["usuario"] = user["usuario"]
                c.close()
                flash("Sesión iniciada.")
                return redirect(url_for("index"))
            else:
                c.close()
                flash("Contraseña incorrecta.")
                return redirect(request.url)
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Sesión cerrada.")
    return redirect(url_for("login"))

# ---------- App ----------
@app.route("/")
@login_required
def index():
    c = conn()
    rows = c.execute("SELECT * FROM siniestros ORDER BY id DESC").fetchall()
    # Traer TODAS las imágenes por siniestro
    images = c.execute("SELECT siniestro_id, filename FROM siniestro_images ORDER BY id ASC").fetchall()
    c.close()
    images_by_id = {}
    for im in images:
        images_by_id.setdefault(im["siniestro_id"], []).append(im["filename"])
    return render_template("index.html", siniestros=rows, images_by_id=images_by_id)


def save_images(files, siniestro_id: int):
    """Guarda imágenes en static/uploads/<id>/ y registra en siniestro_images."""
    if not files:
        return
    target = os.path.join(UPLOAD_FOLDER, str(siniestro_id))
    os.makedirs(target, exist_ok=True)
    c = conn()
    cur = c.cursor()
    for f in files:
        if not f or not getattr(f, "filename", ""):
            continue
        filename = f.filename
        # permitir vacío
        if not filename:
            continue
        # validar extensión
        if not allowed_file(filename):
            continue
        safe_name = secure_filename(filename)
        # evitar colisiones
        base, ext = os.path.splitext(safe_name)
        candidate = safe_name
        i = 1
        while os.path.exists(os.path.join(target, candidate)):
            candidate = f"{base}_{i}{ext}"
            i += 1
        path = os.path.join(target, candidate)
        f.save(path)
        # registrar en DB (tabla: siniestro_images)
        try:
            cur.execute(
                "INSERT INTO siniestro_images (siniestro_id, filename) VALUES (?, ?)",
                (siniestro_id, candidate),
            )
        except Exception:
            # si la tabla no existe, intentamos crearla y repetir
            cur.execute("""
                CREATE TABLE IF NOT EXISTS siniestro_images (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    siniestro_id INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    FOREIGN KEY (siniestro_id) REFERENCES siniestros(id) ON DELETE CASCADE
                )
            """)
            cur.execute(
                "INSERT INTO siniestro_images (siniestro_id, filename) VALUES (?, ?)",
                (siniestro_id, candidate),
            )
    c.commit()
    c.close()
@app.route("/registrar", methods=["GET","POST"])
@login_required
def registrar():
    if request.method == "POST":
        fecha = request.form.get("fecha","").strip()
        lugar = request.form.get("lugar","").strip()
        tipo = request.form.get("tipo","").strip()
        chasis = request.form.get("chasis","").strip()
        if not all([fecha,lugar,tipo,chasis]):
            flash("Completá todos los campos.")
            return redirect(request.url)
        c = conn()
        cur = c.execute("INSERT INTO siniestros (fecha,lugar,tipo,chasis) VALUES (?,?,?,?)",
                        (fecha,lugar,tipo,chasis))
        sid = cur.lastrowid
        c.commit(); c.close()
        save_images(request.files.getlist("images"), sid)
        flash("Siniestro registrado.")
        return redirect(url_for("index"))
    return render_template("registrar.html")

@app.route("/editar/<int:id>", methods=["GET","POST"])
@login_required
def editar(id):
    c = conn()
    s = c.execute("SELECT * FROM siniestros WHERE id=?", (id,)).fetchone()
    if not s:
        c.close(); flash("Siniestro no encontrado."); return redirect(url_for("index"))
    if request.method == "POST":
        fecha = request.form.get("fecha","").strip()
        lugar = request.form.get("lugar","").strip()
        tipo = request.form.get("tipo","").strip()
        chasis = request.form.get("chasis","").strip()
        if not all([fecha,lugar,tipo,chasis]):
            flash("Completá todos los campos."); return redirect(request.url)
        c.execute("UPDATE siniestros SET fecha=?, lugar=?, tipo=?, chasis=? WHERE id=?",
                  (fecha,lugar,tipo,chasis,id))
        c.commit()
        # eliminar marcadas
        for img_id in request.form.getlist("delete_image_ids"):
            try:
                img_id_i = int(img_id)
                img = c.execute("SELECT * FROM siniestro_images WHERE id=?", (img_id_i,)).fetchone()
                if img:
                    path = os.path.join(UPLOAD_FOLDER, img["filename"])
                    if os.path.exists(path):
                        try: os.remove(path)
                        except: pass
                    c.execute("DELETE FROM siniestro_images WHERE id=?", (img_id_i,))
            except: pass
        c.commit()
        # agregar nuevas
        save_images(request.files.getlist("images"), id)
        c.close(); flash("Cambios guardados."); return redirect(url_for("index"))
    images = c.execute("SELECT * FROM siniestro_images WHERE siniestro_id=? ORDER BY id ASC", (id,)).fetchall()
    c.close()
    return render_template("editar.html", s=s, images=images)

@app.route("/eliminar/<int:id>", methods=["POST"])
@login_required
def eliminar(id):
    c = conn()
    imgs = c.execute("SELECT * FROM siniestro_images WHERE siniestro_id=?", (id,)).fetchall()
    for img in imgs:
        path = os.path.join(UPLOAD_FOLDER, img["filename"])
        if os.path.exists(path):
            try: os.remove(path)
            except: pass
    folder = os.path.join(UPLOAD_FOLDER, str(id))
    if os.path.isdir(folder):
        try: shutil.rmtree(folder)
        except: pass
    c.execute("DELETE FROM siniestro_images WHERE siniestro_id=?", (id,))
    c.execute("DELETE FROM siniestros WHERE id=?", (id,))
    c.commit(); c.close()
    flash("Siniestro eliminado.")
    return redirect(url_for("index"))

@app.route("/uploads/<path:filename>")
@login_required
def uploads(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
