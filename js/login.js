import { loginUsuario } from "./api.js";

const SESSION_KEY = "tallerNorteSession";
const form = document.querySelector("#login-form");
const errorMessage = document.querySelector("#login-error");
const passwordInput = document.querySelector("#password");
const passwordToggle = document.querySelector("#password-toggle");

try {
  const session = JSON.parse(localStorage.getItem(SESSION_KEY));
  if (session && session.token) window.location.replace("dashboard.html");
  else localStorage.removeItem(SESSION_KEY);
} catch {
  localStorage.removeItem(SESSION_KEY);
}

passwordToggle.addEventListener("click", () => {
  const shouldShow = passwordInput.type === "password";
  passwordInput.type = shouldShow ? "text" : "password";
  passwordToggle.textContent = shouldShow ? "Ocultar" : "Mostrar";
  passwordToggle.setAttribute("aria-label", shouldShow ? "Ocultar contraseña" : "Mostrar contraseña");
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMessage.textContent = "";
  const submitButton = form.querySelector('button[type="submit"]');
  const username = form.elements.username.value;
  const password = form.elements.password.value;

  if (!username.trim() || !password) {
    errorMessage.textContent = "Ingresa tu usuario y contraseña para continuar.";
    return;
  }

  submitButton.disabled = true;
  submitButton.querySelector("span").textContent = "Validando...";
  try {
    const user = await loginUsuario(username, password);
    localStorage.setItem(SESSION_KEY, JSON.stringify(user));
    window.location.assign("dashboard.html");
  } catch (error) {
    errorMessage.textContent = error instanceof Error ? error.message : "No se pudo iniciar sesión.";
  } finally {
    submitButton.disabled = false;
    submitButton.querySelector("span").textContent = "Iniciar sesión";
  }
});
