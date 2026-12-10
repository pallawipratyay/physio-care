from __future__ import annotations

import os
from datetime import datetime, timezone

from pymongo import MongoClient


MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "physio_db")


def get_client() -> MongoClient:
    return MongoClient(MONGO_URI)


def get_db():
    client = get_client()
    return client[MONGO_DB_NAME]


def get_collections():
    db = get_db()
    return {
        "appointments": db["appointments"],
        "reviews": db["reviews"],
        "contacts": db["contacts"],
        "doctors": db["doctors"],
        "services": db["services"],
        "gallery": db["gallery"],
        "users": db["users"],
        # internal: followups/history is still used by the app
        "followups": db["followups"],
    }


def ensure_seed_data():
    """Seeds default doctor + admin login user (keeps existing login working)."""
    cols = get_collections()
    doctors_col = cols["doctors"]
    users_col = cols["users"]

    doctor_default = {
        "name": "Dr. Pranav Pratyay",
        "qualification": "BPT, MPT (MSK & Orthopaedic)",
        "specialization": "Physiotherapy, Sports Injury Rehabilitation, Manual Therapy, Post Surgery Rehabilitation",
        "phone": os.getenv("DOCTOR_PHONE", "+91 7903209376"),
        "email": os.getenv("DOCTOR_EMAIL", "pranavpratyay@gmail.com"),
        "location": "Raipur, Chhattisgarh, India",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    if doctors_col.count_documents({}) == 0:
        doctors_col.insert_one(doctor_default)

    # Existing app login expects a document with username/password.
    admin_username = os.getenv("ADMIN_USERNAME", "doctor")
    admin_password = os.getenv("ADMIN_PASSWORD", "1234568")

    if users_col.count_documents({"username": admin_username}) == 0:
        users_col.insert_one(
            {
                "username": admin_username,
                "password": admin_password,
                "role": "admin",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )


