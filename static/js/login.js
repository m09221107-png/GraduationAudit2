
import { auth } from "./firebase.js";

import {
    signInWithEmailAndPassword
} from "https://www.gstatic.com/firebasejs/13.1.0/firebase-auth.js";

const loginForm = document.getElementById("login-form");
const loginMessage = document.getElementById("login-message");
const loginButton = document.getElementById("login-button");

loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    loginMessage.textContent = "";
    loginButton.disabled = true;

    const email = document.getElementById("email").value.trim();
    const password = document.getElementById("password").value;

    try {
        const userCredential = await signInWithEmailAndPassword(
            auth,
            email,
            password
        );

        const idToken = await userCredential.user.getIdToken();

        const response = await fetch("/session-login", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ idToken })
        });

        const responseText = await response.text();

        console.log("Session login status:", response.status);
        console.log("Session login response:", responseText);

        let result;

        try {
            result = JSON.parse(responseText);
        } catch {
            throw new Error(
                "السيرفر أعاد صفحة HTML بدل JSON. راجعي Console وPowerShell."
            );
        }

        if (!response.ok) {
            await auth.signOut();

            throw new Error(
                result.message || "تعذر إكمال تسجيل الدخول."
            );
        }

        window.location.href = result.redirect;

    } catch (error) {
        console.error("Login error:", error);

        const messages = {
            "auth/invalid-credential":
                "البريد الإلكتروني أو كلمة المرور غير صحيحة.",

            "auth/invalid-email":
                "يرجى إدخال بريد إلكتروني صحيح.",

            "auth/too-many-requests":
                "محاولات كثيرة. حاولي مرة أخرى لاحقًا."
        };

        loginMessage.textContent =
            messages[error.code] ||
            error.message ||
            "تعذر تسجيل الدخول. حاولي مرة أخرى.";

    } finally {
        loginButton.disabled = false;
    }
});
