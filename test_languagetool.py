import language_tool_python

print("بدء اختبار التدقيق اللغوي...", flush=True)

try:
    with language_tool_python.LanguageToolPublicAPI('ar') as tool:

        text = """
        هذا المشروع يهدف إلى تحسسسسين جودة التنسيق.
        تسعى الجامعه إلى تطوير انظمه حديثه.
        """

        matches = tool.check(text)

        print("\nعدد الملاحظات:", len(matches))

        for match in matches:
            print("-------------------------")
            print("النص:", match.context)
            print("الرسالة:", match.message)
            print("الاقتراحات:", match.replacements)

except Exception as e:
    print("حدث خطأ:", type(e).__name__)
    print(str(e))