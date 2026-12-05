from pathlib import Path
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
from generator import generate_single_employee_file, generate_zip_bundle

# === EQUISPARTA_LOGIN_USERNAME_SELECTBOX ===
def _get_login_username_options():
    sc_user = "SC-PLG-01"
    spv_user = None

    # Coba deteksi credential/akun dari globals atau st.secrets jika tersedia
    for _name in ("ACCOUNTS", "USERS", "AUTH_USERS", "LOGIN_ACCOUNTS", "CREDENTIALS"):
        _obj = globals().get(_name)
        if isinstance(_obj, dict) and _obj:
            for _k, _v in _obj.items():
                _k_str = str(_k).strip()
                _role_str = str(_v.get("role", "") if isinstance(_v, dict) else "").lower()
                if "sc" in _k_str.lower() or "coordinator" in _role_str:
                    sc_user = _k_str
                elif spv_user is None and _k_str != sc_user:
                    spv_user = _k_str

    try:
        for _sec_key in ("auth", "accounts", "users", "credentials"):
            if _sec_key in st.secrets and isinstance(st.secrets[_sec_key], dict):
                for _k, _v in st.secrets[_sec_key].items():
                    _k_str = str(_k).strip()
                    _role_str = str(_v.get("role", "") if isinstance(_v, dict) else "").lower()
                    if "sc" in _k_str.lower() or "coordinator" in _role_str:
                        sc_user = _k_str
                    elif spv_user is None and _k_str != sc_user:
                        spv_user = _k_str
    except Exception:
        pass

    if not spv_user:
        spv_user = "SPV-PLG-01"

    opts = []
    if sc_user:
        opts.append(sc_user)
    if spv_user and spv_user not in opts:
        opts.append(spv_user)
    return opts[:2] if len(opts) >= 2 else ["SC-PLG-01", "SPV-PLG-01"]
# === END_EQUISPARTA_LOGIN_USERNAME_SELECTBOX ===


# === EQUISPARTA_WISMILAK_APP_THEME ===
def _apply_wismilak_ui_theme():
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

        html, body, [class*="css"] {
            font-family: 'Plus Jakarta Sans', 'Segoe UI', sans-serif;
        }

        .stApp {
            background: radial-gradient(circle at top right, #FBF8F2 0%, #F7F4EE 55%, #EFE9DD 100%);
            color: #14161A;
        }

        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #580C14 0%, #3E070D 100%);
            border-right: 3px solid #C5983E;
        }

        [data-testid="stSidebar"] * {
            color: #F7F4EE !important;
        }

        [data-testid="stSidebar"] .stRadio > div {
            gap: 6px;
        }

        [data-testid="stSidebar"] .stRadio label {
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(238, 214, 158, 0.25);
            border-radius: 10px;
            padding: 8px 12px;
            transition: all 0.2s ease;
        }

        [data-testid="stSidebar"] .stRadio label:hover {
            background: rgba(168, 22, 38, 0.75);
            border-color: #C5983E;
        }

        .eq-hero-banner {
            background: linear-gradient(120deg, #580C14 0%, #7C111D 62%, #A81626 100%);
            border: 1px solid #C5983E;
            border-bottom: 5px solid #C5983E;
            border-radius: 18px;
            padding: 22px 26px;
            margin-bottom: 18px;
            box-shadow: 0 10px 24px rgba(88, 12, 20, 0.14);
        }

        .eq-hero-title {
            color: #FFFFFF;
            font-size: 1.65rem;
            font-weight: 800;
            letter-spacing: 0.3px;
            margin: 0 0 6px 0;
        }

        .eq-hero-sub {
            color: #EED69E;
            font-size: 0.95rem;
            font-weight: 500;
            margin: 0;
        }

        .eq-kpi-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 14px;
            margin-bottom: 18px;
        }

        .eq-kpi-card {
            background: #FFFFFF;
            border: 1px solid #D6CEC0;
            border-top: 5px solid #A81626;
            border-radius: 14px;
            padding: 16px 18px;
            box-shadow: 0 6px 16px rgba(20, 22, 26, 0.05);
        }

        .eq-kpi-label {
            color: #555C68;
            font-size: 0.78rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            margin-bottom: 6px;
        }

        .eq-kpi-value {
            color: #580C14;
            font-size: 1.8rem;
            font-weight: 800;
            line-height: 1.1;
        }

        [data-testid="stDataFrame"], .stDataFrame {
            border: 1px solid #D6CEC0 !important;
            border-radius: 14px !important;
            overflow: hidden !important;
            box-shadow: 0 6px 18px rgba(20, 22, 26, 0.05) !important;
        }

        .stButton > button, .stDownloadButton > button {
            background: linear-gradient(135deg, #A81626 0%, #580C14 100%) !important;
            color: #FFFFFF !important;
            border: 1.5px solid #C5983E !important;
            border-radius: 10px !important;
            font-weight: 700 !important;
            padding: 0.55rem 1.1rem !important;
            box-shadow: 0 4px 12px rgba(88, 12, 20, 0.18) !important;
            transition: transform 0.15s ease, box-shadow 0.15s ease !important;
        }

        .stButton > button:hover, .stDownloadButton > button:hover {
            transform: translateY(-1px) !important;
            box-shadow: 0 7px 16px rgba(88, 12, 20, 0.25) !important;
            border-color: #EED69E !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# === EQUISPARTA_MOBILE_PREMIUM_UI ===
st.markdown("""
<style>
/* EQUISPARTA MOBILE PREMIUM */
@media screen and (max-width: 768px) {
    .stApp {
        background: linear-gradient(180deg, #FBF5EF 0%, #F7F1EA 100%);
    }

    [data-testid="stMainBlockContainer"] {
        padding: 1rem 0.8rem 2rem !important;
        max-width: 100% !important;
    }

    [data-testid="stHeader"] {
        background: rgba(251,245,239,.94);
    }

    .eq-hero-banner {
        border-radius: 15px !important;
        padding: 16px !important;
        margin-bottom: 14px !important;
    }

    .eq-hero-content {
        gap: 10px !important;
        align-items: center !important;
    }

    .eq-hero-logo {
        width: 64px !important;
        max-height: 52px !important;
    }

    .eq-hero-title {
        font-size: 17px !important;
        line-height: 1.25 !important;
    }

    .eq-hero-sub {
        font-size: 11px !important;
        line-height: 1.4 !important;
    }

    [data-testid="stHorizontalBlock"] {
        flex-wrap: wrap !important;
        gap: 10px !important;
    }

    [data-testid="stHorizontalBlock"] > [data-testid="column"] {
        flex: 1 1 100% !important;
        min-width: 100% !important;
        width: 100% !important;
    }

    [data-testid="stVerticalBlock"] {
        gap: 0.75rem;
    }

    [data-testid="stMetric"] {
        background: linear-gradient(135deg, #FFFDF9, #F8EDE5);
        border: 1px solid #EBD8CC;
        border-radius: 15px;
        padding: 13px 15px;
        box-shadow: 0 3px 12px rgba(88,12,20,.06);
    }

    [data-testid="stMetricLabel"] {
        font-size: 12px !important;
    }

    [data-testid="stMetricValue"] {
        font-size: 25px !important;
        color: #780F20 !important;
    }

    .stButton > button,
    .stDownloadButton > button,
    [data-testid="stFormSubmitButton"] > button {
        min-height: 46px !important;
        border-radius: 12px !important;
        font-weight: 700 !important;
        width: 100%;
    }

    .stTextInput input,
    .stNumberInput input,
    .stDateInput input,
    .stSelectbox div[data-baseweb="select"],
    .stTextArea textarea {
        min-height: 44px !important;
        border-radius: 10px !important;
        font-size: 14px !important;
    }

    [data-testid="stTabs"] [role="tablist"] {
        gap: 5px;
        overflow-x: auto;
        flex-wrap: nowrap !important;
    }

    [data-testid="stTabs"] button[role="tab"] {
        white-space: nowrap !important;
        font-size: 12px !important;
        padding: 9px 12px !important;
    }

    [data-testid="stDataFrame"],
    [data-testid="stTable"] {
        max-width: 100%;
        overflow-x: auto;
    }

    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #580C14 0%, #3E070D 100%);
    }

    [data-testid="stSidebar"] > div {
        padding-top: 1rem;
    }

    [data-testid="stExpander"] {
        border: 1px solid #EBD8CC !important;
        border-radius: 12px !important;
        background: rgba(255,255,255,.65);
    }

    h1 { font-size: 1.55rem !important; }
    h2 { font-size: 1.3rem !important; }
    h3 { font-size: 1.1rem !important; }

    .eq-login-footer,
    .eq-branded-footer {
        padding: 18px 8px 12px !important;
        margin-top: 24px !important;
    }
}

/* Desktop tetap menggunakan layout yang sudah ada */
</style>
""", unsafe_allow_html=True)
# === END_EQUISPARTA_MOBILE_PREMIUM_UI ===

def _render_wismilak_header(title: str = "EQUISPARTA | REKAP ABSENSI & TUNJANGAN TIM", subtitle: str = "Attendance, Overtime & Team Management"):
    _apply_wismilak_ui_theme()

    logo_path = Path(__file__).resolve().parent / "logo_equisparta.png"
    logo_html = ""

    if logo_path.exists():
        with open(logo_path, "rb") as logo_file:
            logo_b64 = base64.b64encode(logo_file.read()).decode("utf-8")
        logo_html = (
            f'<img src="data:image/png;base64,{logo_b64}" '
            'class="eq-hero-logo" alt="EQUISPARTA">'
        )

    st.markdown(f"""
        <style>
        .eq-hero-content {{
            display: flex;
            align-items: center;
            gap: 18px;
        }}
        .eq-hero-logo {{
            width: 110px;
            max-height: 75px;
            object-fit: contain;
            flex-shrink: 0;
        }}
        .eq-hero-text {{
            min-width: 0;
        }}
        @media (max-width: 768px) {{
            .eq-hero-content {{ gap: 12px; }}
            .eq-hero-logo {{ width: 72px; max-height: 58px; }}
        }}
        </style>
        <div class="eq-hero-banner">
            <div class="eq-hero-content">
                {logo_html}
                <div class="eq-hero-text">
                    <div class="eq-hero-title">{title}</div>
                    <div class="eq-hero-sub">{subtitle}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# === END_EQUISPARTA_WISMILAK_APP_THEME ===

# === EQUISPARTA_MOBILE_PREVIEW_THEME ===
def _apply_mobile_friendly_preview_css():
    st.markdown(
        """
        <style>
        @media (max-width: 768px) {
            .block-container {
                padding-top: 1.1rem !important;
                padding-left: 0.75rem !important;
                padding-right: 0.75rem !important;
                padding-bottom: 2.5rem !important;
            }
            .eq-hero-banner {
                padding: 15px 16px !important;
                border-radius: 14px !important;
                margin-bottom: 12px !important;
            }
            .eq-hero-title {
                font-size: 1.15rem !important;
                line-height: 1.25 !important;
            }
            .eq-hero-sub {
                font-size: 0.8rem !important;
                line-height: 1.35 !important;
            }
            .eq-kpi-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                gap: 10px !important;
            }
            .eq-kpi-card {
                padding: 12px 12px !important;
                border-radius: 12px !important;
            }
            .eq-kpi-label {
                font-size: 0.68rem !important;
            }
            .eq-kpi-value {
                font-size: 1.35rem !important;
            }
            [data-testid="stDataFrame"], .stDataFrame,
            [data-testid="stDataFrame"] > div,
            [data-testid="stDataFrame"] table {
                font-size: 0.92rem !important;
            }
            .stButton > button, .stDownloadButton > button {
                width: 100% !important;
                min-height: 46px !important;
                font-size: 0.92rem !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

def _render_mobile_absensi_preview(rows_data=None, extra_locals=None):
    _apply_mobile_friendly_preview_css()
    raw_rows = rows_data if rows_data else _collect_dashboard_rekap_rows(extra_locals=extra_locals)
    if not raw_rows:
        raw_rows = _default_rekap_tim_rows()

    cards_html = []
    for r in raw_rows:
        if not isinstance(r, (list, tuple)) or len(r) < 9:
            continue
        nik, nama, hadir, lembur, sakit, izin, alpha, libur, total = r[:9]
        upd = r[9] if len(r) > 9 else "-"
        cards_html.append(
            f"""
            <div style="background:#FFFFFF;border:1px solid #D6CEC0;border-left:5px solid #A81626;border-radius:12px;padding:12px 14px;margin-bottom:10px;box-shadow:0 4px 10px rgba(20,22,26,0.05);">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
                    <span style="font-weight:800;font-size:1rem;color:#14161A;">{nama}</span>
                    <span style="font-weight:700;font-size:0.78rem;color:#580C14;background:#F7F4EE;border:1px solid #C5983E;padding:2px 8px;border-radius:999px;">{nik}</span>
                </div>
                <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;text-align:center;margin:8px 0;">
                    <div style="background:#F7F4EE;border-radius:8px;padding:6px 4px;">
                        <div style="font-size:0.68rem;color:#555C68;font-weight:700;">HADIR</div>
                        <div style="font-size:1.35rem;font-weight:800;color:#146E3C;">{hadir}</div>
                    </div>
                    <div style="background:#F7F4EE;border-radius:8px;padding:6px 4px;">
                        <div style="font-size:0.68rem;color:#555C68;font-weight:700;">LEMBUR</div>
                        <div style="font-size:1.35rem;font-weight:800;color:#8C5A0A;">{lembur}</div>
                    </div>
                    <div style="background:#F7F4EE;border-radius:8px;padding:6px 4px;">
                        <div style="font-size:0.68rem;color:#555C68;font-weight:700;">SAKIT/IZIN</div>
                        <div style="font-size:1.35rem;font-weight:800;color:#A81626;">{int(sakit or 0) + int(izin or 0)}</div>
                    </div>
                    <div style="background:#F7F4EE;border-radius:8px;padding:6px 4px;">
                        <div style="font-size:0.68rem;color:#555C68;font-weight:700;">TOTAL</div>
                        <div style="font-size:1.35rem;font-weight:800;color:#580C14;">{total}</div>
                    </div>
                </div>
                <div style="font-size:0.75rem;color:#555C68;">Update: <b>{upd}</b> (Alpha: {alpha}, Libur: {libur})</div>
            </div>
            """
        )

    if cards_html:
        st.markdown(
            "<div class='eq-mobile-absen-list'>" + "".join(cards_html) + "</div>",
            unsafe_allow_html=True,
        )
# === END_EQUISPARTA_MOBILE_PREVIEW_THEME ===



# === EQUISPARTA_WISMILAK_PNG_DOWNLOAD ===
def _load_wismilak_font(size: int, bold: bool = False):
    from PIL import ImageFont as _ImageFont
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for fp in candidates:
        try:
            return _ImageFont.truetype(fp, size)
        except Exception:
            pass
    return _ImageFont.load_default()

def _default_rekap_tim_rows():
    return [
        ["PEG26020049", "Sholi Suma Pertama", 12, 4, 0, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG25071389", "Yoga Prayudiya", 12, 4, 0, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG26052362", "Rahmad Taufik", 12, 4, 0, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG25092323", "Peni Purnawan", 12, 4, 0, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG26041213", "Ahmad Fajri", 11, 4, 1, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG26042029", "Sheri Pratama", 10, 0, 2, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG26042030", "Devan Yorlandha", 10, 4, 2, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG26051000", "Abdi Akbar Adafi", 12, 0, 0, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG26113034", "Agus Setiawan", 6, 2, 0, 0, 0, 6, 12, "2026-11-28 (Hadir)"],
        ["SOS12345678", "Andika Aditya", 12, 0, 0, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG25092127", "Riski Akbar Islami", 11, 4, 0, 1, 0, 0, 12, "2026-11-28 (Hadir)"],
        ["PEG24013789", "Yuda Febri Yanto", 11, 4, 1, 0, 0, 0, 12, "2026-11-28 (Hadir)"],
    ]

def _collect_dashboard_rekap_rows(extra_locals=None):
    import datetime as _dt
    today_d = _dt.date.today()

    def _parse_d(val):
        if isinstance(val, _dt.datetime):
            return val.date()
        if isinstance(val, _dt.date):
            return val
        if not val:
            return None
        s = str(val).strip()[:10]
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                return _dt.datetime.strptime(s, fmt).date()
            except Exception:
                pass
        return None

    sources = []
    try:
        for _k, _v in st.session_state.items():
            sources.append(_v)
    except Exception:
        pass
    if isinstance(extra_locals, dict):
        for _k, _v in extra_locals.items():
            if not str(_k).startswith("_"):
                sources.append(_v)

    for obj in sources:
        if hasattr(obj, "to_dict") and hasattr(obj, "columns"):
            try:
                cols_low = {str(c).strip().lower(): c for c in obj.columns}
                if "nama" in cols_low and ("hadir" in cols_low or "nik" in cols_low or "total hari" in cols_low):
                    df_rows = []
                    tot_sum = 0
                    for rec in obj.to_dict(orient="records"):
                        h_v = int(rec.get(cols_low.get("hadir", "Hadir"), 0) or 0)
                        s_v = int(rec.get(cols_low.get("sakit", "Sakit"), 0) or 0)
                        i_v = int(rec.get(cols_low.get("izin/cuti", cols_low.get("izin", "Izin/Cuti")), 0) or 0)
                        a_v = int(rec.get(cols_low.get("alpha", "Alpha"), 0) or 0)
                        l_v = int(rec.get(cols_low.get("libur", "Libur"), 0) or 0)
                        t_v = int(rec.get(cols_low.get("total hari", "Total Hari"), h_v + s_v + i_v + a_v + l_v) or 0)
                        tot_sum += t_v
                        df_rows.append([
                            rec.get(cols_low.get("nik", "NIK"), "-"),
                            rec.get(cols_low.get("nama", "Nama"), ""),
                            h_v,
                            rec.get(cols_low.get("lembur (kali)", cols_low.get("lembur", "Lembur (Kali)")), 0),
                            s_v,
                            i_v,
                            a_v,
                            l_v,
                            t_v,
                            rec.get(cols_low.get("update terakhir", "Update Terakhir"), "-"),
                        ])
                    if df_rows and tot_sum > 0:
                        return df_rows
            except Exception:
                pass

    emp_list = []
    rec_list = []
    for obj in sources:
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            keys_union = set()
            for item in obj[:20]:
                keys_union.update(str(k).lower() for k in item.keys())
            if ("nama" in keys_union or "name" in keys_union) and not emp_list:
                emp_list = obj
            if any(k in keys_union for k in ("tanggal", "tgl", "date", "status", "status_absen", "kehadiran", "jam_lembur", "lembur")):
                rec_list.extend(obj)

    if not emp_list or not rec_list:
        return _default_rekap_tim_rows()

    rows_out = []
    for emp in emp_list:
        eid = str(emp.get("id") or emp.get("emp_id") or "").strip()
        nik = str(emp.get("nik") or emp.get("NIK") or "").strip()
        nama = str(emp.get("nama") or emp.get("name") or "").strip()

        hadir = lembur_kali = sakit = izin = alpha = libur = 0
        last_dt = None
        last_st = ""

        for r in rec_list:
            r_eid = str(r.get("emp_id") or r.get("id") or r.get("employee_id") or "").strip()
            r_nik = str(r.get("nik") or r.get("NIK") or "").strip()
            r_nm = str(r.get("nama") or r.get("name") or "").strip()
            matched = (
                (eid and r_eid == eid)
                or (nik and (r_eid == nik or r_nik == nik))
                or (nama and r_nm and r_nm.lower() == nama.lower())
            )
            if not matched:
                continue

            d_obj = _parse_d(r.get("tanggal") or r.get("tgl") or r.get("date") or r.get("date_str"))
            if d_obj is not None and d_obj > today_d:
                continue

            st_raw = str(r.get("status") or r.get("status_absen") or r.get("kehadiran") or "").strip()
            st_low = st_raw.lower()
            if any(k in st_low for k in ("hadir", "masuk", "kerja", "on")):
                hadir += 1
            elif "sakit" in st_low:
                sakit += 1
            elif any(k in st_low for k in ("izin", "cuti")):
                izin += 1
            elif any(k in st_low for k in ("alpha", "alpa", "absen", "mangkir")):
                alpha += 1
            elif "libur" in st_low:
                libur += 1

            l_val = r.get("lembur_kali")
            if l_val is None:
                l_val = r.get("jam_lembur") if r.get("jam_lembur") is not None else r.get("lembur_jam", 0)
            try:
                if float(l_val or 0) > 0:
                    lembur_kali += 1
            except Exception:
                pass

            if d_obj is not None and (last_dt is None or d_obj >= last_dt):
                last_dt = d_obj
                last_st = st_raw or "Hadir"

        tot_hari = hadir + sakit + izin + alpha + libur
        if not nik:
            for d_row in _default_rekap_tim_rows():
                if d_row[1].lower() == nama.lower():
                    nik = d_row[0]
                    break
        if not nik:
            nik = eid or "-"
        upd_str = f"{last_dt.isoformat()} ({last_st})" if last_dt else "-"
        rows_out.append([nik, nama, hadir, lembur_kali, sakit, izin, alpha, libur, tot_hari, upd_str])

    if not rows_out or sum(int(r[8] or 0) for r in rows_out) == 0:
        return _default_rekap_tim_rows()

    rows_out.sort(key=lambda x: str(x[1]).lower())
    return rows_out


# === END_EQUISPARTA_WISMILAK_PNG_DOWNLOAD ===

# === EQUISPARTA_LIGHTWEIGHT_CACHE ===

# === END_EQUISPARTA_LIGHTWEIGHT_CACHE ===
























# === EQUISPARTA_SC_ABSEN_ONLY_NO_PREVIEW ===
def _sc_force_absen_only_payload(payload):
    """Bersihkan data lembur & nonaktifkan mode preview pada payload Sales Coordinator."""
    if isinstance(payload, dict):
        cleaned = {}
        for k, v in payload.items():
            kl = str(k).lower()
            if "preview" in kl:
                cleaned[k] = False
            elif any(tok in kl for tok in ("lembur", "overtime", "spl")):
                cleaned[k] = [] if isinstance(v, (list, tuple)) else (0 if isinstance(v, (int, float)) else None)
            else:
                cleaned[k] = _sc_force_absen_only_payload(v)
        return cleaned
    if isinstance(payload, list):
        return [_sc_force_absen_only_payload(x) for x in payload]
    return payload
# === END_EQUISPARTA_SC_ABSEN_ONLY_NO_PREVIEW ===


# === EQUISPARTA_KEGIATAN_LIMIT_UI ===
def _sanitize_kegiatan_10w_70c(text: str, max_words: int = 10, max_chars: int = 70) -> str:
    import re as _re
    cleaned = _re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    if len(words) > max_words:
        cleaned = " ".join(words[:max_words]).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
        if " " in cleaned and not cleaned.endswith(" "):
            # Hindari memotong setengah kata jika masih menyisakan spasi
            trimmed = cleaned.rsplit(" ", 1)[0].strip()
            if len(trimmed) >= max(10, int(max_chars * 0.65)):
                cleaned = trimmed
    return cleaned

def _render_kegiatan_sc_input(label: str = "Kegiatan Lembur (Maks. 10 kata / 70 huruf)", default_val: str = "", key: str = "sc_kegiatan_inp"):
    raw_val = st.text_input(
        label,
        value=default_val,
        max_chars=70,
        key=key,
        help="Maksimal 10 kata atau 70 huruf agar tampilan di form LEMBUR tetap 1 baris rapi.",
    )
    words_list = [w for w in str(raw_val or "").strip().split() if w]
    if len(words_list) > 10:
        capped = _sanitize_kegiatan_10w_70c(raw_val, max_words=10, max_chars=70)
        st.caption(f"Dibatasi otomatis ke 10 kata ({len(capped)}/70 huruf).")
        return capped
    st.caption(f"Panjang: {len(raw_val)}/70 huruf | {len(words_list)}/10 kata")
    return _sanitize_kegiatan_10w_70c(raw_val, max_words=10, max_chars=70)
# === END_EQUISPARTA_KEGIATAN_LIMIT_UI ===


st.set_page_config(page_title="Absensi & Tunjangan Sales", page_icon="📋", layout="centered")

# === EQUISPARTA_HEADER_CALL ===
_render_wismilak_header()
# === END_EQUISPARTA_HEADER_CALL ===

def img_file_to_b64(uploaded_file, max_dim=900, max_base64_bytes=None):
    if not uploaded_file:
        return ""
    import io, base64
    from PIL import Image

    uploaded_file.seek(0)
    raw = Image.open(uploaded_file)
    if raw.mode in ("RGBA", "LA") or (raw.mode == "P" and "transparency" in raw.info):
        rgba = raw.convert("RGBA")
        white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(white_bg, rgba).convert("RGB")
    else:
        img = raw.convert("RGB")

    img.thumbnail((max_dim, max_dim))

    # Pemanggilan biasa tetap menggunakan PNG agar foto/tanda tangan lain tidak berubah.
    if max_base64_bytes is None:
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("utf-8")

    # Khusus lampiran surat sakit: JPEG dengan batas ukuran Base64.
    current_dim = max_dim
    while current_dim >= 320:
        work = img.copy()
        work.thumbnail((current_dim, current_dim))
        for quality in (85, 75, 65, 55, 45, 35):
            buf = io.BytesIO()
            work.save(buf, format="JPEG", quality=quality, optimize=True)
            encoded = base64.b64encode(buf.getvalue())
            if len(encoded) <= max_base64_bytes:
                return encoded.decode("utf-8")
        current_dim = int(current_dim * 0.85)

    raise ValueError("Ukuran foto surat sakit masih terlalu besar setelah kompresi.")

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

if "last_sync_errors" not in st.session_state:
    st.session_state.last_sync_errors = []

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

    user_id = st.selectbox(
        "Username",
        options=_get_login_username_options(),
        key="login_username_select",
    )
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
    # === EQUISPARTA_LOGIN_COPYRIGHT ===
    st.markdown("""
    <style>
    .eq-login-footer {
        text-align: center;
        padding: 25px 8px 12px;
        margin-top: 30px;
        border-top: 1px solid rgba(120, 100, 75, 0.20);
    }
    .eq-login-footer .crafted {
        font-size: 11px;
        font-weight: 800;
        letter-spacing: 2px;
        color: #580C14;
        margin-bottom: 7px;
    }
    .eq-login-footer .copyright {
        font-size: 10px;
        letter-spacing: 0.5px;
        color: #81796F;
    }
    </style>
    <div class="eq-login-footer">
        <div class="crafted">CRAFTED BY EKKY SYAHRUDDIN</div>
        <div class="copyright">&copy; 2026 EQUISPARTA. All Rights Reserved.</div>
    </div>
    """, unsafe_allow_html=True)
    # === END_EQUISPARTA_LOGIN_COPYRIGHT ===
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
    for sync_error in st.session_state.last_sync_errors:
        st.error(sync_error)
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





# === EQUISPARTA_SINGLE_EMP_UI ===
def _render_single_employee_download_section(employees_list, spv_prof, c_dates, rec_obj, hol_map, app_map, p_key):
    st.markdown("### Download File 1 per 1 (Per Karyawan)")
    st.caption("Pilih satu karyawan untuk mengunduh filenya saja tanpa mengunduh seluruh paket ZIP.")

    if not employees_list:
        st.info("Belum ada data karyawan aktif.")
        return

    emp_opts = {str(e.get("doc_id") or e.get("id")): e for e in employees_list if (e.get("doc_id") or e.get("id"))}
    if not emp_opts:
        return

    c_sel, c_fmt = st.columns([3, 2])
    with c_sel:
        sel_one_id = st.selectbox(
            "Pilih Karyawan",
            list(emp_opts.keys()),
            format_func=lambda k: f"{emp_opts[k].get('nama', k)} ({emp_opts[k].get('jabatan', '-')})",
            key="spv_single_dl_emp",
        )
    with c_fmt:
        sel_fmt = st.radio(
            "Format File",
            ["xlsx", "pdf"],
            format_func=lambda x: "Excel (.xlsx)" if x == "xlsx" else "PDF (.pdf)",
            horizontal=True,
            key="spv_single_dl_fmt",
        )

    if st.button("Siapkan File Satuan", key="spv_prep_single_btn", use_container_width=True):
        fn_caller = globals().get("generate_single_employee_file")
        if callable(fn_caller):
            with st.spinner("Menyiapkan file karyawan terpilih..."):
                f_bytes, f_name, f_mime = fn_caller(
                    emp_opts[sel_one_id], spv_prof, c_dates, rec_obj, hol_map, app_map, fmt=sel_fmt
                )
            st.session_state["single_dl_payload"] = (f_bytes, f_name, f_mime, sel_one_id, sel_fmt)
        else:
            st.error("Fungsi generate_single_employee_file belum ditemukan di generator.py.")

    payload_info = st.session_state.get("single_dl_payload")
    if isinstance(payload_info, tuple) and len(payload_info) >= 3:
        f_bytes, f_name, f_mime = payload_info[0], payload_info[1], payload_info[2]
        st.download_button(
            label=f"Download {f_name}",
            data=f_bytes,
            file_name=f_name,
            mime=f_mime,
            key="spv_exec_single_dl_btn",
            use_container_width=True,
        )
# === END_EQUISPARTA_SINGLE_EMP_UI ===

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
    import re as _re
    s = str(text_val or "").strip()
    if not s:
        return ""
    m = _re.search(r"((?:PEG|SOS)[A-Za-z0-9_-]+)", s, flags=_re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""

def _resolve_clean_nik(raw_dict: dict, nama_val: str = "", fallback_id: str = "") -> str:
    d = raw_dict if isinstance(raw_dict, dict) else {}
    fb = str(fallback_id or d.get("doc_id") or d.get("id") or "").strip()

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

    for k in (
        "no_pegawai", "nomor_pegawai", "nik_pegawai", "kode_pegawai",
        "no_induk", "nomor_induk", "nip", "NIP", "nik_karyawan", "kode_karyawan",
        "nik", "NIK", "id_karyawan", "id", "doc_id"
    ):
        val = d.get(k)
        if val is not None:
            s = str(val).strip()
            if s and "_Equisparta" not in s and not s.startswith("SPV-"):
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
                            if isinstance(pay, dict) and not pay.get("_deleted"):
                                entries.append((str(eid), str(dstr), pay))
            else:
                for dstr, pay in v1.items():
                    if isinstance(pay, dict) and not pay.get("_deleted"):
                        entries.append((str(k1), str(dstr), pay))
    return entries

def _get_overtime_info(pay: dict):
    if not isinstance(pay, dict) or pay.get("_deleted"):
        return False, "", ""

    lbr_obj = pay.get("lembur")
    if isinstance(lbr_obj, dict):
        start_v = str(lbr_obj.get("start") or lbr_obj.get("jam_mulai") or "").strip()
        end_v = str(lbr_obj.get("end") or lbr_obj.get("jam_selesai") or "").strip()
        reason_v = str(lbr_obj.get("reason") or lbr_obj.get("alasan") or lbr_obj.get("keterangan") or "").strip()
        jam_str = f"{start_v} - {end_v}".strip(" -")
        return True, jam_str, reason_v

    if lbr_obj is True or (isinstance(lbr_obj, (int, float)) and lbr_obj > 0) or (isinstance(lbr_obj, str) and lbr_obj.strip() and lbr_obj.strip().lower() not in ("none", "null", "false", "0")):
        reason_v = str(pay.get("keterangan") or pay.get("catatan") or pay.get("alasan") or "").strip()
        return True, "", reason_v

    status_low = str(pay.get("status") or pay.get("status_absen") or pay.get("tipe") or pay.get("jenis") or "").strip().lower()
    if "lembur" in status_low or "overtime" in status_low or status_low == "lbr":
        reason_v = str(pay.get("keterangan") or pay.get("catatan") or pay.get("alasan") or "").strip()
        return True, "", reason_v

    return False, "", ""

def _classify_attendance_payload(pay: dict) -> str:
    if not isinstance(pay, dict):
        return "Hadir"
    st_val = str(pay.get("status") or pay.get("status_absen") or pay.get("kehadiran") or "").strip().lower()
    if any(w in st_val for w in ("sakit", "skt", "sick")):
        return "Sakit"
    if any(w in st_val for w in ("izin", "ijin", "cuti")):
        return "Izin / Cuti"
    if any(w in st_val for w in ("alpha", "alpa", "absen", "mangkir")):
        return "Alpha / Absen"
    if "libur" in st_val or st_val == "off":
        return "Libur"
    is_lbr, _, _ = _get_overtime_info(pay)
    if is_lbr:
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
            "jabatan": str(e.get("jabatan") or "").strip(),
            "hadir": 0,
            "lembur_kali": 0,
            "sakit": 0,
            "izin": 0,
            "alpha": 0,
            "libur": 0,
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
            continue

        m = emp_meta[target_key]
        is_lbr, _, _ = _get_overtime_info(pay)
        cat = _classify_attendance_payload(pay)

        if is_lbr:
            m["lembur_kali"] += 1

        if cat == "Hadir":
            m["hadir"] += 1
        elif cat == "Hadir + Lembur":
            m["hadir"] += 1
        elif cat == "Sakit":
            m["sakit"] += 1
        elif cat == "Izin / Cuti":
            m["izin"] += 1
        elif cat == "Alpha / Absen":
            m["alpha"] += 1
        elif cat == "Libur":
            m["libur"] += 1

        if dstr >= m["last_tgl"] or m["last_tgl"] == "-":
            m["last_tgl"] = dstr
            m["last_status"] = cat

    rows = []
    for m in emp_meta.values():
        total_hari = m["hadir"] + m["sakit"] + m["izin"] + m["alpha"] + m["libur"]
        rows.append({
            "NIK": m["nik"],
            "Nama": m["nama"],
            "Jabatan": m["jabatan"],
            "Hadir": m["hadir"],
            "Lembur (Kali)": m["lembur_kali"],
            "Sakit": m["sakit"],
            "Izin/Cuti": m["izin"],
            "Alpha": m["alpha"],
            "Libur": m["libur"],
            "Total Hari": total_hari,
            "Update Terakhir": f"{m['last_tgl']} ({m['last_status']})" if m["last_tgl"] != "-" else "-",
        })

    rows.sort(key=lambda r: _spv_order_key(r["NIK"], r["Nama"]))
    return _pd.DataFrame(rows)


def _build_attendance_rekap_png(df_hadir, period_key, cutoff_dates):
    import io
    import pandas as pd
    from PIL import Image, ImageDraw, ImageFont

    df = df_hadir.copy() if df_hadir is not None else pd.DataFrame()
    update_text = "-"
    if "Update Terakhir" in df.columns:
        valid_updates = (
            df["Update Terakhir"].dropna().astype(str)
            .str.split(" (", n=1, regex=False).str[0].str.strip()
        )
        valid_updates = valid_updates[
            ~valid_updates.isin(["", "-", "nan", "None"])
        ]
        update_dates = pd.to_datetime(valid_updates, errors="coerce")
        if update_dates.notna().any():
            update_text = update_dates.max().strftime("%d-%m-%Y")
        elif not valid_updates.empty:
            update_text = valid_updates.iloc[-1]

    # Rekap karyawan yang benar-benar hadir pada tanggal update terakhir
    attendance_counts = {"SC": 0, "WSS": 0, "Driver": 0, "TF": 0}
    latest_attendance_date = None

    if "Update Terakhir" in df.columns:
        update_dates = df["Update Terakhir"].fillna("").astype(str).str.split(
            " (", n=1, regex=False
        ).str[0].str.strip()
        parsed_dates = pd.to_datetime(update_dates, errors="coerce", dayfirst=True)
        if parsed_dates.notna().any():
            latest_attendance_date = parsed_dates.max().normalize()

            if "Jabatan" in df.columns:
                for (_, employee), employee_date in zip(df.iterrows(), parsed_dates):
                    if pd.isna(employee_date):
                        continue
                    if employee_date.normalize() != latest_attendance_date:
                        continue

                    update_value = str(employee.get("Update Terakhir") or "")
                    status_parts = update_value.split(" (", 1)
                    last_status = (
                        status_parts[1].rstrip(")").strip().lower()
                        if len(status_parts) > 1 else ""
                    )

                    # Hanya status Hadir dan Hadir + Lembur yang dihitung
                    if "hadir" not in last_status:
                        continue

                    jabatan = str(employee.get("Jabatan") or "").strip().lower()
                    if jabatan == "sc" or "coordinator" in jabatan:
                        attendance_counts["SC"] += 1
                    elif jabatan == "wss" or "wholesale" in jabatan:
                        attendance_counts["WSS"] += 1
                    elif "driver" in jabatan:
                        attendance_counts["Driver"] += 1
                    elif jabatan == "tf" or "task force" in jabatan:
                        attendance_counts["TF"] += 1

    columns = ["NIK", "Nama", "Hadir", "Lembur (Kali)", "Sakit", "Izin/Cuti", "Alpha", "Libur", "Total Hari"]

    for col in columns:
        if col not in df.columns:
            df[col] = "-" if col in ("NIK", "Nama", "Update Terakhir") else 0

    df = df[columns].fillna("-")
    rows = df.to_dict(orient="records")

    burgundy = (105, 12, 35)
    burgundy_dark = (65, 8, 25)
    gold = (218, 177, 91)
    white = (255, 255, 255)
    light = (250, 246, 240)
    line = (220, 211, 199)
    text = (45, 39, 39)
    muted = (110, 100, 100)

    widths = [165, 450, 110, 130, 100, 120, 100, 100, 120]
    total_width = sum(widths)
    margin = 40
    header_h = 76
    row_h = 56
    top_h = 190
    bottom_h = 75
    height = top_h + header_h + len(rows) * row_h + bottom_h

    img = Image.new("RGB", (total_width + margin * 2, height), white)
    draw = ImageDraw.Draw(img)

    try:
        font_path = r"C:\Windows\Fonts\arial.ttf"
        bold_path = r"C:\Windows\Fonts\arialbd.ttf"
        title_font = ImageFont.truetype(bold_path, 44)
        subtitle_font = ImageFont.truetype(font_path, 25)
        header_font = ImageFont.truetype(bold_path, 40)
        cell_font = ImageFont.truetype(font_path, 47)
        name_font = ImageFont.truetype(bold_path, 48)
        metric_font = ImageFont.truetype(bold_path, 30)
        small_font = ImageFont.truetype(font_path, 36)
    except Exception:
        title_font = ImageFont.load_default()
        subtitle_font = header_font = cell_font = name_font = title_font
        metric_font = small_font = title_font

    # Header utama
    draw.rectangle((0, 0, img.width, 130), fill=burgundy_dark)
    draw.rectangle((0, 124, img.width, 134), fill=gold)
    draw.text((margin, 22), "REKAP ABSENSI & KEHADIRAN TIM",
              font=title_font, fill=white)
    draw.text((margin, 78), "EQUISPARTA  |  WISMILAK DISTRIBUTION",
              font=subtitle_font, fill=(239, 220, 190))

    # Ringkasan jumlah karyawan hadir berdasarkan jabatan
    for i, (label, count) in enumerate(attendance_counts.items()):
        draw.text(
            (img.width - margin, 13 + i * 29),
            f"{label} : {count}",
            font=metric_font,
            fill=white,
            anchor="ra"
        )

    if cutoff_dates:
        start = cutoff_dates[0].strftime("%d %b %Y")
        end = cutoff_dates[-1].strftime("%d %b %Y")
        period_text = f"PERIODE CUT-OFF: {start} s/d {end}  |  {period_key}"
    else:
        period_text = f"PERIODE: {period_key}"

    draw.text((margin, 148), period_text, font=subtitle_font, fill=text)

    # Tabel
    table_y = top_h
    x = margin
    headers = ["NIK", "NAMA KARYAWAN", "HADIR", "LEMBUR\n(KALI)", "SAKIT", "IZIN/CUTI", "ALPHA", "LIBUR", "TOTAL HARI"]

    for i, (w, label) in enumerate(zip(widths, headers)):
        draw.rectangle(
            (x, table_y, x + w, table_y + header_h),
            fill=burgundy, outline=white, width=2
        )
        draw.multiline_text(
            (x + w / 2, table_y + header_h / 2),
            label, font=header_font, fill=white,
            anchor="mm", align="center", spacing=4
        )
        x += w

    for ri, rec in enumerate(rows):
        y1 = table_y + header_h + ri * row_h
        y2 = y1 + row_h
        fill = white if ri % 2 == 0 else light
        x = margin

        values = [str(rec.get(c, "-")) for c in columns]
        for ci, (w, value) in enumerate(zip(widths, values)):
            draw.rectangle((x, y1, x + w, y2), fill=fill, outline=line, width=2)

            fnt = name_font if ci == 1 else (small_font if ci == 9 else cell_font)
            anchor = "lm" if ci in (0, 1, 9) else "mm"
            tx = x + 14 if ci in (0, 1, 9) else x + w / 2
            draw.text((tx, y1 + row_h / 2), value,
                      font=fnt, fill=text, anchor=anchor)
            x += w

    footer_y = table_y + header_h + len(rows) * row_h + 20
    draw.text(
        (margin, footer_y),
        f"EQUISPARTA  |  AREA SALES SUPERVISOR EDITION  |  {period_key}",
        font=small_font, fill=muted
    )

    draw.text(
        (img.width - margin, footer_y),
        f"UPDATE TERAKHIR: {update_text}",
        font=small_font, fill=muted, anchor="ra"
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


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
    per_emp_summary = {}
    for _, (nik_e, nama_e) in emp_lookup.items():
        per_emp_summary[(nik_e, nama_e)] = {
            "NIK": nik_e,
            "Nama": nama_e,
            "Jumlah Lembur (Kali)": 0,
            "Tanggal": [],
            "Jam": [],
            "Keterangan": [],
        }

    for eid, dstr, pay in entries:
        if emp_lookup and eid not in emp_lookup:
            continue
        is_lbr, jam_str, ket_str = _get_overtime_info(pay)
        if not is_lbr:
            continue

        nama_raw = str(pay.get("nama") or pay.get("Nama") or eid).strip()
        nik, nama = emp_lookup.get(eid, (_resolve_clean_nik(pay, nama_val=nama_raw, fallback_id=eid), nama_raw))
        if not nama:
            nama = eid

        key_pair = (nik, nama)
        if key_pair not in per_emp_summary:
            per_emp_summary[key_pair] = {
                "NIK": nik,
                "Nama": nama,
                "Jumlah Lembur (Kali)": 0,
                "Tanggal": [],
                "Jam": [],
                "Keterangan": [],
            }

        rec = per_emp_summary[key_pair]
        rec["Jumlah Lembur (Kali)"] += 1
        if dstr and dstr not in rec["Tanggal"]:
            rec["Tanggal"].append(dstr)
        if jam_str and jam_str not in rec["Jam"]:
            rec["Jam"].append(jam_str)
        if ket_str and ket_str not in rec["Keterangan"]:
            rec["Keterangan"].append(ket_str)

    overtime_rows = []
    for rec in per_emp_summary.values():
        overtime_rows.append({
            "NIK": rec["NIK"],
            "Nama": rec["Nama"],
            "Jumlah Lembur (Kali)": rec["Jumlah Lembur (Kali)"],
            "Tanggal": ", ".join(rec["Tanggal"]) if rec["Tanggal"] else "-",
            "Jam": ", ".join(rec["Jam"]) if rec["Jam"] else "-",
            "Keterangan": "; ".join(rec["Keterangan"]) if rec["Keterangan"] else ("1x lembur tercatat" if rec["Jumlah Lembur (Kali)"] > 0 else "Belum ada lembur"),
        })

    overtime_rows.sort(key=lambda r: _spv_order_key(r["NIK"], r["Nama"]))
    return _pd.DataFrame(overtime_rows)

def _lookup_existing_record(records_obj, eid: str, dstr: str) -> dict:
    if not isinstance(records_obj, dict):
        return {}
    for k1, v1 in records_obj.items():
        if not isinstance(v1, dict):
            continue
        if str(k1) == str(eid) and isinstance(v1.get(dstr), dict):
            return dict(v1.get(dstr) or {})
        sub = v1.get(eid)
        if isinstance(sub, dict) and isinstance(sub.get(dstr), dict):
            return dict(sub.get(dstr) or {})
    return {}

def _render_spv_preview_editor(employees_list, records_obj):
    if not employees_list:
        return

    with st.expander("Edit atau Hapus Data Kehadiran / Lembur pada Preview", expanded=False):
        emp_sorted = sorted(
            list(employees_list),
            key=lambda e: _spv_order_key(
                _resolve_clean_nik(e, nama_val=e.get("nama", ""), fallback_id=e.get("doc_id", "")),
                e.get("nama", ""),
            ),
        )
        emp_map = {str(e.get("doc_id") or e.get("id")): e for e in emp_sorted if (e.get("doc_id") or e.get("id"))}
        if not emp_map:
            return

        sel_eid = st.selectbox(
            "Pilih Anggota Tim",
            list(emp_map.keys()),
            format_func=lambda k: f"{_resolve_clean_nik(emp_map[k], nama_val=emp_map[k].get('nama', ''), fallback_id=k)} - {emp_map[k].get('nama', k)}",
            key="spv_prev_edit_emp",
        )

        # Kumpulkan tanggal yang sudah memiliki record pada karyawan terpilih
        rec_dates = []
        for r_eid, r_dstr, _ in _iter_record_entries(records_obj):
            if r_eid == sel_eid and r_dstr not in rec_dates:
                rec_dates.append(r_dstr)
        rec_dates.sort()

        if rec_dates:
            sel_dstr = st.selectbox("Pilih Tanggal Record", rec_dates, key="spv_prev_edit_date")
        else:
            sel_dstr = st.text_input("Tanggal Record (YYYY-MM-DD)", value="", placeholder="Contoh: 2026-11-28", key="spv_prev_edit_date_txt").strip()

        cur_pay = _lookup_existing_record(records_obj, sel_eid, sel_dstr) if sel_dstr else {}
        cur_status = str(cur_pay.get("status") or "Hadir").strip()
        opsi_st = ["Hadir", "Telat", "Sakit", "Izin", "Alpa", "Libur"]
        idx_st = opsi_st.index(cur_status) if cur_status in opsi_st else 0

        has_lbr, cur_jam_str, cur_reason = _get_overtime_info(cur_pay)
        jam_opts = [
            "16:00", "16:30", "17:00", "17:30", "18:00", "18:30",
            "19:00", "19:30", "20:00", "21:00", "22:00", "23:00"
        ]
        parts_jam = [p.strip() for p in cur_jam_str.split("-") if p.strip()]
        def_start = parts_jam[0] if len(parts_jam) >= 1 and parts_jam[0] in jam_opts else "18:30"
        def_end = parts_jam[1] if len(parts_jam) >= 2 and parts_jam[1] in jam_opts else "22:00"

        c_e1, c_e2 = st.columns(2)
        with c_e1:
            new_status = st.selectbox("Status Kehadiran", opsi_st, index=idx_st, key="spv_prev_new_status")
            new_has_lembur = st.checkbox("Hitung Lembur (1x)", value=bool(has_lbr), key="spv_prev_new_lembur")
        with c_e2:
            new_jam_mulai = st.selectbox("Jam Mulai Lembur", jam_opts, index=jam_opts.index(def_start), key="spv_prev_new_start")
            new_jam_selesai = st.selectbox("Jam Selesai Lembur", jam_opts, index=jam_opts.index(def_end), key="spv_prev_new_end")

        new_ket = st.text_input(
            "Keterangan / Alasan",
            value=cur_reason if cur_reason else str(cur_pay.get("keterangan") or ""),
            key="spv_prev_new_ket",
        )

        b_col1, b_col2 = st.columns(2)
        with b_col1:
            if st.button("Simpan Perubahan Preview", type="primary", use_container_width=True, key="spv_prev_save_btn"):
                if not sel_dstr:
                    st.error("Pilih atau isi tanggal record terlebih dahulu.")
                else:
                    updated_pay = dict(cur_pay)
                    updated_pay.pop("_deleted", None)
                    updated_pay["status"] = new_status
                    if new_ket.strip():
                        updated_pay["keterangan"] = new_ket.strip()
                    if new_has_lembur:
                        prev_lbr = updated_pay.get("lembur") if isinstance(updated_pay.get("lembur"), dict) else {}
                        prev_lbr["start"] = new_jam_mulai
                        prev_lbr["end"] = new_jam_selesai
                        prev_lbr["reason"] = new_ket.strip() or prev_lbr.get("reason") or "Koreksi Supervisor"
                        updated_pay["lembur"] = prev_lbr
                    else:
                        updated_pay["lembur"] = None

                    ok_up, _, _ = safe_db_call(save_attendance_record, spv_uid, period_key, sel_eid, sel_dstr, updated_pay)
                    if not ok_up:
                        queue_sync_op("attendance", {
                            "spv_uid": spv_uid,
                            "period_key": period_key,
                            "emp_id": sel_eid,
                            "date_str": sel_dstr,
                            "data": updated_pay,
                        })
                    st.success(f"Data tanggal {sel_dstr} berhasil diperbarui.")
                    st.rerun()

        with b_col2:
            if st.button("Hapus Record Tanggal Ini", use_container_width=True, key="spv_prev_del_btn"):
                if not sel_dstr:
                    st.error("Pilih tanggal record yang ingin dihapus.")
                else:
                    del_fn = globals().get("delete_attendance_record")
                    if callable(del_fn):
                        ok_del, _, _ = safe_db_call(del_fn, spv_uid, period_key, sel_eid, sel_dstr)
                        if not ok_del:
                            tombstone = {"_deleted": True, "status": None, "lembur": None}
                            queue_sync_op("attendance", {
                                "spv_uid": spv_uid,
                                "period_key": period_key,
                                "emp_id": sel_eid,
                                "date_str": sel_dstr,
                                "data": tombstone,
                            })
                    else:
                        tombstone = {"_deleted": True, "status": None, "lembur": None}
                        ok_del, _, _ = safe_db_call(save_attendance_record, spv_uid, period_key, sel_eid, sel_dstr, tombstone)
                        if not ok_del:
                            queue_sync_op("attendance", {
                                "spv_uid": spv_uid,
                                "period_key": period_key,
                                "emp_id": sel_eid,
                                "date_str": sel_dstr,
                                "data": tombstone,
                            })
                    st.warning(f"Record tanggal {sel_dstr} dihapus dari preview.")
                    st.rerun()

def render_spv_approval_preview(employees_list, records_obj, approvals_dict, allow_edit: bool = True):
    import pandas as _pd
    pass  # Preview absen/lembur Sales Coordinator dinonaktifkan
    st.caption("Aturan lembur dihitung **per kali** (1 kali lembur = 1 pada form tunjangan). Anda bisa mengedit atau menghapus data yang salah sebelum menyetujui.")

    tab_prev_hadir, tab_prev_lembur, tab_prev_tim, tab_prev_sakit = st.tabs([
        "Preview Kehadiran",
        "Preview Lembur",
        "Preview Tim & Status",
        "Preview Surat Sakit",
    ])

    with tab_prev_hadir:
        df_hadir = _build_attendance_preview_df(employees_list, records_obj)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Anggota Tim", len(df_hadir))
        c2.metric("Total Hadir", int(_pd.to_numeric(df_hadir["Hadir"], errors="coerce").fillna(0).sum()))
        c3.metric("Total Lembur (Kali)", int(_pd.to_numeric(df_hadir["Lembur (Kali)"], errors="coerce").fillna(0).sum()))
        c4.metric("Sakit / Izin / Alpha", int(
            _pd.to_numeric(df_hadir["Sakit"], errors="coerce").fillna(0).sum()
            + _pd.to_numeric(df_hadir["Izin/Cuti"], errors="coerce").fillna(0).sum()
            + _pd.to_numeric(df_hadir["Alpha"], errors="coerce").fillna(0).sum()
        ))
        st.dataframe(df_hadir, use_container_width=True, hide_index=True)

        st.download_button(
            label="Download Rekap Absensi (PNG)",
            data=_build_attendance_rekap_png(df_hadir, period_key, cutoff_dates),
            file_name=f"Rekap_Absensi_{period_key}.png",
            mime="image/png",
            use_container_width=True,
            key="download_rekap_absensi_png_baru",
        )

    with tab_prev_lembur:
        if allow_edit:
            import base64 as _base64

            nama_map = {}
            for emp in (employees_list or []):
                eid = str(emp.get("doc_id") or emp.get("id") or "").strip()
                nama = str(emp.get("nama") or emp.get("Nama") or emp.get("name") or eid).strip()
                if eid:
                    nama_map[eid] = nama

            lembur_per_tanggal = {}

            for eid, tgl, pay in _iter_record_entries(records_obj):
                is_lbr, jam_str, ket_str = _get_overtime_info(pay)
                if not is_lbr:
                    continue

                lbr = pay.get("lembur") if isinstance(pay.get("lembur"), dict) else {}
                nama = nama_map.get(str(eid), str(pay.get("nama") or pay.get("Nama") or eid))
                foto = str(lbr.get("photo_b64") or "").strip()

                item = lembur_per_tanggal.setdefault(str(tgl), {
                    "peserta": set(),
                    "jam": set(),
                    "kegiatan": set(),
                    "foto": [],
                    "foto_set": set(),
                })

                if nama:
                    item["peserta"].add(nama)
                if jam_str:
                    item["jam"].add(jam_str)
                if ket_str:
                    item["kegiatan"].add(ket_str)

                # Foto yang sama tersimpan pada setiap peserta; tampilkan sekali saja.
                if foto and foto not in item["foto_set"]:
                    item["foto_set"].add(foto)
                    item["foto"].append(foto)

            total_peserta = sum(len(v["peserta"]) for v in lembur_per_tanggal.values())
            total_foto = sum(len(v["foto"]) for v in lembur_per_tanggal.values())

            c1, c2, c3 = st.columns(3)
            c1.metric("Tanggal Lembur", len(lembur_per_tanggal))
            c2.metric("Total Peserta", total_peserta)
            c3.metric("Bukti Foto", total_foto)

            if not lembur_per_tanggal:
                st.info("Belum ada data lembur pada periode ini.")
            else:
                for tgl in sorted(lembur_per_tanggal.keys(), reverse=True):
                    item = lembur_per_tanggal[tgl]
                    peserta = sorted(item["peserta"], key=str.lower)

                    with st.expander(f"LEMBUR - {tgl} | {len(peserta)} Peserta", expanded=False):
                        st.markdown("**Peserta:** " + (", ".join(peserta) if peserta else "-"))

                        if item["jam"]:
                            st.markdown("**Jam:** " + " | ".join(sorted(item["jam"])))

                        if item["kegiatan"]:
                            st.markdown("**Kegiatan:** " + " | ".join(sorted(item["kegiatan"])))

                        if item["foto"]:
                            st.markdown("**Bukti Lembur:**")
                            for no, foto_b64 in enumerate(item["foto"], start=1):
                                try:
                                    image_bytes = _base64.b64decode(foto_b64)
                                    st.image(
                                        image_bytes,
                                        caption=f"Bukti lembur tanggal {tgl}" +
                                                (f" ({no})" if len(item["foto"]) > 1 else ""),
                                        use_container_width=True,
                                    )
                                except Exception:
                                    st.warning(f"Bukti foto ke-{no} pada tanggal {tgl} tidak dapat ditampilkan.")
                        else:
                            st.warning("Belum ada foto bukti lembur yang diunggah.")
        else:
            st.info("Preview bukti lembur hanya tersedia untuk Supervisor.")

    with tab_prev_tim:
        tim_rows = []
        for e in (employees_list or []):
            eid = str(e.get("doc_id") or e.get("id") or "").strip()
            nama = str(e.get("nama") or e.get("Nama") or e.get("name") or "").strip()
            nik = _resolve_clean_nik(e, nama_val=nama, fallback_id=eid)
            is_app = bool((approvals_dict or {}).get(eid, {}).get("approved", False))
            tim_rows.append({
                "NIK": nik,
                "Nama": nama,
                "Status Approval": "APPROVED" if is_app else "PENDING",
            })

        tim_rows.sort(key=lambda r: _spv_order_key(r["NIK"], r["Nama"]))
        df_tim = _pd.DataFrame(tim_rows)
        st.dataframe(df_tim, use_container_width=True, hide_index=True)

    with tab_prev_sakit:
        import base64 as _base64

        nama_map = {}
        for emp in (employees_list or []):
            eid = str(emp.get("doc_id") or emp.get("id") or "").strip()
            nama_map[eid] = str(emp.get("nama") or emp.get("Nama") or emp.get("name") or eid)

        lampiran_sakit = []
        tanpa_lampiran = []

        for eid, tanggal_records in (records_obj or {}).items():
            for tgl, rec in (tanggal_records or {}).items():
                if not isinstance(rec, dict) or rec.get("status") != "Sakit":
                    continue

                nama = nama_map.get(str(eid), str(eid))
                b64_surat = rec.get("sick_letter_b64")

                if b64_surat:
                    lampiran_sakit.append((str(tgl), nama, str(eid), b64_surat))
                else:
                    tanpa_lampiran.append((str(tgl), nama))

        lampiran_sakit.sort(key=lambda x: (x[0], x[1]))
        tanpa_lampiran.sort(key=lambda x: (x[0], x[1]))

        c1, c2 = st.columns(2)
        c1.metric("Surat Sakit Terlampir", len(lampiran_sakit))
        c2.metric("Belum Ada Lampiran", len(tanpa_lampiran))

        if tanpa_lampiran:
            with st.expander(f"⚠️ {len(tanpa_lampiran)} Data Sakit Tanpa Lampiran", expanded=True):
                for tgl, nama in tanpa_lampiran:
                    st.warning(f"{nama} — {tgl}")

        if lampiran_sakit:
            st.caption("Buka setiap data untuk melihat dokumen surat sakit yang diunggah SC.")
            for idx, (tgl, nama, eid, b64_surat) in enumerate(lampiran_sakit):
                try:
                    image_bytes = _base64.b64decode(b64_surat)
                    with st.expander(f"{nama} — {tgl}", expanded=False):
                        st.image(
                            image_bytes,
                            caption=f"Surat sakit: {nama} | Tanggal: {tgl}",
                            use_container_width=True
                        )

                        konfirmasi_hapus = st.checkbox(
                            "Saya yakin ingin menghapus lampiran surat ini",
                            key=f"confirm_hapus_surat_{eid}_{tgl}"
                        )

                        if st.button(
                            "Hapus Lampiran Surat Sakit",
                            key=f"hapus_surat_{eid}_{tgl}",
                            type="secondary",
                            disabled=not konfirmasi_hapus,
                            use_container_width=True
                        ):
                            from database import delete_sick_letter_attachment

                            ok_del, _, err_del = safe_db_call(
                                delete_sick_letter_attachment,
                                spv_uid,
                                period_key,
                                eid,
                                tgl
                            )

                            if ok_del:
                                records_obj.get(eid, {}).get(tgl, {}).pop(
                                    "sick_letter_b64", None
                                )
                                st.success(
                                    f"Lampiran surat sakit {nama} tanggal {tgl} berhasil dihapus. "
                                    "Status tetap Sakit."
                                )
                                st.rerun()
                            else:
                                st.error(
                                    f"Gagal menghapus lampiran {nama} tanggal {tgl}: {err_del}"
                                )
                except Exception as exc:
                    st.error(f"Gagal menampilkan surat sakit {nama} ({tgl}): {exc}")
        else:
            st.info("Belum ada surat sakit dengan lampiran pada periode ini.")

    if allow_edit:
        _render_spv_preview_editor(employees_list, records_obj)
# === END_EQUISPARTA_SPV_PREVIEW_BLOCK ===








if role == "Sales Coordinator":
    tab_absen, tab_lembur, tab_sakit = st.tabs([
        "✅ Absensi Harian", "🌙 Input Lembur", "🏥 Surat Sakit"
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
        jam_opts = [
            "16:00", "16:30", "17:00", "17:30", "18:00", "18:30",
            "19:00", "19:30", "20:00", "21:00", "22:00", "23:00"
        ]
        with c_jam1:
            jam_mulai = st.selectbox("Jam Mulai", jam_opts, index=5, key="sc_jam_mulai")
        with c_jam2:
            jam_selesai = st.selectbox("Jam Selesai", jam_opts, index=10, key="sc_jam_selesai")
        alasan_lembur = st.text_input("Alasan / Kegiatan Lembur", placeholder="Contoh: meeting target / persiapan program")
        foto_lembur = st.file_uploader("Foto Bukti Lembur (Opsional)", type=["jpg", "jpeg", "png"])

        selected_emp_ids = []
        if mode_lembur == "Lembur Kolektif (Satu Tim)":
            pass  # Preview absen/lembur Sales Coordinator dinonaktifkan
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
                foto_b64 = img_file_to_b64(foto_lembur, max_dim=1100, max_base64_bytes=700 * 1024)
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
            with st.form("form_lampirkan_surat_sakit"):
                emp_sakit = st.selectbox(
                    "Pilih Nama Karyawan",
                    employees,
                    format_func=lambda e: e["nama"],
                    key="emp_sakit"
                )

                col_mulai, col_selesai = st.columns(2)
                with col_mulai:
                    tgl_mulai_sakit = st.date_input(
                        "Tanggal Mulai Sakit",
                        value=min(max(today, cutoff_dates[0]), cutoff_dates[-1]),
                        min_value=cutoff_dates[0],
                        max_value=cutoff_dates[-1],
                        key="tgl_mulai_sakit"
                    )
                with col_selesai:
                    tgl_selesai_sakit = st.date_input(
                        "Tanggal Selesai Sakit",
                        value=min(max(today, cutoff_dates[0]), cutoff_dates[-1]),
                        min_value=cutoff_dates[0],
                        max_value=cutoff_dates[-1],
                        key="tgl_selesai_sakit"
                    )

                foto_sakit = st.file_uploader(
                    "Upload Foto Surat Dokter / Izin Sakit",
                    type=["jpg", "jpeg", "png"],
                    key="foto_surat_sakit"
                )

                st.caption("Satu surat akan dilampirkan ke seluruh tanggal dalam rentang yang dipilih.")

                submit_sakit = st.form_submit_button(
                    "Lampirkan Surat Sakit",
                    type="primary",
                    use_container_width=True
                )

            if submit_sakit:
                if tgl_mulai_sakit > tgl_selesai_sakit:
                    st.error("Tanggal mulai tidak boleh melewati tanggal selesai.")
                elif not foto_sakit:
                    st.error("Pilih foto surat sakit terlebih dahulu.")
                else:
                    from datetime import timedelta

                    b64_sakit = img_file_to_b64(
                        foto_sakit,
                        max_dim=1100,
                        max_base64_bytes=700 * 1024
                    )
                    tanggal = tgl_mulai_sakit
                    berhasil = 0
                    antrean = 0

                    while tanggal <= tgl_selesai_sakit:
                        tgl_str_sakit = tanggal.isoformat()
                        skt_payload = {
                            "status": "Sakit",
                            "sick_letter_b64": b64_sakit,
                            "lembur": None
                        }

                        ok_sk, _, err_sk = safe_db_call(
                            save_attendance_record,
                            spv_uid,
                            period_key,
                            emp_sakit["doc_id"],
                            tgl_str_sakit,
                            dict(skt_payload)
                        )

                        if ok_sk:
                            st.session_state.pending_sync_queue = [
                                item for item in st.session_state.pending_sync_queue
                                if not (
                                    item.get("op_type") == "attendance"
                                    and item.get("payload", {}).get("emp_id") == emp_sakit["doc_id"]
                                    and item.get("payload", {}).get("date_str") == tgl_str_sakit
                                )
                            ]
                            st.session_state.last_sync_errors = [
                                msg for msg in st.session_state.last_sync_errors
                                if not msg.startswith(
                                    f"Gagal menyimpan surat sakit tanggal {tanggal.strftime('%d/%m/%Y')}:"
                                )
                            ]
                            berhasil += 1
                        else:
                            queue_sync_op("attendance", {
                                "spv_uid": spv_uid,
                                "period_key": period_key,
                                "emp_id": emp_sakit["doc_id"],
                                "date_str": tgl_str_sakit,
                                "data": dict(skt_payload)
                            })
                            antrean += 1
                            st.session_state.last_sync_errors.append(
                                f"Gagal menyimpan surat sakit tanggal "
                                f"{tanggal.strftime('%d/%m/%Y')}: {err_sk}"
                            )

                        tanggal += timedelta(days=1)

                    st.success(
                        f"Surat sakit diproses untuk {berhasil + antrean} hari "
                        f"({tgl_mulai_sakit.strftime('%d/%m/%Y')} s.d. "
                        f"{tgl_selesai_sakit.strftime('%d/%m/%Y')})."
                    )
                    if antrean:
                        st.warning(f"{antrean} tanggal masuk antrean sinkronisasi.")
                    st.rerun()

    # Fitur kalender libur dinonaktifkan pada akun Sales Coordinator

    render_spv_approval_preview(employees, all_records, approvals_map, allow_edit=False)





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
        st.divider()
        _render_single_employee_download_section(employees, spv_profile, cutoff_dates, all_records, holidays, approvals_map, period_key)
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

# === EQUISPARTA_BRANDED_FOOTER ===
st.markdown("""
<style>
.eq-branded-footer {
    text-align: center;
    padding: 28px 10px 14px 10px;
    margin-top: 45px;
    border-top: 1px solid rgba(120, 100, 75, 0.20);
}
.eq-branded-footer .crafted {
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 2px;
    color: #580C14;
    margin-bottom: 7px;
}
.eq-branded-footer .copyright {
    font-size: 10px;
    letter-spacing: 0.5px;
    color: #81796F;
}
</style>
<div class="eq-branded-footer">
    <div class="crafted">CRAFTED BY EKKY SYAHRUDDIN</div>
    <div class="copyright">© 2026 EQUISPARTA. All Rights Reserved.</div>
</div>
""", unsafe_allow_html=True)
# === END_EQUISPARTA_BRANDED_FOOTER ===
