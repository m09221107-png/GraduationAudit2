import os
from google import genai

print("بدء اختبار Gemini...", flush=True)

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("المفتاح غير موجود")
else:
    try:
        client = genai.Client(api_key=api_key)

        print("جاري الاتصال...", flush=True)

        response = client.interactions.create(
            model="gemini-3.8-flash",
            input="اكتب جملة قصيرة عن مشاريع التخرج في تقنية المعلومات."
        )

        print("نجح الاتصال بـ Gemini API", flush=True)
        print(response.output_text, flush=True)

    except Exception as e:
        print("فشل الاختبار:", type(e).__name__, flush=True)
        print(str(e), flush=True)