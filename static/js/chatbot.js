
document.addEventListener("DOMContentLoaded", function () {

    const widget = document.getElementById("chatbotWidget");

    if (!widget) return;

    const toggle = document.getElementById("chatbotToggle");
    const minimize = document.getElementById("chatbotMinimize");
    const windowBox = document.getElementById("chatbotWindow");
    const messages = document.getElementById("chatbotMessages");
    const form = document.getElementById("chatbotForm");
    const input = document.getElementById("chatbotInput");
    const sendButton = document.getElementById("chatbotSend");
    const suggestions = document.getElementById("chatbotSuggestions");

    // التأكد من وجود العناصر الأساسية
    if (
        !toggle ||
        !minimize ||
        !windowBox ||
        !messages ||
        !form ||
        !input ||
        !sendButton
    ) {
        console.error("Chatbot: بعض عناصر HTML المطلوبة غير موجودة.");
        return;
    }

    // فتح وإغلاق نافذة المحادثة
    function toggleChat() {
    const widget = document.getElementById("chatbotWidget");
    const chatWindow = document.getElementById("chatbotWindow");
    const toggleButton = document.getElementById("chatbotToggle");

    if (!widget || !chatWindow) {
        console.error("Chatbot elements not found!");
        return;
    }

    const isOpen = !widget.classList.contains("open");

    widget.classList.toggle("open", isOpen);

    // إظهار وإخفاء النافذة مباشرة
    chatWindow.style.setProperty(
        "display",
        isOpen ? "flex" : "none",
        "important"
    );

    chatWindow.style.setProperty(
        "visibility",
        isOpen ? "visible" : "hidden",
        "important"
    );

    chatWindow.style.setProperty(
        "opacity",
        isOpen ? "1" : "0",
        "important"
    );

    chatWindow.style.setProperty(
        "pointer-events",
        isOpen ? "auto" : "none",
        "important"
    );

    chatWindow.style.setProperty(
        "position",
        "fixed",
        "important"
    );

    chatWindow.style.setProperty(
        "z-index",
        "100000",
        "important"
    );

    if (toggleButton) {
        toggleButton.setAttribute("aria-expanded", String(isOpen));
    }

    console.log("Chatbot opened:", isOpen);

    if (isOpen) {
        const input = document.getElementById("chatbotInput");

        if (input) {
            setTimeout(() => input.focus(), 100);
        }
    }
}

    toggle.addEventListener("click", toggleChat);
    minimize.addEventListener("click", toggleChat);

    // الانتقال إلى آخر رسالة
    function scrollToBottom() {
        messages.scrollTop = messages.scrollHeight;
    }

    // إضافة رسالة إلى المحادثة
    function addMessage(text, type) {

        const message = document.createElement("div");

        message.className =
            "chatbot-message " +
            (type === "user" ? "user-message" : "bot-message");

        if (type === "bot") {

            const avatar = document.createElement("div");
            avatar.className = "message-avatar";

            const icon = document.createElement("span");
            icon.className = "material-symbols-outlined";
            icon.textContent = "smart_toy";

            avatar.appendChild(icon);
            message.appendChild(avatar);
        }

        const content = document.createElement("div");
        content.className = "message-content";

        const bubble = document.createElement("div");
        bubble.className = "message-bubble";

        // عرض النص بأمان دون تفسير HTML
        bubble.textContent = text;

        const time = document.createElement("span");
        time.className = "message-time";
        time.textContent =
            type === "user" ? "أنتِ" : "المساعد الذكي";

        content.appendChild(bubble);
        content.appendChild(time);

        message.appendChild(content);
        messages.appendChild(message);

        scrollToBottom();
    }

    // إظهار مؤشر انتظار الإجابة
    function showTyping() {

        hideTyping();

        const typing = document.createElement("div");
        typing.className = "chatbot-message bot-message";
        typing.id = "chatbotTyping";

        const avatar = document.createElement("div");
        avatar.className = "message-avatar";

        const icon = document.createElement("span");
        icon.className = "material-symbols-outlined";
        icon.textContent = "smart_toy";

        avatar.appendChild(icon);

        const indicator = document.createElement("div");
        indicator.className = "typing-indicator";

        for (let i = 0; i < 3; i++) {
            const dot = document.createElement("span");
            indicator.appendChild(dot);
        }

        typing.appendChild(avatar);
        typing.appendChild(indicator);

        messages.appendChild(typing);

        scrollToBottom();
    }

    // إخفاء مؤشر الانتظار
    function hideTyping() {

        const typing = document.getElementById("chatbotTyping");

        if (typing) {
            typing.remove();
        }
    }

    // إرسال السؤال إلى Flask
    async function sendMessage(question) {

        question = String(question || "").trim();

        if (!question || sendButton.disabled) return;

        addMessage(question, "user");

        input.value = "";
        sendButton.disabled = true;

        if (suggestions) {
            suggestions.style.display = "none";
        }

        showTyping();

        try {

            const response = await fetch("/chatbot/message", {

                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                body: JSON.stringify({
                    message: question
                })
            });

            const data = await response.json();

            hideTyping();

            if (!response.ok || !data.success) {

                addMessage(
                    data.error ||
                    "تعذر إرسال السؤال. يرجى المحاولة مرة أخرى.",
                    "bot"
                );

                return;
            }

            addMessage(
                data.answer || "لم يتم الحصول على إجابة.",
                "bot"
            );

        } catch (error) {

            hideTyping();

            addMessage(
                "حدث خطأ أثناء الاتصال بالمساعد. تأكدي من اتصال الموقع وحاولي مرة أخرى.",
                "bot"
            );

            console.error("Chatbot error:", error);

        } finally {

            sendButton.disabled = false;
            input.focus();
        }
    }

    // إرسال السؤال من النموذج
    form.addEventListener("submit", function (event) {

        event.preventDefault();

        sendMessage(input.value);
    });

    // الأسئلة المقترحة
    if (suggestions) {

        suggestions.addEventListener("click", function (event) {

            const button = event.target.closest("button[data-question]");

            if (!button) return;

            sendMessage(button.dataset.question);
        });
    }

});
