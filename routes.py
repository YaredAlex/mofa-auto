import os
import uuid
from datetime import datetime
from flask import Blueprint, current_app, request, render_template, redirect, url_for, send_from_directory, abort
from database import (
    get_application_by_file_sha,
    insert_application,
    get_all_applications,
    get_application_by_doc_id,
    update_application_review,
    update_application_approval,
)
from utils import (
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
    return render_template('applicant.html')


@main_bp.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(current_app.config['UPLOAD_FOLDER'], filename)


@main_bp.route('/submit', methods=['POST'])
def submit():
    required_files = {
        'police_clearance': 'Police Clearance Certificate',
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

    # Hash the saved (compressed) Police Clearance Certificate
    file_hash = compute_file_hash(saved_paths['police_clearance'])

    envelope_id = generate_envelope_id()
    doc_id = generate_doc_id()
    password = generate_password()
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")

    insert_application((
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
        saved_files['applicant_signature'],
        file_hash,
        'Pending Review',
        now_utc,
        request.remote_addr or '127.0.0.1',
        request.headers.get('User-Agent', 'Web Browser')[:60],
        '99.99489% Similarity'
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
    provided_key = request.args.get('key', '')
    expected_key = os.environ.get('KEY', '')
    print("key ",provided_key)
    print("e-key ",expected_key)
    if not expected_key or not str(provided_key)==str(expected_key):
        return "Unauthorized: Invalid or missing access key.", 403
    
    raw_apps = get_all_applications()
    upload_folder = current_app.config['UPLOAD_FOLDER']
    apps = []
    for row in raw_apps:
        app = dict(row)
        app['police_clearance_file'] = file_to_image_data_uri(
            app.get('police_clearance_filename'), upload_folder, convert_pdf=True
        )
        apps.append(app)

    return render_template('reviewer.html', apps=apps)


@main_bp.route('/review/<doc_id>', methods=['POST'])
def review_doc(doc_id):
    reviewer_name = request.form.get('reviewer_name', 'Reviewer Officer')
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
    update_application_review(doc_id, reviewer_name, now_utc)
    return redirect(url_for('main.reviewer_desk'))


@main_bp.route('/approver')
def approver_desk():
    provided_key = request.args.get('key', '')
    expected_key = os.environ.get('KEY', '')

    if not expected_key or not str(provided_key)==str(expected_key):
        return "Unauthorized: Invalid or missing access key.", 403

    apps = get_all_applications()
    return render_template('approver.html', apps=apps)


@main_bp.route('/approve/<doc_id>', methods=['POST'])
def approve_doc(doc_id):
    approver_name = request.form.get('approver_name', 'Consular Approver')
    now_utc = datetime.utcnow().strftime("%d %b %Y %H:%M:%S UTC")
    approver_ip = request.remote_addr or '127.0.0.1'
    approver_device = request.headers.get('User-Agent', 'Windows/Chrome')[:60]
    update_application_approval(doc_id, approver_name, now_utc, approver_ip, approver_device)
    return redirect(url_for('main.approver_desk'))


@main_bp.route('/certificate/<doc_id>')
def certificate(doc_id):
    record = get_application_by_doc_id(doc_id)
    if not record or record['status'] != 'Approved':
        return "Document not found or not yet approved.", 404

    qr_url = request.host_url.rstrip('/') + f"/verify?id={doc_id}&key={record['file_sha256']}"
    qr_code = create_qr_base64(qr_url)
    verify_url = request.host_url.rstrip('/') + f"/info/pdf/form/{record['file_sha256']}"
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


@main_bp.route('/verify', methods=['GET'])
def verify():
    prefill_id = request.args.get('id', '')
    file_sha256 = request.args.get("key","")
    status = None
    record = None
    
    app_data = get_application_by_doc_id(prefill_id)
    if app_data and app_data['file_sha256'] == file_sha256:
        status = 'valid'
        record = app_data
    else:
        status = 'invalid'

    return render_template('verify.html', prefill_id=prefill_id, status=status, record=record)


@main_bp.route('/info/pdf/form/<file_sha256>', methods=['GET', 'POST'])
def info_pdf(file_sha256):
    status = None
    record = None
    if request.method == 'POST':
        password = request.form.get('password', '').strip()
        app_data = get_application_by_file_sha(file_sha256)
        print(app_data)
        if app_data and app_data['password'] == password and app_data['status'] == 'Approved':
            return redirect(f"/certificate/{app_data['doc_id']}")
        else:
            status = 'invalid'

    return render_template('pdf_form.html', status=status, record=record)