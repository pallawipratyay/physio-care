from flask import Flask, render_template, request, session, redirect, url_for
from email.mime.text import MIMEText
from datetime import date as current_date
import smtplib
import sqlite3
from dotenv import load_dotenv
import os

app = Flask(__name__)

load_dotenv()

EMAIL = os.getenv("EMAIL")
APP_PASSWORD = os.getenv("APP_PASSWORD")

app.secret_key = "physio_secret"


# ==========================
# DATABASE
# ==========================

def create_table():

    conn = sqlite3.connect("appointments.db")
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS appointments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        contact TEXT,
        email TEXT,
        age INTEGER,
        date TEXT,
        address TEXT,
        problem TEXT,
        status TEXT DEFAULT 'Pending',
        followup_notes TEXT DEFAULT ''
    )
    """)

    cursor.execute("PRAGMA table_info(appointments)")
    columns = [column[1] for column in cursor.fetchall()]

    if "followup_notes" not in columns:
        cursor.execute("ALTER TABLE appointments ADD COLUMN followup_notes TEXT DEFAULT ''")

    conn.commit()
    conn.close()

create_table()




# ==========================
# HOME
# ==========================

@app.route('/')
def home():
    return render_template('index.html')


# ==========================
# LOGIN
# ==========================

@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        username = request.form.get('username')
        password = request.form.get('password')

        if username == "doctor" and password == "1234568":

            session['logged_in'] = True

            return redirect(url_for('dashboard'))

        return "Invalid Username or Password"

    return render_template('login.html')


# ==========================
# LOGOUT
# ==========================

@app.route('/logout')
def logout():

    session.clear()

    return redirect('/')


# ==========================
# DASHBOARD
# ==========================

@app.route('/dashboard')
def dashboard():

    if not session.get('logged_in'):
        return redirect('/login')

    search = request.args.get('search', '').strip()
    status_filter = request.args.get('status', '').strip()
    date_filter = request.args.get('date', '').strip()

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("""
    SELECT * FROM appointments
    ORDER BY id DESC
    """)

    all_patients = cursor.fetchall()
    patients = all_patients

    if search:
        search_text = search.lower()
        patients = [
            patient for patient in patients
            if search_text in str(patient[1]).lower()
            or search_text in str(patient[2]).lower()
            or search_text in str(patient[3]).lower()
            or search_text in str(patient[7]).lower()
        ]

    if status_filter:
        patients = [
            patient for patient in patients
            if patient[8] == status_filter
        ]

    if date_filter:
        patients = [
            patient for patient in patients
            if patient[5] == date_filter
        ]

    total_patients = len(all_patients)
    pending_count = sum(1 for patient in all_patients if patient[8] == "Pending")
    completed_count = sum(1 for patient in all_patients if patient[8] == "Completed")
    today_count = sum(1 for patient in all_patients if patient[5] == current_date.today().isoformat())

    conn.close()

    return render_template(
        'dashboard.html',
        patients=patients,
        total_patients=total_patients,
        pending_count=pending_count,
        completed_count=completed_count,
        today_count=today_count,
        search=search,
        status_filter=status_filter,
        date_filter=date_filter,
        filtered_count=len(patients)
    )


# ==========================
# ADD APPOINTMENT
# ==========================

@app.route('/add_appointment', methods=['GET', 'POST'])
def add_appointment():

    if not session.get('logged_in'):
        return redirect('/login')

    if request.method == 'POST':

        name = request.form.get('name')
        contact = request.form.get('contact')
        email = request.form.get('email')
        age = request.form.get('age')
        date = request.form.get('date')
        address = request.form.get('address')
        problem = request.form.get('problem')

        conn = sqlite3.connect('appointments.db')
        cursor = conn.cursor()

        cursor.execute("""
        INSERT INTO appointments
        (
            name,
            contact,
            email,
            age,
            date,
            address,
            problem,
            status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            contact,
            email,
            age,
            date,
            address,
            problem,
            'Confirmed'
        ))

        conn.commit()
        conn.close()

        return redirect('/dashboard')

    return render_template('add_appointment.html')


# ==========================
# VIEW APPOINTMENT
# ==========================

@app.route('/view_appointment/<int:id>')
def view_appointment(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM appointments WHERE id=?", (id,))
    patient = cursor.fetchone()

    conn.close()

    if patient is None:
        return redirect('/dashboard')

    return render_template('appointment_details.html', patient=patient)


# ==========================
# EDIT APPOINTMENT
# ==========================

@app.route('/edit_appointment/<int:id>', methods=['GET', 'POST'])
def edit_appointment(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    if request.method == 'POST':

        name = request.form.get('name')
        contact = request.form.get('contact')
        email = request.form.get('email')
        age = request.form.get('age')
        date = request.form.get('date')
        address = request.form.get('address')
        problem = request.form.get('problem')
        status = request.form.get('status')

        cursor.execute("""
        UPDATE appointments
        SET name=?, contact=?, email=?, age=?, date=?, address=?, problem=?, status=?
        WHERE id=?
        """, (name, contact, email, age, date, address, problem, status, id))

        conn.commit()
        conn.close()

        return redirect('/dashboard')

    cursor.execute("SELECT * FROM appointments WHERE id=?", (id,))
    patient = cursor.fetchone()

    conn.close()

    if patient is None:
        return redirect('/dashboard')

    return render_template('edit_appointment.html', patient=patient)


# ==========================
# CONFIRM APPOINTMENT
# ==========================

@app.route('/confirm/<int:id>')
def confirm(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("""
    UPDATE appointments
    SET status='Confirmed'
    WHERE id=?
    """, (id,))

    conn.commit()
    conn.close()

    return redirect('/dashboard')


# ==========================
# COMPLETE APPOINTMENT
# ==========================

@app.route('/complete/<int:id>')
def complete(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("""
    UPDATE appointments
    SET status='Completed'
    WHERE id=?
    """, (id,))

    conn.commit()
    conn.close()

    return redirect('/dashboard')


# ==========================
# CANCEL APPOINTMENT
# ==========================

@app.route('/cancel/<int:id>')
def cancel(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("""
    UPDATE appointments
    SET status='Cancelled'
    WHERE id=?
    """, (id,))

    conn.commit()
    conn.close()

    return redirect('/dashboard')


# ==========================
# DELETE APPOINTMENT
# ==========================

@app.route('/delete/<int:id>')
def delete(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM appointments WHERE id=?",
        (id,)
    )

    conn.commit()
    conn.close()

    return redirect('/dashboard')


# ==========================
# FOLLOW UP
# ==========================

@app.route('/followup/<int:id>')
def followup(id):

    if not session.get('logged_in'):
        return redirect('/login')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM appointments WHERE id=?", (id,))
    patient = cursor.fetchone()

    conn.close()

    if patient is None:
        return redirect('/dashboard')

    return render_template('followup.html', patient=patient)


@app.route('/save_followup/<int:id>', methods=['POST'])
def save_followup(id):

    if not session.get('logged_in'):
        return redirect('/login')

    notes = request.form.get('notes')

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE appointments
        SET followup_notes=?
        WHERE id=?
    """, (notes, id))

    conn.commit()
    conn.close()

    return redirect('/dashboard')


# ==========================
# BOOK APPOINTMENT
# ==========================

@app.route('/book_appointment', methods=['POST'])
def book_appointment():

    name = request.form.get('name')
    contact = request.form.get('contact')
    email = request.form.get('email')
    age = request.form.get('age')
    date = request.form.get('date')
    address = request.form.get('address')
    problem = request.form.get('problem')

    # SAVE TO DATABASE

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("""
    INSERT INTO appointments
    (
        name,
        contact,
        email,
        age,
        date,
        address,
        problem
    )
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """,
    (
        name,
        contact,
        email,
        age,
        date,
        address,
        problem
    ))

    conn.commit()
    conn.close()

    # EMAIL TO DOCTOR

    email_body = f"""
New Appointment Booked

Patient Name : {name}
Contact : {contact}
Email : {email}
Age : {age}
Appointment Date : {date}
Address : {address}
Problem : {problem}
"""

    try:

        msg = MIMEText(email_body)

        msg['Subject'] = "New Physiotherapy Appointment"
        msg['From'] = EMAIL
        msg['To'] = "pranavpratyay@gmail.com"
        msg['Reply-To'] = email

        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()

        server.login(
            EMAIL,
            APP_PASSWORD
        )

        server.send_message(msg)

        server.quit()

        print("Email Sent Successfully")

    except Exception as e:

        print("Email Error:", e)

    return render_template(
        'sucess.html',
        name=name,
        contact=contact,
        email=email,
        age=age,
        date=date,
        address=address,
        problem=problem
    )


# ==========================
# CHECK DATABASE
# ==========================

@app.route('/checkdb')
def checkdb():

    conn = sqlite3.connect('appointments.db')
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(appointments)")
    data = cursor.fetchall()

    conn.close()

    return str(data)


if __name__ == '__main__':
    app.run(debug=True)
