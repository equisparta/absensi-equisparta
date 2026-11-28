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
    for idx, item in enumerate(rows_tunjangan):
        row = 11 + idx
        if row > 11:
            copy_row_style(ws_tunj, 11, row, max_col=7)
        ws_tunj.cell(row, 1).value = item["tanggal"]
        ws_tunj.cell(row, 2).value = item["bulan"]

        if item["is_shaded"]:
            for c in range(1, 8):
                ws_tunj.cell(row, c).fill = HOLIDAY_FILL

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
        ws_tunj.add_image(fit_image_to_box(emp_ttd_path, 140, 48), f"A{ttd_emp_row}")

    spv_ttd_path = None
    if is_approved:
        ws_tunj.cell(spv_name_row, 4).value = spv.get("nama", "Supervisor")
        spv_ttd_path = decode_base64_to_temp_png(spv.get("signature_b64"), "/tmp/ttd_spv_global.png")
        if spv_ttd_path:
            ws_tunj.add_image(fit_image_to_box(spv_ttd_path, 140, 48), f"D{ttd_spv_row}")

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
        ws_lembur.cell(r_lbr, 7).value = l_item["reason"]

        if is_approved and spv_ttd_path:
            add_centered_image(ws_lembur, spv_ttd_path, 55, 22, col_idx=8, row_idx=r_lbr, span_cols=1, span_rows=1)

    ws_lembur.row_dimensions[33].height = 42
    ws_lembur.row_dimensions[34].height = 20
    if emp_ttd_path:
        add_centered_image(ws_lembur, emp_ttd_path, 125, 42, col_idx=1, row_idx=33, span_cols=2, span_rows=1)
    if is_approved and spv_ttd_path:
        add_centered_image(ws_lembur, spv_ttd_path, 125, 42, col_idx=5, row_idx=33, span_cols=2, span_rows=1)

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
        ws.add_image(fit_image_to_box(emp_ttd_path, 130, 50), "A65")
        ws["A68"] = f"({emp.get('nama', 'Driver')})"

    if is_approved:
        spv_ttd_path = decode_base64_to_temp_png(spv.get("signature_b64"), "/tmp/ttd_spv_global.png")
        if spv_ttd_path:
            ws.add_image(fit_image_to_box(spv_ttd_path, 140, 50), "D65")
        ws["D68"] = f"({spv.get('nama_spv', 'Supervisor')})"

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