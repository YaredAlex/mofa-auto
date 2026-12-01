import os
import uuid
import random
import string
import hashlib
import base64
import mimetypes
from io import BytesIO
import qrcode
import pymupdf  # PyMuPDF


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
    qr = qrcode.QRCode(
        version=9,  # Version 9-10 produces the 6-alignment-square dense grid
        error_correction=qrcode.constants.ERROR_CORRECT_H,  # High density & 30% damage resilience
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    try:
        qr.make(fit=False)  # Enforce version=9 instead of shrinking to fit short URLs
    except qrcode.exceptions.DataOverflowError:
        qr.make(fit=True)   # Fallback if a very long URL exceeds Version 9 capacity

    img = qr.make_image(fill_color="black", back_color="white")
    buffered = BytesIO()
    img.save(buffered, format="PNG")
    return base64.b64encode(buffered.getvalue()).decode("utf-8")

def file_to_image_data_uri(filename, upload_folder, convert_pdf=True):
    if not filename:
        return None

    filepath = os.path.join(upload_folder, filename)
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