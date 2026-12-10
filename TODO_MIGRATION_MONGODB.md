# MongoDB Migration TODO

- [x] Step 1: Update `database.py` to use the exact collection names required:
  - appointments, reviews, contacts, doctors, services, gallery, users

- [x] Step 2: Update `app.py` to use those exact collection names.
- [x] Step 3: Add Contact form persistence to `contacts` collection (route exists in current app.py or update if needed, without changing URLs/UI).
- [x] Step 4: Add review deletion route by id (Mongo `_id`) that deletes from `reviews`.
- [x] Step 5: Ensure Flask routes and URLs remain unchanged.
- [x] Step 6: Ensure no SQL-related code remains.

- [ ] Step 7: Quick runtime check: start app and verify review ordering + deletion + appointment booking basics.

