import os
import uuid
from datetime import datetime
from weasyprint import HTML
from flask import Blueprint, current_app, request, render_template, redirect, url_for, jsonify, abort, send_from_directory, abort
from database import (
    get_active_user_by_name,
    get_applications_paginated,
    get_police_clearance,
    insert_application,
    get_all_applications,
    get_application_by_envelope_id,
    update_application_review,
    update_application_approval,
)
from utils import (
    generate_clearance_doc_id,
    generate_envelope_id,
    generate_doc_id,
    generate_password,
    compute_file_hash,
    create_qr_base64,
    file_to_image_data_uri,
)
from PIL import Image, ImageOps
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:
    PdfReader = None

load_dotenv(override=False)

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff'}
main_bp = Blueprint('main', __name__)

def save_compressed_file(file, upload_folder, field, max_dim=2200, jpeg_quality=82):
    """Compress uploaded images/PDFs while preserving most of the original resolution."""
    original_name = secure_filename(file.filename)
    base_name, ext = os.path.splitext(original_name)
    ext = ext.lower()
    prefix = f"{uuid.uuid4().hex[:10]}_{field}"

    if ext in IMAGE_EXTS:
        img = Image.open(file.stream)
        img = ImageOps.exif_transpose(img)  # Preserve correct orientation from phone cameras

        # Only downscale if larger than max_dim; keeps sharp detail for documents/photos
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

        # Keep transparent PNG for signatures; convert photos/scans to optimized JPEG
        has_alpha = img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info)
        if field == 'applicant_signature' and has_alpha:
            safe_filename = f"{prefix}_{base_name}.png"
            filepath = os.path.join(upload_folder, safe_filename)
            img.save(filepath, format='PNG', optimize=True, compress_level=9)
        else:
            if img.mode != 'RGB':
                img = img.convert('RGB')
            safe_filename = f"{prefix}_{base_name}.jpg"
            filepath = os.path.join(upload_folder, safe_filename)
            img.save(
                filepath,
                format='JPEG',
                quality=jpeg_quality,
                optimize=True,
                progressive=True,
            )

        return safe_filename, filepath

    safe_filename = f"{prefix}_{original_name}"
    filepath = os.path.join(upload_folder, safe_filename)

    if ext == '.pdf' and PdfReader is not None:
        try:
            reader = PdfReader(file.stream)
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            for page in writer.pages:
                page.compress_content_streams()  # Lossless stream compression
            with open(filepath, 'wb') as f:
                writer.write(f)
            return safe_filename, filepath
        except Exception:
            file.stream.seek(0)  # Fallback to raw save if PDF compression fails

    file.save(filepath)
    return safe_filename, filepath


@main_bp.route('/')
def index():
    return render_template('main.html')

@main_bp.route('/application')
def application():
    return render_template('application.html')

@main_bp.route('/application/login')
def application_login():
    return render_template('application_login.html')

def _get_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])

@main_bp.route("/user/create", methods=["GET"])
def user_create():
    return render_template("create_user.html")


@main_bp.route("/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return jsonify({"error": "Username and password are required."}), 400

    user = get_active_user_by_name(username)
    if not user or not user["password"]==password:
        return jsonify({"error": "Invalid username or password."}), 401

    serializer = _get_serializer()
    token = serializer.dumps(
        {"user": user["name"], "role": user["role"]},
        salt="applicant-auth",
    )

    return jsonify({
        "applicant-user": user["name"],
        "applicant-key": token,
    }), 200


@main_bp.route("/auth/check", methods=["POST"])
def auth_check():
    data = request.get_json(silent=True) or {}
    applicant_user = (data.get("applicant-user") or "").strip()
    applicant_key = data.get("applicant-key") or ""

    if not applicant_user or not applicant_key:
        return jsonify({"valid": False, "error": "Missing credentials."}), 401

    serializer = _get_serializer()
    try:
        # Token expires after 8 hours (28800 seconds)
        payload = serializer.loads(
            applicant_key,
            salt="applicant-auth",
            max_age=28800,
        )
    except SignatureExpired:
        return jsonify({"valid": False, "error": "Session expired."}), 401
    except BadSignature:
        return jsonify({"valid": False, "error": "Invalid session key."}), 401

    if payload.get("user") != applicant_user:
        return jsonify({"valid": False, "error": "User mismatch."}), 401

    # Confirm the user is still active in the database
    user = get_active_user_by_name(applicant_user)
    if not user:
        return jsonify({"valid": False, "error": "Account inactive."}), 401

    return jsonify({"valid": True, "user": user["name"], "role": user["role"]}), 200


@main_bp.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(current_app.config['UPLOAD_FOLDER'], filename)

@main_bp.route('/submit', methods=['POST'])
def submit():
    required_files = {
        'passport_scan': 'Passport Scan',
        'applicant_photo': 'Applicant Photo',
        'applicant_signature': 'Applicant Signature',
    }

    uploaded_files = {}
    for field, label in required_files.items():
        file = request.files.get(field)
        if not file or file.filename == '':
            return f"Missing required upload: {label}.", 400
        uploaded_files[field] = file

    # Optional uploads: Police Clearance Certificate & Applicant Clearance Photo
    for optional_field in ('police_clearance', 'applicant_clearance_photo'):
        opt_file = request.files.get(optional_field)
        if opt_file and opt_file.filename != '':
            uploaded_files[optional_field] = opt_file

    saved_files = {}
    saved_paths = {}
    for field, file in uploaded_files.items():
        safe_filename, filepath = save_compressed_file(
            file,
            current_app.config['UPLOAD_FOLDER'],
            field,
        )
        saved_files[field] = safe_filename
        saved_paths[field] = filepath

    # Generate IDs before rendering the clearance PDF template
    envelope_id = generate_envelope_id()
    doc_ref_no = generate_envelope_id()
    doc_id = generate_doc_id()
    password = generate_password()
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
    clearance_doc_id = generate_clearance_doc_id()
    # Build context dictionary matching the Page 3 Clearance template
    app_data = {
        'envelope_id': envelope_id,
        'doc_id': doc_id,
        'application_type': request.form.get('application_type'),
        'nationality_type': request.form.get('nationality_type'),
        'processing_center': request.form.get('processing_center'),
        'title': request.form.get('title'),
        'full_name': request.form.get('full_name', '').upper(),
        'full_name_am': request.form.get('full_name_am', ''),
        'gender': request.form.get('gender'),
        'dob': request.form.get('dob'),
        'place_of_birth': request.form.get('place_of_birth', '').upper(),
        'phone': request.form.get('phone'),
        'email': request.form.get('email'),
        'full_address': request.form.get('full_address'),
        'fayda_id': request.form.get('fayda_id'),
        'passport_no': request.form.get('passport_no', '').upper(),
        'passport_issued_on': request.form.get('passport_issued_on'),
        'destination_country': request.form.get('destination_country'),
        'doc_type': request.form.get('doc_type'),
        'doc_ref_no': request.form.get('doc_ref_no') or doc_ref_no,
        'doc_issue_date': request.form.get('doc_issue_date'),
        'applicant_photo_filename': saved_files['applicant_photo'],
        'clearance_doc_id': clearance_doc_id,
        'clearance_type': request.form.get('clearance_type', ''),
        'address_country': request.form.get('address_country', '').strip(),
        'address_region': request.form.get('address_region', '').strip(),
        'address_sub_city': request.form.get('address_sub_city', '').strip(),
        'address_woreda': request.form.get('address_woreda', '').strip(),
        'applicant_clearance_photo': saved_files.get('applicant_clearance_photo'),
    }

    # Only generate the clearance PDF if no police_clearance file was uploaded
    if 'police_clearance' not in saved_files:
        applicant_clearance_photo = file_to_image_data_uri(
            app_data['applicant_clearance_photo'] or app_data['applicant_photo_filename'],
            current_app.config['UPLOAD_FOLDER'],
            convert_pdf=True,
        )
        clearance_html = render_template(
            'clearance_pdf.html',
            app=app_data,
            applicant_clearance_photo=applicant_clearance_photo,
        )
        clearance_filename = f"police_clearance_{envelope_id}.pdf"
        clearance_filepath = os.path.join(
            current_app.config['UPLOAD_FOLDER'],
            clearance_filename,
        )
        HTML(string=clearance_html, base_url=request.url_root).write_pdf(clearance_filepath)

        saved_files['police_clearance'] = clearance_filename
        saved_paths['police_clearance'] = clearance_filepath

    # Hash the Police Clearance Certificate (uploaded or generated)
    file_hash = compute_file_hash(saved_paths['police_clearance'])

    insert_application((
        envelope_id, doc_id, password,
        app_data['application_type'],
        app_data['nationality_type'],
        app_data['processing_center'],
        app_data['title'],
        app_data['full_name'],
        app_data['full_name_am'],
        app_data['gender'],
        app_data['dob'],
        app_data['place_of_birth'],
        app_data['phone'],
        app_data['email'],
        app_data['full_address'],
        app_data['fayda_id'],
        app_data['passport_no'],
        app_data['passport_issued_on'],
        app_data['destination_country'],
        app_data['doc_type'],
        app_data['doc_ref_no'],
        app_data['doc_issue_date'],
        saved_files['police_clearance'],
        saved_files['passport_scan'],
        saved_files['applicant_photo'],
        saved_files['applicant_signature'],
        file_hash,
        'Pending Review',
        now_utc,
        request.remote_addr or '127.0.0.1',
        request.headers.get('User-Agent', 'Web Browser')[:60],
        '99.99489% Similarity',
        # Section D: Certificate of Good Conduct Details
        app_data['clearance_doc_id'],
        app_data['clearance_type'],
        app_data['address_country'],
        app_data['address_region'],
        app_data['address_sub_city'],
        app_data['address_woreda'],
        app_data['applicant_clearance_photo'],
    ))

    return render_template(
        'submit_success.html',
        envelope_id=envelope_id,
        doc_id=doc_id,
        password=password,
        saved_files=saved_files,
        file_hash=file_hash,
    )


@main_bp.route('/reviewer')
def reviewer_desk():
    per_page = 100
    page = request.args.get('page', 1, type=int)
    if page < 1:
        page = 1

    search_query = request.args.get('q', '').strip()
    current_key = request.args.get('key', '').strip()

    raw_apps, total, page, total_pages = get_applications_paginated(
        page=page,
        per_page=per_page,
        search=search_query,
    )

    apps = []
    for row in raw_apps:
        app = dict(row)
        app['has_file'] = app.get('police_clearance_filename') is not None
        apps.append(app)

    offset = (page - 1) * per_page
    start_item = offset + 1 if total > 0 else 0
    end_item = offset + len(apps)

    return render_template(
        'reviewer.html',
        apps=apps,
        page=page,
        per_page=per_page,
        total=total,
        total_pages=total_pages,
        page_numbers=_build_page_numbers(page, total_pages),
        has_prev=page > 1,
        has_next=page < total_pages,
        start_item=start_item,
        end_item=end_item,
        search_query=search_query,
        current_key=current_key,
    )


@main_bp.route('/review/<envelope_id>', methods=['POST'])
def review_doc(envelope_id):
    reviewer_name = request.form.get('reviewer_name', 'Reviewer Officer')
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
    update_application_review(envelope_id, reviewer_name, now_utc)
    return redirect(url_for('main.reviewer_desk'))


def _build_page_numbers(current_page, total_pages, window=2):
    pages = sorted({
        1,
        total_pages,
        *range(max(1, current_page - window), min(total_pages, current_page + window) + 1),
    })
    items = []
    prev = None
    for p in pages:
        if prev is not None and p - prev > 1:
            items.append(None)  # Ellipsis gap
        items.append(p)
        prev = p
    return items


@main_bp.route('/approver')
def approver_desk():
    per_page = 100
    page = request.args.get('page', 1, type=int)
    if page < 1:
        page = 1

    search_query = request.args.get('q', '').strip()
    current_key = request.args.get('key', '').strip()

    apps, total, page, total_pages = get_applications_paginated(
        page=page,
        per_page=per_page,
        search=search_query,
    )

    offset = (page - 1) * per_page
    start_item = offset + 1 if total > 0 else 0
    end_item = offset + len(apps)

    return render_template(
        'approver.html',
        apps=apps,
        page=page,
        per_page=per_page,
        total=total,
        total_pages=total_pages,
        page_numbers=_build_page_numbers(page, total_pages),
        has_prev=page > 1,
        has_next=page < total_pages,
        start_item=start_item,
        end_item=end_item,
        search_query=search_query,
        current_key=current_key,
    )


@main_bp.route('/approve/<envelope_id>', methods=['POST'])
def approve_doc(envelope_id):
    approver_name = request.form.get('approver_name', 'Consular Approver')
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
    approver_ip = request.remote_addr or '127.0.0.1'
    approver_device = request.headers.get('User-Agent', 'Windows/Chrome')[:60]
    #update pdf generating route
    update_application_approval(envelope_id, approver_name, now_utc, approver_ip, approver_device)
    return redirect(url_for('main.approver_desk'))


@main_bp.route('/public/view-pdf/<envelope_id>')
def certificate(envelope_id):
    record = get_application_by_envelope_id(envelope_id)
    if not record or record['status'] != 'Approved':
        return "Document not found or not yet approved.", 404

    qr_url = request.host_url.rstrip('/') + f"/public/application-verify?key={record['file_sha256']}&id={envelope_id}"
    qr_code = create_qr_base64(qr_url)
    verify_url = request.host_url.rstrip('/') + f"/info/pdf/form/{record['envelope_id']}"
    upload_folder = current_app.config['UPLOAD_FOLDER']

    police_clearance_file = file_to_image_data_uri(
        record['police_clearance_filename'], upload_folder, convert_pdf=True
    )
    passport_scan = file_to_image_data_uri(
        record['passport_scan_filename'], upload_folder, convert_pdf=True
    )
    applicant_photo = file_to_image_data_uri(
        record['applicant_photo_filename'], upload_folder, convert_pdf=False
    )
    applicant_signature = file_to_image_data_uri(
        record['applicant_signature_filename'], upload_folder, convert_pdf=False
    )

    return render_template(
        'certificate.html',
        app=record,
        qr_code=qr_code,
        verify_url=verify_url,
        police_clearance_file=police_clearance_file,
        passport_scan=passport_scan,
        applicant_photo=applicant_photo,
        applicant_signature=applicant_signature
    )


@main_bp.route('/public/application-verify', methods=['GET'])
def verify():
    envelope_id = request.args.get('id', '')
    file_sha256 = request.args.get("key","")
    status = None
    record = None
    
    app_data = get_application_by_envelope_id(envelope_id)
    if app_data and app_data['file_sha256'] == file_sha256:
        status = 'valid'
        record = app_data
    else:
        status = 'invalid'

    return render_template('verify.html', prefill_id=app_data["doc_id"], status=status, record=record)


@main_bp.route('/info/pdf/form/<envelope_id>', methods=['GET', 'POST'])
def info_pdf(envelope_id):
    status = None
    record = None
    if request.method == 'POST':
        password = request.form.get('password', '').strip()
        app_data = get_application_by_envelope_id(envelope_id)
        print(app_data)
        if app_data and app_data['password'] == password and app_data['status'] == 'Approved':
            return redirect(f"/public/view-pdf/{app_data['envelope_id']}")
        else:
            status = 'invalid'

    return render_template('pdf_form.html', status=status, record=record)

@main_bp.route("/api/file/<envelope_id>")
def get_application_file(envelope_id):
    # Query only the file fields for this single doc_id
    app_row = get_police_clearance(envelope_id)

    if not app_row:
        abort(404)

    raw_file = app_row["police_clearance_filename"]
    if not raw_file:
        return jsonify({"error": "No file found"}), 404

    if raw_file.startswith(("data:", "http", "/")):
        file_url = raw_file
    else:
        file_url = f"/uploads/{raw_file}"

    return jsonify({"file_url": file_url})