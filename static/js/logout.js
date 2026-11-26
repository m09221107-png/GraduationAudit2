
import { auth } from "./firebase.js";

const logoutButton = document.getElementById("logout-button");

if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
        logoutButton.disabled = true;

        try {
            const response = await fetch("/logout", {
                method: "POST"
            });

            const result = await response.json();

            if (!response.ok) {
                throw new Error("تعذر تسجيل الخروج.");
            }

            await auth.signOut();
            window.location.href = result.redirect;
        } catch (error) {
            alert("تعذر تسجيل الخروج. حاولي مرة أخرى.");
            logoutButton.disabled = false;
        }
    });
}
