
import sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "care_cure_hospital_demo_secret"


# Database connection
def get_db():
    conn = sqlite3.connect("hospital.db")
    conn.row_factory = sqlite3.Row
    return conn


# Create and update database tables
def create_tables():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            specialization TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            email TEXT,
            doctor TEXT,
            date TEXT,
            time TEXT
        )
    """)

    cursor.execute("PRAGMA table_info(appointments)")
    columns = [row["name"] for row in cursor.fetchall()]

    if "status" not in columns:
        cursor.execute("""
            ALTER TABLE appointments
            ADD COLUMN status TEXT DEFAULT 'Pending'
        """)

    if "patient_id" not in columns:
        cursor.execute("""
            ALTER TABLE appointments
            ADD COLUMN patient_id INTEGER
        """)

    cursor.execute("SELECT COUNT(*) FROM doctors")
    if cursor.fetchone()[0] == 0:
        default_doctors = [
            ("Dr. Ramesh", "General Physician"),
            ("Dr. Priya", "Cardiologist"),
            ("Dr. Kumar", "Orthopedic Doctor"),
            ("Dr. Anitha", "Pediatrician")
        ]

        cursor.executemany("""
            INSERT INTO doctors (name, specialization)
            VALUES (?, ?)
        """, default_doctors)

    conn.commit()
    conn.close()


create_tables()


# Admin protection
def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect("/login")
        return function(*args, **kwargs)
    return wrapper


# Patient protection
def patient_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("patient_id"):
            return redirect("/patient/login")
        return function(*args, **kwargs)
    return wrapper


# Homepage
@app.route("/")
def home():
    conn = get_db()
    doctors = conn.execute("SELECT * FROM doctors ORDER BY name").fetchall()
    conn.close()

    return render_template("index.html", doctors=doctors)


# Patient registration
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("Please fill in all fields.")
            return redirect("/register")

        if len(password) < 6:
            flash("Password must contain at least 6 characters.")
            return redirect("/register")

        hashed_password = generate_password_hash(password)

        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO users (name, email, password)
                VALUES (?, ?, ?)
            """, (name, email, hashed_password))

            conn.commit()
            flash("Registration successful. Please login.")
            return redirect("/patient/login")

        except sqlite3.IntegrityError:
            flash("This email is already registered.")
            return redirect("/register")

        finally:
            conn.close()

    return render_template("register.html")


# Patient login
@app.route("/patient/login", methods=["GET", "POST"])
def patient_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["patient_id"] = user["id"]
            session["patient_name"] = user["name"]
            return redirect("/my_appointments")

        flash("Invalid email or password.")

    return render_template("patient_login.html")


# Patient logout
@app.route("/patient/logout")
def patient_logout():
    session.clear()
    return redirect("/")


# Book appointment
@app.route("/book", methods=["POST"])
@patient_required
def book():
    name = session["patient_name"]

    conn = get_db()
    user = conn.execute(
        "SELECT email FROM users WHERE id = ?",
        (session["patient_id"],)
    ).fetchone()

    doctor = request.form.get("doctor")
    date = request.form.get("date")
    time = request.form.get("time")

    valid_doctor = conn.execute(
        "SELECT id FROM doctors WHERE name = ?",
        (doctor,)
    ).fetchone()

    if not user or not valid_doctor or not date or not time:
        conn.close()
        flash("Please provide valid appointment details.")
        return redirect("/")

    conn.execute("""
        INSERT INTO appointments
        (name, email, doctor, date, time, status, patient_id)
        VALUES (?, ?, ?, ?, ?, 'Pending', ?)
    """, (
        name,
        user["email"],
        doctor,
        date,
        time,
        session["patient_id"]
    ))

    conn.commit()
    conn.close()

    flash("Appointment booked successfully!")
    return redirect("/my_appointments")


# Patient appointment history and status
@app.route("/my_appointments")
@patient_required
def my_appointments():
    conn = get_db()

    appointments = conn.execute("""
        SELECT * FROM appointments
        WHERE patient_id = ?
        ORDER BY id DESC
    """, (session["patient_id"],)).fetchall()

    conn.close()

    return render_template("status.html", appointments=appointments)


# Patient appointment cancellation
@app.route("/cancel/<int:id>", methods=["POST"])
@patient_required
def cancel_appointment(id):
    conn = get_db()

    conn.execute("""
        UPDATE appointments
        SET status = 'Cancelled'
        WHERE id = ?
        AND patient_id = ?
        AND status = 'Pending'
    """, (id, session["patient_id"]))

    conn.commit()
    conn.close()

    flash("Appointment cancellation request processed.")
    return redirect("/my_appointments")


# Admin login
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if username == "admin" and password == "admin123":
            session.clear()
            session["admin"] = True
            return redirect("/appointments")

        flash("Invalid admin username or password.")

    return render_template("login.html")


# Admin dashboard
@app.route("/appointments")
@admin_required
def appointments():
    search = request.args.get("search", "").strip()

    conn = get_db()

    data = conn.execute("""
        SELECT * FROM appointments
        WHERE name LIKE ? OR email LIKE ?
        ORDER BY id DESC
    """, (f"%{search}%", f"%{search}%")).fetchall()

    counts = conn.execute("""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END) AS pending,
            SUM(CASE WHEN status = 'Approved' THEN 1 ELSE 0 END) AS approved,
            SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END) AS rejected,
            SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled
        FROM appointments
    """).fetchone()

    conn.close()

    return render_template(
        "admin.html",
        appointments=data,
        counts=counts,
        search=search
    )


# Admin updates appointment status
@app.route("/update_status/<int:id>", methods=["POST"])
@admin_required
def update_status(id):
    status = request.form.get("status")

    if status not in ["Pending", "Approved", "Rejected"]:
        flash("Invalid appointment status.")
        return redirect("/appointments")

    conn = get_db()
    conn.execute(
        "UPDATE appointments SET status = ? WHERE id = ?",
        (status, id)
    )
    conn.commit()
    conn.close()

    flash("Appointment status updated.")
    return redirect("/appointments")


# Admin deletes appointment
@app.route("/delete/<int:id>", methods=["POST"])
@admin_required
def delete_appointment(id):
    conn = get_db()
    conn.execute("DELETE FROM appointments WHERE id = ?", (id,))
    conn.commit()
    conn.close()

    flash("Appointment deleted.")
    return redirect("/appointments")


# Doctor management
@app.route("/doctors", methods=["GET", "POST"])
@admin_required
def doctors():
    conn = get_db()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        specialization = request.form.get("specialization", "").strip()

        if name and specialization:
            conn.execute("""
                INSERT INTO doctors (name, specialization)
                VALUES (?, ?)
            """, (name, specialization))
            conn.commit()
            conn.close()
            flash("Doctor added successfully.")
            return redirect("/doctors")

        flash("Please enter the doctor's name and specialization.")

    doctor_list = conn.execute(
        "SELECT * FROM doctors ORDER BY id DESC"
    ).fetchall()

    conn.close()
    return render_template("doctors.html", doctors=doctor_list)


# Edit doctor
@app.route("/edit_doctor/<int:id>", methods=["GET", "POST"])
@admin_required
def edit_doctor(id):
    conn = get_db()

    doctor = conn.execute(
        "SELECT * FROM doctors WHERE id = ?",
        (id,)
    ).fetchone()

    if not doctor:
        conn.close()
        return "Doctor not found", 404

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        specialization = request.form.get("specialization", "").strip()

        if name and specialization:
            conn.execute("""
                UPDATE doctors
                SET name = ?, specialization = ?
                WHERE id = ?
            """, (name, specialization, id))

            conn.commit()
            conn.close()
            flash("Doctor details updated.")
            return redirect("/doctors")

        flash("Please fill in all fields.")

    conn.close()
    return render_template("doctors.html", doctors=[], edit_doctor=doctor)


# Delete doctor
@app.route("/delete_doctor/<int:id>", methods=["POST"])
@admin_required
def delete_doctor(id):
    conn = get_db()
    conn.execute("DELETE FROM doctors WHERE id = ?", (id,))
    conn.commit()
    conn.close()

    flash("Doctor deleted.")
    return redirect("/doctors")


# Admin logout
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# Run application
if __name__ == "__main__":
    app.run(debug=True)
