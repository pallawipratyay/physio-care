from datetime import date, datetime
from email.mime.text import MIMEText
import os
import smtplib
from pathlib import Path

from bson.errors import InvalidId
from bson.objectid import ObjectId
from dotenv import load_dotenv
from flask import Flask, Response, flash, redirect, render_template, request, session, url_for

from database import ensure_seed_data, get_collections


load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "physio_clinic_secret_key")

DOCTOR_EMAIL = os.getenv("DOCTOR_EMAIL", "pranavpratyay@gmail.com")
DOCTOR_PHONE = os.getenv("DOCTOR_PHONE", "+91 7903209376")

collections = get_collections()
ensure_seed_data()


def login_required():
    return bool(session.get("logged_in"))


def normalize_patient_phone(value):
    return "".join(character for character in str(value or "") if character.isdigit())


def normalize_patient_email(value):
    return str(value or "").strip().casefold()


def get_patient_groups():
    patients = list(collections["users"].find({"role": "patient"}))
    parents = list(range(len(patients)))

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first, second):
        first_root = find(first)
        second_root = find(second)
        if first_root != second_root:
            parents[second_root] = first_root

    identifiers = {}
    for index, patient in enumerate(patients):
        phone = normalize_patient_phone(patient.get("phone"))
        email = normalize_patient_email(patient.get("email"))
        keys = (["phone:" + phone] if phone else []) + (["email:" + email] if email else [])
        candidates = {
            candidate
            for key in keys
            for candidate in identifiers.get(key, [])
        }
        key_roots = [
            {find(candidate) for candidate in identifiers.get(key, [])}
            for key in keys
            if identifiers.get(key)
        ]
        candidate_roots = {find(candidate) for candidate in candidates}
        has_conflict = any(
            (phone and normalize_patient_phone(patients[candidate].get("phone")) not in {"", phone})
            or (email and normalize_patient_email(patients[candidate].get("email")) not in {"", email})
            for candidate in candidates
        )
        if candidate_roots and not has_conflict and all(len(roots) == 1 for roots in key_roots):
            root = next(iter(candidate_roots))
            for candidate_root in candidate_roots:
                union(root, candidate_root)
            union(index, root)

        for key in keys:
            identifiers.setdefault(key, []).append(index)

    grouped = {}
    for index, patient in enumerate(patients):
        grouped.setdefault(find(index), []).append(patient)

    groups = []
    profile_fields = ("name", "age", "gender", "phone", "email", "address")
    for members in grouped.values():
        canonical = min(members, key=lambda patient: str(patient.get("_id", "")))
        newest_first = sorted(
            members,
            key=lambda patient: (patient.get("updated_at") or patient.get("created_at") or "", str(patient.get("_id", ""))),
            reverse=True,
        )
        profile = dict(canonical)
        for field in profile_fields:
            value = next((patient.get(field) for patient in newest_first if patient.get(field) not in (None, "")), None)
            if value is not None:
                profile[field] = value
        profile["member_ids"] = [patient["_id"] for patient in members]
        profile["patient_id"] = str(canonical["_id"])
        profile["phones"] = {normalize_patient_phone(patient.get("phone")) for patient in members} - {""}
        profile["emails"] = {normalize_patient_email(patient.get("email")) for patient in members} - {""}
        profile["created_at"] = min(
            (patient.get("created_at") for patient in members if patient.get("created_at")),
            default=None,
        )
        groups.append(profile)

    groups.sort(key=lambda patient: (str(patient.get("name") or "").casefold(), patient["patient_id"]))
    return groups


def unique_patient_count():
    return len(get_patient_groups())


def upsert_patient(form):
    users = collections["users"]
    phone = normalize_patient_phone(form.get("contact"))
    email = normalize_patient_email(form.get("email"))
    phone_matches = []
    email_matches = []

    if phone or email:
        for patient in users.find({"role": "patient"}):
            if phone and normalize_patient_phone(patient.get("phone")) == phone:
                phone_matches.append(patient)
            if email and normalize_patient_email(patient.get("email")) == email:
                email_matches.append(patient)

    phone_ids = {patient["_id"] for patient in phone_matches}
    email_ids = {patient["_id"] for patient in email_matches}
    if phone and email and phone_ids and email_ids:
        candidate_ids = phone_ids & email_ids
    else:
        candidate_ids = phone_ids or email_ids

    matches = [
        patient
        for patient in phone_matches + email_matches
        if patient["_id"] in candidate_ids
        and (not phone or not normalize_patient_phone(patient.get("phone")) or normalize_patient_phone(patient.get("phone")) == phone)
        and (not email or not normalize_patient_email(patient.get("email")) or normalize_patient_email(patient.get("email")) == email)
    ]
    matches = list({patient["_id"]: patient for patient in matches}.values())
    if phone and not email and len({normalize_patient_email(patient.get("email")) for patient in matches}) > 1:
        matches = []
    if email and not phone and len({normalize_patient_phone(patient.get("phone")) for patient in matches}) > 1:
        matches = []

    patient_data = {
        "name": form.get("name"),
        "age": form.get("age"),
        "gender": form.get("gender"),
        "phone": form.get("contact"),
        "email": form.get("email"),
        "address": form.get("address"),
        "role": "patient",
    }
    patient_data = {
        key: value.strip() if isinstance(value, str) else value
        for key, value in patient_data.items()
        if key == "role" or value is not None and str(value).strip()
    }

    if matches:
        patient_id = matches[0]["_id"]
        users.update_one(
            {"_id": patient_id},
            {"$set": {**patient_data, "updated_at": datetime.now().isoformat(timespec="seconds")}},
        )
        return str(patient_id)

    result = users.insert_one(
        {**patient_data, "created_at": datetime.now().isoformat(timespec="seconds")}
    )
    return str(result.inserted_id)


def get_patient_group(patient_id):
    try:
        requested_id = ObjectId(patient_id)
    except (InvalidId, TypeError):
        return None
    return next(
        (patient for patient in get_patient_groups() if requested_id in patient["member_ids"]),
        None,
    )


def appointment_belongs_to_patient(appointment, patient, patient_groups):
    linked_id = str(appointment.get("patient_id") or "")
    if linked_id and any(linked_id == str(member_id) for member_id in patient["member_ids"]):
        return True

    phone = normalize_patient_phone(appointment.get("contact"))
    email = normalize_patient_email(appointment.get("email"))
    hits = set()
    for identifier, value in (("phone", phone), ("email", email)):
        if not value:
            continue
        matches = [
            group["patient_id"]
            for group in patient_groups
            if value in group["phones" if identifier == "phone" else "emails"]
        ]
        if len(matches) > 1:
            return False
        hits.update(matches)
    return hits == {patient["patient_id"]}


def link_legacy_appointments(patient, patient_groups):
    for appointment in collections["appointments"].find({}):
        if appointment.get("patient_id") or not appointment_belongs_to_patient(
            appointment, patient, patient_groups
        ):
            continue
        collections["appointments"].update_one(
            {"_id": appointment["_id"]},
            {"$set": {"patient_id": patient["patient_id"]}},
        )




def send_confirmation_email(appointment):
    sender_email = os.getenv("EMAIL")
    app_password = os.getenv("APP_PASSWORD")
    if not sender_email or not app_password:
        return False

    body = f"""
New Appointment Booked

Patient Name: {appointment.get('name')}
Age/Gender: {appointment.get('age')} / {appointment.get('gender')}
Phone: {appointment.get('contact')}
Email: {appointment.get('email')}
Date: {appointment.get('date')}
Preferred Time: {appointment.get('preferred_time')}
Address: {appointment.get('address')}
Problem: {appointment.get('problem')}
"""

    msg = MIMEText(body)
    msg["Subject"] = "New Physiotherapy Appointment"
    msg["From"] = sender_email
    msg["To"] = DOCTOR_EMAIL
    msg["Reply-To"] = appointment["email"]

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=12) as server:
        server.starttls()
        server.login(sender_email, app_password)
        server.send_message(msg)
    return True


def get_appointment(appointment_id: str):
    # Convert string ID to MongoDB ObjectId for querying
    try:
        oid = ObjectId(appointment_id)
    except (InvalidId, TypeError):
        return None
    appt = collections["appointments"].find_one({"_id": oid})
    if appt is not None:
        # Add string id for templates that reference patient.id
        appt["id"] = str(appt["_id"])
    return appt


def get_followups(appointment_id: str):
    return list(
        collections["followups"].find({"appointment_id": appointment_id}).sort(
            [("created_at", -1), ("_id", -1)]
        )
    )



@app.route("/")
def home():
    reviews = list(
        collections["reviews"].find({}, projection={"_id": 1, "patient_name": 1, "rating": 1, "review": 1, "created_at": 1}).sort(
            [("created_at", -1), ("_id", -1)]
        )
    )
    # templates expect id; map _id -> id
    for r in reviews:
        r["id"] = str(r.pop("_id"))
    return render_template("index.html", reviews=reviews)





@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/testimonials")
def testimonials():
    reviews = list(
        collections["reviews"].find({}, projection={"_id": 1, "patient_name": 1, "rating": 1, "review": 1, "created_at": 1}).sort(
            [("created_at", -1), ("_id", -1)]
        )
    )
    for r in reviews:
        r["id"] = str(r.pop("_id"))
    return render_template("testimonials.html", reviews=reviews)



@app.route("/services")
def services():

    services = [
        ("backpain.png", "Back Pain Treatment", "Spine mobility, posture correction, core strengthening and ergonomic education."),
        ("exercisetherapy.png", "Exercise Therapy", "Custom exercise programs for strength, balance, mobility and pain control."),
        ("homevisit.png", "Home Visit Physiotherapy", "Convenient supervised physiotherapy care at home for faster recovery."),
        ("mannual.png", "Manual Therapy", "Hands-on joint and soft tissue techniques supported by corrective exercise."),
        ("neckpain.png", "Neck Pain Treatment", "Cervical mobility work, soft tissue release, strengthening and headache-related care."),
        ("post surgery.png", "Post Surgery Rehabilitation", "Recovery planning after orthopaedic procedures with safe progression."),
        ("shoulderpain.png", "Shoulder Pain Treatment", "Rotator cuff rehabilitation, mobility work and functional shoulder retraining."),
        ("sports.png", "Sports Injury Rehabilitation", "Sprain, strain and return-to-sport rehabilitation with progressive loading."),
    ]

    image_dir = Path(app.static_folder) / "images"
    verified_services = []
    for image_file, title, desc in services:
        if (image_dir / image_file).exists():
            verified_services.append((image_file, title, desc))
        else:
            fallback = "backpain.png"
            if (image_dir / fallback).exists():
                verified_services.append((fallback, title, desc))

    return render_template("services.html", services=verified_services)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        admin = collections["users"].find_one({"username": username, "password": password, "role": "admin"})

        if admin:

            session["logged_in"] = True
            session["doctor_name"] = "Dr. Pranav Pratyay"
            return redirect(url_for("dashboard"))

        flash("Invalid username or password.", "danger")

    return render_template("login.html")



@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/dashboard")
def dashboard():
    if not login_required():
        return redirect(url_for("login"))

    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "").strip()
    date_filter = request.args.get("date", "").strip()

    # Fetch, then filter in Python to preserve existing template behavior.
    # Keeps logic identical without relying on full-text indexes.
    all_appointments = list(collections["appointments"].find({}))
    today = date.today().isoformat()

    def normalize(a):
        # template uses dict-like access and expects id
        a["id"] = str(a.get("_id"))
        return a

    all_appointments = [normalize(a) for a in all_appointments]

    def matches(a):
        if status_filter and a.get("status") != status_filter:
            return False
        if date_filter and a.get("date") != date_filter:
            return False
        if search:
            s = search.lower()
            haystacks = [
                str(a.get("name", "")).lower(),
                str(a.get("contact", "")),
                str(a.get("email", "")).lower(),
                str(a.get("problem", "")).lower(),
            ]
            # contact is case-sensitive in SQLite LIKE('%{search}%') default; keep simple
            if not any(s in h.lower() if isinstance(h, str) else False for h in haystacks):
                # but for contact above we already lower()
                if s not in str(a.get("contact", "")).lower():
                    return False
        return True

    appointments = [a for a in all_appointments if matches(a)]

    # Order by date desc, id desc
    appointments.sort(key=lambda x: (x.get("date", ""), x.get("id", "")), reverse=True)

    total_patients = unique_patient_count()
    followup_count = sum(
        1 for a in all_appointments if a.get("status") in {"Pending", "Confirmed"}
    )


    return render_template(
        "dashboard.html",
        patients=appointments,
        total_patients=total_patients,
        pending_count=sum(1 for item in all_appointments if item.get("status") == "Pending"),
        completed_count=sum(1 for item in all_appointments if item.get("status") == "Completed"),
        today_count=sum(1 for item in all_appointments if item.get("date") == today),
        followup_count=followup_count,
        search=search,
        status_filter=status_filter,
        date_filter=date_filter,
        filtered_count=len(appointments),
    )


@app.route("/patients")
def patients():
    if not login_required():
        return redirect(url_for("login"))

    search = request.args.get("search", "").strip()
    search_lower = search.casefold()
    search_phone = normalize_patient_phone(search)
    filtered_patients = [
        patient
        for patient in get_patient_groups()
        if not search
        or search_lower in str(patient.get("name") or "").casefold()
        or search_lower in str(patient.get("email") or "").casefold()
        or search_phone and any(search_phone in phone for phone in patient["phones"])
    ]

    per_page = 20
    total_count = len(filtered_patients)
    page_count = max(1, (total_count + per_page - 1) // per_page)
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    page = min(page, page_count)
    start = (page - 1) * per_page

    return render_template(
        "patients.html",
        patients=filtered_patients[start:start + per_page],
        search=search,
        page=page,
        page_count=page_count,
        total_count=total_count,
        active_page="patients",
    )


@app.route("/patients/<string:patient_id>")
def patient_profile(patient_id):
    if not login_required():
        return redirect(url_for("login"))

    patient = get_patient_group(patient_id)
    if patient is None:
        flash("Patient record not found.", "danger")
        return redirect(url_for("patients"))

    patient_groups = get_patient_groups()
    appointments = [
        appointment
        for appointment in collections["appointments"].find({})
        if appointment_belongs_to_patient(appointment, patient, patient_groups)
    ]
    appointments.sort(
        key=lambda appointment: (
            str(appointment.get("date") or ""),
            str(appointment.get("preferred_time") or ""),
            str(appointment.get("_id") or ""),
        ),
        reverse=True,
    )
    for appointment in appointments:
        appointment["id"] = str(appointment["_id"])
        appointment["followups"] = get_followups(appointment["id"])

    return render_template(
        "patient_profile.html",
        patient=patient,
        appointments=appointments,
        today=date.today().isoformat(),
        active_page="patients",
    )


@app.route("/patients/<string:patient_id>/edit", methods=["GET", "POST"])
def edit_patient(patient_id):
    if not login_required():
        return redirect(url_for("login"))

    patient = get_patient_group(patient_id)
    if patient is None:
        flash("Patient record not found.", "danger")
        return redirect(url_for("patients"))

    if request.method == "POST":
        patient_data = {
            "name": request.form.get("name", "").strip(),
            "age": request.form.get("age", "").strip(),
            "gender": request.form.get("gender", "").strip(),
            "phone": request.form.get("phone", "").strip(),
            "email": request.form.get("email", "").strip(),
            "address": request.form.get("address", "").strip(),
        }
        if not patient_data["name"]:
            flash("Patient name is required.", "danger")
            return render_template("patient_edit.html", patient=patient, active_page="patients")

        phone = normalize_patient_phone(patient_data["phone"])
        email = normalize_patient_email(patient_data["email"])
        own_ids = {str(member_id) for member_id in patient["member_ids"]}
        own_phones = patient["phones"]
        own_emails = patient["emails"]
        for other in collections["users"].find({"role": "patient"}, {"phone": 1, "email": 1}):
            if str(other.get("_id")) in own_ids:
                continue
            phone_conflict = phone and phone not in own_phones and normalize_patient_phone(other.get("phone")) == phone
            email_conflict = email and email not in own_emails and normalize_patient_email(other.get("email")) == email
            if phone_conflict or email_conflict:
                flash("That phone number or email is already assigned to another patient.", "danger")
                return render_template("patient_edit.html", patient=patient, active_page="patients")

            link_legacy_appointments(patient, get_patient_groups())
        collections["users"].update_many(
            {"_id": {"$in": patient["member_ids"]}},
            {"$set": {**patient_data, "updated_at": datetime.now().isoformat(timespec="seconds")}},
        )
        flash("Patient details updated.", "success")
        return redirect(url_for("patient_profile", patient_id=patient["patient_id"]))

    return render_template("patient_edit.html", patient=patient, active_page="patients")



@app.route("/add_appointment", methods=["GET", "POST"])
def add_appointment():
    if not login_required():
        return redirect(url_for("login"))

    if request.method == "POST":
        patient_id = upsert_patient(request.form)
        appt_doc = {
            "patient_id": patient_id,
            "name": request.form.get("name"),
            "contact": request.form.get("contact"),
            "email": request.form.get("email"),
            "age": request.form.get("age"),
            "gender": request.form.get("gender"),
            "date": request.form.get("date"),
            "preferred_time": request.form.get("preferred_time"),
            "address": request.form.get("address"),
            "problem": request.form.get("problem"),
            "status": request.form.get("status", "Confirmed"),
            "followup_notes": "",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        collections["appointments"].insert_one(appt_doc)
        flash("Appointment added successfully.", "success")
        return redirect(url_for("dashboard"))

    return render_template("add_appointment.html")



@app.route("/book_appointment", methods=["POST"])
def book_appointment():
    patient_id = upsert_patient(request.form)

    # Store/ensure appointment (MongoDB)
    appt_doc = {
        "patient_id": patient_id,

        "name": request.form.get("name"),
        "contact": request.form.get("contact"),
        "email": request.form.get("email"),
        "age": request.form.get("age"),
        "gender": request.form.get("gender"),
        "date": request.form.get("date"),
        "preferred_time": request.form.get("preferred_time"),
        "address": request.form.get("address"),
        "problem": request.form.get("problem"),
        "status": "Pending",
        "followup_notes": "",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    result = collections["appointments"].insert_one(appt_doc)
    appointment = collections["appointments"].find_one({"_id": result.inserted_id})


    email_sent = False
    try:
        email_sent = send_confirmation_email(appointment)
    except Exception as exc:
        print("Email Error:", exc)

    return render_template("success.html", appointment=appointment, email_sent=email_sent)


@app.route("/view_appointment/<string:id>")
def view_appointment(id):
    if not login_required():
        return redirect(url_for("login"))

    appointment = get_appointment(id)
    if appointment is None:
        return redirect(url_for("dashboard"))

    return render_template(
        "appointment_details.html",
        patient=appointment,
        followups=get_followups(id),
    )



@app.route("/edit_appointment/<string:id>", methods=["GET", "POST"])
def edit_appointment(id):
    if not login_required():
        return redirect(url_for("login"))

    appointment = get_appointment(id)
    if appointment is None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        collections["appointments"].update_one(
            {"_id": appointment["_id"]},
            {
                "$set": {
                    "name": request.form.get("name"),
                    "contact": request.form.get("contact"),
                    "email": request.form.get("email"),
                    "age": request.form.get("age"),
                    "gender": request.form.get("gender"),
                    "date": request.form.get("date"),
                    "preferred_time": request.form.get("preferred_time"),
                    "address": request.form.get("address"),
                    "problem": request.form.get("problem"),
                    "status": request.form.get("status"),
                }
            },
        )
        flash("Appointment updated.", "success")
        return redirect(url_for("dashboard"))

    return render_template("edit_appointment.html", patient=appointment)




@app.route("/status/<string:id>/<status>")
def update_status(id, status):
    if not login_required():
        return redirect(url_for("login"))

    allowed = {"Pending", "Confirmed", "Completed", "Cancelled"}
    if status in allowed:
        try:
            oid = ObjectId(id)
        except (InvalidId, TypeError):
            flash("Invalid appointment ID.", "danger")
            return redirect(url_for("dashboard"))
        collections["appointments"].update_one(
            {"_id": oid},
            {"$set": {"status": status}},
        )
    return redirect(url_for("dashboard"))





@app.route("/confirm/<string:id>")
def confirm(id):
    return update_status(id, "Confirmed")


@app.route("/complete/<string:id>")
def complete(id):
    return update_status(id, "Completed")


@app.route("/cancel/<string:id>")
def cancel(id):
    return update_status(id, "Cancelled")



@app.route("/delete/<string:id>")
def delete(id):
    if not login_required():
        return redirect(url_for("login"))

    try:
        oid = ObjectId(id)
    except (InvalidId, TypeError):
        flash("Invalid appointment ID.", "danger")
        return redirect(url_for("dashboard"))

    collections["followups"].delete_many({"appointment_id": id})
    collections["appointments"].delete_one({"_id": oid})
    flash("Appointment deleted.", "success")
    return redirect(url_for("dashboard"))



@app.route("/followup/<string:id>")
def followup(id):
    if not login_required():
        return redirect(url_for("login"))

    appointment = get_appointment(id)
    if appointment is None:
        return redirect(url_for("dashboard"))

    return render_template(
        "followup.html",
        patient=appointment,
        followups=get_followups(id),
    )



@app.route("/save_followup/<string:id>", methods=["POST"])
def save_followup(id):
    if not login_required():
        return redirect(url_for("login"))

    notes = request.form.get("additional_notes", "")

    try:
        oid = ObjectId(id)
    except (InvalidId, TypeError):
        flash("Invalid appointment ID.", "danger")
        return redirect(url_for("dashboard"))

    collections["followups"].insert_one(
        {
            "appointment_id": id,
            "clinical_findings": request.form.get("clinical_findings"),
            "pain_scale": request.form.get("pain_scale"),
            "diagnosis": request.form.get("diagnosis"),
            "treatment_given": request.form.get("treatment_given"),
            "exercise_prescription": request.form.get("exercise_prescription"),
            "medicine_advice": request.form.get("medicine_advice"),
            "precautions": request.form.get("precautions"),
            "next_visit_date": request.form.get("next_visit_date"),
            "additional_notes": notes,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
    )

    collections["appointments"].update_one(
        {"_id": oid},
        {"$set": {"followup_notes": notes, "status": "Completed"}},
    )

    flash("Follow-up saved.", "success")
    return redirect(url_for("followup", id=id))




@app.route("/reviews", methods=["GET", "POST"])
def reviews():
    if request.method == "POST":
        patient_name = request.form.get("patient_name", "").strip()
        rating_raw = request.form.get("rating", "").strip()
        review_text = request.form.get("review", "").strip()

        try:
            rating = int(rating_raw)
        except Exception:
            rating = None

        if patient_name and review_text and rating is not None and 1 <= rating <= 5:
            collections["reviews"].insert_one(
                {
                    "patient_name": patient_name,
                    "rating": rating,
                    "review": review_text,
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                }
            )
            return redirect(url_for("home"))

        flash("Please provide a valid name, rating (1-5), and review message.", "danger")

    return redirect(url_for("home"))


@app.route("/delete_review/<string:review_id>")
def delete_review(review_id):
    """Delete a review by Mongo _id (string)."""
    if not login_required():
        return redirect(url_for("login"))

    try:
        oid = ObjectId(review_id)
        collections["reviews"].delete_one({"_id": oid})
    except (InvalidId, TypeError):
        flash("Invalid review ID.", "danger")
    except Exception as exc:
        flash(f"Failed to delete review: {exc}", "danger")

    return redirect(url_for("home"))




@app.route("/reports")
def reports():
    if not login_required():
        return redirect(url_for("login"))

    appointments = list(collections["appointments"].find({}).sort([("date", -1), ("_id", -1)]))
    for a in appointments:
        a["id"] = str(a.pop("_id"))
    return render_template("reports.html", appointments=appointments)



@app.route("/report/<string:id>")
def patient_report(id):
    if not login_required():
        return redirect(url_for("login"))

    appointment = get_appointment(id)
    if appointment is None:
        return redirect(url_for("dashboard"))
    return render_template(
        "patient_report.html",
        patient=appointment,
        followups=get_followups(id),
    )



def pdf_escape(value):
    return str(value or "").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


@app.route("/report/<string:id>/pdf")
def patient_report_pdf(id):
    if not login_required():
        return redirect(url_for("login"))

    appointment = get_appointment(id)
    if appointment is None:
        return redirect(url_for("dashboard"))

    followups = get_followups(id)

    lines = [
        "Physiotherapy Patient Report",
        "Dr. Pranav Pratyay - BPT, MPT (MSK & Orthopaedic)",
        f"Patient: {appointment['name']}",
        f"Phone: {appointment['contact']}",
        f"Date: {appointment['date']} {appointment['preferred_time'] or ''}",
        f"Problem: {appointment['problem']}",
        f"Status: {appointment['status']}",
        "",
        "Follow-up History",
    ]
    if followups:
        for item in followups:
            lines.extend(
                [
                    f"{item['created_at']} | Pain Scale: {item['pain_scale'] or 'N/A'}",
                    f"Diagnosis: {item['diagnosis'] or 'N/A'}",
                    f"Treatment: {item['treatment_given'] or 'N/A'}",
                    f"Next Visit: {item['next_visit_date'] or 'N/A'}",
                    "",
                ]
            )
    else:
        lines.append("No follow-up entries yet.")

    text_ops = ["BT", "/F1 12 Tf", "50 780 Td"]
    for index, line in enumerate(lines[:42]):
        if index:
            text_ops.append("0 -17 Td")
        text_ops.append(f"({pdf_escape(line[:88])}) Tj")
    text_ops.append("ET")
    stream = "\n".join(text_ops)
    objects = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj",
        "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj",
        "4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj",
        f"5 0 obj << /Length {len(stream.encode('utf-8'))} >> stream\n{stream}\nendstream endobj",
    ]
    pdf = "%PDF-1.4\n"
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf.encode("utf-8")))
        pdf += obj + "\n"
    xref_position = len(pdf.encode("utf-8"))
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    for offset in offsets[1:]:
        pdf += f"{offset:010d} 00000 n \n"
    pdf += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_position}\n%%EOF"

    return Response(
        pdf.encode("utf-8"),
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=patient-report-{id}.pdf"},
    )


@app.route("/checkdb")
def checkdb():
    # MongoDB replacement for SQLite schema inspection.
    return {
        "appointments_count": collections["appointments"].count_documents({}),
        "patients_count": unique_patient_count(),
        "followups_count": collections["followups"].count_documents({}),
        "reviews_count": collections["reviews"].count_documents({}),
        "doctors_count": collections["doctors"].count_documents({}),
        "admin_count": collections["users"].count_documents({"role": "admin"}),
    }




if __name__ == "__main__":
    app.run(debug=True)
