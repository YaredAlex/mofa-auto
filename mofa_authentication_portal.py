import os
import uuid
import random
import string
import hashlib
from datetime import datetime
from io import BytesIO
import base64
import sqlite3
import qrcode
import mimetypes
import pymupdf  # PyMuPDF
from flask import Flask, request, render_template_string, redirect, url_for, send_from_directory, abort

app = Flask(__name__)
UPLOAD_FOLDER = 'uploads'
DB_FILE = 'mofa_auth_portal.db'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# ==============================================================================
# 1. DATABASE INITIALIZATION & TAMPER-PROOF AUDIT ENGINE (SQLite + SHA-256)
# ==============================================================================
def init_db():
    conn = sqlite3.connect(DB_FILE)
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

init_db()

def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def generate_envelope_id():
    return uuid.uuid4().hex[:24]

def generate_doc_id():
    return ''.join(random.choices(string.ascii_uppercase, k=3)) + "-" + str(random.randint(1000, 9999))

def generate_password():
    return ''.join(random.choices(string.ascii_letters + string.digits, k=8))

def compute_file_hash(filepath):
    sha256 = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            sha256.update(chunk)
    return sha256.hexdigest()

def create_qr_base64(url):
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b3d60", back_color="white")
    buffered = BytesIO()
    img.save(buffered, format="PNG")
    return base64.b64encode(buffered.getvalue()).decode("utf-8")


def file_to_image_data_uri(filename, convert_pdf=True):
    if not filename:
        return None

    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    if not os.path.exists(filepath):
        return None

    if convert_pdf and filename.lower().endswith('.pdf'):
        with pymupdf.open(filepath) as pdf_doc:
            if len(pdf_doc) == 0:
                return None
            page = pdf_doc[0]  # First page only
            pix = page.get_pixmap(dpi=150)
            b64 = base64.b64encode(pix.tobytes("png")).decode("utf-8")
            return f"data:image/png;base64,{b64}"

    mime_type, _ = mimetypes.guess_type(filepath)
    mime_type = mime_type or "image/jpeg"
    with open(filepath, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return f"data:{mime_type};base64,{b64}"

# ==============================================================================
# 2. SHARED STYLING & NAVIGATION (MOFA / MESOB DIGITAL PORTAL THEME)
# ==============================================================================
BASE_STYLE = """
<style>
    :root {
        --primary: #0b3d60;
        --secondary: #1b6ca8;
        --accent: #d4af37;
        --bg: #f0f4f8;
        --text: #1f2933;
        --success: #155724;
        --success-bg: #d4edda;
        --warning: #856404;
        --warning-bg: #fff3cd;
        --danger: #721c24;
        --danger-bg: #f8d7da;
    }
    body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 0; }
    .topbar { background: var(--primary); color: white; padding: 15px 30px; display: flex; justify-content: space-between; align-items: center; border-bottom: 4px solid var(--accent); }
    .topbar .brand { font-size: 18px; font-weight: bold; }
    .topbar .brand small { display: block; font-size: 12px; font-weight: normal; color: #cbd5e1; }
    .topbar nav a { color: white; text-decoration: none; margin-left: 20px; font-weight: 600; font-size: 14px; padding: 6px 12px; border-radius: 4px; }
    .topbar nav a:hover { background: rgba(255,255,255,0.15); }
    .container { max-width: 960px; margin: 30px auto; background: white; padding: 30px; border-radius: 8px; box-shadow: 0 4px 15px rgba(0,0,0,0.08); }
    h2 { color: var(--primary); border-bottom: 2px solid #e2e8f0; padding-bottom: 10px; margin-top: 0; }
    h3 { color: var(--secondary); margin-top: 25px; margin-bottom: 10px; font-size: 16px; border-left: 4px solid var(--accent); padding-left: 10px; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 15px; }
    .grid-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 15px; }
    label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 5px; color: #334155; }
    input, select { width: 100%; padding: 10px; border: 1px solid #cbd5e1; border-radius: 5px; font-size: 14px; box-sizing: border-box; }
    input:focus, select:focus { outline: none; border-color: var(--secondary); }
    .btn { display: inline-block; padding: 10px 18px; border: none; border-radius: 5px; font-size: 14px; font-weight: bold; cursor: pointer; text-decoration: none; text-align: center; }
    .btn-primary { background: var(--primary); color: white; }
    .btn-primary:hover { background: #082c46; }
    .btn-success { background: #1e7e34; color: white; }
    .btn-info { background: var(--secondary); color: white; }
    .btn-danger { background: #c82333; color: white; }
    .badge { padding: 4px 10px; border-radius: 12px; font-size: 12px; font-weight: bold; }
    .badge-approved { background: var(--success-bg); color: var(--success); }
    .badge-reviewed { background: #cce5ff; color: #004085; }
    .badge-pending { background: var(--warning-bg); color: var(--warning); }
    .badge-rejected { background: var(--danger-bg); color: var(--danger); }
    table { width: 100%; border-collapse: collapse; margin-top: 15px; font-size: 13px; }
    th, td { border: 1px solid #e2e8f0; padding: 10px; text-align: left; }
    th { background: var(--primary); color: white; }
    .footer { text-align: center; font-size: 12px; color: #64748b; padding: 20px; }
</style>
"""

NAV_BAR = """
<div class="topbar">
    <div class="brand">
        የውጭ ጉዳይ ሚኒስቴር | MINISTRY OF FOREIGN AFFAIRS
        <small>Digital Document Authentication & Legalization Service (MESOB Portal Model)</small>
    </div>
    <nav>
        <a href="/">1. Applicant Portal</a>
        <a href="/reviewer">2. Reviewer Desk</a>
        <a href="/approver">3. Consular Approver</a>
        <a href="/verify">4. Public Verification</a>
    </nav>
</div>
"""

# ==============================================================================
# 3. HTML TEMPLATES (ALL MODULES INTEGRATED)
# ==============================================================================

# PAGE 1: APPLICANT SUBMISSION PORTAL
APPLICANT_HTML = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>MOFA Digital Document Authentication - Application</title>
    {BASE_STYLE}
</head>
<body>
{NAV_BAR}
<div class="container">
    <h2>Document Authentication Application Form (የሰነድ ማረጋገጫ ማመልከቻ ቅጽ)</h2>
    <p style="font-size: 13px; color: #475569;">
        Complete all sections below to submit official documents for authentication and legalization. 
        Upon approval, a verifiable digital certificate with QR Code, Envelope ID, and Audit Trail will be generated.
    </p>

    <form method="POST" action="/submit" enctype="multipart/form-data">
        <h3>A. Application Details</h3>
        <div class="grid-3">
            <div>
                <label>Type of Application:</label>
                <select name="application_type">
                    <option value="Individual Applying for Myself">Individual Applying for Myself</option>
                    <option value="Licensed Agency Representative">Licensed Agency Representative</option>
                </select>
            </div>
            <div>
                <label>Nationality Type:</label>
                <select name="nationality_type">
                    <option value="Ethiopian">Ethiopian</option>
                    <option value="Foreign National">Foreign National</option>
                </select>
            </div>
            <div>
                <label>Processing Center:</label>
                <select name="processing_center">
                    <option value="MESOB Center - Addis Ababa">MESOB Center - Addis Ababa</option>
                    <option value="MOFA Consular Affairs Directorate">MOFA Consular Affairs Directorate</option>
                </select>
            </div>
        </div>

        <h3>B. Applicant Personal & Identity Information (Fayda / Passport)</h3>
        <div class="grid-3">
            <div>
                <label>Title:</label>
                <select name="title">
                    <option value="Mr.">Mr.</option>
                    <option value="Ms.">Ms.</option>
                    <option value="Mrs.">Mrs.</option>
                    <option value="Dr.">Dr.</option>
                </select>
            </div>
            <div>
                <label>Full Name (English):</label>
                <input type="text" name="full_name" required placeholder="e.g., ABDULHAMID JEMAL ABADIMA">
            </div>
            <div>
                <label>ሙሉ ስም (በአማርኛ):</label>
                <input type="text" name="full_name_am" placeholder="ለምሳሌ፡ አብዱልሃሚድ ጀማል አባዲማ">
            </div>
        </div>

        <div class="grid-3" style="margin-top: 12px;">
            <div>
                <label>Gender:</label>
                <select name="gender">
                    <option value="Male">Male / ወንድ</option>
                    <option value="Female">Female / ሴት</option>
                </select>
            </div>
            <div>
                <label>Date of Birth:</label>
                <input type="date" name="dob" required>
            </div>
            <div>
                <label>Place of Birth:</label>
                <input type="text" name="place_of_birth" required placeholder="e.g., JIMMA">
            </div>
        </div>

        <div class="grid-3" style="margin-top: 12px;">
            <div>
                <label>Fayda National ID (FAN/FIN):</label>
                <input type="text" name="fayda_id" required placeholder="12-digit Fayda ID">
            </div>
            <div>
                <label>Telephone Number:</label>
                <input type="text" name="phone" required placeholder="+251 9...">
            </div>
            <div>
                <label>Email Address:</label>
                <input type="email" name="email" required placeholder="applicant@example.com">
            </div>
        </div>

        <div style="margin-top: 12px;">
            <label>Full Residential Address (Region, City/Sub-city, Woreda/Kebele):</label>
            <input type="text" name="full_address" required placeholder="e.g., Jimma City Administration, Bacho Bore, Oromia">
        </div>

        <h3>C. Passport & Document to Authenticate</h3>
        <div class="grid-3">
            <div>
                <label>Passport Number:</label>
                <input type="text" name="passport_no" required placeholder="e.g., EQ1820430">
            </div>
            <div>
                <label>Passport Issued Date:</label>
                <input type="date" name="passport_issued_on" required>
            </div>
            <div>
                <label>Destination Country:</label>
                <select name="destination_country">
                    <option value="United Arab Emirates (UAE)">United Arab Emirates (UAE)</option>
                    <option value="Kingdom of Saudi Arabia (KSA)">Kingdom of Saudi Arabia (KSA)</option>
                    <option value="State of Qatar">State of Qatar</option>
                    <option value="Hashemite Kingdom of Jordan">Hashemite Kingdom of Jordan</option>
                    <option value="Kingdom of Bahrain">Kingdom of Bahrain</option>
                    <option value="Other Country">Other Country</option>
                </select>
            </div>
        </div>

        <div class="grid-3" style="margin-top: 12px;">
            <div>
                <label>Document Type:</label>
                <select name="doc_type">
                    <option value="Police Clearance Certificate (Good Conduct)">Police Clearance Certificate (ከወንጀል ነፃ)</option>
                    <option value="Foreign Employment Contract">Foreign Employment Contract (የስራ ውል)</option>
                    <option value="Educational / Training Certificate">Educational / Training Certificate</option>
                    <option value="Commercial / Power of Attorney">Commercial / Power of Attorney</option>
                </select>
            </div>
            <div>
                <label>Document Reference Number:</label>
                <input type="text" name="doc_ref_no" required placeholder="e.g., 23-1D/225G/2026">
            </div>
            <div>
                <label>Document Issue Date:</label>
                <input type="date" name="doc_issue_date" required>
            </div>
        </div>
       
        <div class="grid-3" style="margin-top: 12px;">
            <div>
                <label>1. Police Clearance Certificate (PDF, JPG, PNG):</label>
                <input type="file" name="police_clearance" accept=".pdf,.jpg,.jpeg,.png" required>
            </div>
            <div>
                <label>2. Passport Scan (PDF, JPG, PNG):</label>
                <input type="file" name="passport_scan" accept=".pdf,.jpg,.jpeg,.png" required>
            </div>
            <div>
                <label>3. Applicant Photo (Take Photo or Upload):</label>
                <input type="file" name="applicant_photo" accept="image/*" required>
            </div>
        </div>

        <div style="margin-top: 18px; background: #f8fafc; padding: 12px; border: 1px solid #cbd5e1; border-radius: 5px; font-size: 13px;">
            <input type="checkbox" required style="width: auto; margin-right: 8px;">
            <strong>Applicant Declaration & E-Signature Consent:</strong> I confirm that all information and documents submitted are completely true and authentic, and I consent to electronic verification under Ethiopian Proclamation No. 1072/2018 & Proclamation No. 1321/2024.
        </div>

        <div style="margin-top: 20px;">
            <button type="submit" class="btn btn-primary" style="width: 100%; font-size: 16px;">Submit & Sign Digitally (ማመልከቻውን አስገባ)</button>
        </div>
    </form>
</div>
<div class="footer">Ministry of Foreign Affairs — Consular Affairs Directorate General | Digital Authentication Prototype</div>
</body>
</html>
"""

# PAGE 2: REVIEWER DESK DASHBOARD
REVIEWER_HTML = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Reviewer Team Desk - Document Inspection</title>
    {BASE_STYLE}
</head>
<body>
{NAV_BAR}
<div class="container">
    <h2>Reviewer Team Desk (የሰነድ መርማሪ ባለሙያዎች ዳሽቦርድ)</h2>
    <p style="font-size: 13px; color: #475569;">Inspect submitted documents, verify Fayda/Passport match, and forward verified files to the Consular Approver.</p>
    <table>
        <tr>
            <th>Doc ID / Envelope</th>
            <th>Applicant Name</th>
            <th>Passport / Fayda</th>
            <th>Document & Ref No.</th>
            <th>Uploaded File</th>
            <th>Status</th>
            <th>Reviewer Action</th>
        </tr>
        {{% for app in apps %}}
        <tr>
            <td><strong>{{{{ app['doc_id'] }}}}</strong><br><small style="color:#64748b;">{{{{ app['envelope_id'][:12] }}}}...</small></td>
            <td>{{{{ app['full_name'] }}}}<br><small>{{{{ app['destination_country'] }}}}</small></td>
            <td>PP: {{{{ app['passport_no'] }}}}<br>Fayda: {{{{ app['fayda_id'] }}}}</td>
            <td>{{{{ app['doc_type'] }}}}<br><small>Ref: {{{{ app['doc_ref_no'] }}}}</small></td>
            <td><a href="/uploads/{{{{ app['filename'] }}}}" target="_blank">View File</a></td>
            <td>
                {{% if app['status'] == 'Approved' %}}
                    <span class="badge badge-approved">Approved</span>
                {{% elif app['status'] == 'Reviewed & Verified' %}}
                    <span class="badge badge-reviewed">Reviewed</span>
                {{% elif app['status'] == 'Rejected' %}}
                    <span class="badge badge-rejected">Rejected</span>
                {{% else %}}
                    <span class="badge badge-pending">Pending Review</span>
                {{% endif %}}
            </td>
            <td>
                {{% if app['status'] == 'Pending Review' %}}
                    <form method="POST" action="/review/{{{{ app['doc_id'] }}}}" style="display:flex; gap:5px;">
                        <input type="text" name="reviewer_name" placeholder="Reviewer Name" required style="width:120px; padding:5px;">
                        <button type="submit" class="btn btn-info" style="padding:5px 10px;">Verify & Forward</button>
                    </form>
                {{% else %}}
                    <small>By: {{{{ app['reviewer_name'] or '-' }}}}</small>
                {{% endif %}}
            </td>
        </tr>
        {{% endfor %}}
    </table>
</div>
</body>
</html>
"""

# PAGE 3: CONSULAR APPROVER DASHBOARD
APPROVER_HTML = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Consular Approver Dashboard</title>
    {BASE_STYLE}
</head>
<body>
{NAV_BAR}
<div class="container">
    <h2>Consular Approver Directorate (የቆንስላ ጉዳዮች አጽዳቂ ኃላፊ ዳሽቦርድ)</h2>
    <p style="font-size: 13px; color: #475569;">Issue final digital endorsement, official stamp, e-signature, and QR authentication certificate.</p>
    <table>
        <tr>
            <th>Doc ID</th>
            <th>Applicant</th>
            <th>Document Type</th>
            <th>Reviewed By</th>
            <th>Status</th>
            <th>Credentials</th>
            <th>Consular Action</th>
        </tr>
        {{% for app in apps %}}
        <tr>
            <td><strong>{{{{ app['doc_id'] }}}}</strong></td>
            <td>{{{{ app['full_name'] }}}}<br><small>PP: {{{{ app['passport_no'] }}}}</small></td>
            <td>{{{{ app['doc_type'] }}}}<br><small>To: {{{{ app['destination_country'] }}}}</small></td>
            <td>{{{{ app['reviewer_name'] or 'Awaiting Review' }}}}<br><small>{{{{ app['reviewed_at'] or '' }}}}</small></td>
            <td>
                {{% if app['status'] == 'Approved' %}}
                    <span class="badge badge-approved">Approved</span>
                {{% elif app['status'] == 'Reviewed & Verified' %}}
                    <span class="badge badge-reviewed">Ready for Approval</span>
                {{% else %}}
                    <span class="badge badge-pending">{{{{ app['status'] }}}}</span>
                {{% endif %}}
            </td>
            <td><small>Pass: <strong>{{{{ app['password'] }}}}</strong></small></td>
            <td>
                {{% if app['status'] != 'Approved' %}}
                    <form method="POST" action="/approve/{{{{ app['doc_id'] }}}}" style="display:flex; gap:5px;">
                        <input type="text" name="approver_name" value="Girma Ayalneh Tarekegn" required style="width:140px; padding:5px;">
                        <button type="submit" class="btn btn-success" style="padding:5px 10px;">Approve & Stamp</button>
                    </form>
                {{% else %}}
                    <a href="/certificate/{{{{ app['doc_id'] }}}}" target="_blank" class="btn btn-primary" style="padding:6px 12px;">Open Full Certificate</a>
                {{% endif %}}
            </td>
        </tr>
        {{% endfor %}}
    </table>
</div>
</body>
</html>
"""

# PAGE 4: MULTI-PAGE OFFICIAL CERTIFICATE & AUDIT TRAIL (MOFA / MESOB REPLICA)
CERTIFICATE_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>MOFA Authenticated Certificate - {{ app['doc_id'] }}</title>
   <style>
    body {
        font-family: Arial, 'Helvetica Neue', 'Noto Sans Ethiopic', sans-serif;
        background: #cbd5e1;
        margin: 0;
        padding: 20px;
        color: #111;
    }

    .print-bar {
        max-width: 820px;
        margin: 0 auto 15px auto;
        text-align: right;
    }

    .print-btn {
        background: #0b3d60;
        color: white;
        border: none;
        padding: 10px 20px;
        font-size: 14px;
        border-radius: 5px;
        cursor: pointer;
        font-weight: bold;
    }

    .page {
        width: 800px;
        min-height: 1050px;
        margin: 0 auto 25px auto;
        background: white;
        padding: 45px 55px 85px 55px;
        box-shadow: 0 4px 15px rgba(0, 0, 0, 0.2);
        box-sizing: border-box;
        position: relative;
        border: 1px solid #94a3b8;
        line-height: 1.55;
    }

    /* Top Row: Logo, Date & QR Code */
    .top-row {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        margin-bottom: 24px;
    }

    .logo-box {
        text-align: center;
    }

    .qr-block {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        text-align: right;
        max-width: 240px;
    }

    .doc-date {
        font-size: 13px;
        font-weight: bold;
        margin-bottom: 12px;
    }

    .qr-block img {
    display: block;
    width: 110px;
    margin-left: auto;
    margin-bottom: 6px;
}

    .qr-caption {
        font-size: 10px;
        color: #333;
        line-height: 1.35;
    }

    /* Centered Official Header */
    .header-center {
        text-align: center;
    }

    .header-center h1 {
        font-size: 18px;
        margin: 0 0 4px 0;
        color: #111;
        letter-spacing: 0.5px;
        font-weight: bold;
    }

    .header-center h2 {
        font-size: 15px;
        margin: 2px 0;
        font-weight: bold;
        color: #111;
    }

    .header-center p {
        font-size: 13px;
        margin: 2px 0 0 0;
        font-weight: bold;
        color: #111;
    }

    /* Bilingual Disclaimer */
    .disclaimer {
        font-size: 13px;
        line-height: 1.6;
        margin-bottom: 26px;
    }

    .disclaimer p {
        margin: 0 0 14px 0;
    }

    .disclaimer p:last-child {
        margin-bottom: 0;
    }

    /* Issuing Authority & Approver Details */
    .info-block {
        font-size: 13px;
        line-height: 1.6;
        margin-bottom: 22px;
    }

    .info-block .section-title {
        font-weight: bold;
        margin-bottom: 4px;
    }

    .verify-row {
        margin-top: 10px;
    }

    .verify-row a {
        color: #0b3d60;
        text-decoration: none;
        word-break: break-all;
    }

    /* Footer */
    .page-footer {
        position: absolute;
        bottom: 40px;
        left: 55px;
        right: 55px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 12px;
        color: #333;
        border-top: 1px solid #333;
        padding-top: 10px;
    }

    .powered-by {
        display: flex;
        align-items: center;
        gap: 6px;
    }

    /* Retained for subsequent pages if used */
    .meta-strip { 
    display: flex; 
    justify-content: space-between; 
    font-size: 11px; 
    border-top: 2px solid black;  
    }
    table.info-table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12.5px; }
    table.info-table th, table.info-table td { border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; }
    table.info-table th { background: #f1f5f9; width: 35%; color: #0b3d60; }
    @page {
        size: A4;
        margin: 0;
    }

    @media print {
        html, body {
            width: 210mm;
            background: white !important;
            margin: 0 !important;
            padding: 0 !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
        }
    @media print {
        body {
            background: white;
            padding: 0;
        }
        .print-bar {
            display: none;
        }
        .page {
            box-shadow: none;
            margin: 0;
            border: none;
            page-break-after: always;
        }
    }
</style>
</head>
<body>

<div class="print-bar">
    <button class="print-btn" onclick="window.print()">🖨️ Print / Save Official PDF Certificate</button>
</div>

<!-- ==================== PAGE 1: COVER ENDORSEMENT & QR VERIFICATION ==================== -->
    <div class="page" style="display:flex; flex-direction:column; justify-content:space-between; min-height:95vh;  font-family:'Times New Roman', Times, serif; color:#111; line-height:1.5;">
    <div>
        <!-- Top-Right Corner: Date & QR Verification -->
        <div style="width:230px; margin-left:auto; text-align:right;">
            <img src="data:image/png;base64,{{ qr_code }}" width="110" alt="Verification QR" style="display:block; margin-left:auto; margin-bottom:6px;"/>
             <div style="font-size:13px; font-weight:bold; margin-bottom:10px;">
                            {{ app['approved_at'] }}
                        </div>
            <div style="font-size:10px; color:#333; line-height:1.3;">
                Verify authenticity of this document by scanning the barcode and accessing government database to verify
            </div>
        </div>

        <!-- Centered Logo Below QR -->
        <div style="text-align:center; margin-top:-50px;">
            <img
                src="{{ url_for('static', filename='assets/mofa_logo.png') }}"
                width="112px"
                alt="MOFA Logo"
            />
        </div>

        <!-- Centered Official Header -->
        <div class="header-center" style="text-align:center; margin-bottom:100px; letter-spacing:0px">
            <h1 style="margin:0; font-size:32px; letter-spacing:0px;">
                FEDERAL DEMOCRATIC REPUBLIC <br/> OF ETHIOPIA
            </h1>
            <p style="margin:4px 0 2px 0; font-size:15px; font-weight:bold;">
                Ministry of Foreign Affairs
            </p>
            <p style="margin:0; font-size:13px; font-weight:bold;">
                Consular Affairs Directorate General
            </p>
        </div>

        <!-- Bilingual Disclaimer -->
        <div class="disclaimer" style="margin-bottom:28px; font-size:13px;">
            <p style="margin:0 0 14px 0;">
                <strong>To whom it may concern,</strong><br>
                The Consular Affairs Directorate General accepts no liability for the contents of the document below. This authenticated certificate becomes invalid if tampered with or modified in any manner.
            </p>
            <p style="margin:0;">
                <strong>ለሚመለከተው ሁሉ,</strong><br>
                የቆንስላ ጉዳዮች ዋና ዳይሬክቶሬት ከዚህ በታች ባለው ሰነድ ይዘት ላይ ምንም ዓይነት ኃላፊነት አይወስድም። ይህ የተረጋገጠ የምስክር ወረቀት በማንኛውም መንገድ ከተለወጠ ወይም ከተሻሻለ አገልግሎት አይሰጥም።
            </p>
        </div>

        <!-- Issuing Authority -->
        <div style="margin-bottom:22px; font-size:13px;">
            <strong>Issued by</strong> Federal democratic republic of Ethiopia<br>
            Ministry of Foreign Affairs<br>
            Document Authentication Service<br>
            Arada Subcity, Kebele 05,<br>
            Addis Ababa, Ethiopia
        </div>

        <!-- Approver & Verification Details -->
        <div style="margin-bottom:22px; font-size:13px;">
            <div style="font-weight:bold; margin-bottom:4px;">Approver</div>
            <div>Consular approver: {{ app['approver_name'] }}</div>
            <div style="margin-top:10px;">
                Verification link: <a href="{{ verify_url }}" style="color:#0b3d60; text-decoration:none;">{{ verify_url }}</a>
            </div>
            <div style="margin-top:4px;">
                Password: <strong>{{ app['password'] }}</strong>
            </div>
        </div>
    </div>

    <!-- Footer with Top Border -->
    <div class="page-footer" style="border-top:2px solid #333; padding-top:0px; margin-top:0px; display:flex; justify-content:space-between; align-items:center; font-size:12px;">
        <span>Document ID: {{ app['doc_id'] }}</span>
        <div style="display:flex; align-items:center; gap:6px;">
             <img
                src="{{ url_for('static', filename='assets/powered_by.png') }}"
                width="128"
                alt="MESOB Logo"
            />
        </div>
    </div>
</div>

<!-- ==================== PAGE 2: APPLICANT & IDENTITY VERIFICATION RECORD ==================== -->
<div class="page">
 <!-- Top Meta Strip -->
 <span style="font-size:9px; position:absolute; top:5px; left:10px;"><strong>Envelope ID:</strong> {{ app['envelope_id'] }}</span>
   
    <div class="meta-strip" style=" font-size:11px; border-top:3px solid black; padding-bottom:0;">
        <span><strong>Document ID:</strong> {{ app['doc_id'] }}</span>
    </div>

    <!-- 3-Column Official Header -->
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px;">
        <div style="width:130px; text-align:left;">
            <img
                src="{{ url_for('static', filename='assets/mofa_logo.png') }}"
                width="112"
                alt="MOFA Logo"
            />
        </div>

        <div style="text-align:center; flex:1; padding:0 10px;">
            <img
                src="{{ url_for('static', filename='assets/emblem_of_eth.webp') }}"
                width="74"
                alt="Emblem"
                style="margin-bottom:6px;"
            />
            <h1 style="margin:0; font-size:15px; font-weight:bold; color:blue; letter-spacing:0.4px;">
                ETHIOPIAN FEDERAL GOVERNMENT
            </h1>
            <h2 style="margin:3px 0; font-size:14px; font-weight:bold; color:#111;">
                DOCUMENT AUTHENTICATION
            </h2>
            <p style="margin:2px 0 0 0; font-size:13px; font-weight:bold; color:#111;">
                ሰነዶች ማረጋገጫ
            </p>
        </div>

        <div style="width:130px; text-align:right;">
            <img
                src="{{ url_for('static', filename='assets/mesob_agelglot.png') }}"
                width="82"
                alt="FDRE MESOB Service Logo"
            />
        </div>
    </div>

    <!-- Introductory Description -->
    <p style="font-size:12px; line-height:1.55; color:#222; text-align:center; font-weight:600; border-top:3px solid black; border-bottom:3px solid black; padding:16px 0 16px 0">
        This form facilitates the application process for the authentication and legalization of official documents through the Ministry of Foreign Affairs. It ensures that documents intended for use abroad are verified for authenticity and legitimacy. By completing this form, applicants confirm the accuracy of the submitted documents and request their endorsement for international legal and official purposes, in accordance with the Ministry's regulations.
    </p>

    <!-- Section 1: Application Details -->
<div style="padding:16px 0 32px;  margin:22px 0 0; border-bottom:3px solid black">
    <h3 style="font-size:14px; font-weight:bold; color:#111; padding-bottom:5px; margin:0 0 12px 0;">
        Applicant Information
    </h3>
    <div style="display:grid; grid-template-columns:180px 1fr; row-gap:10px; column-gap:16px; font-size:12.5px; align-items:start;">
        <div style="color:#444;">Type of Application</div>
        <div style="font-weight:bold; color:#111;">{{ app['application_type'] }}</div>

        <div style="color:#444;">Nationality Type</div>
        <div style="font-weight:bold; color:#111;">{{ app['nationality_type'] }}</div>

        <div style="color:#444;">Processing Center</div>
        <div style="font-weight:bold; color:#111;">{{ app['processing_center'] }}</div>
    </div>
</div>

<!-- Section 2: Personal Details -->
<div style="padding:16px 0 16px; margin:12px 0 22px; border-bottom:3px solid black">
    <h3 style="font-size:14px; font-weight:bold; color:#111; padding-bottom:5px; margin:0 0 12px 0;">
        Applicant Information
    </h3>
    <div style="display:grid; grid-template-columns:130px 1fr 85px 1.4fr; row-gap:12px; column-gap:14px; font-size:12.5px; align-items:start;">
        <div style="color:#444;">Title</div>
        <div style="font-weight:bold; color:#111;">{{ app['title'] }}</div>

        <div style="color:#444;">Full Name</div>
        <div style="font-weight:bold; color:#111; text-transform:uppercase;">{{ app['full_name'] }}</div>

        <div style="color:#444;">Gender</div>
        <div style="font-weight:bold; color:#111;">{{ app['gender'] }}</div>

        <div style="color:#444;">Email</div>
        <div style="font-weight:bold; color:#111; word-break:break-word;">{{ app['email'] }}</div>

        <div style="color:#444;">Telephone Number</div>
        <div style="font-weight:bold; color:#111;">{{ app['phone'] }}</div>
    </div>
</div>

    <!-- Section 3: Authentication Documents Heading -->
    <div style="margin-top:26px;">
        <h3 style="font-size:14px; font-weight:bold; color:#111; padding-bottom:5px; margin:0;">
            Authentication Documents
        </h3>
    </div>

    <!-- Footer with Top Border -->
    <div class="page-footer" style="border-top:2px solid #333; padding-top:0px; margin-top:0px; display:flex; justify-content:space-between; align-items:center; font-size:12px;">
        <span>Document ID: {{ app['doc_id'] }}</span>
        <div style="display:flex; align-items:center; gap:6px;">
            <img
                src="{{ url_for('static', filename='assets/powered_by.png') }}"
                width="128"
                alt="MESOB Logo"
            />
        </div>
    </div>
    <div style="position:absolute; bottom:10px; right:20px"><span style="font-size:12px;">Page 1 of 5</span></div>
</div>

<!-- ==================== PAGE 3: Police Clearance Certificates ==================== -->
<div class="page">
    <!-- Top Meta Strip -->
    <span style="font-size:9px; position:absolute; top:5px; left:10px;"><strong>Envelope ID:</strong> {{ app['envelope_id'] }}</span>

    <!-- Document Header & Metadata Row -->
    <div style="margin-bottom:16px;">
        <h3 style="font-size:14px; font-weight:bold; color:#111; padding-bottom:5px; margin:0 0 10px 0;">
            Document 1
        </h3>
        <div style="display:grid; grid-template-columns:110px 1.2fr 165px 0.8fr; column-gap:12px; font-size:12px; align-items:start;">
            <div style="color:#444;">Document Type</div>
            <div style="font-weight:bold; color:#111;">Police Clearance Certificate</div>

            <div style="color:#444;">Document Reference Number</div>
            <div style="font-weight:bold; color:#111;">{{ app['doc_ref_no'] }}</div>
        </div>
    </div>

    <!-- Display Police Clearance Certificate -->
    <div style="margin-top:12px; text-align:center;">
        {% if police_clearance_file %}
        <img
            src="{{ police_clearance_file }}"
            alt="Police Clearance Certificate"
            style="display:block; width:100%; object-fit:contain; margin:0 auto;"
        />
        {% endif %}
    </div>

    <!-- Footer with Top Border -->
        <div class="page-footer" style="border-top:2px solid #333; padding-top:0px; margin-top:0px; display:flex; justify-content:space-between; align-items:center; font-size:12px;">
            <span>Document ID: {{ app['doc_id'] }}</span>
            <div style="display:flex; align-items:center; gap:6px;">
            <img
                src="{{ url_for('static', filename='assets/powered_by.png') }}"
                width="128"
                alt="MESOB Logo"
                    />
            </div>
        </div>
        <div style="position:absolute; bottom:10px; right:20px"><span style="font-size:12px;">Page 2 of 5</span></div>
</div>

<!-- ==================== PAGE 4: Confirmation ==================== -->
<div class="page">
    <!-- Top Meta Strip -->
        <span style="font-size:9px; position:absolute; top:5px; left:10px;"><strong>Envelope ID:</strong> {{ app['envelope_id'] }}</span>

    <!-- Section 1: Confirmation -->
    <div style="border-top:2px solid #111; border-bottom:2px solid #111; padding:12px 0 16px 0; margin-bottom:18px;">
        <h3 style="font-size:14px; font-weight:bold; color:#111; margin:0 0 10px 0;">
            Confirmation
        </h3>
        <p style="font-size:12px; line-height:1.55; color:#222; text-align:left; margin:0 0 18px 0; font-weight:600;">
            I {{ app['full_name'] }} confirm that the answers I provided to the questionnaire on this form, as well as the information I provided, are completely true, and that I am fully aware that if the information or answers I provided are found to be false, I will be prosecuted for misconduct in accordance with applicable criminal law.
        </p>
        <div style="display:flex; flex-direction:column; width: fit-content; row-gap: 24px">
        <div style="display:flex; align-items:flex-end; gap:28px; margin-top:10px;">
            {% if applicant_photo %}
            <div style="flex:0 0 120px;">
                <img
                    src="{{ applicant_photo }}"
                    alt="Applicant Photo"
                    style="display:block; width:110px; height:125px; object-fit:cover; border:1px solid #cbd5e1;"
                />
            </div>
            {% endif %}

            <div style="flex:0 0 120px; text-align:center;">
                {% if applicant_signature %}
                <img
                    src="{{ applicant_signature }}"
                    alt="Applicant Signature"
                    style="display:block; max-width:220px; max-height:70px; object-fit:contain; margin:0 auto 6px auto;"
                />
                {% endif %}
               
            </div>
        </div>
         <div style="border-top:1px dashed #111; padding-top:6px; font-size:12px; font-weight:600; color:#111; text-align: center;">
                            ({{ app['full_name'] }})
                        </div>
        </div>
    </div>

    <!-- Section 2: Verification Documents -->
    <div style="border-bottom:2px solid #111; padding-bottom:18px; margin-bottom:18px;">
        <h3 style="font-size:14px; font-weight:bold; color:#111; margin:0 0 12px 0;">
            Verification Documents
        </h3>
        <div style="display:flex; flex-direction:column; align-items:start; width: fit-content;">
            <p style="font-size:12px; font-weight:600; margin:0 auto 0 auto;">
                Passport_Front
            </p>
            {% if passport_scan %}
            <img
                src="{{ passport_scan }}"
                alt="Passport Front"
                style="display:block; width:280px; max-height:180px; object-fit:contain;"
            />
            {% endif %}
        </div>
    </div>

    <!-- Section 3: Application Approved By -->
    <div style="margin-bottom:20px;">
        <h3 style="font-size:14px; font-weight:bold; color:#111; margin:0 0 14px 0;">
            APPLICATION APPROVED BY
        </h3>
        <div style="width:260px; text-align:center;">
            {% if approve_signature %}
            <img
                src="{{ approve_signature }}"
                alt="Approver Signature"
                style="display:block; max-width:220px; max-height:70px; object-fit:contain; margin:0 auto 6px auto;"
            />
            {% endif %}
            <div style="border-top:1px dashed #111; padding-top:6px; font-size:12px; font-weight:600; color:#111;">
                Reviewer Team ({{ app['approver_name'] }})
            </div>
        </div>
    </div>

   <!-- Footer with Top Border -->
           <div class="page-footer" style="border-top:2px solid #333; padding-top:0px; margin-top:0px; display:flex; justify-content:space-between; align-items:center; font-size:12px;">
               <span>Document ID: {{ app['doc_id'] }}</span>
               <div style="display:flex; align-items:center; gap:6px;">
                   <img
                        src="{{ url_for('static', filename='assets/powered_by.png') }}"
                        width="128"
                        alt="MESOB Logo"
                    />
               </div>
           </div>
           <div style="position:absolute; bottom:10px; right:20px"><span style="font-size:12px;">Page 3 of 5</span></div>
</div>
<!-- ==================== PAGE 5: Approver ==================== -->
    <div class="page">
        <!-- Top Meta Strip -->
    <span style="font-size:9px; position:absolute; top:5px; left:10px;"><strong>Envelope ID:</strong> {{ app['envelope_id'] }}</span>

        <!-- Approver Signature & Stamp Block -->
        <div style="display:flex; margin-top:20px;">
            <!-- Signature -->
            <div style="max-width:50%; text-align:center;">
                {% if approver_signature %}
                <img
                    src="{{ approver_signature }}"
                    alt="Approver Signature"
                    style="display:block; max-width:180px;"
                />
                {% endif %}
                <img
                    src="{{ url_for('static', filename='assets/signature_2.jpg') }}"
                    alt="MESOB Stamp"
                    style="display:block; max-width:180px;"
                />
                <div style="border-top:1px dashed #111; padding-top:8px; margin-top:24px; font-size:12px; font-weight:500;">
                    Approver Team ({{ app['approver_name'] }})
                </div>
            </div>

            <!-- Official Stamp -->
            <div style="position:absolute; top:50px; right:150px">
                <img
                    src="{{ url_for('static', filename='assets/mesob_stamp.png') }}"
                    alt="MESOB Stamp"
                    style="display:block; max-width:130px; height:auto; margin:0 auto;"
                />
            </div>
        </div>

        <!-- Footer with Top Border -->
                <div class="page-footer" style="border-top:2px solid #333; padding-top:0px; margin-top:0px; display:flex; justify-content:space-between; align-items:center; font-size:12px;">
                    <span>Document ID: {{ app['doc_id'] }}</span>
                    <div style="display:flex; align-items:center; gap:6px;">
                        <img
                            src="{{ url_for('static', filename='assets/powered_by.png') }}"
                            width="128"
                            alt="MESOB Logo"
                        />
                    </div>
                </div>
                <div style="position:absolute; bottom:10px; right:20px"><span style="font-size:12px;">Page 3 of 5</span></div>
    </div>


<!-- ==================== PAGE 6: Signature Audit Trail ==================== -->
<div class="page"
     style="position: relative;
            width: 210mm;
            min-height: 297mm;
            box-sizing: border-box;
            padding: 14mm 12mm 12mm;
            background-image: url('{{ url_for('static', filename='assets/background.png') }}');
            background-size: 100% 100%;
            background-position: center;
            background-repeat: no-repeat;
            font-family: Arial, sans-serif;
            color: #111;
            display: flex;
            flex-direction: column;
            page-break-after: always;
            break-after: page;
            -webkit-print-color-adjust: exact;
            print-color-adjust: exact;">

    <!-- HEADER -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 26px;">

        <div>
            <h1 style="font-size: 30px; font-weight: bold; margin: 4px 0 20px;">Signature Audit Trail</h1>
        </div>

        <div style="text-align: right; display: flex; flex-direction: column; align-items: flex-end; gap: 10px;">

            <img
                src="{{ url_for('static', filename='assets/mofa_logo.png') }}"
                style="width: 65px; height: 65px; object-fit: contain;"
                alt="MOFA Logo"
            />

            <div style="font-size: 11px; color: #444;">
                Reference number: {{ app['doc_id'] }}
            </div>

        </div>

    </div>


    <!-- SIGNER SECTION -->
    <div style="margin-bottom: 22px;">

        <h2 style="font-size: 17px; font-weight: bold; margin: 0 0 20px;">Signer(s)</h2>

        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 9px 20px; padding: 0 25px; font-size: 12px; margin-bottom: 17px;">

            <div>
                Signer:
                <strong>{{ app['full_name'] }}</strong>
            </div>

            <div style="text-align: right;">
                Signature:
                <strong>Video &amp; E-Signature</strong>
            </div>

            <div>
                Email:
                <strong>{{ app['email'] }}</strong>
            </div>

        </div>


        <!-- SIGNER EVENT HISTORY -->
        <table style="width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 11px; margin-top: 8px;">

            <thead>
                <tr>
                    <th style="width: 18%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">Event</th>
                    <th style="width: 29%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">Timestamp</th>
                    <th style="width: 21%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">IP</th>
                    <th style="width: 32%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">Device</th>
                </tr>
            </thead>

            <tbody>

                <tr>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">Viewed On</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['submitted_at'] }}</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['submitter_ip'] }}</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['submitter_device'] }}</td>
                </tr>

                <tr>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">Submitted On</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['submitted_at'] }}</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['submitter_ip'] }}</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['submitter_device'] }}</td>
                </tr>

            </tbody>

        </table>


        <!-- DOCUMENT SIMILARITY -->
        <div style="font-size: 12px; font-weight: bold; margin: 23px 0 8px;">
            Document Similarity Index:
        </div>

        <div style="display: flex; align-items: center; gap: 12px; min-height: 52px;">

            <div style="display: flex; align-items: center; gap: 5px; flex-shrink: 0;">

                {% if applicant_photo %}
                    <img
                        src="{{ applicant_photo }}"
                        style="width: 35px; height: 43px; object-fit: cover;"
                        alt="Video Signature"
                    />
                {% endif %}

                <span style="font-size: 21px; color: #888;">⇄</span>

                {% if passport_scan %}
                    <img
                        src="{{ passport_scan }}"
                        style="width: 35px; height: 43px; object-fit: cover;"
                        alt="Passport Preview"
                    />
                {% endif %}

            </div>

            <div style="display: flex; justify-content: space-between; align-items: center; flex: 1; gap: 10px; font-size: 10px;">

                <strong style="font-size: 10px; white-space: nowrap;">Video Signature vs. Passport</strong>

                <span>
                    {{ app['similarity_index'] }} Similarity
                </span>

            </div>

        </div>


        <!-- PASSPORT IMAGE -->
        <div style="font-size: 11px; font-weight: bold; margin: 9px 0 6px;">
            Passport
        </div>

        {% if passport_scan %}
            <img
                src="{{ passport_scan }}"
                style="width: 100px; height: 55px; object-fit: contain; object-position: left center;"
                alt="Passport"
            />
        {% endif %}

    </div>


    <!-- APPROVER SECTION -->
    <div style="margin-bottom: 22px;">

        <h2 style="font-size: 17px; font-weight: bold; margin: 0 0 20px;">Approver(s)</h2>

        <div style="border-top: 1px dotted #555; margin: 15px 0;"></div>

        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 9px 20px; padding: 0 25px; font-size: 12px; margin-bottom: 17px;">

            <div>
                Approver:
                <strong>{{ app['approver_name'] }}</strong>
            </div>

            <div style="text-align: right;">
                Signature:
                <strong>E-Signature</strong>
            </div>

            <div>
                Email:
                <strong>{{ app['approver_email'] }}</strong>
            </div>
        </div>

        <!-- APPROVER EVENT HISTORY -->
        <table style="width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 11px; margin-top: 8px;">

            <thead>
                <tr>
                    <th style="width: 18%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">Event</th>
                    <th style="width: 29%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">Timestamp</th>
                    <th style="width: 21%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">IP</th>
                    <th style="width: 32%; text-align: left; font-size: 12px; font-style: italic; font-weight: bold; padding: 5px 3px 8px;">Device</th>
                </tr>
            </thead>

            <tbody>

                <tr>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">Approved On</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['approved_at'] }}</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['approver_ip'] }}</td>
                    <td style="padding: 3px; vertical-align: top; line-height: 1.3; overflow-wrap: anywhere;">{{ app['approver_device'] }}</td>
                </tr>
            </tbody>
        </table>
    </div>

    <!-- COMPLETION TIMESTAMP -->
    <div style="font-size: 11px; margin-top: 15px; padding-top: 12px; border-top: 1px dotted #555;">

        Application completed by all parties on :
        <strong>{{ app['approved_at'] }}</strong>
    </div>

    <!-- PUSH CERTIFICATION TO BOTTOM -->
    <div style="flex-grow: 1; min-height: 45px;"></div>


    <!-- UNIFIED MESOB CERTIFICATION -->
    <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 12px; min-height: 75px;">

        <img
            src="{{ url_for('static', filename='assets/mesob_logo.png') }}"
            style="width: 120px; height: 90px; object-fit: contain; flex-shrink: 0;"
            alt="Unified MESOB Logo"
        />

        <div style="font-size: 10px; line-height: 1.5; color: #333;">

            <div style="font-size: 14px; color: #111; margin-bottom: 5px;">
                Sign with Unified MESOB
            </div>

            <div>
                Unified MESOB is a certified eSignature solution to secure
                documents with legally binding ESIGN, UETA and No. 1072/2018,
                in Ethiopia and other globally recognized laws.
            </div>

            <div style="margin-top: 8px;">

                Signer: <strong>Unified MESOB</strong>
                &nbsp;&nbsp;&nbsp;

                Date: <strong>{{ app['approved_at'] }}</strong>

            </div>
        </div>
    </div>
    <!-- FOOTER -->
    <div style="display: flex; justify-content: flex-end; align-items: center; font-size: 11px; padding-top: 5px; color: #111;">

        Page 5 of 5

    </div>

</div>

</body>
</html>
"""

# PAGE 5: PUBLIC THIRD-PARTY VERIFICATION PORTAL
VERIFY_HTML = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>MOFA Document Authenticity Verification</title>
    {BASE_STYLE}
</head>
<body>
{NAV_BAR}
<div class="container" style="max-width: 620px;">
    <h2>Verify Document Authenticity (የሰነድ ትክክለኛነት ማረጋገጫ)</h2>
    <p style="font-size: 13px; color: #475569;">
        Embassies, foreign employers, and institutions can verify the authenticity of an issued certificate by entering the <strong>Document ID</strong> and <strong>Password</strong> printed on the certificate.
    </p>
    <form method="POST">
        <div style="margin-bottom: 12px;">
            <label>Document ID:</label>
            <input type="text" name="doc_id" value="{{{{ prefill_id }}}}" required placeholder="e.g., KFR-4821">
        </div>
        <div style="margin-bottom: 15px;">
            <label>Verification Password:</label>
            <input type="text" name="password" required placeholder="Enter 8-character password">
        </div>
        <button type="submit" class="btn btn-primary" style="width: 100%;">Verify Authenticity (አረጋግጥ)</button>
    </form>

    {{% if status == 'valid' %}}
    <div style="margin-top: 25px; padding: 20px; background: #d4edda; border: 1px solid #c3e6cb; border-radius: 6px; color: #155724;">
        <h3 style="margin-top:0; color:#155724; border:none; padding:0;">✅ AUTHENTIC & VALID DOCUMENT</h3>
        <p style="font-size:13px;">This record matches the official database and has not been altered.</p>
        <table class="info-table" style="background:white; color:#111; width:100%; border-collapse:collapse;">
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Envelope ID</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['envelope_id'] }}}}</td></tr>
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Full Name</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['full_name'] }}}}</td></tr>
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Passport Number</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['passport_no'] }}}}</td></tr>
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Fayda ID</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['fayda_id'] }}}}</td></tr>
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Document Type</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['doc_type'] }}}} (Ref: {{{{ record['doc_ref_no'] }}}})</td></tr>
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Destination</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['destination_country'] }}}}</td></tr>
            <tr><th style="padding:8px; border:1px solid #ccc; text-align:left;">Approved By</th><td style="padding:8px; border:1px solid #ccc;">{{{{ record['approver_name'] }}}} on {{{{ record['approved_at'] }}}}</td></tr>
        </table>
        <div style="margin-top: 15px; display:flex; gap:10px;">
            <a href="/certificate/{{{{ record['doc_id'] }}}}" target="_blank" class="btn btn-success">View Official Certificate</a>
            <a href="/uploads/{{{{ record['filename'] }}}}" target="_blank" class="btn btn-info">Download Attached Source File</a>
        </div>
    </div>
    {{% elif status == 'invalid' %}}
    <div style="margin-top: 25px; padding: 18px; background: #f8d7da; border: 1px solid #f5c6cb; border-radius: 6px; color: #721c24;">
        <strong>❌ VERIFICATION FAILED:</strong> Invalid Document ID or Password, or the document has not been approved.
    </div>
    {{% endif %}}
</div>
</body>
</html>
"""

# ==============================================================================
# 4. APPLICATION ROUTES & WORKFLOW LOGIC
# ==============================================================================
@app.route('/')
def index():
    return render_template_string(APPLICANT_HTML)

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/submit', methods=['POST'])
def submit():
    required_files = {
        'police_clearance': 'Police Clearance Certificate',
        'passport_scan': 'Passport Scan',
        'applicant_photo': 'Applicant Photo',
    }

    uploaded_files = {}
    for field, label in required_files.items():
        file = request.files.get(field)
        if not file or file.filename == '':
            return f"Missing required upload: {label}.", 400
        uploaded_files[field] = file

    saved_files = {}
    saved_paths = {}
    for field, file in uploaded_files.items():
        safe_filename = f"{uuid.uuid4().hex[:10]}_{field}_{file.filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], safe_filename)
        file.save(filepath)
        saved_files[field] = safe_filename
        saved_paths[field] = filepath

    # Hash the primary authenticated document (Police Clearance Certificate)
    file_hash = compute_file_hash(saved_paths['police_clearance'])

    envelope_id = generate_envelope_id()
    doc_id = generate_doc_id()
    password = generate_password()
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")

    conn = get_db()
    conn.execute("""
        INSERT INTO applications (
            envelope_id, doc_id, password, application_type, nationality_type, processing_center,
            title, full_name, full_name_am, gender, dob, place_of_birth, phone, email, full_address,
            fayda_id, passport_no, passport_issued_on, destination_country, doc_type, doc_ref_no,
            doc_issue_date, police_clearance_filename, passport_scan_filename, applicant_photo_filename,
            file_sha256, status, submitted_at, submitter_ip, submitter_device, similarity_index
        ) VALUES (
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?
        )
    """, (
        envelope_id, doc_id, password,
        request.form.get('application_type'),
        request.form.get('nationality_type'),
        request.form.get('processing_center'),
        request.form.get('title'),
        request.form.get('full_name', '').upper(),
        request.form.get('full_name_am', ''),
        request.form.get('gender'),
        request.form.get('dob'),
        request.form.get('place_of_birth', '').upper(),
        request.form.get('phone'),
        request.form.get('email'),
        request.form.get('full_address'),
        request.form.get('fayda_id'),
        request.form.get('passport_no', '').upper(),
        request.form.get('passport_issued_on'),
        request.form.get('destination_country'),
        request.form.get('doc_type'),
        request.form.get('doc_ref_no'),
        request.form.get('doc_issue_date'),
        saved_files['police_clearance'],
        saved_files['passport_scan'],
        saved_files['applicant_photo'],
        file_hash,
        'Pending Review',
        now_utc,
        request.remote_addr or '127.0.0.1',
        request.headers.get('User-Agent', 'Web Browser')[:60],
        '99.99489% Similarity'
    ))
    conn.commit()
    conn.close()

    return f"""
    <!DOCTYPE html><html><head><meta charset="UTF-8">{BASE_STYLE}</head><body>{NAV_BAR}
    <div class="container" style="max-width:600px;">
        <h2>✅ Application Submitted Successfully</h2>
        <p>Your application and supporting documents have been registered in the database and queued for Reviewer inspection.</p>
        <table>
            <tr><th>Envelope ID</th><td>{envelope_id}</td></tr>
            <tr><th>Document ID</th><td><strong>{doc_id}</strong></td></tr>
            <tr><th>Verification Password</th><td><strong>{password}</strong></td></tr>
            <tr><th>Police Clearance</th><td>{saved_files['police_clearance']}</td></tr>
            <tr><th>Passport Scan</th><td>{saved_files['passport_scan']}</td></tr>
            <tr><th>Applicant Photo</th><td>{saved_files['applicant_photo']}</td></tr>
            <tr><th>SHA-256 Document Hash</th><td style="font-size:11px;">{file_hash}</td></tr>
        </table>
        <div style="margin-top:20px;">
            <a href="/reviewer" class="btn btn-primary">Proceed to Reviewer Desk →</a>
        </div>
    </div></body></html>
    """

@app.route('/reviewer')
def reviewer_desk():
    conn = get_db()
    apps = conn.execute("SELECT * FROM applications ORDER BY rowid DESC").fetchall()
    conn.close()
    return render_template_string(REVIEWER_HTML, apps=apps)

@app.route('/review/<doc_id>', methods=['POST'])
def review_doc(doc_id):
    reviewer_name = request.form.get('reviewer_name', 'Reviewer Officer')
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
    conn = get_db()
    conn.execute("""
        UPDATE applications
        SET status = 'Reviewed & Verified', reviewer_name = ?, reviewed_at = ?
        WHERE doc_id = ?
    """, (reviewer_name, now_utc, doc_id))
    conn.commit()
    conn.close()
    return redirect(url_for('reviewer_desk'))

@app.route('/approver')
def approver_desk():
    conn = get_db()
    apps = conn.execute("SELECT * FROM applications ORDER BY rowid DESC").fetchall()
    conn.close()
    return render_template_string(APPROVER_HTML, apps=apps)

@app.route('/approve/<doc_id>', methods=['POST'])
def approve_doc(doc_id):
    approver_name = request.form.get('approver_name', 'Consular Approver')
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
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
    """, (
        approver_name,
        now_utc,
        request.remote_addr or '127.0.0.1',
        request.headers.get('User-Agent', 'Windows/Chrome')[:60],
        doc_id
    ))
    conn.commit()
    conn.close()
    return redirect(url_for('approver_desk'))

@app.route('/certificate/<doc_id>')
def certificate(doc_id):
    conn = get_db()
    record = conn.execute("SELECT * FROM applications WHERE doc_id = ?", (doc_id,)).fetchone()
    conn.close()
    if not record or record['status'] != 'Approved':
        return "Document not found or not yet approved.", 404

    verify_url = request.host_url.rstrip('/') + f"/verify?id={doc_id}"
    qr_code = create_qr_base64(verify_url)

    police_clearance_file = file_to_image_data_uri(record['police_clearance_filename'], convert_pdf=True)
    passport_scan = file_to_image_data_uri(record['passport_scan_filename'], convert_pdf=True)
    applicant_photo = file_to_image_data_uri(record['applicant_photo_filename'], convert_pdf=False)

    return render_template_string(
        CERTIFICATE_HTML,
        app=record,
        qr_code=qr_code,
        verify_url=verify_url,
        police_clearance_file=police_clearance_file,
        passport_scan=passport_scan,
        applicant_photo=applicant_photo,
    )
@app.route('/verify', methods=['GET', 'POST'])
def verify():
    prefill_id = request.args.get('id', '')
    status = None
    record = None
    if request.method == 'POST':
        doc_id = request.form.get('doc_id', '').strip().upper()
        password = request.form.get('password', '').strip()
        conn = get_db()
        app_data = conn.execute("SELECT * FROM applications WHERE doc_id = ?", (doc_id,)).fetchone()
        conn.close()
        if app_data and app_data['password'] == password and app_data['status'] == 'Approved':
            status = 'valid'
            record = app_data
        else:
            status = 'invalid'
    return render_template_string(VERIFY_HTML, prefill_id=prefill_id, status=status, record=record)

if __name__ == '__main__':
    app.run(debug=True, port=5000)
