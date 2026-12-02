#!/usr/bin/env python3
"""高项刷题 - 一个极简的章节练习 / 错题本 Web 应用。"""
import json
import math
import os
import secrets
import sqlite3
from datetime import timedelta
from functools import wraps

from flask import Flask, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(BASE_DIR)
SEED_PATH = os.path.join(BASE_DIR, "seed", "questions.json")


def load_env_file():
    """Load .env without extra dependencies (existing env wins)."""
    for path in (os.path.join(PROJECT_DIR, ".env"), os.path.join(os.getcwd(), ".env")):
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key, value = key.strip(), value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                os.environ.setdefault(key, value)
        return


load_env_file()


def required_env(name):
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"缺少环境变量 {name}，请检查 .env 文件")
    return value


DB_PATH = os.environ.get("DB_PATH") or os.path.join(PROJECT_DIR, "appdata", "quiz.db")
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config.update(
    SECRET_KEY=SECRET_KEY,
    SESSION_COOKIE_NAME="rkgx_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=1024 * 1024,
)
app.json.ensure_ascii = False

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS chapters (
    number INTEGER PRIMARY KEY,
    title TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chapter INTEGER NOT NULL REFERENCES chapters(number),
    section TEXT NOT NULL DEFAULT '',
    section_title TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    number INTEGER,
    stem TEXT NOT NULL,
    option_a TEXT NOT NULL,
    option_b TEXT NOT NULL,
    option_c TEXT NOT NULL,
    option_d TEXT NOT NULL,
    answer TEXT NOT NULL,
    analysis TEXT NOT NULL DEFAULT '',
    page INTEGER,
    image_file TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_questions_chapter ON questions(chapter);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    choice TEXT NOT NULL,
    correct INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id, question_id);
CREATE TABLE IF NOT EXISTS wrong_questions (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    wrong_count INTEGER NOT NULL DEFAULT 1,
    last_wrong_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, question_id)
);
"""


def connect():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def seed_users(conn):
    specs = [
        (required_env("ADMIN_USERNAME"), required_env("ADMIN_PASSWORD"), "admin"),
        (required_env("USER1_USERNAME"), required_env("USER1_PASSWORD"), "user"),
        (required_env("USER2_USERNAME"), required_env("USER2_PASSWORD"), "user"),
    ]
    usernames = [s[0] for s in specs]
    if len(set(usernames)) != len(usernames):
        raise RuntimeError("ADMIN/USER1/USER2 的用户名不能重复")
    for username, password, role in specs:
        conn.execute(
            """INSERT INTO users(username, password_hash, role) VALUES(?,?,?)
               ON CONFLICT(username) DO UPDATE SET
                 password_hash=excluded.password_hash,
                 role=excluded.role""",
            (username, generate_password_hash(password, method="pbkdf2:sha256:600000"), role),
        )
    conn.commit()


def seed_questions(conn, force=False):
    with open(SEED_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    chapters = data.get("chapters", [])
    questions = data.get("questions", [])

    if force:
        conn.execute("DELETE FROM meta WHERE key='questions_seeded'")
        conn.execute("DELETE FROM wrong_questions")
        conn.execute("DELETE FROM attempts")
        conn.execute("DELETE FROM questions")
        conn.execute("DELETE FROM chapters")
        conn.commit()

    if conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0] == 0:
        conn.executemany(
            "INSERT OR IGNORE INTO chapters(number, title) VALUES(?,?)",
            [(c["number"], c["title"]) for c in chapters],
        )
        conn.commit()

    seeded = conn.execute("SELECT value FROM meta WHERE key='questions_seeded'").fetchone()
    if force or (seeded is None and conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0):
        rows = []
        for q in questions:
            options = q.get("options") or {}
            if not all(options.get(k) for k in "ABCD"):
                continue
            rows.append((
                q["id"], q["chapter"], q.get("section", ""), q.get("section_title", ""),
                q.get("source", ""), q.get("number"), q.get("stem", ""),
                options["A"], options["B"], options["C"], options["D"],
                q.get("answer", ""), q.get("analysis", ""), q.get("page"),
                q.get("image_file") or "",
            ))
        conn.executemany(
            """INSERT INTO questions(id, chapter, section, section_title, source, number,
                                     stem, option_a, option_b, option_c, option_d,
                                     answer, analysis, page, image_file)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        conn.execute(
            "INSERT INTO meta(key, value) VALUES('questions_seeded','1') "
            "ON CONFLICT(key) DO UPDATE SET value='1'"
        )
        conn.commit()
        app.logger.warning("已导入 %s 道题目", len(rows))


def init_db():
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        seed_users(conn)
        seed_questions(conn, force=os.environ.get("RESEED_QUESTIONS") == "1")
    finally:
        conn.close()


init_db()


@app.after_request
def api_no_cache(resp):
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------- helpers
def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return get_db().execute(
        "SELECT id, username, role FROM users WHERE id=?", (uid,)
    ).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return jsonify(error="请先登录"), 401
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify(error="请先登录"), 401
        if user["role"] != "admin":
            return jsonify(error="仅管理员可操作"), 403
        return view(*args, **kwargs)

    return wrapped


def option_map(row):
    options = {}
    for letter in "abcd":
        value = row["option_" + letter]
        if value:
            options[letter.upper()] = value
    return options


def serialize_question(row, with_answer=False):
    item = {
        "id": row["id"],
        "chapter": row["chapter"],
        "chapter_title": row["chapter_title"] if "chapter_title" in row.keys() else None,
        "section": row["section"] or "",
        "section_title": row["section_title"] or "",
        "source": row["source"] or "",
        "number": row["number"],
        "stem": row["stem"],
        "options": option_map(row),
        "image_url": ("/static/images/" + row["image_file"]) if row["image_file"] else None,
    }
    if with_answer:
        item["answer"] = row["answer"]
        item["analysis"] = row["analysis"] or ""
        item["page"] = row["page"]
        item["image_file"] = row["image_file"] or ""
    return item


def user_stats(uid):
    db = get_db()
    attempts = db.execute(
        "SELECT COUNT(*) total, COALESCE(SUM(correct),0) correct FROM attempts WHERE user_id=?",
        (uid,),
    ).fetchone()
    wrong = db.execute(
        "SELECT COUNT(*) FROM wrong_questions WHERE user_id=?", (uid,)
    ).fetchone()[0]
    questions = db.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    total = attempts["total"]
    return {
        "attempts": total,
        "correct": attempts["correct"],
        "accuracy": round(attempts["correct"] * 100.0 / total, 1) if total else 0,
        "wrong": wrong,
        "questions": questions,
    }


# ---------------------------------------------------------------- auth
@app.post("/api/login")
def api_login():
    data = json_body()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if len(username) > 100 or len(password) > 200:
        return jsonify(error="用户名或密码错误"), 401
    row = get_db().execute(
        "SELECT id, username, role, password_hash FROM users WHERE username=?", (username,)
    ).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        return jsonify(error="用户名或密码错误"), 401
    session.clear()
    session.permanent = True
    session["uid"] = row["id"]
    return jsonify(user={"id": row["id"], "username": row["username"], "role": row["role"]})


@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/session")
def api_session():
    user = current_user()
    if user is None:
        return jsonify(user=None)
    return jsonify(
        user={"id": user["id"], "username": user["username"], "role": user["role"]},
        stats=user_stats(user["id"]),
    )


@app.get("/api/me")
@login_required
def api_me():
    user = current_user()
    return jsonify(
        user={"id": user["id"], "username": user["username"], "role": user["role"]},
        stats=user_stats(user["id"]),
    )


# ---------------------------------------------------------------- study
@app.get("/api/chapters")
@login_required
def api_chapters():
    uid = current_user()["id"]
    db = get_db()
    rows = db.execute(
        """SELECT c.number, c.title, COUNT(q.id) AS total
           FROM chapters c LEFT JOIN questions q ON q.chapter = c.number
           GROUP BY c.number, c.title ORDER BY c.number"""
    ).fetchall()
    answered = {
        r[0]: r[1]
        for r in db.execute(
            """SELECT q.chapter, COUNT(DISTINCT a.question_id)
               FROM attempts a JOIN questions q ON q.id = a.question_id
               WHERE a.user_id=? GROUP BY q.chapter""",
            (uid,),
        )
    }
    wrong = {
        r[0]: r[1]
        for r in db.execute(
            """SELECT q.chapter, COUNT(*)
               FROM wrong_questions w JOIN questions q ON q.id = w.question_id
               WHERE w.user_id=? GROUP BY q.chapter""",
            (uid,),
        )
    }
    chapters = []
    for row in rows:
        number = row["number"]
        chapters.append({
            "number": number,
            "title": row["title"],
            "total": row["total"],
            "answered": answered.get(number, 0),
            "wrong": wrong.get(number, 0),
        })
    return jsonify(chapters=chapters)


@app.get("/api/quiz")
@login_required
def api_quiz():
    uid = current_user()["id"]
    db = get_db()
    chapter = request.args.get("chapter", type=int)
    mode = request.args.get("mode", "seq")
    if mode not in ("seq", "random", "wrong"):
        mode = "seq"
    limit = request.args.get("limit", type=int)

    if mode == "wrong":
        sql = """SELECT q.*, w.wrong_count, w.last_wrong_at, c.title AS chapter_title
                 FROM wrong_questions w JOIN questions q ON q.id = w.question_id
                 LEFT JOIN chapters c ON c.number = q.chapter
                 WHERE w.user_id=?"""
        params = [uid]
    else:
        sql = """SELECT q.*, NULL AS wrong_count, NULL AS last_wrong_at, c.title AS chapter_title
                 FROM questions q LEFT JOIN chapters c ON c.number = q.chapter
                 WHERE 1=1"""
        params = []
    if chapter:
        sql += " AND q.chapter=?"
        params.append(chapter)
    if mode == "random":
        sql += " ORDER BY RANDOM()"
    elif mode == "wrong":
        sql += " ORDER BY w.last_wrong_at DESC, q.id"
    else:
        sql += " ORDER BY q.chapter, q.id"
    if limit and 0 < limit <= 500:
        sql += " LIMIT ?"
        params.append(limit)

    questions = []
    for row in db.execute(sql, params):
        item = serialize_question(row)
        if mode == "wrong":
            item["wrong_count"] = row["wrong_count"]
            item["last_wrong_at"] = row["last_wrong_at"]
        questions.append(item)

    chapter_info = None
    if chapter:
        row = db.execute("SELECT number, title FROM chapters WHERE number=?", (chapter,)).fetchone()
        if row:
            chapter_info = {"number": row["number"], "title": row["title"]}
    return jsonify(questions=questions, count=len(questions), chapter=chapter_info, mode=mode)


@app.post("/api/answer")
@login_required
def api_answer():
    uid = current_user()["id"]
    db = get_db()
    data = json_body()
    try:
        qid = int(data.get("question_id"))
    except (TypeError, ValueError):
        return jsonify(error="题目参数错误"), 400
    choice = str(data.get("choice", "")).strip().upper()
    row = db.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if row is None:
        return jsonify(error="题目不存在"), 404
    if choice not in option_map(row):
        return jsonify(error="选项无效"), 400

    correct = choice == row["answer"]
    db.execute(
        "INSERT INTO attempts(user_id, question_id, choice, correct) VALUES(?,?,?,?)",
        (uid, qid, choice, 1 if correct else 0),
    )
    mastered = False
    if correct:
        cur = db.execute(
            "DELETE FROM wrong_questions WHERE user_id=? AND question_id=?", (uid, qid)
        )
        mastered = cur.rowcount > 0
    else:
        db.execute(
            """INSERT INTO wrong_questions(user_id, question_id, wrong_count, last_wrong_at)
               VALUES(?,?,1,datetime('now'))
               ON CONFLICT(user_id, question_id) DO UPDATE SET
                 wrong_count = wrong_count + 1,
                 last_wrong_at = datetime('now')""",
            (uid, qid),
        )
    db.commit()
    return jsonify(
        correct=correct,
        answer=row["answer"],
        analysis=row["analysis"] or "",
        mastered=mastered,
    )


# ---------------------------------------------------------------- wrong book
@app.get("/api/wrong")
@login_required
def api_wrong():
    uid = current_user()["id"]
    chapter = request.args.get("chapter", type=int)
    sql = """SELECT q.*, c.title AS chapter_title, w.wrong_count, w.last_wrong_at
             FROM wrong_questions w JOIN questions q ON q.id = w.question_id
             LEFT JOIN chapters c ON c.number = q.chapter
             WHERE w.user_id=?"""
    params = [uid]
    if chapter:
        sql += " AND q.chapter=?"
        params.append(chapter)
    sql += " ORDER BY w.last_wrong_at DESC, q.id"
    items = []
    for row in get_db().execute(sql, params):
        item = serialize_question(row, with_answer=True)
        item["wrong_count"] = row["wrong_count"]
        item["last_wrong_at"] = row["last_wrong_at"]
        items.append(item)
    return jsonify(questions=items, count=len(items))


@app.delete("/api/wrong/<int:qid>")
@login_required
def api_wrong_remove(qid):
    uid = current_user()["id"]
    db = get_db()
    cur = db.execute(
        "DELETE FROM wrong_questions WHERE user_id=? AND question_id=?", (uid, qid)
    )
    db.commit()
    if cur.rowcount == 0:
        return jsonify(error="错题不存在"), 404
    return jsonify(ok=True)


# ---------------------------------------------------------------- admin
def read_question_payload(data):
    errors = []
    try:
        chapter = int(data.get("chapter"))
    except (TypeError, ValueError):
        chapter = 0
    if not chapter:
        errors.append("请选择章节")
    stem = str(data.get("stem", "")).strip()
    raw_options = data.get("options")
    if not isinstance(raw_options, dict):
        raw_options = {}
    options = {key: str(raw_options.get(key, "")).strip() for key in "ABCD"}
    answer = str(data.get("answer", "")).strip().upper()
    if not stem:
        errors.append("题干不能为空")
    if len(stem) > 5000:
        errors.append("题干过长")
    for key, value in options.items():
        if not value:
            errors.append(f"选项 {key} 不能为空")
        elif len(value) > 1000:
            errors.append(f"选项 {key} 过长")
    if answer not in options:
        errors.append("答案必须是 A-D 之一")
    analysis = str(data.get("analysis", "")).strip()
    if len(analysis) > 20000:
        errors.append("解析过长")
    number = data.get("number")
    if number in ("", None):
        number = None
    else:
        try:
            number = int(number)
        except (TypeError, ValueError):
            errors.append("题号必须是整数")
            number = None
    return {
        "chapter": chapter,
        "section": str(data.get("section", "")).strip()[:30],
        "section_title": str(data.get("section_title", "")).strip()[:100],
        "source": str(data.get("source", "")).strip()[:100],
        "number": number,
        "stem": stem,
        "options": options,
        "answer": answer,
        "analysis": analysis,
    }, errors


def require_chapter(chapter):
    return get_db().execute(
        "SELECT 1 FROM chapters WHERE number=?", (chapter,)
    ).fetchone() is not None


@app.get("/api/admin/questions")
@admin_required
def api_admin_questions():
    db = get_db()
    chapter = request.args.get("chapter", type=int)
    keyword = (request.args.get("q") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))
    size = min(50, max(5, request.args.get("size", 20, type=int)))
    where, params = ["1=1"], []
    if chapter:
        where.append("q.chapter=?")
        params.append(chapter)
    if keyword:
        where.append("(q.stem LIKE ? OR q.analysis LIKE ? OR q.source LIKE ?)")
        like = f"%{keyword}%"
        params.extend([like, like, like])
    clause = " AND ".join(where)
    total = db.execute(
        f"SELECT COUNT(*) FROM questions q WHERE {clause}", params
    ).fetchone()[0]
    rows = db.execute(
        f"""SELECT q.*, c.title AS chapter_title FROM questions q
            LEFT JOIN chapters c ON c.number = q.chapter
            WHERE {clause} ORDER BY q.chapter, q.id LIMIT ? OFFSET ?""",
        params + [size, (page - 1) * size],
    ).fetchall()
    return jsonify(
        items=[serialize_question(r, with_answer=True) for r in rows],
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@app.post("/api/admin/questions")
@admin_required
def api_admin_create():
    payload, errors = read_question_payload(json_body())
    if payload["chapter"] and not require_chapter(payload["chapter"]):
        errors.append("章节不存在")
    if errors:
        return jsonify(error="；".join(errors)), 400
    db = get_db()
    opts = payload["options"]
    cur = db.execute(
        """INSERT INTO questions(chapter, section, section_title, source, number, stem,
                                 option_a, option_b, option_c, option_d, answer, analysis)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (payload["chapter"], payload["section"], payload["section_title"],
         payload["source"], payload["number"], payload["stem"],
         opts["A"], opts["B"], opts["C"], opts["D"],
         payload["answer"], payload["analysis"]),
    )
    db.commit()
    row = db.execute(
        """SELECT q.*, c.title AS chapter_title FROM questions q
           LEFT JOIN chapters c ON c.number = q.chapter WHERE q.id=?""",
        (cur.lastrowid,),
    ).fetchone()
    return jsonify(question=serialize_question(row, with_answer=True)), 201


@app.put("/api/admin/questions/<int:qid>")
@admin_required
def api_admin_update(qid):
    db = get_db()
    if db.execute("SELECT 1 FROM questions WHERE id=?", (qid,)).fetchone() is None:
        return jsonify(error="题目不存在"), 404
    payload, errors = read_question_payload(json_body())
    if payload["chapter"] and not require_chapter(payload["chapter"]):
        errors.append("章节不存在")
    if errors:
        return jsonify(error="；".join(errors)), 400
    opts = payload["options"]
    db.execute(
        """UPDATE questions SET chapter=?, section=?, section_title=?, source=?, number=?,
                               stem=?, option_a=?, option_b=?, option_c=?, option_d=?,
                               answer=?, analysis=?, updated_at=datetime('now')
           WHERE id=?""",
        (payload["chapter"], payload["section"], payload["section_title"],
         payload["source"], payload["number"], payload["stem"],
         opts["A"], opts["B"], opts["C"], opts["D"],
         payload["answer"], payload["analysis"], qid),
    )
    db.commit()
    row = db.execute(
        """SELECT q.*, c.title AS chapter_title FROM questions q
           LEFT JOIN chapters c ON c.number = q.chapter WHERE q.id=?""",
        (qid,),
    ).fetchone()
    return jsonify(question=serialize_question(row, with_answer=True))


@app.delete("/api/admin/questions/<int:qid>")
@admin_required
def api_admin_delete(qid):
    db = get_db()
    cur = db.execute("DELETE FROM questions WHERE id=?", (qid,))
    db.commit()
    if cur.rowcount == 0:
        return jsonify(error="题目不存在"), 404
    return jsonify(ok=True)


@app.get("/api/health")
def api_health():
    try:
        count = get_db().execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        return jsonify(ok=True, questions=count)
    except Exception:
        return jsonify(ok=False), 500


@app.get("/")
def index():
    return app.send_static_file("index.html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("APP_PORT", "8090")), debug=False)
