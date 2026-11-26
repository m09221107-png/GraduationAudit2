
from pathlib import Path
import re
from difflib import SequenceMatcher
import win32com.client

from spell_checker import check_word, suggest_corrections

BASE_DIR = Path(__file__).resolve().parent
TEST_FILE = BASE_DIR / "real_test.docx"


def should_skip_word(word):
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


def classify_word(word, language):
    if check_word(word, language):
        return "كلمة معروفة", []

    suggestions = list(
        suggest_corrections(word, language)
    )[:5]

    return "تحتاج إلى مراجعة", suggestions

if not TEST_FILE.exists():
    raise FileNotFoundError(
        "لم يتم العثور على ملف real_test.docx"
    )


word_app = win32com.client.Dispatch("Word.Application")
word_app.Visible = False

document = None

try:
    document = word_app.Documents.Open(
        str(TEST_FILE.resolve())
    )

    document.Repaginate()

    print("بدأ فحص الملف...")
    print("عدد الفقرات:", document.Paragraphs.Count)

    for paragraph_number in range(
        1, document.Paragraphs.Count + 1
    ):

        paragraph = document.Paragraphs(paragraph_number)
        text = paragraph.Range.Text.strip()

        if not text:
            continue

        # تجاهل فقرات المراجع التي تبدأ برقم بين أقواس مربعة
        if re.match(r'^\s*\[\d+\]', text):
            continue

        # استخراج رقم الصفحة
        page_number = paragraph.Range.Information(3)

        # إزالة التشكيل العربي
        clean_text = re.sub(
            r'[\u064B-\u065F\u0670]',
            '',
            text
        )

        # استخراج الكلمات العربية والإنجليزية
        words = re.findall(
            r'[ء-ي]{2,}|[A-Za-z]+',
            clean_text
        )

        for item in words:

            # تجاهل الأنماط غير المناسبة للفحص
            if should_skip_word(item):
                continue

            # تحديد لغة الكلمة
            language = (
                "ar"
                if re.search(r'[\u0600-\u06FF]', item)
                else "en"
            )

            # تصنيف الكلمة
            status, suggestions = classify_word(
                item, language
            )

            # عدم عرض الكلمات المعروفة
            if status == "كلمة معروفة":
                continue

            # عرض نتائج الفحص
            print("\n-------------------------")
            print("الحالة:", status)
            print("الصفحة:", page_number)
            print("الفقرة:", paragraph_number)
            print("الكلمة:", item)
            print("النص:", text)
            print("الاقتراحات:", suggestions)

    print("\nانتهى الفحص.")

finally:
    if document is not None:
        document.Close(False)

    word_app.Quit()
