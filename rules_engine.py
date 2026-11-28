from datetime import date, timedelta

HARI_INDO = {
    0: "SENIN", 1: "SELASA", 2: "RABU", 3: "KAMIS",
    4: "JUMAT", 5: "SABTU", 6: "MINGGU"
}

BULAN_INDO = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember"
}

def generate_cutoff_dates(end_year: int, end_month: int):
    if end_month == 1:
        start_year, start_month = end_year - 1, 12
    else:
        start_year, start_month = end_year, end_month - 1

    start_date = date(start_year, start_month, 16)
    end_date = date(end_year, end_month, 15)

    days = []
    curr = start_date
    while curr <= end_date:
        days.append(curr)
        curr += timedelta(days=1)
    return days

def calculate_sim_allowance(emp: dict, cutoff_dates: list, emp_records: dict, holidays: dict):
    jabatan = emp.get("jabatan", "").strip().lower()
    rows_tunjangan = []
    rows_lembur = []
    missing_sick_letters = []

    for d in cutoff_dates:
        d_str = d.isoformat()
        next_d_str = (d + timedelta(days=1)).isoformat()
        weekday = d.weekday()
        is_sunday = (weekday == 6)
        holiday_desc = holidays.get(d_str)
        is_saturday_holiday = (weekday == 4 and (next_d_str in holidays))

        rec = emp_records.get(d_str, {})
        status = rec.get("status", "Libur" if (is_sunday or holiday_desc) else "Hadir")
        lembur = rec.get("lembur", None)

        if status == "Sakit" and not rec.get("sick_letter_b64"):
            missing_sick_letters.append(f"{d.day} {BULAN_INDO[d.month]}")

        col_d_motor = None
        col_e_makan_lembur = None
        col_f_luar_kota = None
        col_g_honor_harian = None
        col_h_tunj_makan = None
        is_row_shaded = is_sunday or bool(holiday_desc)
        is_present = status in ("Hadir", "Telat")

        if "task force" in jabatan or "ritel" in jabatan:
            if holiday_desc and not is_sunday:
                if is_present:
                    col_g_honor_harian = 1
                else:
                    col_d_motor = holiday_desc
            elif not is_sunday and is_present:
                col_d_motor = 1
                if lembur:
                    col_e_makan_lembur = 1

        elif "coordinator" in jabatan or jabatan == "sc":
            if holiday_desc and not is_sunday:
                if is_present:
                    col_g_honor_harian = 1
                else:
                    col_d_motor = holiday_desc
            elif not is_sunday and is_present:
                col_d_motor = 1
                col_h_tunj_makan = 2 if lembur else 1

        elif "wholesale" in jabatan or "wss" in jabatan:
            if not is_sunday and is_present:
                if weekday == 0 or weekday == 5 or is_saturday_holiday:
                    col_f_luar_kota = 2
                else:
                    col_f_luar_kota = 3
                if holiday_desc:
                    col_g_honor_harian = 1
            elif holiday_desc and not is_sunday and not is_present:
                col_d_motor = holiday_desc

        if lembur and is_present and not ("wholesale" in jabatan or "wss" in jabatan):
            rows_lembur.append({
                "hari": HARI_INDO[weekday],
                "date_obj": d,
                "date_str": d.strftime("%d/%m/%Y"),
                "start": lembur.get("start", ""),
                "end": lembur.get("end", ""),
                "reason": lembur.get("reason", ""),
                "photo_b64": lembur.get("photo_b64")
            })

        rows_tunjangan.append({
            "tanggal": d.day,
            "bulan": BULAN_INDO[d.month],
            "date_obj": d,
            "is_shaded": is_row_shaded,
            "col_d": col_d_motor,
            "col_e": col_e_makan_lembur,
            "col_f": col_f_luar_kota,
            "col_g": col_g_honor_harian,
            "col_h": col_h_tunj_makan,
            "sick_letter_b64": rec.get("sick_letter_b64") if status == "Sakit" else None
        })

    return rows_tunjangan, rows_lembur, missing_sick_letters

def calculate_driver_sos_allowance(emp: dict, cutoff_dates: list, emp_records: dict, holidays: dict):
    TARIF = 17500
    weeks = []
    first_day = cutoff_dates[0]
    days_since_sunday = (first_day.weekday() + 1) % 7
    week_start = first_day - timedelta(days=days_since_sunday)

    cutoff_set = set(cutoff_dates)
    last_day = cutoff_dates[-1]

    curr_sunday = week_start
    while curr_sunday <= last_day:
        week_days = []
        for offset in range(7):
            d = curr_sunday + timedelta(days=offset)
            d_str = d.isoformat()
            next_d_str = (d + timedelta(days=1)).isoformat()
            in_period = d in cutoff_set
            holiday_desc = holidays.get(d_str)
            is_saturday_holiday = (offset == 5 and (next_d_str in holidays))

            rec = emp_records.get(d_str, {})
            status = rec.get("status", "Libur" if (offset == 0 or holiday_desc) else "Hadir")
            is_present = in_period and (status in ("Hadir", "Telat"))

            tempat = ""
            pagi = siang = malam = None

            if not in_period:
                tempat = ""
            elif offset == 0:
                tempat = "Libur"
            elif holiday_desc and not is_present:
                tempat = holiday_desc
            elif is_present:
                if offset == 1:
                    tempat = "Jambi-Palembang"
                    siang = malam = TARIF
                elif offset == 6 or is_saturday_holiday:
                    tempat = "Palembang-Jambi"
                    pagi = siang = TARIF
                else:
                    tempat = "Palembang"
                    pagi = siang = malam = TARIF
            else:
                tempat = status

            week_days.append({
                "date_obj": d,
                "in_period": in_period,
                "tempat": tempat,
                "pagi": pagi,
                "siang": siang,
                "malam": malam
            })
        weeks.append(week_days)
        curr_sunday += timedelta(days=7)

    return weeks