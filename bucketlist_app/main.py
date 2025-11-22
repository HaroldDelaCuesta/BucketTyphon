from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import math  # Needed for calculating total pages
from datetime import datetime

app = Flask(__name__)
app.secret_key = "secret_bucket_key"

# =========================================
# DATABASE SETUP
# =========================================
def init_db():
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            is_admin INTEGER DEFAULT 0,
            is_banned INTEGER DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bucketlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            place TEXT NOT NULL,
            category TEXT,
            done INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            place TEXT NOT NULL,
            tip TEXT NOT NULL,
            created TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    # Default admin
    cur.execute("SELECT * FROM users WHERE username='admin'")
    if not cur.fetchone():
        hashed = generate_password_hash("admin123")
        cur.execute("INSERT INTO users (username, password, is_admin) VALUES (?, ?, ?)",
                    ("admin", hashed, 1))
        print("✅ Default admin created → username: admin | password: admin123")
    conn.commit()
    conn.close()

init_db()

# =========================================
# AUTH ROUTES
# =========================================
@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("home"))
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        conn = sqlite3.connect("bucketlist.db")
        cur = conn.cursor()
        cur.execute("SELECT id, password, is_admin, is_banned FROM users WHERE username=?", (username,))
        user = cur.fetchone()
        conn.close()
        if not user:
            return render_template("login.html", error="User not found.")
        if user[3] == 1:
            return render_template("login.html", error="This account is banned.")
        if check_password_hash(user[1], password):
            session.update({"user_id": user[0], "username": username, "is_admin": bool(user[2])})
            return redirect(url_for("admin_dashboard" if user[2] else "home"))
        return render_template("login.html", error="Invalid password.")
    return render_template("login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        hashed = generate_password_hash(password)
        try:
            conn = sqlite3.connect("bucketlist.db")
            cur = conn.cursor()
            cur.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, hashed))
            conn.commit()
            conn.close()
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            return render_template("register.html", error="Username already exists.")
    return render_template("register.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/home")
def home():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return render_template("home.html", username=session["username"])

# =========================================
# BUCKET LIST
# =========================================
@app.route("/bucket")
def bucket():
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("SELECT id, title, place, category, done FROM bucketlist WHERE user_id=?", (session["user_id"],))
    items = cur.fetchall()
    conn.close()
    bucketlist = [{"id": i[0], "title": i[1], "place": i[2], "category": i[3], "done": bool(i[4])} for i in items]
    return render_template("bucket.html", bucketlist=bucketlist, username=session["username"])

@app.route("/bucket/add", methods=["POST"])
def add_bucket():
    if "user_id" not in session:
        return redirect(url_for("login"))
    title = request.form["title"]
    place = request.form["place"]
    category = request.form["category"]
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("INSERT INTO bucketlist (user_id, title, place, category) VALUES (?, ?, ?, ?)",
                (session["user_id"], title, place, category))
    conn.commit()
    conn.close()
    return redirect(url_for("bucket"))

# =========================================
# AI RECOMMENDATIONS (PAGINATION + SEARCH)
# =========================================
@app.route("/recommend")
def recommend():
    if "user_id" not in session:
        return redirect(url_for("login"))

    # 1. Get User Preferences
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT category FROM bucketlist WHERE user_id=?", (session["user_id"],))
    categories = [c[0] for c in cur.fetchall() if c[0]]
    conn.close()

    # 2. Determine Season
    month = datetime.now().month
    if month in [3, 4, 5]:
        season = "Summer"
    elif month in [6, 7, 8, 9, 10]:
        season = "Rainy"
    else:
        season = "Cool"

    # 3. Define the "AI" Database (Expanded List)
    # We create a master list of all possible recommendations first
    all_recs = [
        {"place": "El Nido, Palawan", "desc": "Limestone cliffs and hidden lagoons.", "tip": "Book Tour A and C for the best views.", "tags": ["Summer", "Nature", "Adventure"]},
        {"place": "Batanes", "desc": "Rolling hills and stone houses.", "tip": "Best visited in summer to avoid typhoons.", "tags": ["Summer", "Nature", "Relaxation"]},
        {"place": "Siargao Island", "desc": "The surfing capital of the Philippines.", "tip": "Cloud 9 is best for pros; try Jacking Horse for beginners.", "tags": ["Summer", "Adventure", "Beach"]},
        {"place": "Boracay", "desc": "World-famous white sand beaches.", "tip": "Station 1 is quiet; Station 2 is for parties.", "tags": ["Summer", "Relaxation", "Party"]},
        {"place": "Tagaytay City", "desc": "Cool breeze and Taal Volcano views.", "tip": "Try the Bulalo at Mahogany Market.", "tags": ["Rainy", "Cool", "Food"]},
        {"place": "Baguio City", "desc": "The Summer Capital with pine trees.", "tip": "Visit the Night Market for thrift finds.", "tags": ["Rainy", "Cool", "City"]},
        {"place": "Sagada", "desc": "Mountain province with hanging coffins.", "tip": "Wake up early for the Sea of Clouds at Kiltepan.", "tags": ["Cool", "Adventure", "Culture"]},
        {"place": "Cebu City", "desc": "Queen City of the South.", "tip": "Visit the Temple of Leah and Sirao Garden.", "tags": ["Cool", "City", "Food"]},
        {"place": "Bohol", "desc": "Home of Chocolate Hills and Tarsiers.", "tip": "Take the Loboc River Cruise for lunch.", "tags": ["Nature", "Relaxation"]},
        {"place": "Vigan, Ilocos Sur", "desc": "Historic Spanish colonial town.", "tip": "Ride a kalesa along Calle Crisologo at night.", "tags": ["Culture", "History"]},
        {"place": "Coron, Palawan", "desc": "Shipwrecks and crystal lakes.", "tip": "Bring your own snorkel gear for hygiene.", "tags": ["Nature", "Adventure"]},
        {"place": "Camiguin", "desc": "Island born of fire.", "tip": "Try the sweet Lanzones fruit in season.", "tags": ["Nature", "Relaxation"]},
        {"place": "Siquijor", "desc": "Mystical island with waterfalls.", "tip": "Swing into the water at Cambugahay Falls.", "tags": ["Adventure", "Nature"]},
        {"place": "Intramuros, Manila", "desc": "The Walled City.", "tip": "Join a bamboo bike tour for a fun history lesson.", "tags": ["History", "Culture"]},
        {"place": "Pampanga", "desc": "Culinary Capital of the Philippines.", "tip": "Don't leave without trying authentic Sisig.", "tags": ["Food", "Culture"]}
    ]

    # 4. Filter by Search Query
    query = request.args.get('q', '').lower()
    filtered_recs = []
    
    for rec in all_recs:
        # If user searches, match name or desc. If no search, prioritize season/category
        match_search = query in rec['place'].lower() or query in rec['desc'].lower()
        
        if query:
            if match_search:
                filtered_recs.append(rec)
        else:
            # Default "AI" Logic: Show if it matches Season OR User Categories
            is_seasonal = season in rec['tags']
            is_preferred = any(c in rec['tags'] for c in categories)
            
            # Logic: Prioritize matches, but fallback to showing interesting ones if list is short
            if is_seasonal or is_preferred:
                filtered_recs.append(rec)
    
    # If list is too short (e.g. new user), add some defaults so pagination works
    if len(filtered_recs) < 5 and not query:
        for rec in all_recs:
            if rec not in filtered_recs:
                filtered_recs.append(rec)
                if len(filtered_recs) >= 10: break

    # 5. Pagination Logic
    page = request.args.get('page', 1, type=int)
    per_page = 5
    total_items = len(filtered_recs)
    total_pages = math.ceil(total_items / per_page)

    start = (page - 1) * per_page
    end = start + per_page
    paginated_recs = filtered_recs[start:end]

    return render_template("recommend.html",
                           username=session["username"],
                           categories=categories,
                           recommendations=paginated_recs,
                           season=season,
                           page=page,
                           total_pages=total_pages,
                           query=query)

# =========================================
# TIPS (SEARCH ENABLED)
# =========================================
@app.route("/tips", methods=["GET", "POST"])
def tips():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()

    if request.method == "POST":
        place = request.form["place"]
        tip = request.form["tip"]
        cur.execute("INSERT INTO tips (user_id, place, tip) VALUES (?, ?, ?)",
                    (session["user_id"], place, tip))
        conn.commit()
        return redirect(url_for("tips")) # Prevent re-submission on refresh

    # Handle Search for Tips
    search_query = request.args.get('q', '')
    if search_query:
        cur.execute("""
            SELECT t.place, t.tip, u.username, t.created
            FROM tips t JOIN users u ON t.user_id = u.id
            WHERE t.place LIKE ? OR t.tip LIKE ?
            ORDER BY t.created DESC
        """, (f'%{search_query}%', f'%{search_query}%'))
    else:
        cur.execute("""
            SELECT t.place, t.tip, u.username, t.created
            FROM tips t JOIN users u ON t.user_id = u.id
            ORDER BY t.created DESC
        """)
    
    tips_data = cur.fetchall()
    conn.close()

    tips_list = [{"place": t[0], "tip": t[1], "user": t[2], "date": t[3]} for t in tips_data]
    return render_template("tips.html", tips=tips_list, username=session["username"], query=search_query)

# =========================================
# ADMIN ROUTES
# =========================================
@app.route("/admin")
def admin_dashboard():
    if not session.get("is_admin"):
        return redirect(url_for("home"))
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("SELECT id, username, is_admin, is_banned FROM users")
    users = cur.fetchall()
    conn.close()
    user_list = [{"id": u[0], "username": u[1], "is_admin": bool(u[2]), "is_banned": bool(u[3])} for u in users]
    return render_template("admin.html", users=user_list, username=session["username"])

@app.route("/admin/toggle-ban/<int:user_id>")
def admin_toggle_ban(user_id):
    if not session.get("is_admin"): return redirect(url_for("home"))
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("SELECT is_banned FROM users WHERE id=?", (user_id,))
    current = cur.fetchone()
    if current:
        cur.execute("UPDATE users SET is_banned=? WHERE id=?", (0 if current[0] else 1, user_id))
    conn.commit()
    conn.close()
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/delete/<int:user_id>")
def admin_delete_user(user_id):
    if not session.get("is_admin"): return redirect(url_for("home"))
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE id=?", (user_id,))
    cur.execute("DELETE FROM bucketlist WHERE user_id=?", (user_id,))
    cur.execute("DELETE FROM tips WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/toggle-admin/<int:user_id>")
def admin_toggle_admin(user_id):
    if not session.get("is_admin"): return redirect(url_for("home"))
    conn = sqlite3.connect("bucketlist.db")
    cur = conn.cursor()
    cur.execute("SELECT is_admin FROM users WHERE id=?", (user_id,))
    current = cur.fetchone()
    if current:
        cur.execute("UPDATE users SET is_admin=? WHERE id=?", (0 if current[0] else 1, user_id))
    conn.commit()
    conn.close()
    return redirect(url_for("admin_dashboard"))

if __name__ == "__main__":
    app.run(debug=True)