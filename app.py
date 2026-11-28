import re
import streamlit as st
import base64
import json
import time
import io
from datetime import date
from PIL import Image

from database import (
    get_supervisor_profile, save_supervisor_profile,
    get_employees, save_employee, deactivate_employee, delete_employee_permanent,
    get_holidays, save_holidays,
    get_attendance_period, save_attendance_record,
    get_approvals, set_approval
)
from rules_engine import (
    BULAN_INDO, HARI_INDO,
    generate_cutoff_dates
)
from generator import generate_zip_bundle

st.set_page_config(page_title="Absensi & Tunjangan Sales", page_icon="📋", layout="centered")

def img_file_to_b64(uploaded_file, max_dim=900):
    if not uploaded_file:
        return None
    uploaded_file.seek(0)
    raw_img = Image.open(uploaded_file)
    if raw_img.mode in ("RGBA", "LA") or (raw_img.mode == "P" and "transparency" in raw_img.info):
        rgba = raw_img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba).convert("RGB")
    else:
        img = raw_img.convert("RGB")
    img.thumbnail((max_dim, max_dim))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("utf-8")

def safe_db_call(fn, *args, retries=2, delay=0.6, **kwargs):
    last_err = None
    for attempt in range(retries + 1):
        try:
            return True, fn(*args, **kwargs), None
        except Exception as exc:
            last_err = str(exc)
            if attempt < retries:
                time.sleep(delay * (attempt + 1))
    return False, None, last_err

if "pending_sync_queue" not in st.session_state:
    st.session_state.pending_sync_queue = []

def queue_sync_op(op_type, payload):
    st.session_state.pending_sync_queue.append({
        "op_type": op_type,
        "payload": payload,
        "queued_at": date.today().isoformat(),
    })

def apply_sync_op(op):
    op_type = op.get("op_type")
    p = op.get("payload", {})
    if op_type == "attendance":
        save_attendance_record(p["spv_uid"], p["period_key"], p["emp_id"], p["date_str"], p["data"])
    elif op_type == "holidays":
        save_holidays(p["spv_uid"], p["period_key"], p["dates"])
    elif op_type == "employee":
        save_employee(p["doc_id"], p["data"])
    else:
        raise ValueError(f"Tipe operasi tidak dikenal: {op_type}")

def flush_sync_queue():
    q = st.session_state.pending_sync_queue
    if not q:
        return 0, 0
    ok_cnt = 0
    remaining = []
    for item in q:
        ok, _, _ = safe_db_call(apply_sync_op, item, retries=1, delay=0.4)
        if ok:
            ok_cnt += 1
        else:
            remaining.append(item)
    st.session_state.pending_sync_queue = remaining
    return ok_cnt, len(remaining)

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

ACCOUNTS = {
    "SPV-PLG-01": {
        "password": "Equisparta2026",
        "role": "Supervisor",
        "spv_uid": "SPV-PLG-01_Equisparta2026",
        "spv_code": "SPV-PLG-01",
        "label": "Supervisor Utama (SPV-PLG-01)",
    },
    "SC-PLG-01": {
        "password": "ScEquisparta2026",
        "role": "Sales Coordinator",
        "spv_uid": "SPV-PLG-01_Equisparta2026",
        "spv_code": "SPV-PLG-01",
        "label": "Sales Coordinator Tim (SC-PLG-01)",
    },
}

if not st.session_state.logged_in:
    st.title("Monitoring Absensi & Tunjangan")
    st.caption("Masuk menggunakan akun Supervisor atau Sales Coordinator")

    with st.expander("Info Akun Tim (Klik untuk lihat)", expanded=True):
        st.markdown("- **Supervisor:** User `SPV-PLG-01` | Pass `(diatur di Secrets)`")
        st.markdown("- **Sales Coordinator:** User `SC-PLG-01` | Pass `Sc(diatur di Secrets)`")

    user_id = st.text_input("Username / Kode Akun", value="SC-PLG-01").strip().upper()
    password = st.text_input("Password", type="password", placeholder="Masukkan password akun")

    if st.button("Masuk Aplikasi", type="primary", use_container_width=True):
        acc = ACCOUNTS.get(user_id)
        if not acc or password != acc["password"]:
            st.error("Username atau password salah.")
        else:
            st.session_state.logged_in = True
            st.session_state.role = acc["role"]
            st.session_state.spv_uid = acc["spv_uid"]
            st.session_state.spv_code = f"{user_id} ({acc['spv_code']})"
            st.rerun()
    st.stop()

spv_uid = st.session_state.spv_uid
role = st.session_state.role

col_top1, col_top2 = st.columns([3, 1])
with col_top1:
    st.markdown(f"### 📋 Absensi & Form Tunjangan ({role})")
    st.caption(f"Workspace: `{st.session_state.spv_code}`")
with col_top2:
    if st.button("Keluar"):
        st.session_state.logged_in = False
        st.rerun()

today = date.today()
default_month = today.month + 1 if today.day >= 16 else today.month
default_year = today.year + (1 if default_month > 12 else 0)
if default_month > 12:
    default_month = 1

c_per1, c_per2 = st.columns(2)
with c_per1:
    sel_month = st.selectbox(
        "Bulan Cut-Off (Akhir Tgl 15)",
        options=list(BULAN_INDO.keys()),
        index=default_month - 1,
        format_func=lambda m: BULAN_INDO[m]
    )
with c_per2:
    sel_year = st.number_input("Tahun", min_value=2025, max_value=2035, value=default_year)

period_key = f"{sel_year}-{sel_month:02d}"
cutoff_dates = generate_cutoff_dates(sel_year, sel_month)
st.info(f"📅 **Periode Cut-Off:** {cutoff_dates[0].strftime('%d %b %Y')} s/d {cutoff_dates[-1].strftime('%d %b %Y')} ({len(cutoff_dates)} hari)")

if st.session_state.pending_sync_queue:
    st.warning(f"**Antrean Sinkronisasi Sinyal Buruk:** {len(st.session_state.pending_sync_queue)} data menunggu terkirim ke database.")
    c_sy1, c_sy2 = st.columns(2)
    with c_sy1:
        if st.button("Sinkronkan Sekarang", type="primary", use_container_width=True):
            done_n, rem_n = flush_sync_queue()
            if done_n:
                st.success(f"{done_n} data berhasil tersinkronisasi.")
            if rem_n:
                st.error(f"Masih ada {rem_n} data gagal kirim karena koneksi belum stabil.")
            st.rerun()
    with c_sy2:
        pkg_json = json.dumps({
            "spv_uid": spv_uid,
            "period_key": period_key,
            "queue": st.session_state.pending_sync_queue,
        }, ensure_ascii=False)
        st.download_button(
            "Unduh Paket Antrean (.json)",
            data=pkg_json.encode("utf-8"),
            file_name=f"sync_antrean_{spv_uid}_{period_key}.json",
            mime="application/json",
            use_container_width=True,
        )

if role == "Supervisor":
    with st.expander("Impor Paket Antrean Sinyal Buruk (dari SC)", expanded=False):
        up_pkg = st.file_uploader("Upload file sync_antrean_*.json", type=["json"], key="up_sync_pkg")
        if up_pkg is not None and st.button("Terapkan Paket ke Database", use_container_width=True):
            try:
                parsed = json.loads(up_pkg.getvalue().decode("utf-8"))
                ops = parsed.get("queue", [])
                applied = 0
                for op in ops:
                    op_fixed = dict(op)
                    p_fixed = dict(op_fixed.get("payload", {}))
                    p_fixed["spv_uid"] = spv_uid
                    p_fixed["period_key"] = period_key
                    op_fixed["payload"] = p_fixed
                    ok_i, _, _ = safe_db_call(apply_sync_op, op_fixed)
                    if ok_i:
                        applied += 1
                st.success(f"Berhasil menerapkan {applied} dari {len(ops)} item antrean ke workspace `{spv_uid}`.")
                st.rerun()
            except Exception as e:
                st.error(f"Gagal membaca paket JSON: {e}")

spv_profile = get_supervisor_profile(spv_uid) or {"nama": "Ekky Syahruddin", "jabatan": "Area Sales Supervisor", "branch": "GAWIH JAYA PALEMBANG"}
employees = get_employees(spv_uid, include_inactive=False)
holidays = get_holidays(spv_uid, period_key)
all_records = get_attendance_period(spv_uid, period_key)
approvals_map = get_approvals(spv_uid, period_key)

missing_sakit_alerts = []
for emp in employees:
    emp_recs = all_records.get(emp["doc_id"], {})
    for d in cutoff_dates:
        rec = emp_recs.get(d.isoformat(), {})
        if rec.get("status") == "Sakit" and not rec.get("sick_letter_b64"):
            missing_sakit_alerts.append(f"**{emp['nama']}** ({d.day} {BULAN_INDO[d.month]})")

if missing_sakit_alerts:
    st.warning("⚠️ **Audit Surat Sakit Belum Dilampirkan:** " + ", ".join(missing_sakit_alerts))

# === EQUISPARTA_SPV_PREVIEW_BLOCK ===
TEAM_ORDER_REF = [
    ("72201036", "Sholi Suma Pertama"),
    ("72201029", "Riski Akbar"),
    ("72201026", "Yoga Prayudiya"),
    ("72201041", "Rahmad Taufik"),
    ("72201037", "Septian Harkitnas"),
    ("72201030", "Peni Purnawan"),
    ("72201040", "Ahmad Fajri"),
    ("72201038", "Sheri Pratama"),
    ("72201039", "Devan Yorlandha"),
]

_REF_ORDER_BY_NAME = {nm.strip().lower(): idx for idx, (_, nm) in enumerate(TEAM_ORDER_REF)}
_REF_ORDER_BY_NIK = {nik.strip(): idx for idx, (nik, _) in enumerate(TEAM_ORDER_REF)}

def _extract_peg_or_sos(text_val: str) -> str:
    import re
    s = str(text_val or "").strip()
    if not s:
        return ""
    m = re.search(r"((?:PEG|SOS)[A-Za-z0-9_-]+)", s, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""

def _resolve_clean_nik(raw_dict: dict, nama_val: str = "", fallback_id: str = "") -> str:
    d = raw_dict if isinstance(raw_dict, dict) else {}
    fb = str(fallback_id or d.get("doc_id") or d.get("id") or "").strip()

    # 1. Cari nomor pegawai yang mengandung PEG atau SOS pada field maupun doc_id/id
    candidate_keys = (
        "no_pegawai", "nomor_pegawai", "nik_pegawai", "kode_pegawai",
        "no_induk", "nomor_induk", "nip", "NIP", "nik", "NIK",
        "nik_karyawan", "id_karyawan", "kode_karyawan", "kode", "id", "doc_id"
    )
    for k in candidate_keys:
        val = d.get(k)
        if val is not None:
            peg_sos = _extract_peg_or_sos(str(val))
            if peg_sos:
                return peg_sos

    peg_sos_fb = _extract_peg_or_sos(fb)
    if peg_sos_fb:
        return peg_sos_fb

    # 2. Jika tidak ada PEG/SOS, ambil field non-ID-sales yang bersih tanpa prefix workspace
    for k in (
        "no_pegawai", "nomor_pegawai", "nik_pegawai", "kode_pegawai",
        "no_induk", "nomor_induk", "nip", "NIP", "nik_karyawan", "kode_karyawan"
    ):
        val = d.get(k)
        if val is not None:
            s = str(val).strip()
            if s and "_Equisparta" not in s and not s.startswith("SPV-"):
                return s

    # 3. Fallback ke nik/id jika bukan nomor ID sales 8 digit
    for k in ("nik", "NIK", "id_karyawan"):
        val = d.get(k)
        if val is not None:
            s = str(val).strip()
            if s and "_Equisparta" not in s and not s.startswith("SPV-") and not re.fullmatch(r"\d{8}", s):
                return s

    if "_PEG" in fb:
        return fb.split("_PEG", 1)[-1].strip()
    if "_SOS" in fb:
        return "SOS" + fb.split("_SOS", 1)[-1].strip()
    return fb

def _spv_order_key(nik_val, nama_val):
    nik_s = str(nik_val or "").strip()
    nama_s = str(nama_val or "").strip().lower()
    if nama_s in _REF_ORDER_BY_NAME:
        return (0, _REF_ORDER_BY_NAME[nama_s], nama_s)
    if nik_s in _REF_ORDER_BY_NIK:
        return (0, _REF_ORDER_BY_NIK[nik_s], nama_s)
    return (1, 999, nama_s)

def _iter_record_entries(records_obj):
    entries = []
    if not isinstance(records_obj, dict):
        return entries
    for k1, v1 in records_obj.items():
        if not isinstance(v1, dict):
            continue
        sample_vals = list(v1.values())
        if sample_vals and isinstance(sample_vals[0], dict):
            inner_vals = list(sample_vals[0].values())
            if inner_vals and isinstance(inner_vals[0], dict):
                for eid, dmap in v1.items():
                    if isinstance(dmap, dict):
                        for dstr, pay in dmap.items():
                            if isinstance(pay, dict):
                                entries.append((str(eid), str(dstr), pay))
            else:
                for dstr, pay in v1.items():
                    if isinstance(pay, dict):
                        entries.append((str(k1), str(dstr), pay))
    return entries

def _classify_attendance_payload(pay: dict) -> str:
    if not isinstance(pay, dict):
        return "Hadir"
    raw_label = " ".join(
        str(pay.get(k) or "").strip().lower()
        for k in ("status", "status_absen", "kehadiran", "tipe", "jenis", "keterangan", "alasan")
    )
    if any(w in raw_label for w in ("sakit", "skt", "sick")):
        return "Sakit"
    if any(w in raw_label for w in ("izin", "ijin", "cuti", "off", "libur")):
        return "Izin / Cuti"
    if any(w in raw_label for w in ("alpha", "alpa", "absen", "mangkir", "tidak hadir")):
        return "Alpha / Absen"
    for jk in ("jam_lembur", "lembur_jam", "overtime_hours", "durasi_lembur"):
        if jk in pay and pay[jk] not in (None, "", 0, "0", False):
            return "Hadir + Lembur"
    if "lembur" in raw_label or "overtime" in raw_label:
        return "Hadir + Lembur"
    return "Hadir"

def _build_attendance_preview_df(employees_list, records_obj):
    import pandas as _pd

    emp_meta = {}
    for e in (employees_list or []):
        eid = str(e.get("doc_id") or e.get("id") or "").strip()
        nama = str(e.get("nama") or e.get("Nama") or e.get("name") or "").strip()
        nik = _resolve_clean_nik(e, nama_val=nama, fallback_id=eid)
        key = eid or nik or nama
        if not key:
            continue
        emp_meta[key] = {
            "eid": eid,
            "nik": nik,
            "nama": nama or key,
            "hadir": 0,
            "lembur": 0,
            "sakit": 0,
            "izin": 0,
            "alpha": 0,
            "last_tgl": "-",
            "last_status": "-",
        }

    for nik_ref, nama_ref in TEAM_ORDER_REF:
        found = False
        for m in emp_meta.values():
            if m["nama"].lower() == nama_ref.lower():
                if not m["nik"] or m["nik"] == nik_ref:
                    resolved = _resolve_clean_nik({}, nama_val=nama_ref, fallback_id=m.get("eid", ""))
                    if resolved:
                        m["nik"] = resolved
                if not m["nama"]:
                    m["nama"] = nama_ref
                found = True
                break
        if not found:
            emp_meta[nama_ref] = {
                "eid": nama_ref,
                "nik": "",
                "nama": nama_ref,
                "hadir": 0,
                "lembur": 0,
                "sakit": 0,
                "izin": 0,
                "alpha": 0,
                "last_tgl": "-",
                "last_status": "-",
            }

    entries = _iter_record_entries(records_obj)
    for eid, dstr, pay in entries:
        target_key = None
        for k, m in emp_meta.items():
            if eid in (k, m.get("eid"), m.get("nik")):
                target_key = k
                break
        if target_key is None:
            nama_p = str(pay.get("nama") or pay.get("Nama") or eid).strip()
            nik_p = _resolve_clean_nik(pay, nama_val=nama_p, fallback_id=eid)
            target_key = eid or nik_p
            emp_meta[target_key] = {
                "eid": eid,
                "nik": nik_p,
                "nama": nama_p,
                "hadir": 0,
                "lembur": 0,
                "sakit": 0,
                "izin": 0,
                "alpha": 0,
                "last_tgl": "-",
                "last_status": "-",
            }

        cat = _classify_attendance_payload(pay)
        m = emp_meta[target_key]
        if cat == "Hadir":
            m["hadir"] += 1
        elif cat == "Hadir + Lembur":
            m["hadir"] += 1
            m["lembur"] += 1
        elif cat == "Sakit":
            m["sakit"] += 1
        elif cat == "Izin / Cuti":
            m["izin"] += 1
        elif cat == "Alpha / Absen":
            m["alpha"] += 1

        if dstr >= m["last_tgl"] or m["last_tgl"] == "-":
            m["last_tgl"] = dstr
            m["last_status"] = cat

    rows = []
    for m in emp_meta.values():
        total_hari = m["hadir"] + m["sakit"] + m["izin"] + m["alpha"]
        rows.append({
            "NIK": m["nik"],
            "Nama": m["nama"],
            "Hadir": m["hadir"],
            "Hari Lembur": m["lembur"],
            "Sakit": m["sakit"],
            "Izin/Cuti": m["izin"],
            "Alpha": m["alpha"],
            "Total Hari": total_hari,
            "Update Terakhir": f"{m['last_tgl']} ({m['last_status']})" if m["last_tgl"] != "-" else "-",
        })

    rows.sort(key=lambda r: _spv_order_key(r["NIK"], r["Nama"]))
    return _pd.DataFrame(rows)

def _extract_overtime_from_records(employees_list, records_obj):
    import pandas as _pd
    emp_lookup = {}
    for e in (employees_list or []):
        eid = str(e.get("doc_id") or e.get("id") or "").strip()
        nama = str(e.get("nama") or e.get("Nama") or e.get("name") or "").strip()
        nik = _resolve_clean_nik(e, nama_val=nama, fallback_id=eid)
        if eid:
            emp_lookup[eid] = (nik, nama)
        if nik:
            emp_lookup.setdefault(nik, (nik, nama))

    entries = _iter_record_entries(records_obj)
    overtime_rows = []
    for eid, dstr, pay in entries:
        low_blob = " ".join(str(x).lower() for x in pay.values() if not isinstance(x, (dict, list)))
        jam_val = None
        for jk in ("jam_lembur", "lembur_jam", "overtime_hours", "durasi_lembur", "jam"):
            if jk in pay and pay[jk] not in (None, "", 0, "0"):
                jam_val = pay[jk]
                break
        is_lembur = (
            jam_val is not None
            or "lembur" in low_blob
            or "overtime" in low_blob
            or str(pay.get("tipe") or pay.get("jenis") or pay.get("status_absen") or "").lower() in ("lembur", "overtime", "lbr")
        )
        if not is_lembur:
            continue

        nama_raw = str(pay.get("nama") or pay.get("Nama") or eid).strip()
        nik, nama = emp_lookup.get(eid, (_resolve_clean_nik(pay, nama_val=nama_raw, fallback_id=eid), nama_raw))
        if not nama:
            nama = eid
        nominal_val = pay.get("nominal_lembur") or pay.get("tunjangan_lembur") or pay.get("nominal") or pay.get("amount") or "-"
        ket_val = pay.get("keterangan") or pay.get("catatan") or pay.get("alasan") or "-"
        overtime_rows.append({
            "NIK": nik,
            "Nama": nama,
            "Tanggal": dstr,
            "Jam Lembur": jam_val if jam_val is not None else 1,
            "Nominal": nominal_val,
            "Keterangan": ket_val,
        })

    if not overtime_rows:
        for nik, nama in TEAM_ORDER_REF:
            overtime_rows.append({
                "NIK": nik,
                "Nama": nama,
                "Tanggal": "-",
                "Jam Lembur": 0,
                "Nominal": "-",
                "Keterangan": "Tidak ada lembur tercatat",
            })

    overtime_rows.sort(key=lambda r: _spv_order_key(r["NIK"], r["Nama"]))
    return _pd.DataFrame(overtime_rows)

def render_spv_approval_preview(employees_list, records_obj, approvals_dict):
    import pandas as _pd
    st.markdown("#### Preview Data Tim, Kehadiran & Lembur Sebelum Approve")
    st.caption("Cek rekap kehadiran, detail lembur, dan status approval tim di bawah ini sebelum menyetujui semua pengajuan.")

    tab_prev_hadir, tab_prev_lembur, tab_prev_tim = st.tabs([
        "Preview Kehadiran",
        "Preview Lembur",
        "Preview Tim & Status",
    ])

    with tab_prev_hadir:
        df_hadir = _build_attendance_preview_df(employees_list, records_obj)
        c1, c2, c3 = st.columns(3)
        c1.metric("Anggota Tim", len(df_hadir))
        c2.metric("Total Hadir", int(_pd.to_numeric(df_hadir["Hadir"], errors="coerce").fillna(0).sum()))
        c3.metric("Sakit / Izin / Alpha", int(
            _pd.to_numeric(df_hadir["Sakit"], errors="coerce").fillna(0).sum()
            + _pd.to_numeric(df_hadir["Izin/Cuti"], errors="coerce").fillna(0).sum()
            + _pd.to_numeric(df_hadir["Alpha"], errors="coerce").fillna(0).sum()
        ))
        st.dataframe(df_hadir, use_container_width=True, hide_index=True)

    with tab_prev_lembur:
        df_lembur = _extract_overtime_from_records(employees_list, records_obj)
        c1, c2 = st.columns(2)
        c1.metric("Baris Preview Lembur", len(df_lembur))
        try:
            tot_jam = _pd.to_numeric(df_lembur["Jam Lembur"], errors="coerce").fillna(0).sum()
            c2.metric("Total Jam Lembur", f"{tot_jam:g} jam")
        except Exception:
            c2.metric("Total Jam Lembur", "-")
        st.dataframe(df_lembur, use_container_width=True, hide_index=True)

    with tab_prev_tim:
        tim_rows = []
        if employees_list:
            for e in employees_list:
                eid = str(e.get("doc_id") or e.get("id") or "").strip()
                nama = str(e.get("nama") or e.get("Nama") or e.get("name") or "").strip()
                nik = _resolve_clean_nik(e, nama_val=nama, fallback_id=eid)
                is_app = bool((approvals_dict or {}).get(eid, {}).get("approved", False))
                tim_rows.append({
                    "NIK": nik,
                    "Nama": nama,
                    "Status Approval": "APPROVED" if is_app else "PENDING",
                })
        else:
            for nik, nama in TEAM_ORDER_REF:
                tim_rows.append({
                    "NIK": nik,
                    "Nama": nama,
                    "Status Approval": "-",
                })

        tim_rows.sort(key=lambda r: _spv_order_key(r["NIK"], r["Nama"]))
        df_tim = _pd.DataFrame(tim_rows)
        st.dataframe(df_tim, use_container_width=True, hide_index=True)
# === END_EQUISPARTA_SPV_PREVIEW_BLOCK ===





if role == "Sales Coordinator":
    tab_absen, tab_lembur, tab_sakit, tab_kalender = st.tabs([
        "✅ Absensi Harian", "🌙 Input Lembur", "🏥 Surat Sakit", "📅 Kalender Libur"
    ])

    with tab_absen:
        if not employees:
            st.warning("Belum ada data karyawan. Minta Supervisor mengisi Master Data terlebih dahulu.")
        else:
            tgl_pilih = st.date_input(
                "Pilih Tanggal Absensi",
                value=min(max(today, cutoff_dates[0]), cutoff_dates[-1]),
                min_value=cutoff_dates[0],
                max_value=cutoff_dates[-1]
            )
            tgl_str = tgl_pilih.isoformat()
            hari_nama = HARI_INDO[tgl_pilih.weekday()]
            libur_ket = holidays.get(tgl_str)

            st.markdown(f"**Hari: {hari_nama}**" + (f" — 🔴 *Libur Kalender: {libur_ket}*" if libur_ket else ""))

            with st.form("form_absen_harian"):
                status_inputs = {}
                for emp in employees:
                    emp_id = emp["doc_id"]
                    is_locked = approvals_map.get(emp_id, {}).get("approved", False)
                    existing = all_records.get(emp_id, {}).get(tgl_str, {})
                    default_stat = existing.get(
                        "status",
                        "Libur" if (tgl_pilih.weekday() == 6 or libur_ket) else "Hadir"
                    )
                    opsi = ["Hadir", "Telat", "Sakit", "Izin", "Alpa", "Libur"]
                    idx_stat = opsi.index(default_stat) if default_stat in opsi else 0

                    col_n, col_s = st.columns([2, 2])
                    with col_n:
                        st.markdown(f"**{emp['nama']}**")
                        st.caption(f"{emp.get('jabatan')} • {emp.get('district', '-')}" + (" 🔒" if is_locked else ""))
                    with col_s:
                        status_inputs[emp_id] = st.selectbox(
                            f"Status {emp_id}",
                            opsi,
                            index=idx_stat,
                            disabled=is_locked,
                            label_visibility="collapsed"
                        )

                if st.form_submit_button("💾 Simpan Absensi Hari Ini", type="primary", use_container_width=True):
                    for emp_id, st_val in status_inputs.items():
                        if not approvals_map.get(emp_id, {}).get("approved", False):
                            payload = {"status": st_val}
                            if st_val in ("Sakit", "Izin", "Alpa"):
                                payload["lembur"] = None
                            ok_s, _, _ = safe_db_call(save_attendance_record, spv_uid, period_key, emp_id, tgl_str, payload)
                            if not ok_s:
                                queue_sync_op("attendance", {"spv_uid": spv_uid, "period_key": period_key, "emp_id": emp_id, "date_str": tgl_str, "data": payload})
                    st.success(f"Absensi tanggal {tgl_pilih.strftime('%d/%m/%Y')} tersimpan!")
                    st.rerun()

    with tab_lembur:
        st.caption("Catatan: WSS & Driver tidak memiliki kolom tunjangan lembur (uang makan sudah 3x/hari).")
        eligible_lembur = [
            e for e in employees
            if "wholesale" not in e.get("jabatan", "").lower()
            and "wss" not in e.get("jabatan", "").lower()
            and "driver" not in e.get("jabatan", "").lower()
        ]
        mode_lembur = st.radio("Mode Input Lembur:", ["Lembur Kolektif (Satu Tim)", "Lembur Pribadi (1 Orang)"], horizontal=True)
        tgl_lembur = st.date_input(
            "Tanggal Lembur",
            value=min(max(today, cutoff_dates[0]), cutoff_dates[-1]),
            min_value=cutoff_dates[0],
            max_value=cutoff_dates[-1],
            key="tgl_lembur"
        )
        c_jam1, c_jam2 = st.columns(2)
        with c_jam1:
            jam_mulai = st.text_input("Jam Mulai", value="18,30")
        with c_jam2:
            jam_selesai = st.text_input("Jam Selesai", value="22,00")
        alasan_lembur = st.text_input("Alasan / Kegiatan Lembur", placeholder="Contoh: meeting target / persiapan program")
        foto_lembur = st.file_uploader("Foto Bukti Lembur (Opsional)", type=["jpg", "jpeg", "png"])

        selected_emp_ids = []
        if mode_lembur == "Lembur Kolektif (Satu Tim)":
            st.markdown("**Centang Tim yang Ikut Lembur:**")
            for emp in eligible_lembur:
                if st.checkbox(f"{emp['nama']} ({emp['jabatan']})", value=True, key=f"chk_lbr_{emp['doc_id']}"):
                    selected_emp_ids.append(emp["doc_id"])
        else:
            if eligible_lembur:
                pilih_1 = st.selectbox("Pilih Karyawan", eligible_lembur, format_func=lambda e: f"{e['nama']} ({e['jabatan']})")
                selected_emp_ids = [pilih_1["doc_id"]]

        if st.button("🌙 Simpan Data Lembur", type="primary", use_container_width=True):
            if not alasan_lembur.strip():
                st.error("Isi alasan/kegiatan lembur terlebih dahulu.")
            elif not selected_emp_ids:
                st.error("Pilih minimal 1 karyawan.")
            else:
                foto_b64 = img_file_to_b64(foto_lembur)
                tgl_l_str = tgl_lembur.isoformat()
                for eid in selected_emp_ids:
                    if not approvals_map.get(eid, {}).get("approved", False):
                        lbr_payload = {
                            "lembur": {
                                "start": jam_mulai,
                                "end": jam_selesai,
                                "reason": alasan_lembur.strip(),
                                "photo_b64": foto_b64
                            }
                        }
                        ok_l, _, _ = safe_db_call(save_attendance_record, spv_uid, period_key, eid, tgl_l_str, lbr_payload)
                        if not ok_l:
                            queue_sync_op("attendance", {"spv_uid": spv_uid, "period_key": period_key, "emp_id": eid, "date_str": tgl_l_str, "data": lbr_payload})
                st.success(f"Data lembur berhasil disimpan untuk {len(selected_emp_ids)} orang!")
                st.rerun()

    with tab_sakit:
        if employees:
            emp_sakit = st.selectbox("Pilih Nama Karyawan", employees, format_func=lambda e: e["nama"], key="emp_sakit")
            tgl_sakit = st.date_input(
                "Tanggal Sakit",
                value=min(max(today, cutoff_dates[0]), cutoff_dates[-1]),
                min_value=cutoff_dates[0],
                max_value=cutoff_dates[-1],
                key="tgl_sakit"
            )
            foto_sakit = st.file_uploader("Upload Foto Surat Dokter / Izin Sakit", type=["jpg", "jpeg", "png"])
            if st.button("📎 Lampirkan Surat Sakit", type="primary", use_container_width=True):
                if not foto_sakit:
                    st.error("Pilih foto surat sakit terlebih dahulu.")
                else:
                    b64_sakit = img_file_to_b64(foto_sakit, max_dim=1100)
                    skt_payload = {
                        "status": "Sakit",
                        "sick_letter_b64": b64_sakit,
                        "lembur": None
                    }
                    ok_sk, _, _ = safe_db_call(save_attendance_record, spv_uid, period_key, emp_sakit["doc_id"], tgl_sakit.isoformat(), skt_payload)
                    if not ok_sk:
                        queue_sync_op("attendance", {"spv_uid": spv_uid, "period_key": period_key, "emp_id": emp_sakit["doc_id"], "date_str": tgl_sakit.isoformat(), "data": skt_payload})
                    st.success("Surat sakit berhasil dilampirkan!")
                    st.rerun()

    with tab_kalender:
        st.markdown("**Setting Hari Libur Non-Minggu (1x per Periode Cut-Off)**")
        non_sundays = [d for d in cutoff_dates if d.weekday() != 6]
        tgl_libur = st.selectbox("Pilih Tanggal Libur", non_sundays, format_func=lambda d: f"{HARI_INDO[d.weekday()]}, {d.strftime('%d %b %Y')}")
        ket_libur = st.text_input("Keterangan Libur", value="Cuti Bersama PT. Gawih Jaya")
        c_cal1, c_cal2 = st.columns(2)
        with c_cal1:
            if st.button("➕ Tambah Libur", use_container_width=True):
                holidays[tgl_libur.isoformat()] = ket_libur.strip() or "Libur Nasional"
                ok_h, _, _ = safe_db_call(save_holidays, spv_uid, period_key, holidays)
                if not ok_h:
                    queue_sync_op("holidays", {"spv_uid": spv_uid, "period_key": period_key, "dates": dict(holidays)})
                st.rerun()
        with c_cal2:
            if st.button("🗑️ Hapus Libur Tanggal Ini", use_container_width=True):
                holidays.pop(tgl_libur.isoformat(), None)
                ok_h, _, _ = safe_db_call(save_holidays, spv_uid, period_key, holidays)
                if not ok_h:
                    queue_sync_op("holidays", {"spv_uid": spv_uid, "period_key": period_key, "dates": dict(holidays)})
                st.rerun()

        if holidays:
            for h_iso, h_ket in sorted(holidays.items()):
                st.write(f"• `{h_iso}` : **{h_ket}**")



else:
    tab_approve, tab_master, tab_spv, tab_kalender_spv = st.tabs([
        "✅ Approval & Download", "👥 Master Tim & TTD", "👔 Profil SPV", "📅 Kalender Libur"
    ])

    with tab_approve:
        st.subheader("Review & Approval Form Tunjangan")

        render_spv_approval_preview(employees, all_records, approvals_map)
        with st.expander("⚡ APPROVE SEMUA TIM SEKALIGUS", expanded=False):
            st.warning(f"Konfirmasi: Anda akan menyetujui seluruh **{len(employees)} anggota tim** pada periode **{period_key}** dan membubuhkan tanda tangan digital **{spv_profile.get('nama')}**.")
            note_all = st.text_input("Catatan Konfirmasi Approval Massal (Opsional)", key="note_all")
            confirm_all = st.checkbox("Saya menyatakan seluruh data absensi & lembur tim sudah valid.", key="chk_all")
            if st.button("✅ Konfirmasi & Approve Semua", type="primary", disabled=not confirm_all):
                for emp in employees:
                    set_approval(spv_uid, period_key, emp["doc_id"], True, note_all)
                st.success("Seluruh tim berhasil di-Approve!")
                st.rerun()

        st.divider()

        for emp in employees:
            eid = emp["doc_id"]
            app_info = approvals_map.get(eid, {})
            is_app = app_info.get("approved", False)
            badge = "🟢 APPROVED" if is_app else "🟡 PENDING"

            with st.container(border=True):
                c1, c2 = st.columns([3, 2])
                with c1:
                    st.markdown(f"**{emp['nama']}** — {badge}")
                    st.caption(f"{emp.get('jabatan')} | {emp.get('vendor', 'PT. SIM')} | Zona: {emp.get('district', '-')}")
                    if is_app and app_info.get("note"):
                        st.caption(f"Catatan SPV: _{app_info.get('note')}_")
                with c2:
                    if not is_app:
                        with st.popover("✅ Approve"):
                            st.write(f"Setujui form **{emp['nama']}**")
                            note_1 = st.text_input("Catatan (opsional)", key=f"note_{eid}")
                            if st.button("Konfirmasi Approve", key=f"btn_app_{eid}", type="primary"):
                                set_approval(spv_uid, period_key, eid, True, note_1)
                                st.rerun()
                    else:
                        if st.button("↩️ Batalkan Approve", key=f"btn_unapp_{eid}"):
                            set_approval(spv_uid, period_key, eid, False)
                            st.rerun()

        st.divider()
        st.subheader("📦 Download Laporan Terpadu (Excel + PDF)")
        if st.button("🚀 Generate & Siapkan File ZIP (Excel + PDF)", type="primary", use_container_width=True):
            if not employees:
                st.error("Belum ada data karyawan.")
            else:
                with st.spinner("Menyusun form PT. SIM & PT. S.O.S, menempelkan TTD, dan mengonversi PDF..."):
                    zip_buf = generate_zip_bundle(
                        employees, spv_profile, cutoff_dates, all_records, holidays, approvals_map
                    )
                    st.session_state["ready_zip"] = zip_buf.getvalue()
                    st.success("Paket ZIP siap diunduh!")

        if "ready_zip" in st.session_state:
            st.download_button(
                label=f"⬇️ Download Paket_Tunjangan_SPL_{period_key}.zip",
                data=st.session_state["ready_zip"],
                file_name=f"Paket_Tunjangan_SPL_{period_key}.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True
            )

    with tab_master:
        mode_master = st.radio(
            "Mode Pengelolaan",
            ["Tambah Karyawan Baru", "Edit Karyawan Tersimpan"],
            horizontal=True,
            key="mode_master_karyawan",
        )

        jabatan_opts = ["Task Force", "Wholesale Salesman", "Sales Coordinator", "Driver"]
        vendor_opts = ["PT. SIM", "PT. S.O.S"]

        if mode_master == "Tambah Karyawan Baru":
            st.subheader("Tambah Data Karyawan & Tanda Tangan")
            with st.form("form_tambah_karyawan"):
                id_sales = st.text_input("ID Salesman / Karyawan", placeholder="Contoh: SLS-001")
                simid = st.text_input("Nomor Pegawai / SIMID", placeholder="Contoh: PEG26051000")
                nama_emp = st.text_input("Nama Lengkap Sesuai Form")
                jabatan_emp = st.selectbox("Jabatan", jabatan_opts)
                vendor_emp = st.selectbox("Vendor / PT Outsourcing", vendor_opts)
                district_emp = st.text_input("Sales District / Zona Kerja", placeholder="Contoh: TF Plaju / SP. Jambi")
                ttd_upload = st.file_uploader("Upload Gambar / Foto Tanda Tangan (PNG/JPG)", type=["png", "jpg", "jpeg"], key="ttd_emp_up")

                if st.form_submit_button("Simpan Profil Karyawan", type="primary", use_container_width=True):
                    if not nama_emp.strip():
                        st.error("Nama lengkap wajib diisi.")
                    else:
                        raw_key = (simid.strip() or id_sales.strip() or nama_emp.strip()).replace(" ", "_")
                        doc_id = f"{spv_uid}_{raw_key}"
                        sig_b64 = img_file_to_b64(ttd_upload, max_dim=400)
                        payload_emp = {
                            "spv_uid": spv_uid,
                            "id_salesman": id_sales.strip(),
                            "simid": simid.strip(),
                            "nama": nama_emp.strip(),
                            "jabatan": jabatan_emp,
                            "vendor": vendor_emp,
                            "district": district_emp.strip(),
                            "signature_b64": sig_b64,
                            "is_active": True,
                            "active": True,
                        }
                        save_employee(doc_id, payload_emp)
                        st.success(f"Data {nama_emp.strip()} tersimpan.")
                        st.rerun()
        else:
            st.subheader("Edit Data Karyawan Tersimpan")
            all_emps_edit = get_employees(spv_uid, include_inactive=True)
            if not all_emps_edit:
                st.info("Belum ada data karyawan yang bisa diedit.")
            else:
                target_emp = st.selectbox(
                    "Pilih Karyawan yang Ingin Diedit",
                    all_emps_edit,
                    format_func=lambda e: f"{e.get('nama', '-')} | SIMID: {e.get('simid') or '-'} | {e.get('jabatan', '-')}{' [Nonaktif]' if not e.get('is_active', e.get('active', True)) else ''}",
                    key="pilih_edit_karyawan",
                )

                jab_val = target_emp.get("jabatan", "Task Force")
                jab_idx = jabatan_opts.index(jab_val) if jab_val in jabatan_opts else 0
                ven_val = target_emp.get("vendor", "PT. SIM")
                ven_idx = vendor_opts.index(ven_val) if ven_val in vendor_opts else 0

                with st.form(f"form_edit_karyawan_{target_emp['doc_id']}"):
                    e_id_sales = st.text_input("ID Salesman / Karyawan", value=target_emp.get("id_salesman", ""))
                    e_simid = st.text_input("Nomor Pegawai / SIMID", value=target_emp.get("simid", ""))
                    e_nama = st.text_input("Nama Lengkap Sesuai Form", value=target_emp.get("nama", ""))
                    e_jabatan = st.selectbox("Jabatan", jabatan_opts, index=jab_idx)
                    e_vendor = st.selectbox("Vendor / PT Outsourcing", vendor_opts, index=ven_idx)
                    e_district = st.text_input("Sales District / Zona Kerja", value=target_emp.get("district", ""))
                    st.caption(f"Status TTD saat ini: {'Sudah ada (kosongkan upload jika tidak ingin ganti)' if target_emp.get('signature_b64') else 'Belum ada TTD'}")
                    e_ttd_upload = st.file_uploader("Ganti Gambar / Foto Tanda Tangan (Opsional)", type=["png", "jpg", "jpeg"], key=f"ttd_edit_{target_emp['doc_id']}")
                    e_active = st.checkbox("Status Karyawan Aktif", value=bool(target_emp.get('is_active', target_emp.get('active', True))))

                    if st.form_submit_button("Update Data Karyawan", type="primary", use_container_width=True):
                        if not e_nama.strip():
                            st.error("Nama lengkap wajib diisi.")
                        else:
                            new_sig = img_file_to_b64(e_ttd_upload, max_dim=400) or target_emp.get("signature_b64")
                            updated_payload = {
                                **target_emp,
                                "spv_uid": spv_uid,
                                "id_salesman": e_id_sales.strip(),
                                "simid": e_simid.strip(),
                                "nama": e_nama.strip(),
                                "jabatan": e_jabatan,
                                "vendor": e_vendor,
                                "district": e_district.strip(),
                                "signature_b64": new_sig,
                                "is_active": e_active,
                                "active": e_active,
                            }
                            updated_payload.pop("doc_id", None)
                            save_employee(target_emp["doc_id"], updated_payload)
                            st.success(f"Perubahan data {e_nama.strip()} berhasil disimpan.")
                            st.rerun()

        st.divider()
        st.subheader("Daftar Tim Aktif")
        for emp in employees:
            eid = emp["doc_id"]
            with st.container(border=True):
                st.markdown(f"**{emp['nama']}** (`{emp.get('simid', '-')}`)")
                st.caption(f"{emp['jabatan']} | {emp.get('vendor', 'PT. SIM')} Zona: {emp.get('district', '-')} TTD: {'Ada' if emp.get('signature_b64') else 'Belum'}")
                col_del1, col_del2 = st.columns(2)
                with col_del1:
                    if st.button("Nonaktifkan (Resign)", key=f"deact_{eid}"):
                        deactivate_employee(eid)
                        st.success(f"{emp['nama']} dinonaktifkan.")
                        st.rerun()
                with col_del2:
                    if st.button("Hapus Permanen", key=f"del_{eid}"):
                        delete_employee_permanent(eid)
                        st.warning(f"{emp['nama']} dihapus permanen.")
                        st.rerun()

    with tab_spv:
        st.subheader("Pengaturan Profil & Tanda Tangan Supervisor")
        spv_nama = st.text_input("Nama Lengkap Supervisor", value=spv_profile.get("nama", ""))
        spv_jabatan = st.text_input("Jabatan", value=spv_profile.get("jabatan", "Area Sales Supervisor"))
        spv_branch = st.text_input("Branch / Cabang (Tercetak di Form)", value=spv_profile.get("branch", "GAWIH JAYA PALEMBANG"))
        ttd_spv_up = st.file_uploader("Upload Gambar / Foto TTD Supervisor (PNG/JPG)", type=["png", "jpg", "jpeg"], key="ttd_spv_up")

        if st.button("Simpan Profil Supervisor", type="primary", use_container_width=True):
            sig_spv = img_file_to_b64(ttd_spv_up, max_dim=400)
            new_spv = {
                "nama": spv_nama.strip(),
                "jabatan": spv_jabatan.strip(),
                "branch": spv_branch.strip()
            }
            if sig_spv:
                new_spv["signature_b64"] = sig_spv
            save_supervisor_profile(spv_uid, new_spv)
            st.success("Profil & Tanda Tangan Supervisor berhasil disimpan!")
            st.rerun()

    with tab_kalender_spv:
        st.markdown("**Setting Hari Libur Non-Minggu (1x per Periode Cut-Off)**")
        non_sundays = [d for d in cutoff_dates if d.weekday() != 6]
        tgl_libur_s = st.selectbox("Pilih Tanggal Libur", non_sundays, format_func=lambda d: f"{HARI_INDO[d.weekday()]}, {d.strftime('%d %b %Y')}", key="tgl_lib_spv")
        ket_libur_s = st.text_input("Keterangan Libur", value="Cuti Bersama PT. Gawih Jaya", key="ket_lib_spv")
        c_cs1, c_cs2 = st.columns(2)
        with c_cs1:
            if st.button("➕ Tambah Libur", key="add_lib_spv", use_container_width=True):
                holidays[tgl_libur_s.isoformat()] = ket_libur_s.strip() or "Libur Nasional"
                ok_h, _, _ = safe_db_call(save_holidays, spv_uid, period_key, holidays)
                if not ok_h:
                    queue_sync_op("holidays", {"spv_uid": spv_uid, "period_key": period_key, "dates": dict(holidays)})
                st.rerun()
        with c_cs2:
            if st.button("🗑️ Hapus Libur", key="del_lib_spv", use_container_width=True):
                holidays.pop(tgl_libur_s.isoformat(), None)
                ok_h, _, _ = safe_db_call(save_holidays, spv_uid, period_key, holidays)
                if not ok_h:
                    queue_sync_op("holidays", {"spv_uid": spv_uid, "period_key": period_key, "dates": dict(holidays)})
                st.rerun()

        if holidays:
            for h_iso, h_ket in sorted(holidays.items()):
                st.write(f"• `{h_iso}` : **{h_ket}**")