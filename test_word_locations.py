
from pathlib import Path
from docx import Document
import win32com.client
import re

from spell_checker import check_word, suggest_corrections

BASE_DIR = Path(__file__).resolve().parent
TEST_FILE = BASE_DIR / "location_test.docx"

# إنشاء مستند تجريبي
doc = Document()

for i in range(1, 101):
    if i == 2:
        text = "هذه فقرة تجريبية تحتوي على الكلمة الخطأ الكتبا."
    elif i == 80:
        text = "This paragraph contains the misspelled word computar."
    else:
        text = f"This is test paragraph number {i}."

    doc.add_paragraph(text)

doc.save(TEST_FILE)

# فتح المستند باستخدام Microsoft Word
word = win32com.client.Dispatch("Word.Application")
word.Visible = False

document = word.Documents.Open(str(TEST_FILE.resolve()))
document.Repaginate()

print("Starting spelling and location test...")

# فحص الفقرات وتحديد مواقع الكلمات غير المعروفة
for paragraph_number in range(1, document.Paragraphs.Count + 1):
    paragraph = document.Paragraphs(paragraph_number)
    text = paragraph.Range.Text.strip()

    page_number = paragraph.Range.Information(3)

    words = re.findall(r'[\u0600-\u06FF]+|[A-Za-z]+', text)

    for item in words:
        language = "ar" if re.search(r'[\u0600-\u06FF]', item) else "en"

        if not check_word(item, language):
            suggestions = list(suggest_corrections(item, language))[:5]

            print("\nPossible spelling error:")
            print("Page:", page_number)
            print("Paragraph:", paragraph_number)
            print("Word:", item)
            print("Paragraph text:", text)
            print("Suggestions:", suggestions)

document.Close(False)
word.Quit()

print("\nTest finished.")
