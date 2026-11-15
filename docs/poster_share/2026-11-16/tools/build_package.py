"""Build exact-size raster proof PDFs and a portable file manifest."""
from pathlib import Path
import hashlib
import json

from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = {
    'A': 'poster_A_lightblue.png',
    'B': 'poster_B_navy.png',
    'C': 'poster_C_academic.png',
}


def build():
    out = ROOT / 'output' / 'pdf'
    out.mkdir(parents=True, exist_ok=True)
    width, height = 790 * mm, 2020 * mm
    pdf_checks = []
    for key, name in VARIANTS.items():
        src = ROOT / 'images' / name
        with Image.open(src) as im:
            iw, ih = im.size
        scale = min(width / iw, height / ih)
        dw, dh = iw * scale, ih * scale
        pdf = out / f'poster_{key}_79x202cm_preview.pdf'
        c = canvas.Canvas(str(pdf), pagesize=(width, height), pageCompression=1)
        c.setTitle(f'TA2.0 academic poster {key} - 79 x 202 cm raster proof')
        c.setSubject('Layout preview; generated illustrative imagery; not print master')
        c.setCreator('Huaikesong poster sharing package')
        c.setTrimBox((0, 0, width, height))
        if key == 'B':
            c.setFillColorRGB(0.005, 0.08, 0.14)
        else:
            c.setFillColorRGB(1, 1, 1)
        c.rect(0, 0, width, height, stroke=0, fill=1)
        c.drawImage(str(src), (width-dw)/2, (height-dh)/2, width=dw, height=dh)
        c.showPage()
        c.save()
        reader = PdfReader(pdf)
        assert len(reader.pages) == 1
        page = reader.pages[0]
        wmm = float(page.mediabox.width) / mm
        hmm = float(page.mediabox.height) / mm
        assert abs(wmm - 790) < 0.01 and abs(hmm - 2020) < 0.01
        assert len(page.trimbox) == 4 and abs(float(page.trimbox.width) - width) < 0.01
        pdf_checks.append({'path': pdf.relative_to(ROOT).as_posix(), 'width_mm': round(wmm, 4),
                           'height_mm': round(hmm, 4), 'source_pixels': [iw, ih],
                           'effective_dpi': round(iw / (dw / 72), 2), 'pages': 1})
    files = []
    for path in sorted(ROOT.rglob('*')):
        if not path.is_file() or path.name == 'manifest.json' or path.suffix == '.zip':
            continue
        rel = path.relative_to(ROOT)
        if rel.parts[0] in ('tmp', '.git') or '__pycache__' in rel.parts:
            continue
        data = path.read_bytes()
        entry = {'path': rel.as_posix(), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        if path.suffix.lower() in ('.png', '.jpg', '.jpeg'):
            with Image.open(path) as im:
                entry['pixels'] = list(im.size)
        files.append(entry)
    manifest = {'date': '2026-11-16', 'repository': 'Dalaoyuan2020/huaikesong-2026',
                'evidence_commit': 'c2b02f19f003b71217bbfc5d0804920e7f229560',
                'poster_size_mm': [790, 2020], 'qr': 'reserved',
                'status': 'academic sharing previews, not print masters',
                'pdf_checks': pdf_checks, 'files': files}
    (ROOT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'pdfs': pdf_checks, 'files': len(files),
                      'total_bytes': sum(x['bytes'] for x in files)}, ensure_ascii=False))


if __name__ == '__main__':
    build()
