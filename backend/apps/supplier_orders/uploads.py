"""Strict, bounded uploads. Unknown/unavailable antivirus fails closed."""
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import warnings
import zipfile

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadhandler import FileUploadHandler
from PIL import Image
from rest_framework.exceptions import APIException, ValidationError


MAX_FILE_SIZE = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {'.pdf', '.xlsx', '.xls', '.png', '.jpg', '.jpeg'}


class ScannerUnavailable(APIException):
    status_code = 503
    default_detail = 'File scanning is temporarily unavailable. Please try again later.'


class BoundedUploadHandler(FileUploadHandler):
    def __init__(self, request, error_field='proforma', max_files=1, max_total=MAX_FILE_SIZE):
        super().__init__(request)
        self.error_field = error_field
        self.total = 0
        self.count = 0
        self.max_files = max_files
        self.max_total = max_total
        self.current_size = 0

    def new_file(self, *args, **kwargs):
        super().new_file(*args, **kwargs)
        self.count += 1
        self.current_size = 0
        if self.count > self.max_files:
            raise ValidationError({self.error_field: f'Upload up to {self.max_files} files at a time.'})

    def receive_data_chunk(self, raw_data, start):
        self.total += len(raw_data)
        self.current_size += len(raw_data)
        if self.current_size > MAX_FILE_SIZE:
            raise ValidationError({self.error_field: 'Maximum file size is 5 MB.'})
        if self.total > self.max_total:
            raise ValidationError({self.error_field: 'Total upload size exceeded.'})
        return raw_data

    def file_complete(self, file_size):
        return None


def scan_file(path):
    """Optional JSON argv supports a locally installed scanner; never uses a shell.

    The scanner must return 0 ONLY for a clean file; the path is appended to argv.
    Otherwise use clamscan or Windows Defender when installed.
    """
    configured = getattr(settings, 'SUPPLIER_UPLOAD_SCAN_COMMAND', None)
    if configured is None:
        raw = os.environ.get('SUPPLIER_UPLOAD_SCAN_COMMAND', '')
        try:
            configured = json.loads(raw) if raw else None
        except ValueError:
            raise ScannerUnavailable() from None
    if configured:
        if not isinstance(configured, (list, tuple)) or not all(isinstance(arg, str) for arg in configured):
            raise ScannerUnavailable()
        command = [*configured, str(path)]
    elif shutil.which('clamscan'):
        command = [shutil.which('clamscan'), '--no-summary', '--alert-encrypted=yes', str(path)]
    elif os.name == 'nt':
        platform = Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'Microsoft/Windows Defender/Platform'
        candidates = sorted(platform.glob('*/MpCmdRun.exe'), reverse=True)
        if not candidates:
            raise ScannerUnavailable()
        command = [str(candidates[0]), '-Scan', '-ScanType', '3', '-File', str(path), '-DisableRemediation']
    else:
        raise ScannerUnavailable()
    try:
        result = subprocess.run(command, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise ScannerUnavailable() from None
    if result.returncode != 0:
        # Do not expose scanner output, paths, or details to an anonymous uploader.
        raise ValidationError({'proforma': 'The file could not pass the security check.'})


def validate_proforma(upload):
    suffix = Path(upload.name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS or not 0 < upload.size <= MAX_FILE_SIZE:
        raise ValidationError({'proforma': 'Use PDF, XLSX, XLS, PNG or JPEG, up to 5 MB.'})
    data = upload.read(MAX_FILE_SIZE + 1)
    if len(data) > MAX_FILE_SIZE:
        raise ValidationError({'proforma': 'Maximum file size is 5 MB.'})
    try:
        if suffix in {'.png', '.jpg', '.jpeg'}:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as image:
                    expected = 'PNG' if suffix == '.png' else 'JPEG'
                    if image.format != expected or image.width * image.height > 25_000_000:
                        raise ValueError()
                    image.verify()
                # Strip metadata and appended content; never serve original image bytes.
                with Image.open(io.BytesIO(data)) as image:
                    output = io.BytesIO()
                    options = {'quality': 95, 'optimize': True} if expected == 'JPEG' else {}
                    image.convert('RGB').save(output, format=expected, **options)
                    data = output.getvalue()
        elif suffix == '.pdf':
            if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
                raise ValueError()
        elif suffix == '.xls':
            if not data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
                raise ValueError()
        elif suffix == '.xlsx':
            with zipfile.ZipFile(io.BytesIO(data)) as workbook:
                entries = workbook.infolist()
                if len(entries) > 2000 or sum(entry.file_size for entry in entries) > 80 * 1024 * 1024:
                    raise ValueError()
                names = {entry.filename for entry in entries}
                if not {'[Content_Types].xml', 'xl/workbook.xml'}.issubset(names):
                    raise ValueError()
                for entry in entries:
                    name = entry.filename.lower()
                    if entry.flag_bits & 1 or name.endswith(('.bin', '.exe', '.js')) or 'externallinks/' in name:
                        raise ValueError()
                    if entry.file_size > 40 * 1024 * 1024 or entry.file_size > max(entry.compress_size, 1) * 200:
                        raise ValueError()
                    if name.endswith(('.xml', '.rels')):
                        content = workbook.read(entry)
                        if b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper():
                            raise ValueError()
                        if name.endswith('.rels') and re.search(rb'TargetMode\s*=\s*[\'"]External[\'"]', content, re.I):
                            raise ValueError()
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError, Image.DecompressionBombWarning,
            Image.DecompressionBombError):
        raise ValidationError({'proforma': 'The file content does not match a supported document.'}) from None
    if len(data) > MAX_FILE_SIZE:
        raise ValidationError({'proforma': 'Maximum file size is 5 MB.'})
    with tempfile.TemporaryDirectory(prefix='supplier-scan-') as directory:
        path = Path(directory) / f'upload{suffix}'
        path.write_bytes(data)
        scan_file(path)
    # Original names are metadata only; filesystem names are generated by storage.
    name = Path(upload.name.replace('\\', '/')).name
    name = ''.join(char for char in name if char.isprintable())
    name = (name[:-len(suffix)][:190 - len(suffix)] or 'document') + suffix
    return ContentFile(data, name=name)


def validate_payment_receipt(upload):
    if Path(upload.name).suffix.lower() not in {'.png', '.jpg', '.jpeg', '.pdf'}:
        raise ValidationError({'receipt': 'Use PNG, JPEG or PDF, up to 5 MB.'})
    try:
        return validate_proforma(upload)
    except ValidationError as error:
        raise ValidationError({'receipt': error.detail.get('proforma', error.detail)}) from None
