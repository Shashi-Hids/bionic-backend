import io
import fitz
from flask import Flask, request, send_file, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app, origins="*")

BOLD_MAP = {
    'helv': ('helv', 'hebo'), 'helvetica': ('helv', 'hebo'),
    'arial': ('helv', 'hebo'), 'verdana': ('helv', 'hebo'),
    'tiro': ('tiro', 'tibo'), 'times': ('tiro', 'tibo'),
    'georgia': ('tiro', 'tibo'), 'garamond': ('tiro', 'tibo'),
    'palatino': ('tiro', 'tibo'), 'bookman': ('tiro', 'tibo'),
    'cour': ('cour', 'cobo'), 'courier': ('cour', 'cobo'),
    'hebo': ('helv', 'hebo'), 'tibo': ('tiro', 'tibo'), 'cobo': ('cour', 'cobo'),
}
ITALIC_MAP = {
    'helv': ('heit', 'hebi'), 'helvetica': ('heit', 'hebi'), 'arial': ('heit', 'hebi'),
    'tiro': ('tiit', 'tibi'), 'times': ('tiit', 'tibi'),
    'cour': ('coit', 'cobi'), 'courier': ('coit', 'cobi'),
}

def get_font_pair(fontname, is_bold, is_italic):
    fn = fontname.lower().split('+')[-1]
    mp = ITALIC_MAP if is_italic else BOLD_MAP
    for key, pair in mp.items():
        if key in fn:
            return pair
    return ('heit', 'hebi') if is_italic else ('helv', 'hebo')

def fixation_len(word_len, intensity):
    ratios = [0.3, 0.4, 0.5, 0.6, 0.7]
    return max(1, round(word_len * ratios[min(intensity - 1, 4)]))

def int_to_rgb(c):
    return (((c >> 16) & 0xFF) / 255.0, ((c >> 8) & 0xFF) / 255.0, (c & 0xFF) / 255.0)

def apply_bionic(pdf_bytes, intensity=3):
    doc = fitz.open(stream=pdf_bytes, filetype='pdf')
    font_cache = {}

    for page in doc:
        raw = page.get_text('rawdict', flags=fitz.TEXT_PRESERVE_WHITESPACE)
        spans = [
            sp for blk in raw.get('blocks', []) if blk.get('type') == 0
            for ln in blk.get('lines', [])
            for sp in ln.get('spans', []) if sp.get('chars')
        ]
        if not spans:
            continue

        for sp in spans:
            page.add_redact_annot(fitz.Rect(sp['bbox']) + (-0.5, -1, 0.5, 1))
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

        color_groups = {}

        for sp in spans:
            chars = sp['chars']
            sz = sp['size']
            col = int_to_rgb(sp.get('color', 0))
            flags = sp['flags']
            rfn, bfn = get_font_pair(sp['font'], bool(flags & 16), bool(flags & 2))

            for fn in (rfn, bfn):
                if fn not in font_cache:
                    try: font_cache[fn] = fitz.Font(fn)
                    except: font_cache[fn] = fitz.Font('hebo' if 'b' in fn else 'helv')

            cg = color_groups.setdefault(col, {'reg': [], 'bold': []})
            i = 0
            while i < len(chars):
                c = chars[i]['c']
                if not c.strip():
                    cg['reg'].append((chars[i]['origin'], c, font_cache[rfn], sz))
                    i += 1
                else:
                    word = []
                    while i < len(chars) and chars[i]['c'].strip():
                        word.append(chars[i]); i += 1
                    fl = fixation_len(len(word), intensity)
                    for j, wc in enumerate(word):
                        bucket = 'bold' if j < fl else 'reg'
                        fn = bfn if j < fl else rfn
                        cg[bucket].append((wc['origin'], wc['c'], font_cache[fn], sz))

        for col, grps in color_groups.items():
            for items in grps.values():
                if not items: continue
                tw = fitz.TextWriter(page.rect)
                for pos, ch, font, sz in items:
                    try: tw.append(pos, ch, font=font, fontsize=sz)
                    except: pass
                tw.write_text(page, color=col)

    buf = io.BytesIO()
    doc.save(buf, garbage=4, deflate=True)
    doc.close()
    return buf.getvalue()

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'version': '1.0.0'})

@app.route('/convert', methods=['POST'])
def convert():
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400
    f = request.files['file']
    if not f.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'Only PDF files are supported'}), 400

    intensity = min(5, max(1, int(request.form.get('intensity', 3))))
    try:
        result_bytes = apply_bionic(f.read(), intensity)
        out_name = f.filename.rsplit('.', 1)[0] + '_bionic.pdf'
        return send_file(
            io.BytesIO(result_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=out_name,
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=10000)
