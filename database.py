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
    conn.commit()
    conn.close()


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
                submitter_device, similarity_index
            ) VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?
            )
        """, data)
        conn.commit()
    finally:
        conn.close()


def get_all_applications():
    conn = get_db()
    apps = conn.execute("SELECT * FROM applications ORDER BY rowid DESC").fetchall()
    conn.close()
    return apps


def get_application_by_doc_id(doc_id):
    conn = get_db()
    record = conn.execute("SELECT * FROM applications WHERE doc_id = ?", (doc_id,)).fetchone()
    conn.close()
    return record

def get_application_by_file_sha(file_sha256):
    conn = get_db()
    record = conn.execute("SELECT * FROM applications WHERE file_sha256 = ?", (file_sha256,)).fetchone()
    conn.close()
    return record


def update_application_review(doc_id, reviewer_name, reviewed_at):
    conn = get_db()
    conn.execute("""
        UPDATE applications
        SET status = 'Reviewed & Verified', reviewer_name = ?, reviewed_at = ?
        WHERE doc_id = ?
    """, (reviewer_name, reviewed_at, doc_id))
    conn.commit()
    conn.close()


def update_application_approval(doc_id, approver_name, approved_at, approver_ip, approver_device):
    conn = get_db()
    conn.execute("""
        UPDATE applications
        SET status = 'Approved',
            approver_name = ?,
            approver_email = 'consular.approver@mofa.gov.et',
            approved_at = ?,
            approver_ip = ?,
            approver_device = ?
        WHERE doc_id = ?
    """, (approver_name, approved_at, approver_ip, approver_device, doc_id))
    conn.commit()
    conn.close()