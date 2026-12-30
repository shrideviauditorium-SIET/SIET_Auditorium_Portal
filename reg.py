import json
from pathlib import Path
import re
import threading
import streamlit as st
from database import db

with st.spinner("Connecting..."):
    try:
        db.command("ping")
        #MongoDB Atlas Connection Test
        st.write("`Connected`")
    except Exception as exc:
        #st.write(f"MongoDB Atlas: Disconnected ({exc}")
        st.write("Connection Failed!")

bookings_collection = db["bookings"]

st.markdown(
    """
    <style>
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        header {visibility: hidden;}
        [data-testid="stToolbar"] {display: none;}
        [data-testid="stDecoration"] {display: none;}
    </style>
    """,
    unsafe_allow_html=True,
)

# st.set_page_config must be the first Streamlit command
st.set_page_config(
    page_title="SIET Auditorium Portal",
    page_icon="🧑‍🎓",
    layout="wide",
)

def inject_custom_css() -> None:
    """Inject clean styling for the two-column registration and admin login portal."""
    st.markdown(
        """
        <style>
        .block-container {
            max-width: 1120px;
            padding-top: 2rem;
            padding-bottom: 3rem;
        }

        [data-testid="stForm"] {
            background-color: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            padding: 1.6rem 1.75rem;
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
        }

        [data-testid="stWidgetLabel"] p {
            font-weight: 600;
            color: #1e293b;
            font-size: 0.95rem;
        }

        [data-testid="stTextInput"] input,
        [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
            border-radius: 8px;
            border-color: #cbd5e1;
        }

        [data-testid="stTextInput"] input:focus {
            border-color: #1d4ed8;
            box-shadow: 0 0 0 2px rgba(29, 78, 216, 0.15);
        }

        [data-testid="stFormSubmitButton"] button {
            width: 100%;
            background-color: #1d4ed8;
            color: #ffffff;
            font-weight: 600;
            border: none;
            border-radius: 8px;
            padding: 0.65rem 1.2rem;
            transition: background-color 0.2s ease;
        }

        [data-testid="stFormSubmitButton"] button:hover {
            background-color: #1e40af;
            color: #ffffff;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


inject_custom_css()

SALUTATIONS = ["Mr.", "Ms.", "Mrs.", "Miss", "Dr.", "Prof."]

INSTITUTES = [
    "Shridevi Institute of Engineering & Technology",
    "Shridevi Institute of Medical Science & Research Hospital",
    "Shridevi Institute of Allied Health Sciences",
    "Shridevi Institute of Pharmaceutical Sciences",
    "Shridevi College of Physiotherapy",
    "Shridevi College of Nursing",
    "Shridevi Degree College",
    "Shridevi Polytechnic",
    "Shridevi ITI",
    "Shridevi PU College",
    "test"
]

VALID_EMAILS = {
    INSTITUTES[0]: "principal@shrideviengineering.org",
    INSTITUTES[1]: "principalshridevi@gmail.com",
    INSTITUTES[2]: "princisipms@gmail.com",
    INSTITUTES[3]: "shridevipharmacy@gmail.com",
    INSTITUTES[4]: "shrideviphysiotherapy@gmail.com",
    INSTITUTES[5]: "shridevinursing@gmail.com",
    INSTITUTES[6]: "sreenivasa.hv@gmail.com",
    INSTITUTES[7]: "lokeshhosamane1@gmail.com",
    INSTITUTES[8]: "purushothamaps123@gmail.com",
    INSTITUTES[9]: "shridevipucollege2024@gmail.com",
    INSTITUTES[10]:"praffulnavii@gmail.com"
}

JSON_FILE = Path(__file__).with_name("registrations.json")
FILE_LOCK = threading.Lock()

def normalize_phone(raw_phone: str) -> str:
    """Strip spaces, dashes, and parentheses for consistent phone storage."""
    return re.sub(r"[()\s-]", "", raw_phone.strip())


def is_valid_phone(cleaned_phone: str) -> bool:
    """Accept a 10-digit mobile number or +countrycode with 10 to 15 digits."""
    digits_only = cleaned_phone.lstrip("+")
    if not digits_only.isdigit():
        return False
    if cleaned_phone.startswith("+"):
        return 10 <= len(digits_only) <= 15
    return len(digits_only) == 10

from database import db

registrations_collection = db["registrations"]

def load_registrations() -> list[dict]:
    """Load all registration records from MongoDB Atlas."""
    try:
        records = list(
            registrations_collection.find({}, {"_id": 0})
        )
        return records

    except Exception as exc:
        print(f"[MONGODB] Failed to load registrations: {exc}")
        return []


def save_registration_to_mongodb(record: dict) -> bool:
    """Save a new registration record to MongoDB Atlas."""
    try:
        # Remove MongoDB-generated ID if supplied
        record = record.copy()
        record.pop("_id", None)

        registrations_collection.insert_one(record)

        print(
            f"[MONGODB] Registration saved: "
            f"{record.get('email', 'Unknown')}"
        )
        return True

    except Exception as exc:
        print(f"[MONGODB] Failed to save registration: {exc}")
        return False


def authenticate_admin(email: str, password: str) -> dict | None:
    """Return matching admin record from registrations.json if credentials are valid."""
    clean_email = email.strip().lower()
    for user in load_registrations():
        stored_email = user.get("email", "").strip().lower()
        stored_pin = user.get("pin", "")
        if stored_email == clean_email and stored_pin in (password, password) and user.get('inst',"")=="Admin":
            return user
    return None


if "logged_in_admin" not in st.session_state:
    st.session_state["logged_in_admin"] = None

import json
import secrets
import smtplib
import threading
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

REGISTRATIONS_PATH = Path(__file__).resolve().with_name("registrations.json")
REG_LOCK = threading.Lock()
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587


def _read_registrations_safe() -> list[dict]:
    """Read registration records from MongoDB Atlas."""
    try:
        return list(
            registrations_collection.find({}, {"_id": 0})
        )
    except Exception as exc:
        print(f"[MONGODB] Registration read failed: {exc}")
        return []


def _write_registrations_atomic(records: list[dict]) -> None:
    """
    Synchronize registration records with MongoDB Atlas.

    Preserves the previous JSON behavior:
    records in the supplied list become the complete collection.
    """
    try:
        clean_records = []

        for record in records:
            record = record.copy()
            record.pop("_id", None)
            clean_records.append(record)

        emails = [
            record.get("email")
            for record in clean_records
        ]

        if len(emails) != len(set(emails)):
            raise ValueError("Duplicate registration emails found")

        if any(not email for email in emails):
            raise ValueError("Every registration must have an email")

        # Replace collection contents with supplied records
        registrations_collection.delete_many({})

        if clean_records:
            registrations_collection.insert_many(clean_records)

        print(
            f"[MONGODB] Successfully synchronized "
            f"{len(clean_records)} registrations"
        )

    except Exception as exc:
        print(f"[MONGODB] Registration write failed: {exc}")
        raise

def _get_admin_smtp_creds() -> tuple[str, str]:
    with REG_LOCK:
        records = _read_registrations_safe()
    for row in records:
        if isinstance(row, dict) and str(row.get("inst") or "").strip().lower() == "admin":
            sender = str(row.get("email") or "").strip()
            app_pw = str(row.get("app_password") or "").replace(" ", "").strip()
            if sender and app_pw:
                return sender, app_pw
    raise RuntimeError("Admin email or app_password missing in registrations.json.")

def _load_admin_mail_config() -> tuple[str, str, str]:

    admin_entry = db["registrations"].find_one(
        {
            "inst": {"$regex": "^admin$", "$options": "i"},
            "email": {
                "$regex": "^rayan\\.hussain1512@gmail\\.com$",
                "$options": "i"
            }
        },
        {
            "_id": 0,
            "email": 1,
            "app_password": 1,
            "gmail_app_password": 1
        }
    )

    if not admin_entry:
        admin_entry = db["registrations"].find_one(
            {
                "inst": {"$regex": "^admin$", "$options": "i"}
            },
            {
                "_id": 0,
                "email": 1,
                "app_password": 1,
                "gmail_app_password": 1
            }
        )

    if not admin_entry:
        return "", "", ""

    admin_email = str(
        admin_entry.get("email") or ""
    ).strip()

    app_password = str(
        admin_entry.get("app_password")
        or admin_entry.get("gmail_app_password")
        or ""
    ).replace(" ", "").strip()

    return admin_email, app_password, admin_email

def _send_gmail(to_email: str, subject: str, body_text: str) -> bool:
    recipient = (to_email or "").strip()
    sender, app_password, _ = _load_admin_mail_config()
    if not recipient or not sender or not app_password:
        print("[MAIL] Skipped: Admin email or app_password missing in registrations.json.")
        return False

    msg = MIMEMultipart("alternative")
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.attach(MIMEText(body_text, "plain", "utf-8"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(sender, app_password)
            server.sendmail(sender, [recipient], msg.as_string())
        print(f"[MAIL] Sent to {recipient}: {subject}")
        return True
    except Exception as exc:
        print(f"[MAIL] Failed to send to {recipient}: {exc}")
        return False

def send_update_to_requestee(
    booking: dict,
    decision: str,
    admin_email: str | None = None,
    note: str = "",
) -> bool:
    default_admin_email, _, _ = _load_admin_mail_config()
    # Check common email field names in the booking document
    recipient = str(
        booking.get("coordinatorEmail")
        or booking.get("email")
        or booking.get("requestee_email")
        or ""
    ).strip()
    if not recipient:
        print(f"[MAIL] Skipped: No recipient email found on booking {booking.get('id')}")
        return False

    normalized = str(decision or booking.get("status") or "UPDATED").strip().upper()
    booking_id = booking.get("id", "N/A")
    title = booking.get("title", "Untitled Event")
    date = booking.get("date", "N/A")
    start_time = booking.get("startTime", "")
    end_time = booking.get("endTime", "")
    reviewer = (admin_email or booking.get("confirmed_by") or default_admin_email).strip()

    subject = f"[Auditorium Booking {normalized}] {title} ({date}) — {booking_id}"
    body = (
        f"Your auditorium booking request has been {normalized.lower()}.\n\n"
        f"Booking ID:  {booking_id}\n"
        f"Event Title: {title}\n"
        f"Date:        {date}\n"
        f"Time:        {start_time} - {end_time}\n"
        f"Decision:    {normalized}\n"
        f"Updated By:  {reviewer}\n"
    )
    if note:
        body += f"Remarks:     {note}\n"

    return _send_gmail(recipient, subject, body)

def authorize_fp(inst: str, email: str) -> bool:
    clean_inst = str(inst or "").strip().lower()
    clean_email = str(email or "").strip().lower()
    if not clean_inst or not clean_email:
        return False

    with REG_LOCK:
        records = _read_registrations_safe()

    return any(
        isinstance(row, dict)
        and str(row.get("inst") or "").strip().lower() == clean_inst
        and str(row.get("email") or "").strip().lower() == clean_email
        for row in records
    )


def gen_otp_n_send_email(to_email: str) -> str | None:
    recipient = str(to_email or "").strip().lower()
    if not recipient:
        return None

    otp = f"{secrets.randbelow(1_000_000):06d}"

    try:
        sender, app_password = _get_admin_smtp_creds()
        msg = MIMEMultipart("alternative")
        msg["From"] = sender
        msg["To"] = recipient
        msg["Subject"] = "SIET Auditorium — Password Reset OTP"
        body = (
            "Your One-Time Password (OTP) to reset your SIET Auditorium account password is:\n\n"
            f"  {otp}\n\n"
            "If you did not request this, ignore this email."
        )
        msg.attach(MIMEText(body, "plain", "utf-8"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(sender, app_password)
            server.sendmail(sender, [recipient], msg.as_string())
        return otp
    except Exception as exc:
        print(f"[OTP MAIL ERROR] {exc}")
        return None


def update_password(inst: str, email: str, new_password: str) -> bool:
    clean_inst = str(inst or "").strip().lower()
    clean_email = str(email or "").strip().lower()
    clean_pw = str(new_password or "").strip()
    if not clean_inst or not clean_email or len(clean_pw) < 6:
        return False

    with REG_LOCK:
        records = _read_registrations_safe()
        updated = False
        for row in records:
            if (
                isinstance(row, dict)
                and str(row.get("inst") or "").strip().lower() == clean_inst
                and str(row.get("email") or "").strip().lower() == clean_email
            ):
                row["pin"] = clean_pw
                updated = True
                break
        if not updated:
            return False
        _write_registrations_atomic(records)
    return True

def render_registration_column() -> None:
    """Left column: Auditorium registration form."""
    st.subheader("Register")
    st.caption("SIET Auditorium Registration — official institute email required")

    with st.form("auditorium_registration_form"):
        salutation = st.radio(
            "Title:",
            options=SALUTATIONS,
            horizontal=True,
            key="reg_sal",
        )
        full_name = st.text_input(
            "Full Name:",
            placeholder="Enter your full name",
            key="reg_name",
        )
        inst_name = st.selectbox("Institute:", options=INSTITUTES, key="reg_inst")
        email = st.text_input(
            "Email ID:",
            placeholder="you@siet.edu",
            key="reg_email",
        )
        phone = st.text_input(
            "Phone Number:",
            placeholder="9876543210",
            key="reg_phone",
        )
        password = st.text_input("Password:", type="password", key="reg_password")
        agree = st.checkbox(
            "I confirm my registration details are accurate.",
            key="reg_agree",
        )

        submitted = st.form_submit_button("Register", use_container_width=True)

    if submitted:
        clean_name = " ".join(full_name.split())
        clean_email = email.strip().lower()
        clean_phone = normalize_phone(phone)
        display_name = f"{salutation} {clean_name}"
        expected_email = VALID_EMAILS.get(inst_name, "").strip().lower()

        if not clean_name or not clean_email or not clean_phone or not password:
            st.error("Please fill in your full name, email ID, phone number, and password.")
        elif "@" not in clean_email or "." not in clean_email.split("@")[-1]:
            st.error("Please enter a valid email ID.")
        elif expected_email and clean_email != expected_email:
            st.error(
                f"Email ID does not match the registered official email for {inst_name}."
            )
        elif not is_valid_phone(clean_phone):
            st.error("Please enter a valid 10-digit phone number (or include +country code).")
        elif len(password) < 6:
            st.error("Password must be at least 6 characters long.")
        elif not agree:
            st.warning("Please check the confirmation box before submitting.")
        else:
            existing = load_registrations()
            duplicate = any(
                item.get("email", "").strip().lower() == clean_email
                for item in existing
            )

            if duplicate:
                st.warning(f"An account with {clean_email} is already registered.")
            else:
                record = {
                    "sal": salutation,
                    "name": clean_name,
                    "inst": inst_name,
                    "email": clean_email,
                    "phone": clean_phone,
                    "pin": password,
                }
                try:
                    save_registration_to_mongodb(record)
                    st.success(
                        f"Registered {display_name} from {inst_name} for the SIET Auditorium."
                    )
                except Exception as exc:
                    st.error(f"Could not save registration: {exc}")

    if st.button("Forgot Password?", use_container_width=True,type="primary"):
        st.session_state["show_fp"] = not st.session_state.get("show_fp", False)

    if st.session_state.get("show_fp", False):
        st.markdown("#### Reset Password")
        fp_inst = st.selectbox("Select your Institute:", options=INSTITUTES, key="fp_inst")
        fp_email = st.text_input(
            "Enter your registered Email ID:",
            placeholder="registered email",
            key="fp_email",
        )

        col_send, col_reset = st.columns([1, 1])
        with col_send:
            if st.button("Send OTP", use_container_width=True, key="fp_send_otp"):
                clean_fp_email = fp_email.strip().lower()
                if not clean_fp_email:
                    st.error("Please enter your registered email ID.")
                elif not authorize_fp(fp_inst, clean_fp_email):
                    st.error("No registered account matches this institute and email ID.")
                else:
                    otp = gen_otp_n_send_email(clean_fp_email)
                    if otp:
                        st.session_state["fp_otp"] = otp
                        st.session_state["fp_verified_target"] = (fp_inst, clean_fp_email)
                        st.session_state["fp_otp_verified"] = False
                        st.success("OTP sent to your registered email. Please check your inbox.")
                    else:
                        st.error("Could not send OTP email. Check admin SMTP settings.")

        with col_reset:
            if st.button("Close", use_container_width=True, key="fp_close"):
                st.session_state["show_fp"] = False
                st.session_state.pop("fp_otp", None)
                st.session_state.pop("fp_verified_target", None)
                st.session_state["fp_otp_verified"] = False
                st.rerun()

        if st.session_state.get("fp_otp"):
            with st.form("forgot_password_verify_form"):
                fp_otp_input = st.text_input(
                    "Enter your OTP:",
                    placeholder="6-digit OTP",
                    key="fp_otp_input",
                )
                new_password = st.text_input(
                    "Enter New Password:",
                    type="password",
                    key="fp_new_password",
                )
                confirm_password = st.text_input(
                    "Confirm New Password:",
                    type="password",
                    key="fp_confirm_password",
                )
                update_submitted = st.form_submit_button(
                    "Update Password", use_container_width=True
                )

            if update_submitted:
                target = st.session_state.get("fp_verified_target")
                expected_otp = st.session_state.get("fp_otp")

                if not target or target != (fp_inst, fp_email.strip().lower()):
                    st.error("Institute or email changed. Please request a new OTP.")
                elif fp_otp_input.strip() != expected_otp:
                    st.error("Invalid OTP. Please check your inbox and try again.")
                elif len(new_password) < 6:
                    st.error("New password must be at least 6 characters long.")
                elif new_password != confirm_password:
                    st.error("Passwords do not match.")
                else:
                    import time
                    if update_password(fp_inst, fp_email.strip().lower(), new_password):
                        st.session_state["show_fp"] = False
                        st.session_state.pop("fp_otp", None)
                        st.session_state.pop("fp_verified_target", None)
                        st.session_state.pop("fp_otp_verified", None)
                        st.toast("Password updated successfully. You can now log in.", icon="✅",duration="long")
                        st.success("Password updated successfully. You can now log in.")
                        placeholder = st.empty()
                        placeholder.success("Password updated successfully. You can now log in.")
                        placeholder.empty()
                        st.rerun()
                    else:
                        st.error("Could not update password. Please try again.")                
                
            
BOOKINGS_FILE = Path(__file__).with_name("booking.json")

def _parse_minutes(value: str | None) -> int | None:
    raw = str(value or "").strip().upper()
    if not raw:
        return None

    match = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)?$", raw)
    if not match:
        return None

    hours = int(match.group(1))
    mins = int(match.group(2))
    meridiem = match.group(3)

    if meridiem == "PM" and hours != 12:
        hours += 12
    elif meridiem == "AM" and hours == 12:
        hours = 0

    return hours * 60 + mins

def load_bookings(json_path=None) -> list[dict]:
    """Read all booking records from MongoDB Atlas."""
    try:
        bookings = list(
            bookings_collection.find({}, {"_id": 0})
        )
        return bookings

    except Exception as exc:
        print(f"[MONGODB] Failed to load bookings: {exc}")
        return []


def save_bookings(bookings: list[dict]) -> None:
    """Synchronize booking records with MongoDB Atlas."""
    try:
        clean_bookings = []

        for booking in bookings:
            if not isinstance(booking, dict):
                continue

            booking = booking.copy()
            booking.pop("_id", None)
            clean_bookings.append(booking)

        booking_ids = [
            str(booking.get("id", "")).strip()
            for booking in clean_bookings
        ]

        if any(not booking_id for booking_id in booking_ids):
            raise ValueError("Every booking must have an ID")

        if len(booking_ids) != len(set(booking_ids)):
            raise ValueError("Duplicate booking IDs found")

        # Replace collection contents
        bookings_collection.delete_many({})

        if clean_bookings:
            bookings_collection.insert_many(clean_bookings)

        print(
            f"[MONGODB] Successfully saved "
            f"{len(clean_bookings)} bookings"
        )

    except Exception as exc:
        print(f"[MONGODB] Failed to save bookings: {exc}")
        raise

def find_overlapping_bookings(target: dict, bookings: list[dict]) -> list[dict]:
    t_date = str(target.get("date") or "").strip()
    t_id = str(target.get("id") or "")
    t_start = _parse_minutes(target.get("startTime"))
    t_end = _parse_minutes(target.get("endTime"))

    overlaps: list[dict] = []
    for row in bookings:
        if not isinstance(row, dict) or str(row.get("id") or "") == t_id:
            continue
        if str(row.get("date") or "").strip() != t_date:
            continue

        status = str(row.get("status") or "").strip().upper()
        if status not in {"CONFIRMED", "PENDING"}:
            continue

        o_start = _parse_minutes(row.get("startTime"))
        o_end = _parse_minutes(row.get("endTime"))

        if None in (t_start, t_end, o_start, o_end) or (t_start < o_end and o_start < t_end):
            overlaps.append(row)

    return overlaps


def confirm_booking_in_mongodb(
    booking_id: object,
    title: str,
) -> bool:
    """Mark a matching pending booking as CONFIRMED in MongoDB Atlas."""

    try:
        if booking_id is not None:
            query = {"id": str(booking_id).strip()}
        else:
            query = {
                "title": title,
                "status": {"$regex": "^pending$", "$options": "i"}
            }

        result = bookings_collection.update_one(
            query,
            {
                "$set": {
                    "status": "CONFIRMED"
                }
            }
        )

        if result.matched_count == 0:
            print("[MONGODB] No matching booking found.")
            return False

        print(f"[MONGODB] Booking {booking_id} confirmed.")
        return True

    except Exception as exc:
        print(f"[MONGODB] Booking confirmation failed: {exc}")
        return False

def render_admin_booking_approvals() -> None:
    st.subheader("Pending Auditorium Requests (Admin)")
    bookings = load_bookings()
    pending = [
        b for b in bookings if str(b.get("status") or "").strip().upper() == "PENDING"
    ]

    if not pending:
        st.info("No pending bookings to review.")
        return

    logged_in_admin = st.session_state.get("logged_in_admin") or {}
    current_admin_email = str(logged_in_admin.get("email") or "").strip()

    for booking in pending:
        b_id = str(booking.get("id") or "")
        title = booking.get("title") or "Untitled Event"
        date = booking.get("date") or ""
        window = f"{booking.get('startTime', '')} - {booking.get('endTime', '')}"
        dept = booking.get("department") or "N/A"

        overlaps = find_overlapping_bookings(booking, bookings)
        confirmed_conflicts = [
            o for o in overlaps if str(o.get("status") or "").strip().upper() == "CONFIRMED"
        ]

        with st.container(border=True):
            st.markdown(f"**{title}** — `{date}` ({window}) · *{dept}*")

            if overlaps:
                lines = "\n".join(
                    f"- **{o.get('title', 'Untitled')}** ({o.get('startTime', '')}–{o.get('endTime', '')}) "
                    f"`{str(o.get('status', '')).upper()}`"
                    for o in overlaps
                )
                st.error(f"⚠️ Overlap detected with {len(overlaps)} request(s):\n{lines}")

            override_key = f"override_overlap_{b_id}"
            if confirmed_conflicts:
                st.warning("Slot already has a CONFIRMED booking. Override only if intentional.")
                allow_override = st.checkbox("Override confirmed conflict", key=override_key)
            else:
                allow_override = True

            col_ok, col_reject = st.columns(2)
            with col_ok:
                if st.button(
                    "Confirm Booking",
                    key=f"confirm_{b_id}",
                    type="primary",
                    disabled=bool(confirmed_conflicts) and not allow_override,
                    use_container_width=True,
                ):
                    target_booking = None
                    for row in bookings:
                        if str(row.get("id") or "") == b_id:
                            row["status"] = "CONFIRMED"
                            if current_admin_email:
                                row["confirmed_by"] = current_admin_email
                            target_booking = row
                            break

                    if target_booking:
                        save_bookings(bookings)
                        mail_sent = send_update_to_requestee(
                            booking=target_booking,
                            decision="CONFIRMED",
                            admin_email=current_admin_email or None,
                            note="",
                        )
                        if mail_sent:
                            st.toast(f"Confirmed & email sent: {title}", icon="✅")
                        else:
                            st.toast(
                                f"Confirmed {title}, but email failed (check SMTP/requestee email).",
                                icon="⚠️",
                            )
                        st.rerun()

            with col_reject:
                if st.button("Reject", key=f"reject_{b_id}", use_container_width=True):
                    target_booking = None
                    for row in bookings:
                        if str(row.get("id") or "") == b_id:
                            row["status"] = "CANCELLED"
                            target_booking = row
                            break

                    if target_booking:
                        save_bookings(bookings)
                        # Optional: also notify requestee on rejection
                        send_update_to_requestee(
                            booking=target_booking,
                            decision="REJECTED",
                            admin_email=current_admin_email or None,
                            note="",
                        )
                        st.toast(f"Rejected: {title}", icon="⚠️")
                        st.rerun()
                        
def render_admin_login_column() -> None:
    """Right column: Admin login form or signed-in admin summary."""
    st.subheader("Admin Login")

    admin = st.session_state["logged_in_admin"]
    if isinstance(admin, dict):
        admin_label = f"{admin.get('sal', '')} {admin.get('name', admin.get('email', ''))}".strip()
        st.success(f"Logged in as **{admin_label}**")
        if st.button("Logout", use_container_width=True):
            st.session_state["logged_in_admin"] = None
            st.rerun()

        render_admin_booking_approvals()

        st.divider()
        records = load_registrations()
        st.metric("Total Registrations", len(records))
        if records:
            safe_rows = [
                {
                    "Name": f"{r.get('sal', '')} {r.get('name', '')}".strip(),
                    "Institute": r.get("inst", ""),
                    "Email": r.get("email", ""),
                    "Phone": r.get("phone", ""),
                }
                for r in records
            ]
            st.dataframe(safe_rows, use_container_width=True, hide_index=True)
        return

    with st.form("admin_login_form"):
        login_email = st.text_input(
            "Admin Email ID:",
            key="login_email",
        )
        login_password = st.text_input(
            "Password:",
            type="password",
            key="login_password",
        )
        login_submitted = st.form_submit_button("Admin Login", use_container_width=True)

    if login_submitted:
        if not login_email.strip() or not login_password:
            st.error("Please enter both your Email ID and Password.")
        else:
            user = authenticate_admin(login_email, login_password)
            if user:
                st.session_state["logged_in_admin"] = user
                st.rerun()
            else:
                st.error("Invalid Email ID or Password, or account is not registered.")

import json
import streamlit as st
import streamlit.components.v1 as components

BACKEND_ORIGIN = "http://localhost:8000"  # Use https://<your-domain> in production

def render_admin_push_widget(admin_email: str, is_admin: bool):
    if not is_admin or not admin_email:
        st.info("Log in as Admin to enable push notifications.")
        return

    payload = json.dumps({"origin": BACKEND_ORIGIN, "email": admin_email})
    components.html(
        f"""
        <button id="enablePushBtn" style="padding:8px 14px;border-radius:8px;cursor:pointer;">
          Enable Admin Push Notifications
        </button>
        <p id="pushStatus" style="font-family:sans-serif;font-size:13px;"></p>
        <script>
          const cfg = {payload};
          const statusEl = document.getElementById("pushStatus");

          function b64ToUint8(base64) {{
            const pad = "=".repeat((4 - (base64.length % 4)) % 4);
            const raw = atob((base64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
            return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
          }}

          document.getElementById("enablePushBtn").addEventListener("click", async () => {{
            try {{
              if (!("serviceWorker" in navigator) || !("PushManager" in window)) {{
                statusEl.textContent = "Push not supported in this browser.";
                return;
              }}
              const perm = await Notification.requestPermission();
              if (perm !== "granted") {{
                statusEl.textContent = "Permission not granted.";
                return;
              }}
              const keyRes = await fetch(`${{cfg.origin}}/api/push/public-key`);
              const {{ publicKey }} = await keyRes.json();
              const reg = await navigator.serviceWorker.register(`${{cfg.origin}}/sw.js`);
              await navigator.serviceWorker.ready;
              const sub = await reg.pushManager.subscribe({{
                userVisibleOnly: true,
                applicationServerKey: b64ToUint8(publicKey),
              }});
              const res = await fetch(`${{cfg.origin}}/api/push/subscribe`, {{
                method: "POST",
                headers: {{ "Content-Type": "application/json" }},
                body: JSON.stringify({{ role: "admin", email: cfg.email, subscription: sub.toJSON() }}),
              }});
              statusEl.textContent = res.ok ? "Admin push enabled." : `Subscribe failed (${{res.status}})`;
            }} catch (err) {{
              statusEl.textContent = `Error: ${{err.message}}`;
            }}
          }});
        </script>
        """,
        height=95,
    )

st.title("SIET Auditorium Portal")
tab1,tab2=st.tabs(["Registration","Admin Login"])
with tab1:
    render_registration_column()

with tab2:
    render_admin_login_column()
