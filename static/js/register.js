
import { auth } from "./firebase.js";
import {
    createUserWithEmailAndPassword,
    updateProfile
} from "https://www.gstatic.com/firebasejs/13.1.0/firebase-auth.js";

const form = document.getElementById("register-form");
const message = document.getElementById("register-message");
const button = document.getElementById("register-button");

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    message.textContent = "";

    const fullname = document.getElementById("fullname").value.trim();
    const email = document.getElementById("email").value.trim();
    const password = document.getElementById("password").value;
    const confirmPassword =
        document.getElementById("confirm-password").value;

    if (fullname.length > 150) {
        message.textContent = "الاسم الكامل طويل جدًا.";
        return;
    }

    if (password.length < 8) {
        message.textContent = "يجب أن تتكون كلمة المرور من 8 أحرف على الأقل.";
        return;
    }

    if (password !== confirmPassword) {
        message.textContent = "كلمتا المرور غير متطابقتين.";
        return;
    }

    button.disabled = true;

    try {
        const credential = await createUserWithEmailAndPassword(
            auth,
            email,
            password
        );

        await updateProfile(credential.user, {
            displayName: fullname
        });

        const idToken = await credential.user.getIdToken();

        const response = await fetch("/session-register", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                fullname,
                idToken
            })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.message || "تعذر إكمال التسجيل."
            );
        }

        window.location.href = result.redirect;

    } catch (error) {
        const messages = {
            "auth/email-already-in-use":
                "هذا البريد الإلكتروني مسجل بالفعل.",
            "auth/invalid-email":
                "يرجى إدخال بريد إلكتروني صحيح.",
            "auth/weak-password":
                "كلمة المرور ضعيفة. استخدمي 8 أحرف على الأقل."
        };

        message.textContent =
            messages[error.code] ||
            error.message ||
            "تعذر إنشاء الحساب. حاولي مرة أخرى.";

    } finally {
        button.disabled = false;
    }
});
