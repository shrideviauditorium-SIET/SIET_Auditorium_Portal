import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from pymongo import ASCENDING, UpdateOne
from pymongo.errors import DuplicateKeyError

# Import existing MongoDB connection
from database import db


ROOT_DIR = Path(__file__).resolve().parent

# MongoDB collections
bookings_collection = db["bookings"]
registrations_collection = db["registrations"]

# Unique indexes
bookings_collection.create_index(
    [("id", ASCENDING)], unique=True
)

registrations_collection.create_index(
    [("email", ASCENDING)], unique=True
)

ALLOWED_PUT_FILES = {"/booking.json", "/registrations.json"}

ALLOWED_STATUSES = {
    "PENDING",
    "CONFIRMED",
    "CANCELLED",
    "REJECTED"
}

# ==========================================
# MONGODB HELPERS
# ==========================================

def _mongo_records(collection):
    return list(collection.find({}, {"_id": 0}))


def _get_booking(booking_id):
    return bookings_collection.find_one(
        {"id": booking_id},
        {"_id": 0}
    )


def _sync_collection(collection, records, unique_field):
    """
    Synchronize the complete JSON array received from the frontend
    with MongoDB.

    Existing records are updated, new records are inserted,
    and records omitted from the array are deleted.
    """

    if not isinstance(records, list):
        raise ValueError("Expected a JSON array")

    seen = set()
    operations = []

    for item in records:

        if not isinstance(item, dict):
            raise ValueError("Every record must be a JSON object")

        key = str(item.get(unique_field) or "").strip()

        if not key:
            raise ValueError(f"Missing {unique_field}")

        if key in seen:
            raise ValueError(f"Duplicate {unique_field}: {key}")

        seen.add(key)

        document = dict(item)
        document.pop("_id", None)

        if unique_field == "id":
            existing = collection.find_one(
                {unique_field: key},
                {"_id": 0}
            )

            # Preserve confirmed bookings, as in the old JSON server
            if existing and str(
                existing.get("status") or ""
            ).upper() == "CONFIRMED":

                document["status"] = "CONFIRMED"

                if (
                    existing.get("confirmed_by")
                    and not document.get("confirmed_by")
                ):
                    document["confirmed_by"] = existing["confirmed_by"]

            else:
                incoming_status = str(
                    document.get("status") or ""
                ).strip().upper()

                document["status"] = (
                    incoming_status
                    if incoming_status in ALLOWED_STATUSES
                    else "PENDING"
                )

        operations.append(
            UpdateOne(
                {unique_field: key},
                {"$set": document},
                upsert=True
            )
        )

    if operations:
        collection.bulk_write(operations, ordered=True)

    # Remove records not present in the incoming complete array
    if seen:
        collection.delete_many({
            unique_field: {"$nin": list(seen)}
        })
    else:
        collection.delete_many({})


# ==========================================
# HTTP HANDLER
# ==========================================

class AuditoriumHandler(SimpleHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        super().__init__(
            *args,
            directory=str(ROOT_DIR),
            **kwargs
        )

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _send_json(self, status, data):
        raw = json.dumps(data).encode("utf-8")
    
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            print("MongoDB booking write completed")
            
            print(
                "Total bookings:",
                bookings_collection.count_documents({})
            )
            
            print("Booking IDs:", list(
                bookings_collection.find({}, {"_id": 0, "id": 1})
            ))
    
        except (BrokenPipeError, ConnectionResetError):
            print("Client disconnected before receiving response.")
            
    def _read_json_body(self):
        try:
            content_length = int(
                self.headers.get("Content-Length", "0")
            )

            if content_length <= 0:
                self.send_error(400, "Empty request body")
                return None

            raw_body = self.rfile.read(content_length)

            return json.loads(raw_body.decode("utf-8"))

        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.send_error(400, f"Invalid JSON: {exc}")
            return None

    # ======================================
    # GET: READ FROM MONGODB
    # ======================================

    def do_GET(self):

        parsed_path = urlparse(self.path).path

        if parsed_path=="/":
            self.path="/SIET_Auditorium_Portal.html"
        try:
            if parsed_path == "/booking.json":
                self._send_json(
                    200,
                    _mongo_records(bookings_collection)
                )
                return

            if parsed_path in {
                "/registrations.json",
                "/registration.json"
            }:
                self._send_json(
                    200,
                    _mongo_records(registrations_collection)
                )
                return

            super().do_GET()

        except Exception as exc:
            print(f"[MONGODB GET ERROR] {exc}")
            self._send_json(500, {
                "ok": False,
                "error": "Database read failed"
            })

    # ======================================
    # PUT: UPDATE / SYNCHRONIZE RECORDS
    # ======================================

    def do_PUT(self):

        parsed_path = urlparse(self.path).path

        if parsed_path not in ALLOWED_PUT_FILES:
            self.send_error(405, "PUT not allowed for this path")
            return

        parsed_json = self._read_json_body()

        if parsed_json is None:
            return

        try:
            if parsed_path == "/booking.json":

                _sync_collection(
                    bookings_collection,
                    parsed_json,
                    "id"
                )

                self._send_json(200, {
                    "ok": True,
                    "collection": "bookings",
                    "total": bookings_collection.count_documents({})
                })

            else:

                _sync_collection(
                    registrations_collection,
                    parsed_json,
                    "email"
                )

                self._send_json(200, {
                    "ok": True,
                    "collection": "registrations",
                    "total": registrations_collection.count_documents({})
                })

        except DuplicateKeyError:
            self._send_json(409, {
                "ok": False,
                "error": "Duplicate record"
            })

        except Exception as exc:
            print(f"[MONGODB PUT ERROR] {exc}")
            self._send_json(500, {
                "ok": False,
                "error": str(exc)
            })

    # ======================================
    # POST: BOOKING OPERATIONS
    # ======================================

    def do_POST(self):

        parsed_path = urlparse(self.path).path
        payload = self._read_json_body()

        if payload is None:
            return

        if not isinstance(payload, dict):
            self.send_error(400, "Expected a JSON object")
            return

        try:

            # --------------------------------
            # Notify admin of new request
            # --------------------------------

            if parsed_path == "/api/bookings/notify-admin":

                booking = (
                    payload.get("booking")
                    if isinstance(payload.get("booking"), dict)
                    else payload
                )

                if not booking.get("id"):
                    self.send_error(400, "Missing booking payload")
                    return

                # Make sure the booking exists in MongoDB
                booking_id = str(booking["id"]).strip()

                print("[MAIL DEBUG] Received booking ID:", booking_id)

                existing = _get_booking(booking_id)

                print("[MAIL DEBUG] MongoDB booking found:", existing is not None)

                if not existing:
                    print("[MAIL DEBUG] Booking does not exist in MongoDB")
                    self.send_error(404, "Booking not found in MongoDB")
                    return

                return

            # --------------------------------
            # Confirm booking
            # --------------------------------

            if parsed_path == "/api/bookings/confirm":

                booking_id = str(
                    payload.get("id") or ""
                ).strip()

                confirmed_by = str(
                    payload.get("confirmed_by") or ""
                ).strip()

                if not booking_id or not confirmed_by:
                    self.send_error(400, "Missing id or confirmed_by")
                    return

                result = bookings_collection.update_one(
                    {"id": booking_id},
                    {
                        "$set": {
                            "status": "CONFIRMED",
                            "confirmed_by": confirmed_by
                        }
                    }
                )

                if result.matched_count == 0:
                    self.send_error(404, "Booking not found")
                    return

                matched = _get_booking(booking_id)

                
                return

            # --------------------------------
            # Booking decision
            # --------------------------------

            if parsed_path == "/api/bookings/decision":

                booking_id = str(
                    payload.get("id") or ""
                ).strip()

                decision = str(
                    payload.get("status") or ""
                ).strip().upper()

                admin_email = str(
                    payload.get("admin_email") or ""
                ).strip()

                note = str(
                    payload.get("note") or ""
                ).strip()

                if (
                    not booking_id
                    or decision not in {
                        "CONFIRMED",
                        "CANCELLED",
                        "REJECTED"
                    }
                ):
                    self.send_error(400, "Invalid id or decision status")
                    return

                updates = {"status": decision}

                if decision == "CONFIRMED" and admin_email:
                    updates["confirmed_by"] = admin_email

                result = bookings_collection.update_one(
                    {"id": booking_id},
                    {"$set": updates}
                )

                if result.matched_count == 0:
                    self.send_error(404, "Booking not found")
                    return

                matched = _get_booking(booking_id)

                return

            self.send_error(405, "POST not allowed for this path")

        # Inside /api/bookings/notify-admin (after existing check):
            self._send_json(200, {"ok": True, "booking": existing})
            return
            
            # Inside /api/bookings/confirm (after matched = _get_booking(booking_id)):
            self._send_json(200, {"ok": True, "booking": matched})
            return
            
            # Inside /api/bookings/decision (after matched = _get_booking(booking_id)):
            self._send_json(200, {"ok": True, "booking": matched})
            return

        except Exception as exc:
            print(f"[MONGODB POST ERROR] {exc}")
            self._send_json(500, {
                "ok": False,
                "error": "Database operation failed"
            })


# ==========================================
# START SERVER
# ==========================================

def main():

    port = int(os.environ.get("PORT", 10000))

    server = ThreadingHTTPServer(
        ("0.0.0.0", port),
        AuditoriumHandler
    )

    print(
        f"Serving {ROOT_DIR} at "
        f"http://localhost:{port}"
    )
    print("Database: MongoDB Atlas")
    print("Collections: bookings, registrations")

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nShutting down server.")

    finally:
        server.server_close()


if __name__ == "__main__":
    main()
