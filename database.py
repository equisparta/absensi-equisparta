import firebase_admin
from firebase_admin import credentials, firestore
import streamlit as st
import json
import os

def init_db():
    if not firebase_admin._apps:
        if os.path.exists("firebase_key.json"):
            cred = credentials.Certificate("firebase_key.json")
        elif (os.path.exists(".streamlit/secrets.toml") and "firebase" in st.secrets):
            key_dict = json.loads(st.secrets["firebase"]["certificate"])
            cred = credentials.Certificate(key_dict)
        else:
            raise FileNotFoundError("File firebase_key.json tidak ditemukan!")
        firebase_admin.initialize_app(cred)
    return firestore.client()

db = init_db()

def get_supervisor_profile(spv_uid):
    doc = db.collection("supervisors").document(spv_uid).get()
    return doc.to_dict() if doc.exists else None

def save_supervisor_profile(spv_uid, data):
    db.collection("supervisors").document(spv_uid).set(data, merge=True)

def get_employees(spv_uid, include_inactive=False):
    query = db.collection("employees").where("spv_uid", "==", spv_uid)
    docs = query.stream()
    result = []
    for d in docs:
        item = d.to_dict()
        item["doc_id"] = d.id
        if include_inactive or item.get("is_active", True):
            result.append(item)
    return sorted(result, key=lambda x: x.get("nama", ""))

def save_employee(emp_id, data):
    db.collection("employees").document(emp_id).set(data, merge=True)

def deactivate_employee(emp_id):
    db.collection("employees").document(emp_id).update({"is_active": False})

def delete_employee_permanent(emp_id):
    db.collection("employees").document(emp_id).delete()

def get_holidays(spv_uid, period_key):
    doc_id = f"{spv_uid}_{period_key}"
    doc = db.collection("holidays").document(doc_id).get()
    return doc.to_dict().get("dates", {}) if doc.exists else {}

def save_holidays(spv_uid, period_key, dates_dict):
    doc_id = f"{spv_uid}_{period_key}"
    db.collection("holidays").document(doc_id).set({
        "spv_uid": spv_uid,
        "period_key": period_key,
        "dates": dates_dict
    })

def get_attendance_period(spv_uid, period_key):
    docs = (
        db.collection("attendance")
        .where("spv_uid", "==", spv_uid)
        .where("period_key", "==", period_key)
        .stream()
    )
    records = {}
    for d in docs:
        data = d.to_dict()
        emp_id = data["emp_id"]
        tgl = data["date_str"]
        records.setdefault(emp_id, {})[tgl] = data
    return records

def save_attendance_record(spv_uid, period_key, emp_id, date_str, payload):
    doc_id = f"{spv_uid}_{period_key}_{emp_id}_{date_str}"
    payload.update({
        "spv_uid": spv_uid,
        "period_key": period_key,
        "emp_id": emp_id,
        "date_str": date_str
    })
    db.collection("attendance").document(doc_id).set(payload, merge=True)

def get_approvals(spv_uid, period_key):
    doc_id = f"{spv_uid}_{period_key}"
    doc = db.collection("approvals").document(doc_id).get()
    return doc.to_dict().get("approved_map", {}) if doc.exists else {}

def set_approval(spv_uid, period_key, emp_id, is_approved, note=""):
    doc_id = f"{spv_uid}_{period_key}"
    ref = db.collection("approvals").document(doc_id)
    doc = ref.get()
    approved_map = doc.to_dict().get("approved_map", {}) if doc.exists else {}
    if is_approved:
        approved_map[emp_id] = {"approved": True, "note": note}
    else:
        approved_map.pop(emp_id, None)
    ref.set({"spv_uid": spv_uid, "period_key": period_key, "approved_map": approved_map})
