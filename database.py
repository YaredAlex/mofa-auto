import sqlite3
from config import Config


def get_db():
    conn = sqlite3.connect(Config.DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = sqlite3.connect(Config.DB_FILE)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            envelope_id TEXT PRIMARY KEY,
            doc_id TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            application_type TEXT,
            nationality_type TEXT,
            processing_center TEXT,
            title TEXT,
            full_name TEXT NOT NULL,
            full_name_am TEXT,
            gender TEXT,
            dob TEXT,
            place_of_birth TEXT,
            phone TEXT,
            email TEXT,
            full_address TEXT,
            fayda_id TEXT,
            passport_no TEXT,
            passport_issued_on TEXT,
            destination_country TEXT,
            doc_type TEXT,
            doc_ref_no TEXT,
            doc_issue_date TEXT,
            police_clearance_filename TEXT,
            passport_scan_filename TEXT,
            applicant_photo_filename TEXT,
            applicant_signature_filename TEXT,
            file_sha256 TEXT,
            status TEXT DEFAULT 'Pending Review',
            reviewer_name TEXT,
            reviewed_at TEXT,
            approver_name TEXT,
            approver_email TEXT,
            approved_at TEXT,
            submitted_at TEXT,
            submitter_ip TEXT,
            submitter_device TEXT,
            approver_ip TEXT,
            approver_device TEXT,
            similarity_index TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'applicant',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


# --- User Authentication Methods ---

def create_user(name, password, role="applicant", active=1):
    conn = get_db()
    try:
        cursor = conn.execute("""
            INSERT INTO users (name, password, role, active)
            VALUES (?, ?, ?, ?)
        """, (name, password, role, int(bool(active))))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_user_by_name(name):
    conn = get_db()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE name = ?",
            (name,)
        ).fetchone()
        return user
    finally:
        conn.close()


def get_active_user_by_name(name):
    conn = get_db()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE name = ? AND active = 1",
            (name,)
        ).fetchone()
        return user
    finally:
        conn.close()


# --- Application Methods ---
def insert_application(data):
    conn = get_db()
    try:
        conn.execute("""
            INSERT INTO applications (
                envelope_id, doc_id, password, application_type, nationality_type, processing_center,
                title, full_name, full_name_am, gender, dob, place_of_birth, phone, email, full_address,
                fayda_id, passport_no, passport_issued_on, destination_country, doc_type, doc_ref_no,
                doc_issue_date, police_clearance_filename, passport_scan_filename, applicant_photo_filename,
                applicant_signature_filename, file_sha256, status, submitted_at, submitter_ip,
                submitter_device, similarity_index,
                clearance_doc_id, clearance_type, address_country, address_region,
                address_sub_city, address_woreda, applicant_clearance_photo
            ) VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?
            )
        """, data)
        conn.commit()
    finally:
        conn.close()

def update_clearance_details(
    envelope_id,
    clearance_doc_id,
    clearance_type,
    address_country,
    address_region,
    address_sub_city,
    address_woreda,
    applicant_clearance_photo,
):
    conn = sqlite3.connect(Config.DB_FILE)
    try:
        conn.execute("""
            UPDATE applications
            SET clearance_doc_id = ?,
                clearance_type = ?,
                address_country = ?,
                address_region = ?,
                address_sub_city = ?,
                address_woreda = ?,
                applicant_clearance_photo = ?
            WHERE envelope_id = ?
        """, (
            clearance_doc_id,
            clearance_type,
            address_country,
            address_region,
            address_sub_city,
            address_woreda,
            applicant_clearance_photo,
            envelope_id,
        ))
        conn.commit()
    finally:
        conn.close()


def get_all_applications():
    conn = get_db()
    apps = conn.execute("SELECT * FROM applications ORDER BY rowid DESC").fetchall()
    conn.close()
    return apps

import math


def get_applications_paginated(page=1, per_page=50, search=""):
    where_sql = ""
    params = ()

    if search:
        # Escape SQLite LIKE wildcards so literal % or _ searches work as expected
        escaped = (
            search.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        search_columns = (
            "doc_id",
            "full_name",
            "passport_no",
            "doc_type",
            "destination_country",
            "reviewer_name",
            "status",
            "envelope_id",
            "doc_ref_no",
        )
        where_sql = "WHERE " + " OR ".join(
            f"{col} LIKE ? ESCAPE '\\'" for col in search_columns
        )
        params = tuple(pattern for _ in search_columns)

    conn = get_db()
    try:
        total = conn.execute(
            f"SELECT COUNT(*) FROM applications {where_sql}",
            params,
        ).fetchone()[0]

        total_pages = max(1, math.ceil(total / per_page))
        page = max(1, min(page, total_pages))
        offset = (page - 1) * per_page

        apps = conn.execute(
            f"""
            SELECT * FROM applications
            {where_sql}
            ORDER BY rowid DESC
            LIMIT ? OFFSET ?
            """,
            (*params, per_page, offset),
        ).fetchall()

        return apps, total, page, total_pages
    finally:
        conn.close()


def get_application_by_envelope_id(envelope_id):
    conn = get_db()
    record = conn.execute("SELECT * FROM applications WHERE envelope_id = ?", (envelope_id,)).fetchone()
    conn.close()
    return record


def get_police_clearance(envelope_id):
    conn = get_db()
    try:
        app_row = conn.execute(
            "SELECT police_clearance_filename FROM applications WHERE envelope_id = ?",
            (envelope_id,)
        ).fetchone()
        return app_row
    finally:
        conn.close()


def update_application_review(envelope_id, reviewer_name, reviewed_at):
    conn = get_db()
    conn.execute("""
        UPDATE applications
        SET status = 'Reviewed & Verified', reviewer_name = ?, reviewed_at = ?
        WHERE envelope_id = ?
    """, (reviewer_name, reviewed_at, envelope_id))
    conn.commit()
    conn.close()


def update_application_approval(envelope_id, approver_name, approved_at, approver_ip, approver_device):
    conn = get_db()
    conn.execute("""
        UPDATE applications
        SET status = 'Approved',
            approver_name = ?,
            approver_email = 'consular.approver@mofa.gov.et',
            approved_at = ?,
            approver_ip = ?,
            approver_device = ?
        WHERE envelope_id = ?
    """, (approver_name, approved_at, approver_ip, approver_device, envelope_id))
    conn.commit()
    conn.close()