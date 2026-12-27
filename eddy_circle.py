"""EDDY CIRCLE - social media app by Eddy Yung Media
Pydroid 3: Pip > install flask, press Run, open http://127.0.0.1:5000
"""
import os, re, sqlite3, secrets
from flask import (Flask, g, request, session, redirect, url_for, flash,
                   abort, render_template, send_from_directory)
from jinja2 import DictLoader
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "eddy_circle.db")
UPLOADS = os.path.join(BASE, "circle_uploads")
os.makedirs(UPLOADS, exist_ok=True)

KEY = os.path.join(BASE, "circle_secret.key")
if not os.path.exists(KEY):
    with open(KEY, "w") as f:
        f.write(secrets.token_hex(32))

app = Flask(__name__)
with open(KEY) as f:
    app.secret_key = f.read()
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE,
 password TEXT, bio TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, user_id INTEGER,
 body TEXT, image TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS likes(user_id INTEGER, post_id INTEGER,
 UNIQUE(user_id, post_id));
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, user_id INTEGER,
 post_id INTEGER, body TEXT);
CREATE TABLE IF NOT EXISTS follows(follower INTEGER, followed INTEGER,
 UNIQUE(follower, followed));
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.db.close()

def q(sql, *a):
    return db().execute(sql, a).fetchall()

def run(sql, *a):
    db().execute(sql, a)
    db().commit()

def back():
    return redirect(request.referrer or url_for("home"))

@app.before_request
def guard():
    g.user = None
    if "uid" in session:
        rows = q("SELECT * FROM users WHERE id=?", session["uid"])
        g.user = rows[0] if rows else None
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)
    if not g.user and request.endpoint != "auth":
        return redirect(url_for("auth"))

def get_posts(where="1", *a):
    posts = [dict(r) for r in q(f"""SELECT p.*, u.username,
      (SELECT COUNT(*) FROM likes WHERE post_id=p.id) likes,
      EXISTS(SELECT 1 FROM likes WHERE post_id=p.id AND user_id=?) liked
      FROM posts p JOIN users u ON u.id=p.user_id WHERE {where}
      ORDER BY p.id DESC LIMIT 50""", g.user["id"], *a)]
    for p in posts:
        p["comments"] = q("""SELECT c.body, u.username FROM comments c
          JOIN users u ON u.id=c.user_id WHERE post_id=? ORDER BY c.id""", p["id"])
    return posts

@app.route("/auth", methods=["GET", "POST"])
def auth():
    if request.method == "POST":
        name = "_".join(request.form["username"].lower().split())
        pw = request.form["password"]
        found = q("SELECT * FROM users WHERE username=?", name)
        if request.form["action"] == "join":
            if found:
                flash("That username is taken. Try another.")
            elif not re.fullmatch(r"[a-z0-9][a-z0-9_.]{2,19}", name):
                flash("Username: 3-20 characters, starting with a letter or number. "
                      "Use letters, numbers, spaces, _ or . (no @).")
            elif len(pw) < 6:
                flash("Your password needs at least 6 characters.")
            else:
                run("INSERT INTO users(username,password) VALUES(?,?)",
                    name, generate_password_hash(pw))
                found = q("SELECT * FROM users WHERE username=?", name)
                session["uid"] = found[0]["id"]
                return redirect(url_for("home"))
        elif found and check_password_hash(found[0]["password"], pw):
            session["uid"] = found[0]["id"]
            return redirect(url_for("home"))
        else:
            flash("Wrong username or password.")
    return render_template("auth.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth"))

@app.route("/")
def home():
    me = g.user["id"]
    return render_template("feed.html", title="Your circle", compose=True,
        posts=get_posts("p.user_id=? OR p.user_id IN "
                        "(SELECT followed FROM follows WHERE follower=?)", me, me))

@app.route("/explore")
def explore():
    term = request.args.get("q", "").strip()
    people = q("SELECT * FROM users WHERE username LIKE ? AND id!=? LIMIT 20",
               f"%{term}%", g.user["id"])
    return render_template("feed.html", title="Explore", search=True, term=term,
        people=people, posts=get_posts("p.body LIKE ?", f"%{term}%"))

@app.post("/post")
def post():
    body = request.form.get("body", "").strip()[:500]
    pic, image = request.files.get("image"), None
    if pic and pic.filename:
        ext = pic.filename.rsplit(".", 1)[-1].lower()
        if ext not in ("jpg", "jpeg", "png", "gif", "webp"):
            flash("Choose a JPG, PNG, GIF or WEBP picture.")
            return back()
        image = f"{secrets.token_hex(8)}.{ext}"
        pic.save(os.path.join(UPLOADS, image))
    if body or image:
        run("INSERT INTO posts(user_id,body,image) VALUES(?,?,?)",
            g.user["id"], body, image)
    return back()

@app.route("/uploads/<name>")
def uploads(name):
    return send_from_directory(UPLOADS, name)

@app.post("/like/<int:pid>")
def like(pid):
    a = (g.user["id"], pid)
    if q("SELECT 1 FROM likes WHERE user_id=? AND post_id=?", *a):
        run("DELETE FROM likes WHERE user_id=? AND post_id=?", *a)
    else:
        run("INSERT INTO likes VALUES(?,?)", *a)
    return redirect((request.referrer or "/").split("#")[0] + f"#p{pid}")

@app.post("/comment/<int:pid>")
def comment(pid):
    body = request.form["body"].strip()[:300]
    if body:
        run("INSERT INTO comments(user_id,post_id,body) VALUES(?,?,?)",
            g.user["id"], pid, body)
    return redirect((request.referrer or "/").split("#")[0] + f"#p{pid}")

@app.post("/delete/<int:pid>")
def delete(pid):
    rows = q("SELECT image FROM posts WHERE id=? AND user_id=?", pid, g.user["id"])
    if rows:
        for table, col in (("posts", "id"), ("likes", "post_id"), ("comments", "post_id")):
            run(f"DELETE FROM {table} WHERE {col}=?", pid)
        if rows[0]["image"]:
            try:
                os.remove(os.path.join(UPLOADS, rows[0]["image"]))
            except OSError:
                pass
    return back()

@app.route("/u/<name>")
def profile(name):
    rows = q("SELECT * FROM users WHERE username=?", name)
    if not rows:
        abort(404)
    u = rows[0]
    count = lambda col: q(f"SELECT COUNT(*) n FROM follows WHERE {col}=?", u["id"])[0]["n"]
    return render_template("feed.html", title="@" + name, profile=u,
        followers=count("followed"), following=count("follower"),
        is_following=q("SELECT 1 FROM follows WHERE follower=? AND followed=?",
                       g.user["id"], u["id"]),
        posts=get_posts("p.user_id=?", u["id"]))

@app.post("/follow/<int:uid>")
def follow(uid):
    a = (g.user["id"], uid)
    if uid != g.user["id"]:
        if q("SELECT 1 FROM follows WHERE follower=? AND followed=?", *a):
            run("DELETE FROM follows WHERE follower=? AND followed=?", *a)
        else:
            run("INSERT INTO follows VALUES(?,?)", *a)
    return back()

@app.post("/bio")
def bio():
    run("UPDATE users SET bio=? WHERE id=?",
        request.form["bio"].strip()[:160], g.user["id"])
    return back()

LAYOUT = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Eddy Circle</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@500;800&family=Figtree:wght@400;600&display=swap" rel="stylesheet">
<style>
body{background:#f3f0fa;color:#21123a;font-family:Figtree,sans-serif;padding-bottom:90px}
h1,h2,.brand{font-family:'Bricolage Grotesque',sans-serif;font-weight:800}
a{color:#5b2bd9;text-decoration:none}
.top{background:#3b168f;color:#fff;padding:18px 0 46px;border-radius:0 0 32px 32px}
.wrap{max-width:600px;margin:auto;padding:0 14px}
.lift{margin-top:-30px}
.box{background:#fff;border-radius:22px;padding:16px;margin-bottom:14px;border:1px solid #e4ddf5}
.av{width:44px;height:44px;border-radius:50% 50% 50% 8px;background:#ffb52e;color:#21123a;display:inline-grid;place-items:center;font-weight:800;flex:none}
.btn{border-radius:99px;font-weight:600}
.btn-main{background:#5b2bd9;color:#fff}.btn-main:hover{background:#3b168f;color:#fff}
.form-control{border-radius:14px;border-color:#ddd4f3}
.liked{background:#ff4f7b;color:#fff}
.photo{width:100%;border-radius:16px;max-height:520px;object-fit:cover}
.dock{position:fixed;bottom:12px;left:50%;transform:translateX(-50%);background:#21123a;border-radius:99px;padding:8px;display:flex;gap:4px;z-index:9;white-space:nowrap}
.dock a{color:#fff;padding:9px 18px;border-radius:99px;font-weight:600}
.dock a.on{background:#ffb52e;color:#21123a}
p{overflow-wrap:anywhere}
</style></head><body>
<header class="top"><div class="wrap d-flex justify-content-between align-items-center">
<span class="brand fs-3">Eddy Circle</span>
{% if g.user %}<form method="post" action="/logout"><input type="hidden" name="csrf" value="{{session.csrf}}">
<button class="btn btn-sm btn-outline-light">Log out</button></form>{% endif %}
</div></header>
<main class="wrap lift">
{% for m in get_flashed_messages() %}<div class="alert alert-warning">{{m}}</div>{% endfor %}
{% block main %}{% endblock %}</main>
{% if g.user %}<nav class="dock">
<a href="/" class="{{'on' if request.path=='/'}}">Home</a>
<a href="/explore" class="{{'on' if request.path=='/explore'}}">Explore</a>
<a href="/u/{{g.user.username}}" class="{{'on' if request.path=='/u/'+g.user.username}}">Profile</a>
</nav>{% endif %}</body></html>"""

AUTH = """{% extends "layout.html" %}{% block main %}
<div class="box p-4"><h1>Find your people.</h1>
<p>Share moments, follow friends, join the conversation.</p>
<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
<input class="form-control mb-2" name="username" placeholder="Username" required>
<input class="form-control mb-3" type="password" name="password" placeholder="Password" required>
<p class="small text-muted">New here? Pick a username (3-20 characters, no @) and a password (6 or more), then tap Create account.</p>
<button class="btn btn-main w-100 mb-2" name="action" value="login">Log in</button>
<button class="btn btn-outline-dark w-100" name="action" value="join">Create account</button>
</form></div>{% endblock %}"""

FEED = """{% extends "layout.html" %}{% block main %}
{% set token %}<input type="hidden" name="csrf" value="{{session.csrf}}">{% endset %}
{% if compose %}<form class="box" method="post" action="/post" enctype="multipart/form-data">{{token}}
<textarea class="form-control mb-2" name="body" maxlength="500" rows="3" placeholder="What's happening, {{g.user.username}}?"></textarea>
<input class="form-control form-control-sm mb-2" type="file" name="image" accept="image/*">
<button class="btn btn-main w-100">Post</button></form>{% endif %}
{% if search %}<form class="box d-flex gap-2"><input class="form-control" name="q" value="{{term}}" placeholder="Search people and posts">
<button class="btn btn-main">Search</button></form>
{% if people %}<div class="box"><h2 class="fs-5">People</h2>{% for u in people %}
<a class="d-flex align-items-center gap-2 mb-2" href="/u/{{u.username}}"><span class="av">{{u.username[0]|upper}}</span>@{{u.username}}</a>{% endfor %}</div>{% endif %}{% endif %}
{% if profile %}<div class="box text-center"><span class="av fs-3">{{profile.username[0]|upper}}</span>
<h1 class="fs-3 mt-2">@{{profile.username}}</h1><p>{{profile.bio}}</p>
<p><b>{{followers}}</b> followers, <b>{{following}}</b> following</p>
{% if profile.id==g.user.id %}<form class="d-flex gap-2" method="post" action="/bio">{{token}}
<input class="form-control" name="bio" maxlength="160" value="{{profile.bio}}" placeholder="Write your bio">
<button class="btn btn-main">Save</button></form>
{% else %}<form method="post" action="/follow/{{profile.id}}">{{token}}
<button class="btn btn-main px-5">{{'Unfollow' if is_following else 'Follow'}}</button></form>{% endif %}</div>{% endif %}
{% for p in posts %}<article class="box" id="p{{p.id}}">
<div class="d-flex align-items-center gap-2 mb-2"><span class="av">{{p.username[0]|upper}}</span>
<div class="flex-grow-1"><a href="/u/{{p.username}}"><b>@{{p.username}}</b></a><br><small class="text-muted">{{p.created[:16]}} UTC</small></div>
{% if p.user_id==g.user.id %}<form method="post" action="/delete/{{p.id}}" onsubmit="return confirm('Delete this post?')">{{token}}
<button class="btn btn-sm btn-light">Delete</button></form>{% endif %}</div>
<p>{{p.body}}</p>
{% if p.image %}<img class="photo mb-2" src="/uploads/{{p.image}}" alt="Photo from {{p.username}}">{% endif %}
<form method="post" action="/like/{{p.id}}">{{token}}
<button class="btn btn-sm {{'liked' if p.liked else 'btn-light'}}">&#9829; {{p.likes}}</button></form>
{% for c in p.comments %}<div class="mt-2"><b>{{c.username}}</b> {{c.body}}</div>{% endfor %}
<form class="d-flex gap-2 mt-2" method="post" action="/comment/{{p.id}}">{{token}}
<input class="form-control form-control-sm" name="body" maxlength="300" placeholder="Add a comment" required>
<button class="btn btn-sm btn-main">Send</button></form></article>
{% else %}<div class="box text-center">No posts yet. Share your first one, or find people in Explore.</div>{% endfor %}
{% endblock %}"""

app.jinja_loader = DictLoader({"layout.html": LAYOUT, "auth.html": AUTH, "feed.html": FEED})

with sqlite3.connect(DB) as con:
    con.executescript(SCHEMA)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
