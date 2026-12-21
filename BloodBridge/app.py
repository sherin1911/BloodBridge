
from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY", "change-this-demo-secret"
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DB = os.path.join(os.path.dirname(__file__), "bloodbridge.db")


# DATABASE CONNECTION
def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


# CREATE DATABASE TABLES
def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            blood_group TEXT,
            phone TEXT,
            city TEXT,
            available INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT NOT NULL,
            blood_group TEXT NOT NULL,
            units INTEGER NOT NULL,
            hospital TEXT NOT NULL,
            city TEXT NOT NULL,
            urgency TEXT NOT NULL,
            contact TEXT NOT NULL,
            details TEXT,
            status TEXT DEFAULT 'Open',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            user_id INTEGER
        );
        """)

        if not con.execute("SELECT id FROM users LIMIT 1").fetchone():
            con.execute(
                """INSERT INTO users
                (name,email,password,role,blood_group,phone,city)
                VALUES(?,?,?,?,?,?,?)""",
                (
                    "Demo Donor",
                    "donor@bloodbridge.demo",
                    generate_password_hash("donor123"),
                    "donor",
                    "O+",
                    "9876543210",
                    "Trichy"
                )
            )

            con.execute(
                """INSERT INTO users(name,email,password,role)
                VALUES(?,?,?,?)""",
                (
                    "Demo Recipient",
                    "recipient@bloodbridge.demo",
                    generate_password_hash("recipient123"),
                    "recipient"
                )
            )


# HOME PAGE
@app.route("/")
def home():
    with db() as con:
        stats = {
            "donors": con.execute(
                "SELECT COUNT(*) FROM users WHERE role='donor'"
            ).fetchone()[0],

            "requests": con.execute(
                "SELECT COUNT(*) FROM requests WHERE status='Open'"
            ).fetchone()[0],

            "cities": con.execute(
                """SELECT COUNT(DISTINCT city) FROM users
                WHERE role='donor' AND city IS NOT NULL"""
            ).fetchone()[0]
        }

        recent = con.execute(
            "SELECT * FROM requests ORDER BY id DESC LIMIT 4"
        ).fetchall()

    return render_template("index.html", stats=stats, recent=recent)


# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form

        try:
            with db() as con:
                con.execute(
                    """INSERT INTO users
                    (name,email,password,role,blood_group,phone,city)
                    VALUES(?,?,?,?,?,?,?)""",
                    (
                        f["name"].strip(),
                        f["email"].lower().strip(),
                        generate_password_hash(f["password"]),
                        f["role"],
                        f.get("blood_group"),
                        f.get("phone"),
                        f.get("city")
                    )
                )

            flash("Account created. You can now sign in.", "success")
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            flash("That email is already registered.", "error")

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        with db() as con:
            user = con.execute(
                "SELECT * FROM users WHERE email=?",
                (request.form["email"].lower().strip(),)
            ).fetchone()

        if user and check_password_hash(
            user["password"], request.form["password"]
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]

            return redirect(url_for("dashboard"))

        flash("Email or password is incorrect.", "error")

    return render_template("login.html")


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# DASHBOARD
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    with db() as con:
        user = con.execute(
            "SELECT * FROM users WHERE id=?",
            (session["user_id"],)
        ).fetchone()

        requests = con.execute(
            "SELECT * FROM requests ORDER BY id DESC LIMIT 10"
        ).fetchall()

    if user is None:
        session.clear()
        return redirect(url_for("login"))

    return render_template(
        "dashboard.html",
        user=user,
        requests=requests
    )


# FIND BLOOD DONORS
@app.route("/donors")
def donors():
    group = request.args.get("blood_group", "")
    city = request.args.get("city", "")

    with db() as con:
        rows = con.execute(
            """
            SELECT name,blood_group,phone,city
            FROM users
            WHERE role='donor'
            AND available=1
            AND (?='' OR blood_group=?)
            AND (?='' OR city LIKE ?)
            ORDER BY city,name
            """,
            (group, group, city, "%" + city + "%")
        ).fetchall()

    return render_template(
        "donors.html",
        donors=rows,
        blood_group=group,
        city=city
    )


# REQUEST BLOOD
@app.route("/request-blood", methods=["GET", "POST"])
def request_blood():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        f = request.form

        try:
            units = int(f["units"])

            if units <= 0:
                flash("Units must be greater than zero.", "error")
                return render_template("request.html")

            with db() as con:
                con.execute(
                    """
                    INSERT INTO requests
                    (patient_name,blood_group,units,hospital,city,
                    urgency,contact,details,user_id)
                    VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        f["patient_name"].strip(),
                        f["blood_group"],
                        units,
                        f["hospital"].strip(),
                        f["city"].strip(),
                        f["urgency"],
                        f["contact"].strip(),
                        f.get("details", ""),
                        session["user_id"]
                    )
                )

            flash("Blood request posted successfully.", "success")
            return redirect(url_for("dashboard"))

        except (ValueError, KeyError):
            flash("Please enter valid blood request details.", "error")

    return render_template("request.html")


# UPDATE DONOR AVAILABILITY
@app.route("/availability", methods=["POST"])
def availability():
    if "user_id" not in session or session.get("role") != "donor":
        return redirect(url_for("login"))

    available = 1 if request.form.get("available") == "1" else 0

    with db() as con:
        con.execute(
            "UPDATE users SET available=? WHERE id=?",
            (available, session["user_id"])
        )

    flash("Your availability was updated.", "success")

    return redirect(url_for("dashboard"))


# INITIALIZE DATABASE
init_db()


# RUN APPLICATION
if __name__ == "__main__":
    app.run(debug=True)
