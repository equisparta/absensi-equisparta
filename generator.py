import os
import re
import zipfile
import shutil
import base64
from datetime import datetime
from io import BytesIO
from copy import copy
import openpyxl
from openpyxl.styles import PatternFill
from openpyxl.drawing.image import Image as XLImage
from PIL import Image as PILImage
from rules_engine import (



    BULAN_INDO,
    calculate_sim_allowance,
    calculate_driver_sos_allowance,
)

# === EQUISPARTA_DRIVER_MEAL_TODAY_CAP ===
def _parse_driver_cell_date(val, fallback_year: int = 2026):
    import datetime as _dt
    if isinstance(val, _dt.datetime):
        return val.date()
    if isinstance(val, _dt.date):
        return val
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s:
        return None
    month_map = {
        "jan": 1, "januari": 1,
        "feb": 2, "februari": 2,
        "mar": 3, "maret": 3,
        "apr": 4, "april": 4,
        "mei": 5, "may": 5,
        "jun": 6, "juni": 6,
        "jul": 7, "juli": 7,
        "agu": 8, "ags": 8, "agustus": 8, "aug": 8,
        "sep": 9, "september": 9,
        "okt": 10, "oktober": 10, "oct": 10,
        "nov": 11, "november": 11,
        "des": 12, "desember": 12, "dec": 12,
    }
    for fmt in ("%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            d_obj = _dt.datetime.strptime(s, fmt).date()
            if d_obj.year < 100:
                d_obj = d_obj.replace(year=2000 + d_obj.year)
            return d_obj
        except ValueError:
            pass
    parts = s.replace("/", "-").split("-")
    if len(parts) >= 2 and parts[0].isdigit():
        day_i = int(parts[0])
        m_str = parts[1].strip().lower()
        yr_i = fallback_year
        if len(parts) >= 3 and parts[2].strip().isdigit():
            y_raw = int(parts[2].strip())
            yr_i = (2000 + y_raw) if y_raw < 100 else y_raw
        m_i = month_map.get(m_str)
        if m_i and 1 <= day_i <= 31:
            try:
                return _dt.date(yr_i, m_i, day_i)
            except ValueError:
                pass
    return None

def _apply_today_cutoff_to_driver_sheet(ws, fallback_year: int = 2026, spv_name: str = ""):
    import datetime as _dt
    if ws is None:
        return
    today_d = _dt.date.today()

    def _terbilang_id(n: int) -> str:
        n = int(round(n))
        if n <= 0:
            return "Nol Rupiah"
        satuan = ["", "Satu", "Dua", "Tiga", "Empat", "Lima", "Enam", "Tujuh", "Delapan", "Sembilan", "Sepuluh", "Sebelas"]
        def _spell(x: int) -> str:
            if x < 12:
                return satuan[x]
            if x < 20:
                return _spell(x - 10) + " Belas"
            if x < 100:
                return _spell(x // 10) + " Puluh" + (" " + _spell(x % 10) if x % 10 else "")
            if x < 200:
                return "Seratus" + (" " + _spell(x - 100) if x % 100 else "")
            if x < 1000:
                return _spell(x // 100) + " Ratus" + (" " + _spell(x % 100) if x % 100 else "")
            if x < 2000:
                return "Seribu" + (" " + _spell(x - 1000) if x % 1000 else "")
            if x < 1_000_000:
                return _spell(x // 1000) + " Ribu" + (" " + _spell(x % 1000) if x % 1000 else "")
            if x < 1_000_000_000:
                return _spell(x // 1_000_000) + " Juta" + (" " + _spell(x % 1_000_000) if x % 1_000_000 else "")
            return str(x)
        return " ".join(_spell(n).split()) + " Rupiah"

    # 1. Isi nama SPV jika masih placeholder & kosongkan input uang makan setelah hari ini
    tgl_rows = []
    for r in range(1, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            v = ws.cell(r, c).value
            if isinstance(v, str) and "(Supervisor)" in v and spv_name:
                ws.cell(r, c).value = v.replace("(Supervisor)", f"({spv_name})")

        lbl_a = str(ws.cell(r, 1).value or "").strip().upper()
        lbl_b = str(ws.cell(r, 2).value or "").strip().upper()
        if "TGL" in (lbl_a, lbl_b) or "TANGGAL" in (lbl_a, lbl_b):
            tgl_rows.append(r)
            for c in range(2, min(ws.max_column + 1, 11)):
                dt_val = _parse_driver_cell_date(ws.cell(r, c).value, fallback_year=fallback_year)
                if dt_val and dt_val > today_d:
                    for rr in range(r + 1, min(ws.max_row + 1, r + 9)):
                        kind_a = str(ws.cell(rr, 1).value or "").strip().upper()
                        kind_b = str(ws.cell(rr, 2).value or "").strip().upper()
                        if any(k in (kind_a, kind_b) for k in ("PAGI", "SIANG", "MALAM", "T. MALAM", "SEWA MOTOR", "UANG MAKAN")):
                            ws.cell(rr, c).value = None

    # 2. Hitung ulang nilai angka di baris TOTAL tiap blok mingguan & grand total agar tidak kosong saat dikonversi
    grand_total = 0.0
    weekly_total_rows = []
    for r_tgl in tgl_rows:
        meal_r_start = r_tgl + 2
        meal_r_end = min(ws.max_row, r_tgl + 6)
        tot_row = None
        for rr in range(meal_r_end + 1, min(ws.max_row + 1, r_tgl + 9)):
            k_lbl = str(ws.cell(rr, 1).value or "").strip().upper()
            if k_lbl == "TOTAL":
                tot_row = rr
                break
        if tot_row is not None:
            weekly_total_rows.append(tot_row)
            wk_sum = 0.0
            for c in range(3, 10):
                col_sum = 0.0
                for mr in range(meal_r_start, meal_r_end + 1):
                    mv = ws.cell(mr, c).value
                    if isinstance(mv, (int, float)):
                        col_sum += float(mv)
                wk_sum += col_sum
            grand_total += wk_sum
            # Jika sel J{tot_row} berformula, pertahankan formula tetapi isi cache/nilai fallback jika perlu
            j_val = ws.cell(tot_row, 10).value
            if j_val is None or not str(j_val).startswith("="):
                ws.cell(tot_row, 10).value = int(round(wk_sum))

    # Isi grand total & terbilang di baris ringkasan bawah (biasanya Row 60 & Row 61)
    for r in range(1, ws.max_row + 1):
        f_lbl = str(ws.cell(r, 6).value or "").strip().upper()
        if f_lbl == "TOTAL":
            j_cell = ws.cell(r, 10).value
            if j_cell is None or not str(j_cell).startswith("="):
                ws.cell(r, 10).value = int(round(grand_total))
        if "TERBILANG" in f_lbl:
            # Tulis teks terbilang di kolom G (col 7) jika kosong atau ArrayFormula
            g_cell = ws.cell(r, 7)
            if g_cell.value is None or not isinstance(g_cell.value, str):
                g_cell.value = _terbilang_id(int(round(grand_total)))

def _clamp_kegiatan_10w_70c(val: str) -> str:
    import re as _re
    s = _re.sub(r"\s+", " ", str(val or "")).strip()
    if not s:
        return ""
    words = s.split(" ")
    if len(words) > 10:
        s = " ".join(words[:10]).strip()
    if len(s) > 70:
        s = s[:70].rstrip()
        if " " in s:
            cut = s.rsplit(" ", 1)[0].strip()
            if len(cut) >= 40:
                s = cut
    return s

def _style_lembur_row_and_paraf(ws_lem, r_lbr: int, reason_text: str, spv_ttd_p: str, approved_flag: bool):
    from openpyxl.styles import Alignment as _Alignment

    clean_txt = _clamp_kegiatan_10w_70c(reason_text)
    ws_lem.cell(r_lbr, 7).value = clean_txt

    # Pastikan kolom G cukup lebar agar teks <= 70 huruf tampil 1 baris rapi seperti referensi
    cur_g_w = ws_lem.column_dimensions["G"].width or 0.0
    if cur_g_w < 44.0:
        ws_lem.column_dimensions["G"].width = 44.0

    # Tinggi baris proporsional (1 baris rapi, tidak kepotong maupun melebar berlebih)
    target_pt = 20.0
    cur_h = ws_lem.row_dimensions[r_lbr].height or 0.0
    if cur_h < target_pt or cur_h > 26.0:
        ws_lem.row_dimensions[r_lbr].height = target_pt

    cell_g = ws_lem.cell(r_lbr, 7)
    old_g_align = cell_g.alignment
    cell_g.alignment = _Alignment(
        horizontal=old_g_align.horizontal if (old_g_align and old_g_align.horizontal) else "center",
        vertical="center",
        wrap_text=False,
    )

    if approved_flag and spv_ttd_p:
        if "center_ttd_in_cell" in globals() and callable(globals()["center_ttd_in_cell"]):
            globals()["center_ttd_in_cell"](
                ws_lem, spv_ttd_p, col_idx=8, row_idx=r_lbr, max_w=64, max_h=20, span_cols=1, span_rows=1
            )
        elif "add_centered_image" in globals() and callable(globals()["add_centered_image"]):
            globals()["add_centered_image"](
                ws_lem, spv_ttd_p, 64, 20, col_idx=8, row_idx=r_lbr, span_cols=1, span_rows=1
            )
# === END_EQUISPARTA_LEMBUR_ROW_PARAF_FIX ===


# === EQUISPARTA_HEADER_ROW10_FIX ===
def _normalize_tunjangan_header_row10(ws):
    from openpyxl.styles import Alignment as _Alignment
    if ws is None or ws.max_row < 10:
        return
    ws.row_dimensions[10].height = max(ws.row_dimensions[10].height or 0, 52.0)
    for c in range(1, 8):
        cell = ws.cell(10, c)
        cell.alignment = _Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )
# === END_EQUISPARTA_HEADER_ROW10_FIX ===


# === EQUISPARTA_TODAY_CUTOFF_AND_TTD_FIX ===
def _parse_item_date_safe(item: dict, fallback_year: int = 2026):
    import datetime as _dt
    if not isinstance(item, dict):
        return None
    for k in ("date", "tgl", "tanggal_date", "dt"):
        v = item.get(k)
        if isinstance(v, _dt.datetime):
            return v.date()
        if isinstance(v, _dt.date):
            return v
        if isinstance(v, str) and v.strip():
            s = v.strip()[:10]
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                try:
                    return _dt.datetime.strptime(s, fmt).date()
                except ValueError:
                    pass
    tgl_num = item.get("tanggal")
    bln_val = item.get("bulan")
    month_map = {
        "januari": 1, "februari": 2, "maret": 3, "april": 4, "mei": 5, "juni": 6,
        "juli": 7, "agustus": 8, "september": 9, "oktober": 10, "november": 11, "desember": 12,
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "agu": 8, "sep": 9, "okt": 10, "nov": 11, "des": 12,
    }
    try:
        d_int = int(tgl_num)
        m_int = None
        if isinstance(bln_val, int):
            m_int = bln_val
        elif isinstance(bln_val, str):
            m_int = month_map.get(bln_val.strip().lower())
        if m_int and 1 <= d_int <= 31:
            return _dt.date(int(fallback_year), int(m_int), int(d_int))
    except Exception:
        pass
    return None

def flatten_png_transparent_to_white(img_obj):
    from PIL import Image as _Image, ImageOps as _ImageOps
    if img_obj is None:
        return None

    im = img_obj
    has_alpha = (
        im.mode in ("RGBA", "LA")
        or ("transparency" in getattr(im, "info", {}))
        or (im.mode == "P" and "transparency" in getattr(im, "info", {}))
    )

    if has_alpha:
        rgba = im.convert("RGBA")
        white_bg = _Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        rgb = _Image.alpha_composite(white_bg, rgba).convert("RGB")
    else:
        rgb = im.convert("RGB")

    # Deteksi latar hitam akibat konversi PNG transparan lama
    w, h = rgb.size
    if w > 4 and h > 4:
        corners = [
            rgb.getpixel((1, 1)),
            rgb.getpixel((w - 2, 1)),
            rgb.getpixel((1, h - 2)),
            rgb.getpixel((w - 2, h - 2)),
        ]
        dark_corners = sum(1 for r, g, b in corners if (r + g + b) < 60)
        if dark_corners >= 3:
            gray = rgb.convert("L")
            _, hi = gray.getextrema()
            if hi > 45:
                rgb = _ImageOps.invert(rgb)

    # Auto-crop area goretan TTD agar proporsional & tidak ada margin kosong berlebih
    gray_c = rgb.convert("L")
    inv_c = _ImageOps.invert(gray_c)
    mask = inv_c.point(lambda p: 255 if p > 18 else 0)
    bbox = mask.getbbox()
    if bbox:
        pad = 5
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(w, bbox[2] + pad)
        y1 = min(h, bbox[3] + pad)
        if (x1 - x0) >= 6 and (y1 - y0) >= 6:
            rgb = rgb.crop((x0, y0, x1, y1))

    # Jaga latar tetap putih bersih & goretan tetap tegas tanpa menebal berlebihan
    g_im = _ImageOps.autocontrast(rgb.convert("L"), cutoff=1)
    g_clean = g_im.point(lambda val: 255 if val >= 232 else max(25, int(val * 0.78)))
    return g_clean.convert("RGB")

def center_ttd_in_cell(ws, img_path: str, col_idx: int, row_idx: int, max_w: int = 135, max_h: int = 46, span_cols: int = 1, span_rows: int = 1):
    import os as _os
    from PIL import Image as _Image
    from openpyxl.drawing.image import Image as _XLImage
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils import get_column_letter as _get_col_let

    if not img_path or not _os.path.exists(img_path):
        return False

    try:
        with _Image.open(img_path) as raw_im:
            clean_rgb = flatten_png_transparent_to_white(raw_im)
            w_px, h_px = clean_rgb.size
            if w_px <= 0 or h_px <= 0:
                return False
            scale = min(max_w / float(w_px), max_h / float(h_px))
            target_w = max(36, int(round(w_px * scale)))
            target_h = max(24, int(round(h_px * scale)))
            resized = clean_rgb.resize((target_w, target_h), _Image.Resampling.LANCZOS)
            clean_path = _os.path.splitext(img_path)[0] + "_clean_white.png"
            resized.save(clean_path, format="PNG")
    except Exception:
        clean_path = img_path
        target_w, target_h = max_w, max_h

    col_w_px = 0.0
    for c in range(col_idx, col_idx + max(1, span_cols)):
        c_let = _get_col_let(c)
        cw = ws.column_dimensions[c_let].width
        col_w_px += (float(cw) * 7.4 if cw else 74.0)

    row_h_px = 0.0
    for r in range(row_idx, row_idx + max(1, span_rows)):
        rh = ws.row_dimensions[r].height
        row_h_px += (float(rh) * 1.3333 if rh else 26.0)

    if target_w > col_w_px * 0.80 and col_w_px > 20:
        ratio = (col_w_px * 0.80) / float(target_w)
        target_w = max(28, int(round(target_w * ratio)))
        target_h = max(20, int(round(target_h * ratio)))

    offset_x_px = max(2.0, (col_w_px - target_w) / 2.0)
    offset_y_px = max(2.0, (row_h_px - target_h) / 2.0)
    emu_per_px = 9525

    xl_img = _XLImage(clean_path)
    xl_img.width = target_w
    xl_img.height = target_h

    from_marker = AnchorMarker(
        col=max(0, col_idx - 1),
        colOff=int(offset_x_px * emu_per_px),
        row=max(0, row_idx - 1),
        rowOff=int(offset_y_px * emu_per_px),
    )
    ext = XDRPositiveSize2D(cx=int(target_w * emu_per_px), cy=int(target_h * emu_per_px))
    xl_img.anchor = OneCellAnchor(_from=from_marker, ext=ext)
    ws.add_image(xl_img)
    return True
# === END_EQUISPARTA_TODAY_CUTOFF_AND_TTD_FIX ===





HOLIDAY_FILL = PatternFill(start_color="F4CCCC", end_color="F4CCCC", fill_type="solid")


def safe_filename(text):
    return re.sub(r"[^A-Za-z0-9_\-]", "_", str(text).strip())


def decode_base64_to_temp_png(b64_str, out_path):
    if not b64_str:
        return None
    if "," in b64_str:
        b64_str = b64_str.split(",", 1)[1]
    img_bytes = base64.b64decode(b64_str)
    img = PILImage.open(BytesIO(img_bytes)).convert("RGBA")
    img = flatten_png_transparent_to_white(img)
    img.save(out_path, format="PNG")
    return out_path


from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.utils.units import pixels_to_EMU

def add_centered_image(ws, img_path, max_w, max_h, col_idx, row_idx, span_cols=1, span_rows=1):
    xl_img = fit_image_to_box(img_path, max_w, max_h)
    box_w_px = 0
    for c in range(col_idx, col_idx + span_cols):
        col_let = openpyxl.utils.get_column_letter(c)
        w_char = ws.column_dimensions[col_let].width or 14
        box_w_px += w_char * 7.5
    box_h_px = 0
    for r in range(row_idx, row_idx + span_rows):
        h_pt = ws.row_dimensions[r].height or 20
        box_h_px += h_pt * 1.333

    off_x_px = max(0, (box_w_px - xl_img.width) / 2)
    off_y_px = max(0, (box_h_px - xl_img.height) / 2)

    marker = AnchorMarker(
        col=col_idx - 1,
        colOff=pixels_to_EMU(off_x_px),
        row=row_idx - 1,
        rowOff=pixels_to_EMU(off_y_px),
    )
    xl_img.anchor = OneCellAnchor(
        _from=marker,
        ext=openpyxl.drawing.xdr.XDRPositiveSize2D(
            pixels_to_EMU(xl_img.width),
            pixels_to_EMU(xl_img.height),
        ),
    )
    ws.add_image(xl_img)


def calc_row_height(ws, row_idx, min_h=18.0, max_h=60.0, line_h=14.5, pad=6.0):
    max_lines = 1
    for c in range(1, ws.max_column + 1):
        val = ws.cell(row_idx, c).value
        if val is None:
            continue
        s = str(val)
        if s.startswith("="):
            continue
        col_let = openpyxl.utils.get_column_letter(c)
        col_w = ws.column_dimensions[col_let].width or 12.0
        eff_w = max(col_w - 2.0, 6.0)
        lines = 0
        for para in s.splitlines() or [s]:
            lines += max(1, int((len(para) + eff_w - 1) // eff_w))
        if lines > max_lines:
            max_lines = lines
    needed = max_lines * line_h + pad
    return max(min_h, min(max_h, needed))


def fit_image_to_box(img_path, max_w, max_h):
    pil_img = PILImage.open(img_path)
    w, h = pil_img.size
    ratio = min(max_w / w, max_h / h)
    xl_img = XLImage(img_path)
    xl_img.width = int(w * ratio)
    xl_img.height = int(h * ratio)
    return xl_img


def copy_row_style(ws, src_row, dst_row, max_col=7):
    ws.row_dimensions[dst_row].height = ws.row_dimensions[src_row].height
    for col in range(1, max_col + 1):
        src_cell = ws.cell(src_row, col)
        dst_cell = ws.cell(dst_row, col)
        if src_cell.has_style:
            dst_cell.font = copy(src_cell.font)
            dst_cell.fill = copy(src_cell.fill)
            dst_cell.border = copy(src_cell.border)
            dst_cell.alignment = copy(src_cell.alignment)
            dst_cell.number_format = src_cell.number_format


def build_sim_excel(emp, spv, cutoff_dates, emp_records, holidays, is_approved, output_path):
    wb = openpyxl.load_workbook("templates/template_sim.xlsx")
    ws_tunj = wb["TUNJANGAN"]
    ws_lembur = wb["LEMBUR"]
    ws_sakit = wb["Lampiran Surat Izin Sakit"]

    # 1. Isi Biodata TUNJANGAN (B4:D4 s/d B7:D7 sudah di-merge ke B4..B7)
    ws_tunj["B4"] = f": {emp.get('nama', '')}"
    ws_tunj["B5"] = f": {emp.get('jabatan', '')}"
    ws_tunj["B6"] = f": {emp.get('simid', '')}"
    ws_tunj["B7"] = f": {spv.get('branch', '')}"

    # 2. Hitung tunjangan & lembur memakai aturan asli rules_engine.py
    rows_tunjangan, rows_lembur, _ = calculate_sim_allowance(
        emp, cutoff_dates, emp_records, holidays
    )

    # 3. Sesuaikan jumlah baris tabel TUNJANGAN (Template awal: 31 baris = row 11..41, Total = row 42)
    num_days = len(rows_tunjangan)
    base_rows = 31
    diff = num_days - base_rows

    if diff != 0:
        merges_to_restore = []
        for rng in list(ws_tunj.merged_cells.ranges):
            if rng.min_row >= 42:
                merges_to_restore.append((rng.min_row, rng.min_col, rng.max_row, rng.max_col))
                ws_tunj.unmerge_cells(str(rng))

        if diff < 0:
            ws_tunj.delete_rows(11 + num_days, abs(diff))
        elif diff > 0:
            ws_tunj.insert_rows(42, diff)
            for r in range(42, 42 + diff):
                copy_row_style(ws_tunj, 41, r, max_col=7)

        for min_r, min_c, max_r, max_c in merges_to_restore:
            ws_tunj.merge_cells(
                start_row=min_r + diff,
                start_column=min_c,
                end_row=max_r + diff,
                end_column=max_c,
            )

    last_data_row = 10 + num_days
    total_row = last_data_row + 1
    ttd_emp_row = total_row + 8    # Row 50 jika 31 hari
    ttd_spv_row = total_row + 8    # Row 50 jika 31 hari
    spv_name_row = total_row + 10  # Row 52 jika 31 hari

    # Update rumus SUM di baris Total (Kolom C s/d G)
    for col_idx, col_let in [(3, "C"), (4, "D"), (5, "E"), (6, "F"), (7, "G")]:
        ws_tunj.cell(total_row, col_idx).value = f"=SUM({col_let}11:{col_let}{last_data_row})"

    # 4. Isi Data Harian TUNJANGAN
    # Mapping rules_engine -> kolom template_sim.xlsx:
    # A=Tanggal, B=Bulan, C=Sewa Motor(col_d), D=Makan Lembur(col_e), E=Luar Kota(col_f), F=Honor Harian(col_g), G=Tunj Makan(col_h)
    sick_images = []
    import datetime as _dt
    _today_limit = _dt.date.today()
    import datetime as _dt
    _today_cap = _dt.date.today()
    _period_yr = cutoff_dates[-1].year if cutoff_dates else _today_cap.year

    for idx, item in enumerate(rows_tunjangan):
        row = 11 + idx
        if row > 11:
            copy_row_style(ws_tunj, 11, row, max_col=7)
        ws_tunj.cell(row, 1).value = item["tanggal"]
        ws_tunj.cell(row, 2).value = item["bulan"]

        _parsed_d = _parse_item_date_safe(item, fallback_year=_period_yr)
        _is_after_today = bool(_parsed_d and _parsed_d > _today_cap)

        if item["is_shaded"] and not _is_after_today:
            for c in range(1, 8):
                ws_tunj.cell(row, c).fill = HOLIDAY_FILL

        if _is_after_today:
            for c in range(3, 8):
                ws_tunj.cell(row, c).value = None
        else:
            ws_tunj.cell(row, 3).value = item["col_d"]
            ws_tunj.cell(row, 4).value = item["col_e"]
            ws_tunj.cell(row, 5).value = item["col_f"]
            ws_tunj.cell(row, 6).value = item["col_g"]
            ws_tunj.cell(row, 7).value = item["col_h"]

            if item.get("sick_letter_b64"):
                d_label = f"{item['tanggal']} {item['bulan']}"
                sick_images.append((d_label, item["sick_letter_b64"]))
    # Tempel TTD di sheet TUNJANGAN
    emp_ttd_path = decode_base64_to_temp_png(emp.get("signature_b64"), f"/tmp/ttd_emp_{emp['doc_id']}.png")
    if emp_ttd_path:
        if not _put_centered_ttd(ws_tunj, emp_ttd_path, col_idx=1, row_idx=ttd_emp_row, span_cols=3, span_rows=2, max_w=155, max_h=52):
            _put_centered_ttd(ws, emp_ttd_path, col_idx=1, row_idx=65, span_cols=2, span_rows=3, max_w=135, max_h=46)

    spv_ttd_path = None
    if is_approved:
        ws_tunj.cell(spv_name_row, 4).value = spv.get("nama", "Supervisor")
        spv_ttd_path = decode_base64_to_temp_png(spv.get("signature_b64"), "/tmp/ttd_spv_global.png")
        if spv_ttd_path:
            if not _put_centered_ttd(ws_tunj, spv_ttd_path, col_idx=4, row_idx=ttd_spv_row, span_cols=2, span_rows=2, max_w=155, max_h=52):
                _put_centered_ttd(ws, spv_ttd_path, col_idx=4, row_idx=65, span_cols=3, span_rows=3, max_w=145, max_h=46)

    # 5. Isi Sheet LEMBUR (SPL)
    end_d = cutoff_dates[-1]
    ws_lembur["B6"] = f": {BULAN_INDO[end_d.month]} {end_d.year}"
    ws_lembur["A34"] = f"=TUNJANGAN!A{spv_name_row}"
    ws_lembur["E34"] = f"=TUNJANGAN!D{spv_name_row}"

    for idx, l_item in enumerate(rows_lembur[:15]):
        r_lbr = 10 + idx
        ws_lembur.cell(r_lbr, 2).value = l_item["hari"]
        ws_lembur.cell(r_lbr, 3).value = l_item["date_str"]
        ws_lembur.cell(r_lbr, 4).value = l_item["start"]
        ws_lembur.cell(r_lbr, 5).value = l_item["end"]
        try:
            m1, m2 = [int(x) for x in str(l_item["start"]).replace(":", ".").split(".")[:2]]
            s1, s2 = [int(x) for x in str(l_item["end"]).replace(":", ".").split(".")[:2]]
            durasi = round(((s1 * 60 + s2) - (m1 * 60 + m2)) / 60.0, 1)
            if durasi > 0:
                ws_lembur.cell(r_lbr, 6).value = f"{durasi:g} Jam"
        except Exception:
            pass
        _format_lembur_row_clean(ws_lembur, r_lbr, l_item.get("reason", ""), spv_ttd_path, bool(is_approved))

    if emp_ttd_path:
        _put_centered_ttd(ws_lembur, emp_ttd_path, col_idx=1, row_idx=33, span_cols=2, span_rows=1, max_w=135, max_h=44)
    if is_approved and spv_ttd_path:
        _put_centered_ttd(ws_lembur, spv_ttd_path, col_idx=5, row_idx=33, span_cols=2, span_rows=1, max_w=135, max_h=44)

    # 6. Isi Sheet Lampiran Surat Izin Sakit
    if sick_images:
        if "A1:F59" in [str(r) for r in ws_sakit.merged_cells.ranges]:
            ws_sakit.unmerge_cells("A1:F59")
        curr_row = 3
        for d_label, b64_s in sick_images:
            ws_sakit.cell(curr_row, 1).value = f"Bukti Surat Sakit Tanggal: {d_label}"
            s_path = decode_base64_to_temp_png(b64_s, f"/tmp/sakit_{emp['doc_id']}_{safe_filename(d_label)}.png")
            if s_path:
                ws_sakit.add_image(fit_image_to_box(s_path, 450, 320), f"A{curr_row + 1}")
                curr_row += 19
    else:
        ws_sakit["A1"] = "LAMPIRAN SURAT SAKIT (Tidak ada pengajuan sakit periode ini)"

    _normalize_tunjangan_header_row10(ws_tunj)
    _yr_cap = cutoff_dates[-1].year if ('cutoff_dates' in locals() and cutoff_dates) else 2026
    _spv_nm = spv.get('nama', '') if ('spv' in locals() and isinstance(spv, dict)) else ''
    for _ws_all in wb.worksheets:
        _apply_today_cutoff_to_driver_sheet(_ws_all, fallback_year=_yr_cap, spv_name=_spv_nm)
    wb.save(output_path)


def build_sos_excel(emp, spv, cutoff_dates, emp_records, holidays, is_approved, output_path):
    wb = openpyxl.load_workbook("templates/template_sos.xlsx")
    ws = wb["Sheet1"]

    # Header Biodata Driver di C5..C8
    ws["C5"] = f": {spv.get('branch', '')}"
    ws["C6"] = f": {emp.get('nama', '')}"
    ws["C7"] = f": {emp.get('jabatan', '')}"
    periode_str = f"{cutoff_dates[0].strftime('%d %b %Y')} - {cutoff_dates[-1].strftime('%d %b %Y')}"
    ws["C8"] = f": {periode_str}"

    # Hitung mingguan memakai aturan asli rules_engine.py
    weeks_data = calculate_driver_sos_allowance(emp, cutoff_dates, emp_records, holidays)
    week_tgl_rows = [11, 21, 31, 41, 51]

    for w_i, week_days in enumerate(weeks_data[:5]):
        tgl_row = week_tgl_rows[w_i]
        tempat_row = tgl_row + 1
        pagi_row = tgl_row + 2
        siang_row = tgl_row + 3
        malam_row = tgl_row + 4

        for offset, day_info in enumerate(week_days):
            col = 3 + offset  # C=Minggu .. I=Sabtu
            d_obj = day_info["date_obj"]
            ws.cell(tgl_row, col).value = d_obj.strftime("%d-%b-%y")
            ws.cell(tempat_row, col).value = day_info["tempat"]
            ws.cell(pagi_row, col).value = day_info["pagi"]
            ws.cell(siang_row, col).value = day_info["siang"]
            ws.cell(malam_row, col).value = day_info["malam"]

    # Tempel TTD Driver (A65:B67) & SPV (D65:F67)
    emp_ttd_path = decode_base64_to_temp_png(emp.get("signature_b64"), f"/tmp/ttd_drv_{emp['doc_id']}.png")
    if emp_ttd_path:
        center_ttd_in_cell(ws, emp_ttd_path, col_idx=1, row_idx=65, max_w=120, max_h=44, span_cols=2, span_rows=3)
        ws["A68"] = f"({emp.get('nama', 'Driver')})"

    if is_approved:
        spv_ttd_path = decode_base64_to_temp_png(spv.get("signature_b64"), "/tmp/ttd_spv_global.png")
        if spv_ttd_path:
            center_ttd_in_cell(ws, spv_ttd_path, col_idx=4, row_idx=65, max_w=130, max_h=44, span_cols=3, span_rows=3)
        ws["D68"] = f"({spv.get('nama_spv', 'Supervisor')})"

    _yr_cap = cutoff_dates[-1].year if ('cutoff_dates' in locals() and cutoff_dates) else 2026
    _spv_nm = spv.get('nama', '') if ('spv' in locals() and isinstance(spv, dict)) else ''
    for _ws_d in wb.worksheets:
        _apply_today_cutoff_to_driver_sheet(_ws_d, fallback_year=_yr_cap, spv_name=_spv_nm)
    _yr_cap = cutoff_dates[-1].year if ('cutoff_dates' in locals() and cutoff_dates) else 2026
    _spv_nm = spv.get('nama', '') if ('spv' in locals() and isinstance(spv, dict)) else ''
    for _ws_all in wb.worksheets:
        _apply_today_cutoff_to_driver_sheet(_ws_all, fallback_year=_yr_cap, spv_name=_spv_nm)
    wb.save(output_path)


def convert_xlsx_to_pdf_libreoffice(xlsx_path, out_dir):
    import subprocess
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice_bin:
        return None
    try:
        subprocess.run(
            [soffice_bin, "--headless", "--convert-to", "pdf", "--outdir", out_dir, xlsx_path],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        pdf_name = os.path.splitext(os.path.basename(xlsx_path))[0] + ".pdf"
        pdf_path = os.path.join(out_dir, pdf_name)
        return pdf_path if os.path.exists(pdf_path) else None
    except Exception:
        return None


def generate_zip_bundle(employees, spv_profile, cutoff_dates, all_records, holidays, approvals_map):
    os.makedirs("/tmp", exist_ok=True)
    work_dir = f"/tmp/export_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    excel_dir = os.path.join(work_dir, "01_EXCEL_EDITABLE")
    pdf_dir = os.path.join(work_dir, "02_PDF_SIAP_PRINT")
    os.makedirs(excel_dir, exist_ok=True)
    os.makedirs(pdf_dir, exist_ok=True)

    for emp in employees:
        doc_id = emp["doc_id"]
        nama_clean = safe_filename(emp.get("nama", "Karyawan"))
        vendor = emp.get("vendor", "PT. SIM")
        emp_records = all_records.get(doc_id, {})
        is_approved = approvals_map.get(doc_id, False)

        if vendor == "PT. S.O.S":
            xlsx_name = f"UangMakan_SOS_{nama_clean}.xlsx"
            xlsx_path = os.path.join(excel_dir, xlsx_name)
            build_sos_excel(emp, spv_profile, cutoff_dates, emp_records, holidays, is_approved, xlsx_path)
        else:
            xlsx_name = f"Tunjangan_SPL_SIM_{nama_clean}.xlsx"
            xlsx_path = os.path.join(excel_dir, xlsx_name)
            build_sim_excel(emp, spv_profile, cutoff_dates, emp_records, holidays, is_approved, xlsx_path)

        convert_xlsx_to_pdf_libreoffice(xlsx_path, pdf_dir)

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(work_dir):
            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, work_dir)
                zf.write(full_path, rel_path)

    shutil.rmtree(work_dir, ignore_errors=True)
    zip_buffer.seek(0)
    return zip_buffer



# === EQUISPARTA_SINGLE_FILE_DOWNLOAD ===
def _fallback_safe_name(val: str) -> str:
    import re as _re
    s = _re.sub(r"[^A-Za-z0-9._-]+", "_", str(val or "item").strip())
    return s.strip("_") or "item"

def generate_single_employee_file(emp, spv_profile, cutoff_dates, all_records, holidays, approvals_map, fmt: str = "xlsx"):
    import io as _io
    import os as _os
    import tempfile as _tempfile
    import zipfile as _zipfile
    import shutil as _shutil
    import subprocess as _subprocess

    clean_fn = globals().get("safe_filename")
    if not callable(clean_fn):
        clean_fn = _fallback_safe_name

    eid = emp.get("doc_id") or emp.get("id") or "emp"
    emp_records = (all_records or {}).get(eid, {})
    is_approved = bool((approvals_map or {}).get(eid, {}).get("approved", False))
    safe_nama = clean_fn(emp.get("nama") or eid)

    with _tempfile.TemporaryDirectory() as tmpdir:
        zip_out = _os.path.join(tmpdir, "single_bundle.zip")
        buf = generate_zip_bundle([emp], spv_profile, cutoff_dates, {eid: emp_records}, holidays, {eid: {"approved": is_approved}})
        with open(zip_out, "wb") as fz:
            fz.write(buf.getvalue())

        extract_dir = _os.path.join(tmpdir, "extracted")
        _os.makedirs(extract_dir, exist_ok=True)
        with _zipfile.ZipFile(zip_out, "r") as zf:
            zf.extractall(extract_dir)

        xlsx_candidates = []
        pdf_candidates = []
        for root, _, files in _os.walk(extract_dir):
            for fn in files:
                fp = _os.path.join(root, fn)
                low = fn.lower()
                if low.endswith(".xlsx"):
                    xlsx_candidates.append((fn, fp))
                elif low.endswith(".pdf"):
                    pdf_candidates.append((fn, fp))

        if str(fmt).lower() == "pdf":
            if pdf_candidates:
                fn_p, fp_p = pdf_candidates[0]
                with open(fp_p, "rb") as fp_f:
                    return fp_f.read(), fn_p, "application/pdf"
            if xlsx_candidates:
                fn_x, fp_x = xlsx_candidates[0]
                soffice = _shutil.which("soffice") or _shutil.which("libreoffice")
                if soffice:
                    _subprocess.run(
                        [soffice, "--headless", "--convert-to", "pdf", "--outdir", extract_dir, fp_x],
                        check=False,
                        stdout=_subprocess.DEVNULL,
                        stderr=_subprocess.DEVNULL,
                    )
                    base_no_ext = _os.path.splitext(fn_x)[0] + ".pdf"
                    conv_pdf = _os.path.join(extract_dir, base_no_ext)
                    if _os.path.exists(conv_pdf):
                        with open(conv_pdf, "rb") as cp_f:
                            return cp_f.read(), base_no_ext, "application/pdf"

        if xlsx_candidates:
            fn_x, fp_x = xlsx_candidates[0]
            with open(fp_x, "rb") as fx_f:
                return fx_f.read(), fn_x, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        mem = _io.BytesIO(buf.getvalue())
        return mem.getvalue(), f"Form_{safe_nama}_{eid}.zip", "application/zip"
# === END_EQUISPARTA_SINGLE_FILE_DOWNLOAD ===

# === EQUISPARTA_DIRECT_TTD_AND_LEMBUR_OVERRIDE ===
def _clean_ttd_image_file(raw_path: str, max_w: int = 140, max_h: int = 48):
    import os as _os
    from PIL import Image as _Image, ImageOps as _ImageOps

    if not raw_path or not _os.path.exists(raw_path):
        return None, 0, 0

    try:
        with _Image.open(raw_path) as im:
            has_alpha = (
                im.mode in ("RGBA", "LA")
                or ("transparency" in getattr(im, "info", {}))
                or (im.mode == "P" and "transparency" in getattr(im, "info", {}))
            )
            if has_alpha:
                rgba = im.convert("RGBA")
                white_bg = _Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                rgb = _Image.alpha_composite(white_bg, rgba).convert("RGB")
            else:
                rgb = im.convert("RGB")

            w, h = rgb.size
            if w > 4 and h > 4:
                corners = [
                    rgb.getpixel((1, 1)),
                    rgb.getpixel((w - 2, 1)),
                    rgb.getpixel((1, h - 2)),
                    rgb.getpixel((w - 2, h - 2)),
                ]
                if sum(1 for r, g, b in corners if (r + g + b) < 60) >= 3:
                    gray = rgb.convert("L")
                    if gray.getextrema()[1] > 45:
                        rgb = _ImageOps.invert(rgb)

            gray_c = rgb.convert("L")
            mask = _ImageOps.invert(gray_c).point(lambda p: 255 if p > 18 else 0)
            bbox = mask.getbbox()
            if bbox:
                pad = 5
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(w, bbox[2] + pad)
                y1 = min(h, bbox[3] + pad)
                if (x1 - x0) >= 6 and (y1 - y0) >= 6:
                    rgb = rgb.crop((x0, y0, x1, y1))

            g_enh = _ImageOps.autocontrast(rgb.convert("L"), cutoff=1).point(
                lambda val: 255 if val >= 230 else max(20, int(val * 0.72))
            ).convert("RGB")

            cw, ch = g_enh.size
            scale = min(max_w / float(max(1, cw)), max_h / float(max(1, ch)))
            out_w = max(36, int(round(cw * scale)))
            out_h = max(24, int(round(ch * scale)))
            final_im = g_enh.resize((out_w, out_h), _Image.Resampling.LANCZOS)
            out_path = _os.path.splitext(raw_path)[0] + "_final_ttd.png"
            final_im.save(out_path, format="PNG")
            return out_path, out_w, out_h
    except Exception:
        return raw_path, max_w, max_h

def _put_centered_ttd(ws, raw_path: str, col_idx: int, row_idx: int, span_cols: int, span_rows: int, max_w: int = 160, max_h: int = 54):
    from openpyxl.drawing.image import Image as _XLImage
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils import get_column_letter as _get_col_let

    clean_p, tw, th = _clean_ttd_image_file(raw_path, max_w=max_w, max_h=max_h)
    if not clean_p or tw <= 0 or th <= 0:
        return False

    # Hitung lebar total kolom gabungan & tinggi total baris gabungan (dalam px)
    col_w_px = 0.0
    for c in range(col_idx, col_idx + max(1, span_cols)):
        cw = ws.column_dimensions[_get_col_let(c)].width
        col_w_px += (float(cw) * 8.2 if cw else 82.0)

    row_h_px = 0.0
    for r in range(row_idx, row_idx + max(1, span_rows)):
        rh = ws.row_dimensions[r].height
        row_h_px += (float(rh) * 1.3333 if rh else 28.0)

    # Batasi lebar gambar maksimal 72% lebar kotak agar benar-benar di tengah dan tidak mepet garis batas
    if tw > col_w_px * 0.72 and col_w_px > 20:
        ratio = (col_w_px * 0.72) / float(tw)
        tw = max(36, int(round(tw * ratio)))
        th = max(24, int(round(th * ratio)))

    off_x = max(8.0, (col_w_px - tw) / 2.0)
    off_y = max(4.0, (row_h_px - th) / 2.0)
    emu = 9525

    xl_img = _XLImage(clean_p)
    xl_img.width = tw
    xl_img.height = th
    xl_img.anchor = OneCellAnchor(
        _from=AnchorMarker(
            col=max(0, col_idx - 1),
            colOff=int(off_x * emu),
            row=max(0, row_idx - 1),
            rowOff=int(off_y * emu),
        ),
        ext=XDRPositiveSize2D(cx=int(tw * emu), cy=int(th * emu)),
    )
    ws.add_image(xl_img)
    return True

def _format_lembur_row_clean(ws_lem, r_lbr: int, reason_val: str, spv_path: str, approved: bool):
    import re as _re
    from openpyxl.styles import Alignment as _Alignment

    txt = _re.sub(r"\s+", " ", str(reason_val or "")).strip()
    words = txt.split(" ")
    if len(words) > 10:
        txt = " ".join(words[:10]).strip()
    if len(txt) > 70:
        txt = txt[:70].rstrip()
        if " " in txt:
            cut = txt.rsplit(" ", 1)[0].strip()
            if len(cut) >= 40:
                txt = cut

    ws_lem.cell(r_lbr, 7).value = txt
    cur_gw = ws_lem.column_dimensions["G"].width or 0.0
    if cur_gw < 46.0:
        ws_lem.column_dimensions["G"].width = 46.0

    # Beri ruang baris yang aman agar teks 1-2 baris tidak kepotong di atas/bawah
    ws_lem.row_dimensions[r_lbr].height = 19.5
    cell_g = ws_lem.cell(r_lbr, 7)
    cell_g.alignment = _Alignment(
        horizontal=cell_g.alignment.horizontal if (cell_g.alignment and cell_g.alignment.horizontal) else "center",
        vertical="center",
        wrap_text=False,
    )

    if approved and spv_path:
        _put_centered_ttd(ws_lem, spv_path, col_idx=8, row_idx=r_lbr, span_cols=1, span_rows=1, max_w=68, max_h=20)
# === END_EQUISPARTA_DIRECT_TTD_AND_LEMBUR_OVERRIDE ===
