import unittest
from datetime import date, timedelta

import database

database.ensure_seed_data = lambda: None
database.get_collections = lambda: {}

import app as application
from bson.objectid import ObjectId


class MemoryCursor(list):
    def sort(self, sort_spec):
        for field, direction in reversed(sort_spec):
            super().sort(
                key=lambda document: document.get(field) or "",
                reverse=direction < 0,
            )
        return self


class MemoryCollection:
    def __init__(self):
        self.documents = []

    @staticmethod
    def _matches(document, query):
        for field, expected in query.items():
            actual = document.get(field)
            if isinstance(expected, dict) and "$in" in expected:
                if actual not in expected["$in"]:
                    return False
            elif actual != expected:
                return False
        return True

    def find(self, query=None, projection=None):
        query = query or {}
        return MemoryCursor(
            dict(document)
            for document in self.documents
            if self._matches(document, query)
        )

    def find_one(self, query=None):
        return next(iter(self.find(query)), None)

    def insert_one(self, document):
        stored = dict(document)
        stored.setdefault("_id", ObjectId())
        self.documents.append(stored)
        return type("InsertResult", (), {"inserted_id": stored["_id"]})()

    def update_one(self, query, update):
        for document in self.documents:
            if self._matches(document, query):
                document.update(update.get("$set", {}))
                return

    def update_many(self, query, update):
        for document in self.documents:
            if self._matches(document, query):
                document.update(update.get("$set", {}))

    def count_documents(self, query):
        return len(self.find(query))


class PatientManagementTests(unittest.TestCase):
    def setUp(self):
        self.users = MemoryCollection()
        self.appointments = MemoryCollection()
        self.followups = MemoryCollection()
        application.collections = {
            "users": self.users,
            "appointments": self.appointments,
            "followups": self.followups,
        }
        application.app.config.update(TESTING=True, SECRET_KEY="patient-tests")
        self.client = application.app.test_client()
        with self.client.session_transaction() as session:
            session["logged_in"] = True

    @staticmethod
    def appointment_form(name, phone, email="patient@example.com"):
        return {
            "name": name,
            "age": "35",
            "gender": "Other",
            "contact": phone,
            "email": email,
            "date": date.today().isoformat(),
            "preferred_time": "10:00",
            "status": "Confirmed",
            "address": "Clinic Road",
            "problem": "Back pain",
        }

    def test_repeat_bookings_share_one_patient_and_stable_identifier(self):
        form = self.appointment_form("Patient One", "+1 (555) 010-2000")
        self.client.post("/add_appointment", data=form)
        self.client.post("/add_appointment", data=form)

        self.assertEqual(application.unique_patient_count(), 1)
        self.assertEqual(self.appointments.count_documents({}), 2)
        self.assertEqual(
            self.appointments.documents[0]["patient_id"],
            self.appointments.documents[1]["patient_id"],
        )

    def test_directory_search_and_pagination(self):
        for index in range(21):
            self.users.insert_one(
                {
                    "role": "patient",
                    "name": f"Patient {index:02}",
                    "phone": f"+1 555 010 {index:04}",
                    "email": f"patient{index}@example.com",
                    "created_at": "2025-01-01T10:00:00",
                }
            )

        for query in ("Patient 07", "5550100007", "patient7@example.com"):
            response = self.client.get("/patients", query_string={"search": query})
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"Patient 07", response.data)

        page = self.client.get("/patients", query_string={"page": 2})
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Page 2 of 2", page.data)
        self.assertEqual(application.unique_patient_count(), 21)

    def test_profile_shows_legacy_and_linked_appointments_and_followups(self):
        patient_id = self.users.insert_one(
            {
                "role": "patient",
                "name": "Care History Patient",
                "age": "42",
                "gender": "Female",
                "phone": "+1 555 010 3000",
                "email": "history@example.com",
                "address": "Raipur",
                "created_at": "2024-06-01T09:00:00",
            }
        ).inserted_id
        self.users.insert_one(
            {
                "role": "patient",
                "name": "Care History Patient",
                "phone": "15550103000",
                "email": "HISTORY@example.com",
                "created_at": "2024-06-02T09:00:00",
            }
        )
        linked = self.appointments.insert_one(
            {
                "patient_id": str(patient_id),
                "name": "Care History Patient",
                "contact": "+1 555 010 3000",
                "email": "history@example.com",
                "date": (date.today() + timedelta(days=14)).isoformat(),
                "status": "Confirmed",
                "problem": "Shoulder pain",
                "address": "Raipur",
            }
        ).inserted_id
        legacy = self.appointments.insert_one(
            {
                "name": "Care History Patient",
                "contact": "15550103000",
                "email": "history@example.com",
                "date": "2020-01-10",
                "status": "Completed",
                "problem": "Back pain",
            }
        ).inserted_id
        for offset, status in ((3, "Pending"), (4, "Cancelled")):
            self.appointments.insert_one(
                {
                    "patient_id": str(patient_id),
                    "date": (date.today() + timedelta(days=offset)).isoformat(),
                    "status": status,
                    "problem": f"{status} visit",
                }
            )
        self.followups.insert_one(
            {
                "appointment_id": str(legacy),
                "created_at": "2020-01-12T10:00:00",
                "diagnosis": "Lumbar strain",
                "treatment_given": "Mobility and strengthening",
            }
        )

        response = self.client.get(f"/patients/{patient_id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Shoulder pain", response.data)
        self.assertIn(b"Back pain", response.data)
        self.assertIn(b"Upcoming", response.data)
        self.assertIn(b"Previous", response.data)
        self.assertIn(b"Confirmed", response.data)
        self.assertIn(b"Completed", response.data)
        self.assertIn(b"Pending", response.data)
        self.assertIn(b"Cancelled", response.data)
        self.assertIn(b"42 years", response.data)
        self.assertIn(b"2024-06-01", response.data)
        self.assertIn(b"Raipur", response.data)
        self.assertIn(b"Lumbar strain", response.data)
        self.assertEqual(application.unique_patient_count(), 1)
        self.assertEqual(len([linked, legacy]), 2)

    def test_edit_updates_patient_and_rejects_duplicate_contact(self):
        first_id = self.users.insert_one(
            {"role": "patient", "name": "First", "phone": "15550104000", "email": "first@example.com"}
        ).inserted_id
        self.users.insert_one(
            {"role": "patient", "name": "Second", "phone": "15550104001", "email": "second@example.com"}
        )
        legacy_appointment_id = self.appointments.insert_one(
            {
                "contact": "15550104000",
                "email": "first@example.com",
                "problem": "Legacy visit",
                "date": "2022-01-10",
                "status": "Completed",
            }
        ).inserted_id

        response = self.client.post(
            f"/patients/{first_id}/edit",
            data={"name": "First Updated", "age": "41", "gender": "Other", "phone": "15550104000", "email": "first@example.com", "address": "New address"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.users.documents[0]["name"], "First Updated")
        self.assertEqual(self.users.documents[0]["address"], "New address")
        self.assertEqual(
            self.appointments.find_one({"_id": legacy_appointment_id})["patient_id"],
            str(first_id),
        )
        profile = self.client.get(f"/patients/{first_id}")
        self.assertIn(b"Legacy visit", profile.data)

        response = self.client.post(
            f"/patients/{first_id}/edit",
            data={"name": "First Updated", "phone": "15550104001", "email": "first@example.com"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.users.documents[0]["phone"], "15550104000")
        self.assertIn(b"already assigned", response.data)


if __name__ == "__main__":
    unittest.main()