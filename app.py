
import os
import re
import tempfile
import time

from functools import wraps
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from copy import deepcopy
import os
import smtplib
from email.message import EmailMessage
from chatbot_service import get_chatbot_response


from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    jsonify,
    send_file,
    abort
)

from werkzeug.utils import secure_filename
from docx import Document
from firebase_admin import auth as firebase_auth

from spell_checker import check_word, suggest_corrections, classify_word
from project_structure import check_project_structure
from ai_content_checker import analyze_content

from audit_engine import (
    load_docx,
    get_paragraph_count,
    get_document_text,
    get_active_rules,
    run_font_size_checks,
    check_font_name,
    run_font_name_checks,
    run_line_spacing_checks,
    run_page_margin_checks,
    run_paper_size_checks,
    run_font_color_checks,
    run_page_numbering_checks
)

from firebase_config import db


app = Flask(__name__)

# مفتاح الجلسة من متغيرات البيئة
app.secret_key = os.environ.get("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError(
        "يجب ضبط متغير البيئة FLASK_SECRET_KEY قبل تشغيل الموقع."
    )

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False  # للتطوير المحلي فقط
)


# ==================================================
# التحقق من تسجيل الدخول والصلاحيات
# ==================================================

def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get("uid"):
            return redirect(url_for("login"))

        return view(*args, **kwargs)

    return wrapped_view



def role_required(*required_roles):
    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):

            if not session.get("uid"):
                return redirect(url_for("login"))

            if session.get("role") not in required_roles:
                return "غير مسموح لكِ بالوصول إلى هذه الصفحة.", 403

            return view(*args, **kwargs)

        return wrapped_view

    return decorator
@app.route("/chatbot/message", methods=["POST"])
@login_required
@role_required("student")
def chatbot_message():

    try:
        data = request.get_json(silent=True) or {}

        user_message = data.get("message", "")

        if not isinstance(user_message, str):
            return jsonify({
                "success": False,
                "error": "صيغة الرسالة غير صحيحة."
            }), 400

        user_message = user_message.strip()

        if not user_message:
            return jsonify({
                "success": False,
                "error": "يرجى كتابة سؤال أولًا."
            }), 400

        if len(user_message) > 1000:
            return jsonify({
                "success": False,
                "error": "السؤال طويل جدًا. يرجى اختصاره."
            }), 400

        answer = get_chatbot_response(user_message)

        return jsonify({
            "success": True,
            "answer": answer
        }), 200

    except Exception:
        app.logger.exception(
            "حدث خطأ أثناء معالجة رسالة الشات بوت."
        )

        return jsonify({
            "success": False,
            "error": "حدث خطأ أثناء معالجة سؤالك. يرجى المحاولة مرة أخرى."
        }), 500

# ==================================================
# الصفحات الرئيسية وتسجيل الدخول
# ==================================================




def calculate_compliance_percentage(rules, results):

    supported_checks = {
        "font_size",
        "font_name",
        "line_spacing",
        "margins",
        "paper_size",
        "font_color",
        "page_numbering"
    }

    eligible_rules = {}

    for rule in rules:
        rule_id = rule.get("ruleId") or rule.get("id")
        check_type = rule.get("checkType")

        if rule_id and check_type in supported_checks:
            eligible_rules[rule_id] = rule

    failed_rules = set()
    uncheckable_rules = set()

    for result in results:
        rule_id = result.get("ruleId")
        status = result.get("status")

        if rule_id not in eligible_rules:
            continue

        if status in ("warning", "review"):
            failed_rules.add(rule_id)

        elif status == "error":
            uncheckable_rules.add(rule_id)

    # إذا وُجدت مخالفة مؤكدة، فالقاعدة غير مطابقة
    uncheckable_rules -= failed_rules

    total = len(eligible_rules)
    uncheckable = len(uncheckable_rules)

    checked_total = total - uncheckable
    not_matched = len(failed_rules)
    matched = checked_total - not_matched

    percentage = (
        round((matched / checked_total) * 100)
        if checked_total > 0 else None
    )

    # إنشاء قوائم القواعد حسب نتيجة التدقيق
    matched_rules = []
    not_matched_rules = []
    uncheckable_rules_list = []

    for rule_id, rule in eligible_rules.items():

        rule_info = {
            "ruleId": rule_id,
            "name": rule.get("name", "معيار بدون اسم"),
            "checkType": rule.get("checkType"),
            "expectedValue": rule.get("expectedValue")
        }

        if rule_id in failed_rules:
            not_matched_rules.append(rule_info)

        elif rule_id in uncheckable_rules:
            uncheckable_rules_list.append(rule_info)

        else:
            matched_rules.append(rule_info)

    print("\n--- تفاصيل احتساب نسبة المطابقة ---")

    print("القواعد المطابقة:")
    for rule in matched_rules:
        print(rule["name"])

    print("القواعد غير المطابقة:")
    for rule in not_matched_rules:
        print(rule["name"])

    print("القواعد التي تعذر فحصها:")
    for rule in uncheckable_rules_list:
        print(rule["name"])

    print("إجمالي المعايير:", total)
    print("المعايير المطابقة:", matched)
    print("المعايير غير المطابقة:", not_matched)
    print("تعذر فحصها:", uncheckable)
    print("نسبة المطابقة:", percentage)

    return {
        "percentage": percentage,
        "matched": matched,
        "not_matched": not_matched,
        "uncheckable": uncheckable,
        "total": total,
        "checked_total": checked_total,
        "matched_rules": matched_rules,
        "not_matched_rules": not_matched_rules,
        "uncheckable_rules": uncheckable_rules_list
    }




@app.route("/")
def home():
    return render_template("index.html")


@app.route("/login")
def login():
    if session.get("uid"):
        if session.get("role") in ("admin", "student"):
            return redirect(url_for("home"))

    return render_template("login.html")


@app.route("/register")
def register():
    return render_template("register.html")


# إنشاء حساب الطالب وحفظ بياناته
@app.route("/session-register", methods=["POST"])
def session_register():
    data = request.get_json(silent=True) or {}

    id_token = data.get("idToken")
    fullname = data.get("fullname", "").strip()

    if not id_token or not fullname:
        return jsonify(
            message="يرجى إدخال الاسم الكامل وإكمال التسجيل."
        ), 400

    if len(fullname) > 150:
        return jsonify(
            message="الاسم الكامل طويل جدًا."
        ), 400

    try:
        decoded_token = firebase_auth.verify_id_token(id_token)

        uid = decoded_token["uid"]
        email = decoded_token.get("email")

        if not email:
            return jsonify(
                message="تعذر التحقق من البريد الإلكتروني."
            ), 400

        user_ref = db.collection("users").document(uid)

        if user_ref.get().exists:
            return jsonify(
                message="هذا الحساب مسجل مسبقًا. انتقلي إلى تسجيل الدخول."
            ), 409

        user_ref.create({
            "uid": uid,
            "fullname": fullname,
            "email": email,
            "role": "student",
            "active": True
        })

        session.clear()
        session["uid"] = uid
        session["role"] = "student"

        return jsonify(
            redirect=url_for("dashboard")
        ), 201

    except Exception:
        app.logger.exception(
            "تعذر إكمال تسجيل حساب الطالب"
        )

        return jsonify(
            message="تعذر إكمال إنشاء الحساب. حاولي تسجيل الدخول أو أعيدي المحاولة."
        ), 500


# تسجيل الدخول وإنشاء جلسة Flask

@app.route("/session-login", methods=["POST"])
def session_login():
    data = request.get_json(silent=True) or {}
    id_token = data.get("idToken")

    if not id_token:
        return jsonify(
            message="لم يتم إرسال رمز تسجيل الدخول."
        ), 400

    try:
        decoded_token = firebase_auth.verify_id_token(id_token)
        uid = decoded_token["uid"]

        user_doc = db.collection("users").document(uid).get()

        if not user_doc.exists:
            return jsonify(
                message="الحساب غير مكتمل الإعداد. يرجى مراجعة المسؤول."
            ), 403

        user_data = user_doc.to_dict() or {}
        role = user_data.get("role")

        if role not in ("student", "admin"):
            return jsonify(
                message="دور الحساب غير صالح. يرجى مراجعة المسؤول."
            ), 403

        session.clear()
        session["uid"] = uid
        session["role"] = role

        # المسؤول ينتقل إلى الصفحة الرئيسية
        # المسؤول والطالب ينتقلان إلى الصفحة الرئيسية
        destination = url_for("home")

        

        return jsonify(
            redirect=destination
        ), 200

    except Exception:
        app.logger.exception(
            "تعذر إكمال تسجيل الدخول"
        )

        return jsonify(
            message="تعذر التحقق من الحساب. حاولي تسجيل الدخول مجددًا."
        ), 401



@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ==================================================
# لوحات التحكم
# ==================================================


@app.route("/dashboard")
@login_required
@role_required("student")
def dashboard():

    from datetime import datetime
    from google.cloud.firestore_v1 import FieldFilter, Query

    uid = session["uid"]
    print("PROFILE UID:", uid)
    print("PROFILE ROLE:", session.get("role"))

    activity_summary = {
        "uploaded_files": 0,
        "total_audits": 0,
        "in_progress": 0
    }

    audit_history = []
    latest_audit = None

    try:
        # الاستعلام الأساسي لسجلات الطالب
        base_query = (
            db.collection("audits")
            .where(filter=FieldFilter("uid", "==", uid))
        )

        # =====================================
        # 1. حساب إجمالي عمليات التدقيق
        # دون تحميل جميع السجلات
        # =====================================

        total_result = base_query.count().get()

        total_audits = total_result[0][0].value

        activity_summary["total_audits"] = total_audits

        # كل سجل تدقيق محفوظ يمثل عملية رفع ملف
        activity_summary["uploaded_files"] = total_audits

        # =====================================
        # 2. حساب العمليات قيد المعالجة
        # =====================================

        pending_query = base_query.where(
            filter=FieldFilter(
                "status",
                "in",
                ["pending", "processing", "in_progress"]
            )
        )

        pending_result = pending_query.count().get()

        activity_summary["in_progress"] = pending_result[0][0].value

        # =====================================
        # 3. جلب أحدث خمس عمليات فقط
        # =====================================

        latest_documents = (
            base_query
            .order_by("createdAt", direction=Query.DESCENDING)
            .limit(5)
            .stream()
        )

        audits = []

        for document in latest_documents:

            audit = document.to_dict()
            audit["audit_id"] = document.id

            # قراءة تاريخ التدقيق
            created_at = audit.get("createdAt")

            if isinstance(created_at, datetime):

                audit["display_date"] = created_at.strftime(
                    "%Y-%m-%d %H:%M"
                )

            elif isinstance(created_at, str):

                try:
                    parsed_date = datetime.fromisoformat(
                        created_at.replace("Z", "+00:00")
                    )

                    audit["display_date"] = parsed_date.strftime(
                        "%Y-%m-%d %H:%M"
                    )

                except (ValueError, TypeError):

                    audit["display_date"] = created_at

            else:

                audit["display_date"] = "غير محدد"

            # قراءة حالة التدقيق
            status = audit.get("status", "unknown")

            if status == "completed":

                audit["status_text"] = "مكتمل"
                audit["status_class"] = "status-completed"

            elif status in ("pending", "processing", "in_progress"):

                audit["status_text"] = "قيد المعالجة"
                audit["status_class"] = "status-pending"

            elif status == "failed":

                audit["status_text"] = "لم يكتمل"
                audit["status_class"] = "status-failed"

            else:

                audit["status_text"] = "غير محدد"
                audit["status_class"] = "status-unknown"

            # قراءة نسبة المطابقة
            compliance = audit.get("compliance")
            percentage = None

            if isinstance(compliance, (int, float)):

                percentage = compliance

            elif isinstance(compliance, dict):

                percentage = compliance.get("percentage")

                if percentage is None:
                    percentage = compliance.get(
                        "compliance_percentage"
                    )

            if isinstance(percentage, (int, float)):

                audit["compliance_percentage"] = round(percentage)

            else:

                audit["compliance_percentage"] = None

            audits.append(audit)

        # أحدث عملية تدقيق
        if audits:
            latest_audit = audits[0]

        # سجل آخر خمس عمليات
        audit_history = audits

    except Exception as e:

        print("====================================")
        print("خطأ تحميل لوحة الطالب:")
        print(type(e).__name__)
        print(str(e))
        print("====================================")

    return render_template(
        "dashboard.html",
        activity_summary=activity_summary,
        latest_audit=latest_audit,
        audit_history=audit_history
    )

# ==================================================
# الملف الشخصي للطالب
# ==================================================

@app.route("/profile", methods=["GET", "POST"])
@login_required
@role_required("student", "admin")
def profile():

    uid = session["uid"]
    user_ref = db.collection("users").document(uid)

    try:
        user_doc = user_ref.get()

        if not user_doc.exists:
            return "بيانات الحساب غير موجودة.", 404

        user_data = user_doc.to_dict() or {}
        print("PROFILE USER DATA:", user_data)

        # تحديث الاسم عند إرسال النموذج
        if request.method == "POST":

            fullname = request.form.get("fullname", "").strip()

            if not fullname:
                return render_template(
                    "profile.html",
                    user_data=user_data,
                    message="يرجى إدخال الاسم الكامل."
                )

            if len(fullname) > 150:
                return render_template(
                    "profile.html",
                    user_data=user_data,
                    message="الاسم الكامل طويل جدًا."
                )

            user_ref.update({
                "fullname": fullname
            })

            user_data["fullname"] = fullname

            return render_template(
                "profile.html",
                user_data=user_data,
                message="تم تحديث بياناتك الشخصية بنجاح."
            )

        return render_template(
            "profile.html",
            user_data=user_data
        )

    except Exception:
        app.logger.exception("تعذر تحميل الملف الشخصي")

        return render_template(
            "profile.html",
            user_data={},
            message="تعذر تحميل بيانات الملف الشخصي."
        )



@app.route("/admin/dashboard")
@login_required
@role_required("admin")
def admin_dashboard():

    from zoneinfo import ZoneInfo
    from datetime import datetime, timezone, timedelta

    # التوقيت المحلي لليبيا
    local_timezone = ZoneInfo("Africa/Tripoli")
    now = datetime.now(local_timezone)
    today = now.date()
    week_ago = today - timedelta(days=6)

    # ==========================================
    # القيم الافتراضية للإحصائيات
    # ==========================================

    statistics = {
        "total_students": 0,
        "active_students": 0,
        "inactive_students": 0,
        "total_audits": 0,
        "completed_audits": 0,
        "in_progress_audits": 0,
        "today_audits": 0,
        "week_audits": 0,
        "average_compliance": None,
        "total_rules": 0,
        "active_rules": 0,
        "inactive_rules": 0
    }

    daily_activity = []

    recent_audits = []

    statistics_error = None

    # ==========================================
    # تحويل تاريخ التدقيق إلى تاريخ قابل للمقارنة
    # ==========================================

    def parse_audit_date(value):

        if isinstance(value, datetime):
            parsed = value

        elif isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(
                    value.replace("Z", "+00:00")
                )
            except ValueError:
                return None

        else:
            return None

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(local_timezone)

    try:

        # ======================================
        # 1. إحصائيات حسابات الطلاب
        # ======================================

        users_documents = (
            db.collection("users").stream()
        )

        for document in users_documents:

            user_data = document.to_dict() or {}

            if user_data.get("role") != "student":
                continue

            statistics["total_students"] += 1

            if user_data.get("active") is True:
                statistics["active_students"] += 1
            else:
                statistics["inactive_students"] += 1

        # ======================================
        # 2. إحصائيات عمليات التدقيق
        # ======================================

        audits_documents = (
            db.collection("audits").stream()
        )

        compliance_values = []
        audits_for_display = []

        daily_counts = {
            week_ago + timedelta(days=i): 0
            for i in range(7)
        }

        for document in audits_documents:

            audit = document.to_dict() or {}

            audit["audit_id"] = document.id

            statistics["total_audits"] += 1

            # حالة التدقيق
            status = audit.get("status", "unknown")

            if status == "completed":
                statistics["completed_audits"] += 1

            elif status in (
                "pending",
                "processing",
                "in_progress"
            ):
                statistics["in_progress_audits"] += 1

            # تاريخ التدقيق
            audit_date = parse_audit_date(
                audit.get("createdAt")
            )

            if audit_date:

                audit["parsed_date"] = audit_date

                audit["display_date"] = (
                    audit_date.strftime("%Y-%m-%d %H:%M")
                )

                audit_day = audit_date.date()

                if audit_day == today:
                    statistics["today_audits"] += 1

                if week_ago <= audit_day <= today:
                    statistics["week_audits"] += 1
                    daily_counts[audit_day] += 1

            else:
                audit["parsed_date"] = None
                audit["display_date"] = "غير محدد"

            # نسبة المطابقة
            compliance = audit.get("compliance")
            percentage = None

            if isinstance(compliance, (int, float)):
                percentage = compliance

            elif isinstance(compliance, dict):
                percentage = compliance.get("percentage")

                if percentage is None:
                    percentage = compliance.get(
                        "compliance_percentage"
                    )

            if isinstance(percentage, (int, float)):
                if 0 <= percentage <= 100:
                    compliance_values.append(percentage)

            # اسم الملف
            audit["filename"] = audit.get(
                "filename",
                "ملف بدون اسم"
            )

            # تجهيز الحالة للعرض
            if status == "completed":
                audit["status_text"] = "مكتمل"
                audit["status_class"] = "status-completed"

            elif status in (
                "pending",
                "processing",
                "in_progress"
            ):
                audit["status_text"] = "قيد المعالجة"
                audit["status_class"] = "status-pending"

            elif status == "failed":
                audit["status_text"] = "لم يكتمل"
                audit["status_class"] = "status-failed"

            else:
                audit["status_text"] = "غير محدد"
                audit["status_class"] = "status-unknown"

            audit["compliance_percentage"] = (
                round(percentage)
                if isinstance(percentage, (int, float))
                else None
            )

            audits_for_display.append(audit)

        # متوسط نسب المطابقة
        if compliance_values:
            statistics["average_compliance"] = round(
                sum(compliance_values) / len(compliance_values)
            )

        # ترتيب عمليات التدقيق من الأحدث إلى الأقدم
        audits_for_display.sort(
            key=lambda item: (
                item["parsed_date"] is not None,
                item["parsed_date"] or datetime.min.replace(
                    tzinfo=timezone.utc
                )
            ),
            reverse=True
        )

        # آخر ست عمليات تدقيق
        recent_audits = audits_for_display[:6]

        # ======================================
        # 3. نشاط الموقع خلال آخر سبعة أيام
        # ======================================

        arabic_days = [
            "الاثنين",
            "الثلاثاء",
            "الأربعاء",
            "الخميس",
            "الجمعة",
            "السبت",
            "الأحد"
        ]

        for day, count in daily_counts.items():

            daily_activity.append({
                "date": day.strftime("%Y-%m-%d"),
                "day_name": arabic_days[day.weekday()],
                "count": count
            })

        max_daily_count = max(
            [item["count"] for item in daily_activity] or [0]
        )

        for item in daily_activity:
            item["bar_width"] = (
                round(item["count"] / max_daily_count * 100)
                if max_daily_count > 0
                else 0
            )

        # ======================================
        # 4. إحصائيات معايير التدقيق
        # ======================================

        rules_documents = (
            db.collection("rules").stream()
        )

        for document in rules_documents:

            rule = document.to_dict() or {}

            statistics["total_rules"] += 1

            if rule.get("isActive", True) is True:
                statistics["active_rules"] += 1
            else:
                statistics["inactive_rules"] += 1

    except Exception:
        app.logger.exception(
            "تعذر تحميل إحصائيات لوحة المسؤول"
        )

        statistics_error = (
            "تعذر تحميل بعض الإحصائيات. "
            "يرجى التحقق من اتصال Firebase."
        )

    return render_template(
        "admin_dashboard.html",
        statistics=statistics,
        daily_activity=daily_activity,
        recent_audits=recent_audits,
        statistics_error=statistics_error
    )


# ==================================================
# إدارة معايير التدقيق
# ==================================================

ALLOWED_CATEGORIES = {
    "page", "text", "headings", "paragraphs",
    "content", "references", "tables_figures", "other"
}

ALLOWED_CHECK_TYPES = {
    "font_size", "font_name", "font_color",
    "margins", "paper_size", "orientation",
    "line_spacing", "required_section",
    "title_word_count", "page_numbering",
    "reference_format"
}

ALLOWED_DOCUMENT_TYPES = {
    "final_report", "proposal"
}

ALLOWED_AUTOMATION_STATUSES = {
    "automatic", "partial"
}

ALLOWED_SEVERITIES = {"warning", "error"}


def get_all_rules():
    rules = []

    for doc in db.collection("rules").stream():
        rule = doc.to_dict() or {}
        rule["id"] = doc.id
        rules.append(rule)

    rules.sort(
        key=lambda rule: rule.get("createdAt", ""),
        reverse=True
    )

    return rules


def render_rules_page(message=None):
    try:
        rules = get_all_rules()
    except Exception:
        app.logger.exception("تعذر تحميل معايير التدقيق")
        rules = []
        message = "تعذر تحميل المعايير من Firebase."

    return render_template(
        "manage_rules.html",
        rules=rules,
        message=message
    )


def validate_rule_form(form):
    data = {
        "name": form.get("name", "").strip(),
        "documentType": form.get("documentType", "").strip(),
        "category": form.get("category", "").strip(),
        "checkType": form.get("checkType", "").strip(),
        "expectedValue": form.get("expectedValue", "").strip(),
        "sourcePage": form.get("sourcePage", "").strip(),
        "automationStatus": form.get("automationStatus", "").strip(),
        "description": form.get("description", "").strip(),
        "severity": form.get("severity", "warning").strip()
    }

    if (
        not data["name"]
        or data["documentType"] not in ALLOWED_DOCUMENT_TYPES
        or data["category"] not in ALLOWED_CATEGORIES
        or data["checkType"] not in ALLOWED_CHECK_TYPES
        or not data["expectedValue"]
        or data["automationStatus"] not in ALLOWED_AUTOMATION_STATUSES
        or data["severity"] not in ALLOWED_SEVERITIES
    ):
        return None

    if (
        len(data["name"]) > 200
        or len(data["expectedValue"]) > 500
        or len(data["description"]) > 1000
        or len(data["sourcePage"]) > 50
    ):
        return None

    return data


@app.route("/admin/rules", methods=["GET", "POST"])
@login_required
@role_required("admin")
def manage_rules():
    if request.method == "GET":
        return render_rules_page()

    data = validate_rule_form(request.form)

    if data is None:
        return render_rules_page(
            "يرجى مراجعة الحقول والتأكد من اختيار القيم الصحيحة."
        )

    try:
        rule_ref = db.collection("rules").document()
        now = datetime.now(timezone.utc).isoformat()

        rule_data = {
            **data,
            "ruleId": rule_ref.id,
            "isActive": True,
            "createdAt": now,
            "updatedAt": now,
            "createdBy": session["uid"],
            "updatedBy": session["uid"]
        }

        rule_ref.set(rule_data)
        notify_all_students(
    "إضافة معيار تدقيق جديد",
    f"تمت إضافة معيار جديد إلى قواعد التدقيق: {rule_data.get('name', 'معيار جديد')}.",
    "rules"
)

        return render_rules_page("تم حفظ المعيار بنجاح.")

    except Exception:
        app.logger.exception("تعذر حفظ معيار التدقيق")
        return render_rules_page(
            "تعذر حفظ المعيار. تحققي من اتصال Firebase."
        )


@app.route("/admin/rules/<rule_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def edit_rule(rule_id):
    rule_ref = db.collection("rules").document(rule_id)
    rule_doc = rule_ref.get()

    if not rule_doc.exists:
        return render_rules_page("المعيار المطلوب غير موجود.")

    if request.method == "POST":
        data = validate_rule_form(request.form)

        if data is None:
            return render_template(
                "edit_rule.html",
                rule={**(rule_doc.to_dict() or {}), "id": rule_id},
                message="يرجى مراجعة الحقول المدخلة."
            )

        try:
            rule_ref.update({
                **data,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
                "updatedBy": session["uid"]
            })
            notify_all_students(
    "تحديث في قواعد التدقيق",
    f"تم تحديث معيار التدقيق: {data.get('name', 'معيار التدقيق')}.",
    "rules"
)

            return redirect(url_for("manage_rules"))

        except Exception:
            app.logger.exception("تعذر تعديل معيار التدقيق")

            return render_template(
                "edit_rule.html",
                rule={**(rule_doc.to_dict() or {}), "id": rule_id},
                message="تعذر تعديل المعيار. حاولي مرة أخرى."
            )

    rule = rule_doc.to_dict() or {}
    rule["id"] = rule_id

    return render_template("edit_rule.html", rule=rule)


@app.route("/admin/rules/<rule_id>/toggle", methods=["POST"])
@login_required
@role_required("admin")
def toggle_rule(rule_id):
    rule_ref = db.collection("rules").document(rule_id)
    rule_doc = rule_ref.get()

    if not rule_doc.exists:
        return render_rules_page("المعيار المطلوب غير موجود.")

    try:
        rule = rule_doc.to_dict() or {}

        rule_ref.update({
            "isActive": not rule.get("isActive", True),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "updatedBy": session["uid"]
        })
        new_status = not rule.get("isActive", True)

        notify_all_students(
    "تحديث حالة معيار التدقيق",
    f"تم {'تفعيل' if new_status else 'تعطيل'} المعيار: {rule.get('name', 'معيار التدقيق')}.",
    "rules"
)

        return redirect(url_for("manage_rules"))

    except Exception:
        app.logger.exception("تعذر تغيير حالة المعيار")
        return render_rules_page("تعذر تغيير حالة المعيار.")


@app.route("/admin/rules/<rule_id>/delete", methods=["POST"])
@login_required
@role_required("admin")
def delete_rule(rule_id):
    rule_ref = db.collection("rules").document(rule_id)

    if not rule_ref.get().exists:
        return render_rules_page("المعيار المطلوب غير موجود.")

    try:
        rule_ref.delete()
        return redirect(url_for("manage_rules"))

    except Exception:
        app.logger.exception("تعذر حذف معيار التدقيق")
        return render_rules_page("تعذر حذف المعيار.")


# ==================================================
# إنشاء نسخة Word مع تمييز النصوص المخالفة
# ==================================================

def create_highlighted_docx(document, results):
    """إنشاء نسخة Word مع تمييز النصوص المخالفة المحددة."""
    from docx.enum.text import WD_COLOR_INDEX

    targets = {}

    for result in results:
        if result.get("check") != "font_name":
            continue

        if result.get("status") != "warning":
            continue

        paragraph_index = result.get("paragraph")
        run_index = result.get("runIndex")
        start = result.get("runStart")
        end = result.get("runEnd")

        if not all(isinstance(value, int) for value in (
            paragraph_index, run_index, start, end
        )):
            continue

        key = (paragraph_index - 1, run_index)
        targets.setdefault(key, []).append((start, end))

    for (paragraph_index, run_index), ranges in targets.items():
        if paragraph_index >= len(document.paragraphs):
            continue

        paragraph = document.paragraphs[paragraph_index]

        if run_index >= len(paragraph.runs):
            continue

        run = paragraph.runs[run_index]
        text = run.text

        if not text:
            continue

        ranges.sort()

        for start, end in ranges:
            if start < 0 or end > len(text) or start >= end:
                continue

            if start == 0 and end == len(text):
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    return document


# ==================================================
# استخراج أرقام الصفحات باستخدام Microsoft Word
# ==================================================

def get_word_page_numbers(file_path, paragraph_texts):
    """استخراج أرقام الصفحات باستخدام Microsoft Word."""
    import pythoncom
    import win32com.client

    page_numbers = {}
    word = None
    doc = None
    com_initialized = False

    def normalize_text(text):
        return " ".join(
            str(text)
            .replace("\r", " ")
            .replace("\x07", " ")
            .replace("\xa0", " ")
            .split()
        )

    try:
        pythoncom.CoInitialize()
        com_initialized = True

        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0

        doc = word.Documents.Open(
            str(Path(file_path).resolve()),
            ReadOnly=True,
            AddToRecentFiles=False
        )

        doc.Repaginate()
        word_paragraphs = doc.Paragraphs
        word_items = []

        for i in range(1, word_paragraphs.Count + 1):
            paragraph = word_paragraphs(i)
            text = normalize_text(paragraph.Range.Text)

            if text:
                page = int(paragraph.Range.Information(3))
                word_items.append((text, page))

        for index, text in enumerate(paragraph_texts, start=1):
            normalized = normalize_text(text)

            if not normalized:
                continue

            for word_text, page in word_items:
                if normalized == word_text:
                    page_numbers[index] = page
                    break

        return page_numbers

    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:
                pass

        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass

        if com_initialized:
            pythoncom.CoUninitialize()


# ==================================================
# التدقيق الإملائي
# ==================================================

def should_skip_spelling_word(word):
    """استبعاد الأنماط التي لا يناسبها الفحص الإملائي الحالي."""

    # استبعاد الروابط والبريد الإلكتروني
    if "://" in word or "@" in word:
        return True

    # استبعاد الاختصارات الإنجليزية المكتوبة بأحرف كبيرة
    if re.fullmatch(r"[A-Z]{2,}", word):
        return True

    # استبعاد الكلمات التي تحتوي على أرقام
    if re.search(r"\d", word):
        return True

    return False


def run_spelling_checks(document, page_numbers):
    """
    فحص الكلمات العربية والإنجليزية مع قياس زمن كل مرحلة.
    """

    total_start = time.perf_counter()

    results = []
    words_to_check = []
    unique_words = {}

    # المرحلة الأولى: استخراج الكلمات
    extraction_start = time.perf_counter()

    for paragraph_number, paragraph in enumerate(
        document.paragraphs,
        start=1
    ):
        text = paragraph.text.strip()

        if not text:
            continue

        if re.match(r'^\s*\[\d+\]', text):
            continue

        clean_text = re.sub(
            r'[\u064B-\u065F\u0670]',
            '',
            text
        )

        words = re.findall(
            r'[ء-ي]{2,}|[A-Za-z]+',
            clean_text
        )

        for word in words:
            if should_skip_spelling_word(word):
                continue

            language = (
                "ar"
                if re.search(r'[\u0600-\u06FF]', word)
                else "en"
            )

            words_to_check.append(
                (word, language, paragraph_number)
            )

            unique_words[(word, language)] = None

    extraction_time = time.perf_counter() - extraction_start

    app.logger.info(
        "استخراج الكلمات | الزمن: %.2f ثانية | "
        "إجمالي الكلمات: %d | الكلمات الفريدة: %d",
        extraction_time,
        len(words_to_check),
        len(unique_words)
    )

    # المرحلة الثانية: فحص الكلمات الإنجليزية
    english_start = time.perf_counter()

    english_words = [
        word
        for word, language in unique_words
        if language == "en"
    ]

    with ThreadPoolExecutor(max_workers=5) as executor:
        english_results = list(
            executor.map(
                lambda word: classify_word(word, "en"),
                english_words
            )
        )

    for word, result in zip(english_words, english_results):
        unique_words[(word, "en")] = result

    english_time = time.perf_counter() - english_start

    app.logger.info(
        "التدقيق الإنجليزي | الزمن: %.2f ثانية | "
        "عدد الكلمات الفريدة: %d",
        english_time,
        len(english_words)
    )

    # المرحلة الثالثة: فحص الكلمات العربية
    arabic_start = time.perf_counter()

    arabic_words = [
        word
        for word, language in unique_words
        if language == "ar"
    ]

    for word in arabic_words:
        try:
            unique_words[(word, "ar")] = classify_word(
                word,
                "ar"
            )
        except Exception:
            app.logger.exception(
                "تعذر فحص الكلمة العربية: %s",
                word
            )
            unique_words[(word, "ar")] = (
                "يحتاج إلى مراجعة",
                []
            )

    arabic_time = time.perf_counter() - arabic_start

    app.logger.info(
        "التدقيق العربي | الزمن: %.2f ثانية | "
        "عدد الكلمات الفريدة: %d",
        arabic_time,
        len(arabic_words)
    )

    # المرحلة الرابعة: تجهيز النتائج
    results_start = time.perf_counter()

    for word, language, paragraph_number in words_to_check:
        try:
            classification, suggestions = unique_words[
                (word, language)
            ]

            if classification == "كلمة معروفة":
                continue

            if classification == "خطأ إملائي":
                status = "error"
                message = "خطأ إملائي"
            else:
                status = "warning"
                message = "الكلمة تحتاج إلى مراجعة إملائية"

            results.append({
                "check": "spelling",
                "checkType": "spelling",
                "status": status,
                "classification": classification,
                "message": message,
                "word": word,
                "actualValue": word,
                "suggestions": suggestions,
                "paragraph": paragraph_number,
                "paragraphText": document.paragraphs[
                    paragraph_number - 1
                ].text.strip(),
                "filePage": page_numbers.get(paragraph_number)
            })

        except Exception:
            app.logger.exception(
                "تعذر تجهيز نتيجة الكلمة: %s",
                word
            )

    results_time = time.perf_counter() - results_start
    total_time = time.perf_counter() - total_start

    app.logger.info(
        "تجهيز النتائج | الزمن: %.2f ثانية | "
        "عدد الملاحظات: %d",
        results_time,
        len(results)
    )

    app.logger.info(
        "ملخص التدقيق الإملائي | العربية: %.2f ثانية | "
        "الإنجليزية: %.2f ثانية | الإجمالي: %.2f ثانية",
        arabic_time,
        english_time,
        total_time
    )

    return results


# ==================================================
# رفع الملف وتنفيذ التدقيق
# ==================================================

@app.route("/upload", methods=["GET", "POST"])
@login_required
@role_required("student")
def upload():

    if request.method == "GET":
        return render_template("upload.html")

    file = request.files.get("project_file")

    if not file or not file.filename:
        return render_template(
            "upload.html",
            message="يرجى اختيار ملف Word أولاً."
        )

    original_filename = file.filename.strip()

    print("اسم الملف المستلم:", repr(original_filename))

    if not original_filename.lower().endswith(".docx"):
        return render_template(
            "upload.html",
            message="الرجاء اختيار ملف بصيغة DOCX فقط."
        )

    temp_path = None
    content_analysis = None
    content_analysis_error = None

    try:
        # حفظ الملف مؤقتًا حتى يستطيع Microsoft Word فتحه
        fd, temp_path = tempfile.mkstemp(suffix=".docx")
        os.close(fd)

        file.save(temp_path)

        # قراءة مستند Word
        start_time = time.perf_counter()
        app.logger.info("بدأت قراءة ملف Word")

        document = load_docx(temp_path)
        paragraph_count = get_paragraph_count(document)

        app.logger.info(
            "انتهت قراءة ملف Word | عدد الفقرات: %s | الزمن: %.2f ثانية",
            paragraph_count,
            time.perf_counter() - start_time
        )

        # الاحتفاظ بنصوص الفقرات بالترتيب نفسه
        paragraph_texts = [
            paragraph.text for paragraph in document.paragraphs
        ]

        # ------------------------------------------
        # استخراج أرقام الصفحات
        # ------------------------------------------

        start_time = time.perf_counter()
        app.logger.info("بدأ استخراج أرقام الصفحات")

        page_numbers = get_word_page_numbers(
            temp_path,
            paragraph_texts
        )

        app.logger.info(
            "انتهى استخراج أرقام الصفحات: %s فقرة | الزمن: %.2f ثانية",
            len(page_numbers),
            time.perf_counter() - start_time
        )

        # ------------------------------------------
        # جلب المعايير من Firebase
        # ------------------------------------------

        start_time = time.perf_counter()
        app.logger.info("بدأ تحميل معايير التدقيق من Firebase")

        rules = get_active_rules(db, "final_report")

        app.logger.info(
            "انتهى تحميل المعايير: %s معيار | الزمن: %.2f ثانية",
            len(rules),
            time.perf_counter() - start_time
        )

        print("قواعد لون الخط:", [
            rule for rule in rules
            if rule.get("checkType") == "font_color"
        ])

        # ------------------------------------------
        # فحوصات التنسيق مع قياس زمن كل فحص
        # ------------------------------------------

        results = []
     

        # فحص عدد صفحات المشروع (تنبيه فقط)
        if page_numbers:
            total_pages = max(page_numbers.values())

            if total_pages < 50:
                results.append({
                    "type": "عدد صفحات المشروع",
                    "check": "page_count",
                    "checkType": "page_count",
                    "status": "review",
                    "message": (
                        f"تنبيه: عدد صفحات المشروع هو {total_pages} صفحة، "
                        "وهو أقل من الحد الأدنى المذكور في دليل الكلية (50 صفحة)."
                    ),
                    "actualValue": total_pages
                })

            elif total_pages > 100:
                results.append({
                    "type": "عدد صفحات المشروع",
                    "check": "page_count",
                    "checkType": "page_count",
                    "status": "review",
                    "message": (
                        f"تنبيه: عدد صفحات المشروع هو {total_pages} صفحة، "
                        "وهو يتجاوز الحد الأعلى المذكور في دليل الكلية (100 صفحة)."
                    ),
                    "actualValue": total_pages
                })

            app.logger.info("عدد صفحات المشروع: %s", total_pages)

        else:
            app.logger.warning("تعذر تحديد عدد صفحات المشروع.")

        # فحص أجزاء المشروع وترتيبها
        structure_results = check_project_structure(document)
        results.extend(structure_results)

        checks = [
            (
                "حجم الخط",
                lambda: run_font_size_checks(document, rules)
            ),
            (
                "نوع الخط",
                lambda: run_font_name_checks(document, rules)
            ),
            (
                "تباعد الأسطر",
                lambda: run_line_spacing_checks(document, rules)
            ),
            (
                "الهوامش",
                lambda: run_page_margin_checks(document, rules)
            ),
            (
                "حجم الورق",
                lambda: run_paper_size_checks(document, rules)
            ),
            (
                "لون الخط",
                lambda: run_font_color_checks(document, rules)
            ),
            (
                "ترقيم الصفحات",
                lambda: run_page_numbering_checks(
                    document,
                    rules,
                    temp_path
                )
            )
        ]

        
        for check_name, check_function in checks:
            start_time = time.perf_counter()

            app.logger.info("بدأ فحص: %s", check_name)

            check_results = check_function()
            results.extend(check_results)

            app.logger.info(
                "انتهى فحص: %s | عدد الملاحظات: %s | الزمن: %.2f ثانية",
                check_name,
                len(check_results),
                time.perf_counter() - start_time
            )

        # إضافة رقم الصفحة لملاحظات التنسيق
        for result in results:
            paragraph_index = result.get("paragraph")

            if paragraph_index is not None:
                result["filePage"] = page_numbers.get(
                    int(paragraph_index)
                )

        # ------------------------------------------
        # حساب نسبة المطابقة لمعايير التنسيق
        # ------------------------------------------

        compliance = calculate_compliance_percentage(
            rules,
            results
        )

        # حذف علامات النجاح الداخلية بعد حساب النسبة
        results = [
            result for result in results
            if not result.get("_complianceOnly")
        ]


        # ------------------------------------------
        # التدقيق الإملائي
        # ------------------------------------------

                # ------------------------------------------
        # التدقيق الإملائي التقليدي معطل مؤقتًا
        # سيتم الاعتماد على Gemini في التدقيق اللغوي
        # ------------------------------------------

        spelling_results = []

        app.logger.info(
            "تم تعطيل التدقيق الإملائي التقليدي مؤقتًا."
        )
        # ------------------------------------------
        # تحليل المحتوى الأكاديمي بالذكاء الاصطناعي
        # ------------------------------------------

        ai_start = time.perf_counter()
        app.logger.info("بدأ تحليل المحتوى الأكاديمي")

        try:
            content_analysis = analyze_content(paragraph_texts)
            app.logger.info("اكتمل تحليل المحتوى الأكاديمي")

        except Exception as error:
            content_analysis_error = str(error)
            app.logger.exception("تعذر تحليل المحتوى الأكاديمي")

        ai_duration = time.perf_counter() - ai_start

        app.logger.info(
            "انتهى تحليل المحتوى الأكاديمي | الزمن: %.2f ثانية",
            ai_duration
        )

        app.logger.info(
            "عدد ملاحظات الفحوصات: %s",
            len(results)
        )

    except Exception:
        app.logger.exception("تعذر تنفيذ تدقيق ملف Word")

        return render_template(
            "upload.html",
            message=(
                "تعذر تدقيق الملف أو استخراج أرقام الصفحات. "
                "راجعي رسالة الخطأ في الطرفية."
            )
        )

    finally:
        # حذف النسخة المؤقتة بعد الانتهاء
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                app.logger.warning(
                    "تعذر حذف الملف المؤقت: %s",
                    temp_path
                )

    # ==================================================
    # حفظ نتيجة التدقيق في Firebase
    # ==================================================

    try:
        start_time = time.perf_counter()
        app.logger.info("بدأ حفظ نتيجة التدقيق في Firebase")

        audit_ref = db.collection("audits").document()

        audit_ref.set({
            "auditId": audit_ref.id,
            "uid": session["uid"],
            "filename": original_filename,
            "status": "completed",
            "documentType": "final_report",
            "paragraphCount": paragraph_count,
            "results": results,
            "compliance": compliance,
            "issueCount": len(results),
            "contentAnalysis": content_analysis,
            "contentAnalysisError": content_analysis_error,
            "createdAt": datetime.now(
                timezone.utc
            ).isoformat()
        })
        create_notification(
    session["uid"],
    "اكتمل تدقيق ملفك",
    f"اكتمل تدقيق الملف {original_filename}، ويمكنك الآن الاطلاع على نتيجة التدقيق.",
    "audit",
    audit_ref.id
)

        app.logger.info(
            "انتهى حفظ نتيجة التدقيق في Firebase | الزمن: %.2f ثانية",
            time.perf_counter() - start_time
        )

    except Exception:
        app.logger.exception("تعذر حفظ نتيجة التدقيق")

        return render_template(
            "upload.html",
            message="تم فحص الملف، لكن تعذر حفظ النتيجة. حاولي مرة أخرى."
        )

    # ==================================================
    # عرض نتيجة التدقيق
    # ==================================================

    return redirect(url_for("results", audit_id=audit_ref.id))


# ==================================================
# صفحة نتائج التدقيق
# ==================================================


@app.route("/results")
@login_required
@role_required("student")
def results():

    audit_id = request.args.get("audit_id")

    try:
        # إذا وصلنا بمعرّف تقرير محدد
        if audit_id:
            audit_ref = db.collection("audits").document(audit_id)
            audit_doc = audit_ref.get()

            if not audit_doc.exists:
                return render_template(
                    "results.html",
                    audit=False
                )

            audit_data = audit_doc.to_dict()

            # التأكد أن التقرير يخص الطالب الحالي
            if audit_data.get("uid") != session["uid"]:
                return render_template(
                    "results.html",
                    audit=False
                )

        else:
            # جلب تقارير الطالب الحالي
            print("1 - بدء البحث عن تقارير الطالب")
            audit_docs = (
                db.collection("audits")
                .where("uid", "==", session["uid"])
                .stream()
            )
            print("2 - تم الاتصال باستعلام التقارير")

            audits = [doc.to_dict() for doc in audit_docs]
            print("3 - عدد التقارير:", len(audits))

            if not audits:
                return render_template(
                    "results.html",
                    audit=False
                )

            # اختيار أحدث تقرير
            audits.sort(
                key=lambda item: item.get("createdAt", ""),
                reverse=True
            )

            audit_data = audits[0]

        compliance = audit_data.get("compliance", {})

        return render_template(
            "results.html",
            audit=True,
            filename=audit_data.get("filename"),
            paragraph_count=audit_data.get("paragraphCount"),
            audit_id=audit_data.get("auditId"),
            results=audit_data.get("results", []),
            issue_count=audit_data.get("issueCount", 0),
            compliance=compliance,
            content_analysis=audit_data.get("contentAnalysis"),
            content_analysis_error=audit_data.get(
                "contentAnalysisError"
            )
        )

    except Exception:
        app.logger.exception("تعذر استرجاع نتائج التدقيق")

        return render_template(
            "results.html",
            audit=False,
            message="تعذر استرجاع نتائج التدقيق. حاولي مرة أخرى."
        )



# ==================================================
# دليل التنسيق
# ==================================================

@app.route("/guide")
def guide():

    print("\n========== فحص صفحة الدليل ==========")

    template = app.jinja_env.get_template("guide.html")

    print("مسار الملف المستخدم:")
    print(template.filename)

    with open(template.filename, "r", encoding="utf-8") as file:
        source = file.read()

    print("\nفحص الملف المحفوظ:")
    print("بطاقة الدليل:", "official-guide-card" in source)
    print("زر الرجوع:", "guide-top-navigation" in source)

    app.jinja_env.cache.clear()

    html = render_template("guide.html")

    print("\nفحص الصفحة الناتجة:")
    print("بطاقة الدليل:", "official-guide-card" in html)
    print("زر الرجوع:", "guide-top-navigation" in html)

    print("====================================\n")

    return html

# ==================================================
# نظام الإشعارات - إضافة جديدة دون تغيير الكود السابق
# ==================================================

def send_notification_email(uid, title, message):
    """إرسال إشعار بالبريد الإلكتروني إلى الطالب."""

    try:
        # بيانات البريد المرسل
        sender_email = os.environ.get("SMTP_EMAIL")
        app_password = os.environ.get("SMTP_APP_PASSWORD")

        if not sender_email or not app_password:
            app.logger.warning("بيانات البريد الإلكتروني غير مكتملة.")
            return

        # جلب بيانات الطالب من Firebase
        user_doc = db.collection("users").document(uid).get()

        if not user_doc.exists:
            app.logger.warning("حساب الطالب غير موجود.")
            return

        user_data = user_doc.to_dict() or {}

        # استخراج بريد الطالب
        recipient_email = user_data.get("email")

        if not recipient_email:
            app.logger.warning("لا يوجد بريد إلكتروني مسجل للطالب.")
            return

        # تجهيز الرسالة
        email_message = EmailMessage()
        email_message["Subject"] = title
        email_message["From"] = sender_email
        email_message["To"] = recipient_email

        email_message.set_content(
            f"""
مرحبًا،

{title}

{message}

يمكنك تسجيل الدخول إلى موقع تدقيق مشاريع التخرج
للاطلاع على التفاصيل.

مع تحيات
موقع تدقيق ملفات مشاريع التخرج
"""
        )

        # إرسال البريد
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.starttls()
            server.login(
                sender_email,
                app_password.replace(" ", "")
            )
            server.send_message(email_message)

        app.logger.info(
            "تم إرسال إشعار البريد الإلكتروني بنجاح."
        )

    except Exception:
        app.logger.exception(
            "تعذر إرسال إشعار البريد الإلكتروني."
        )


def create_notification(uid, title, message, notification_type="info", audit_id=None):
    """إنشاء إشعار لمستخدم واحد."""

    try:
        notification_data = {
            "uid": uid,
            "title": title,
            "message": message,
            "type": notification_type,
            "isRead": False,
            "createdAt": datetime.now(timezone.utc).isoformat()
        }

        if audit_id:
            notification_data["auditId"] = audit_id

        # حفظ الإشعار داخل Firebase
        db.collection("notifications").add(notification_data)

        # إرسال إشعار البريد الإلكتروني
        try:
            send_notification_email(uid, title, message)
        except Exception:
            app.logger.exception("تعذر إرسال إشعار البريد الإلكتروني.")

    except Exception:
        app.logger.exception("تعذر إنشاء الإشعار")



def notify_all_students(title, message, notification_type="rules"):
    """إرسال إشعار إلى حسابات الطلاب النشطة."""

    try:
        students = (
            db.collection("users")
            .where("role", "==", "student")
            .where("active", "==", True)
            .stream()
        )

        for student in students:
            create_notification(
                student.id,
                title,
                message,
                notification_type
            )

    except Exception:
        app.logger.exception("تعذر إرسال إشعارات تحديث المعايير")


@app.context_processor
def inject_unread_notifications_count():
    """إظهار عدد الإشعارات غير المقروءة في صفحات الطالب."""

    unread_count = 0

    if session.get("uid") and session.get("role") == "student":
        try:
            notifications = (
                db.collection("notifications")
                .where("uid", "==", session["uid"])
                .where("isRead", "==", False)
                .stream()
            )

            unread_count = sum(1 for _ in notifications)

        except Exception:
            app.logger.exception("تعذر حساب الإشعارات غير المقروءة")

    return {
        "unread_notifications_count": unread_count
    }


@app.route("/notifications")
@login_required
@role_required("student")
def student_notifications():

    try:
        documents = (
            db.collection("notifications")
            .where("uid", "==", session["uid"])
            .stream()
        )

        notifications = []

        for document in documents:
            item = document.to_dict() or {}
            item["notification_id"] = document.id
            notifications.append(item)

        notifications.sort(
            key=lambda item: item.get("createdAt", ""),
            reverse=True
        )

        return render_template(
            "notifications.html",
            notifications=notifications
        )

    except Exception:
        app.logger.exception("تعذر تحميل الإشعارات")

        return render_template(
            "notifications.html",
            notifications=[],
            message="تعذر تحميل الإشعارات حاليًا."
        )


@app.route("/notifications/<notification_id>/read", methods=["POST"])
@login_required
@role_required("student")
def mark_notification_read(notification_id):

    notification_ref = (
        db.collection("notifications").document(notification_id)
    )

    try:
        notification_doc = notification_ref.get()

        if not notification_doc.exists:
            abort(404)

        notification_data = notification_doc.to_dict() or {}

        if notification_data.get("uid") != session["uid"]:
            abort(403)

        notification_ref.update({
            "isRead": True
        })

        return redirect(url_for("student_notifications"))

    except Exception:
        app.logger.exception("تعذر تحديث حالة الإشعار")
        return redirect(url_for("student_notifications"))


@app.route("/notifications/read-all", methods=["POST"])
@login_required
@role_required("student")
def mark_all_notifications_read():

    try:
        documents = (
            db.collection("notifications")
            .where("uid", "==", session["uid"])
            .where("isRead", "==", False)
            .stream()
        )

        for document in documents:
            document.reference.update({
                "isRead": True
            })

    except Exception:
        app.logger.exception("تعذر تحديد جميع الإشعارات كمقروءة")

    return redirect(url_for("student_notifications"))
# ==================================================
# تشغيل الموقع
# ==================================================

if __name__ == "__main__":
    app.run(debug=True)
