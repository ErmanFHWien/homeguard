// Posts the password as JSON (no form library needed) and redirects on success.
document.getElementById("login").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = document.getElementById("err");
  err.textContent = "";
  const res = await fetch("/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: document.getElementById("pw").value }),
  });
  if (res.ok) {
    location.href = "/";
  } else if (res.status === 429) {
    err.textContent = "Zu viele Versuche. Bitte kurz warten.";
  } else {
    err.textContent = "Falsches Passwort.";
  }
});
