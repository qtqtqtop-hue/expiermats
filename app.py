"""مخزن الصلاحية - شركة الريان (Flask)."""
import csv, io, json, math, os, secrets, sqlite3, tempfile, time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import click
from flask import Flask, abort, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BASE = Path(__file__).resolve().parent
FIELDS = ["name", "code", "qty", "place", "exp"]
LABELS = ["اسم المادة", "الرمز / الوجبة", "الكمية", "موقع الخزن", "تاريخ الانتهاء"]
STATES = {"bad": "منتهية", "warn": "قريبة", "ok": "صالحة"}
INSERT = "INSERT INTO items(name,code,qty,place,exp) VALUES(?,?,?,?,?)"
MAX_FAILS, LOCK_SECONDS = 5, 15 * 60
DUMMY_HASH = generate_password_hash(secrets.token_hex(16))


def secret_key():
    """مفتاح سري يُولَّد مرة واحدة على الخادم ولا يُرفع إلى GitHub."""
    path = BASE / "secret_key"
    try:
        with open(path, "x") as f:
            os.chmod(path, 0o600)
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text().strip()


app = Flask(__name__)
app.config.update(
    DB=BASE / "inventory.db",
    USERS_DB=BASE / "users.db",  # منفصلة كي لا تخرج كلمات السر مع النسخة الاحتياطية
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("LOCAL_HTTP") != "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    MAX_FORM_MEMORY_SIZE=2 * 1024 * 1024,
)


def query(db, sql, args=()):
    con = sqlite3.connect(app.config[db], timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            return con.execute(sql, args).fetchall()
    finally:
        con.close()


def init_db():
    query("DB", "CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT, qty REAL, place TEXT, exp TEXT NOT NULL)")
    query("USERS_DB", "CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, hash TEXT NOT NULL)")
    query("USERS_DB", "CREATE TABLE IF NOT EXISTS fails(who TEXT, at REAL)")


def today():
    return datetime.now(ZoneInfo("Asia/Baghdad")).date()


def rows(days, q="", only=""):
    out = []
    for r in query("DB", "SELECT * FROM items ORDER BY exp"):
        d = {k: "" if r[k] is None else r[k] for k in r.keys()}
        d["left"] = (date.fromisoformat(d["exp"]) - today()).days
        d["state"] = "bad" if d["left"] <= 0 else "warn" if d["left"] <= days else "ok"
        if q.lower() in f"{d['name']} {d['code']} {d['place']}".lower() and only in ("", d["state"]):
            out.append(d)
    return out


def clean(data):
    v = [str(data.get(k, "")).strip() for k in FIELDS]
    if not v[0]:
        raise ValueError("name")
    v[2] = float(v[2] or 0)
    if not math.isfinite(v[2]):
        raise ValueError("qty")
    v[4] = date.fromisoformat(v[4]).isoformat()
    return v


def get_days():
    try:
        return max(1, min(int(request.args.get("days") or 30), 36500))
    except ValueError:
        abort(400)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def protect():
    if request.endpoint == "static":
        return
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            abort(400)
    if request.endpoint == "login":
        return
    user = query("USERS_DB", "SELECT hash FROM users WHERE name=?", (session.get("user", ""),))
    # تغيير كلمة السر أو حذف المستخدم ينهي جلساته
    if not user or session.get("stamp") != user[0]["hash"][-16:]:
        session.clear()
        return redirect(url_for("login"))


@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; form-action 'self'"
    if request.endpoint != "static":
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(400)
def bad_request(_):
    return "طلب أو بيانات غير صالحة. ارجع للصفحة السابقة، حدّثها وحاول مرة أخرى.", 400


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        name = request.form.get("user", "").strip()
        ip = request.headers.get("X-Real-IP", request.remote_addr)  # PythonAnywhere
        who, now = f"{ip}|{name}", time.time()
        query("USERS_DB", "DELETE FROM fails WHERE at<?", (now - LOCK_SECONDS,))
        if query("USERS_DB", "SELECT COUNT(*) n FROM fails WHERE who=?", (who,))[0]["n"] >= MAX_FAILS:
            error = "محاولات كثيرة. انتظر ربع ساعة ثم حاول."
        else:
            user = query("USERS_DB", "SELECT hash FROM users WHERE name=?", (name,))
            ok = check_password_hash(user[0]["hash"] if user else DUMMY_HASH, request.form.get("password", ""))
            if user and ok:
                query("USERS_DB", "DELETE FROM fails WHERE who=?", (who,))
                session.clear()
                session.permanent = True
                session.update(user=name, stamp=user[0]["hash"][-16:])
                return redirect(url_for("index"))
            query("USERS_DB", "INSERT INTO fails VALUES(?,?)", (who, now))
            error = "اسم المستخدم أو كلمة السر غير صحيحة."
    return render_template("login.html", error=error)


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
def index():
    days, q, only = get_days(), request.args.get("q", ""), request.args.get("only", "")
    everything = rows(days)
    bad = sum(r["state"] == "bad" for r in everything)
    warn = sum(r["state"] == "warn" for r in everything)
    edit = next((r for r in everything if str(r["id"]) == request.args.get("edit")), {})
    cards = [("", "كل المواد", len(everything)), ("bad", "منتهية", bad),
             ("warn", "قريبة الانتهاء", warn), ("ok", "صالحة", len(everything) - bad - warn)]
    return render_template("index.html", items=rows(days, q, only), edit=edit, cards=cards, bad=bad,
                           warn=warn, days=days, q=q, only=only, fields=list(zip(FIELDS, LABELS)),
                           states=STATES, today=today())


@app.post("/save")
def save():
    try:
        values = clean(request.form)
    except ValueError:
        abort(400)
    if request.form.get("id"):
        query("DB", "UPDATE items SET name=?,code=?,qty=?,place=?,exp=? WHERE id=?", values + [request.form["id"]])
    else:
        query("DB", INSERT, values)
    return redirect(url_for("index"), 303)


@app.post("/delete")
def delete():
    query("DB", "DELETE FROM items WHERE id=?", (request.form.get("id"),))
    return redirect(url_for("index"), 303)


@app.post("/import")
def import_json():
    try:
        values = [clean(i) for i in json.loads(request.form["data"])]
    except (ValueError, KeyError, TypeError, AttributeError):
        abort(400)
    con = sqlite3.connect(app.config["DB"], timeout=10)
    try:
        with con:  # إما أن تضاف كلها أو لا يضاف شيء
            con.executemany(INSERT, values)
    finally:
        con.close()
    return redirect(url_for("index"), 303)


@app.get("/report.csv")
def report():
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(LABELS + ["الأيام المتبقية", "الحالة"])
    for r in rows(get_days()):
        cells = [str(r[k]) for k in FIELDS]
        # منع تنفيذ النص كمعادلة داخل Excel
        cells = ["'" + c if c.startswith(("=", "+", "-", "@", "\t", "\r")) else c for c in cells]
        w.writerow(cells + [r["left"], STATES[r["state"]]])
    return send_file(io.BytesIO(out.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                     as_attachment=True, download_name=f"report-{today()}.csv")


@app.get("/backup")
def backup():
    with tempfile.TemporaryDirectory() as tmp:
        src = sqlite3.connect(app.config["DB"])
        dst = sqlite3.connect(Path(tmp) / "b.db")
        src.backup(dst)
        src.close()
        dst.close()
        data = (Path(tmp) / "b.db").read_bytes()
    return send_file(io.BytesIO(data), mimetype="application/octet-stream",
                     as_attachment=True, download_name=f"inventory-{today()}.db")


@app.cli.command("set-password")
@click.argument("name")
def set_password(name):
    """إضافة مستخدم أو تغيير كلمة سره: flask --app app set-password admin"""
    password = click.prompt("كلمة السر", hide_input=True, confirmation_prompt=True)
    if len(password) < 10:
        raise click.ClickException("استخدم 10 أحرف على الأقل")
    query("USERS_DB", "INSERT OR REPLACE INTO users VALUES(?,?)", (name.strip(), generate_password_hash(password)))
    click.echo("تم الحفظ")


init_db()
