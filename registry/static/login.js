"use strict";
document.documentElement.dataset.theme = localStorage.getItem("theme") ||
  (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("login");
  const button = form.querySelector("button");
  const error = document.getElementById("login-error");
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    button.textContent = "正在登录…";
    error.hidden = true;
    try {
      // Only the login endpoint needs credentials. Caddy verifies them and
      // strips the header before forwarding the request to the session issuer.
      const {username, password} = form.elements;
      const bytes = new TextEncoder().encode(username.value + ":" + password.value);
      const response = await fetch(form.action, {
        method: "POST", mode: "same-origin", redirect: "error", cache: "no-store",
        headers: {Authorization: "Basic " + btoa(String.fromCharCode(...bytes))}
      });
      if (response.status === 204) {
        location.reload();
        return;
      }
      error.textContent = response.status === 401 ? "用户名或密码不正确，请重试。" : "登录失败，请检查站点配置。";
      password.select();
    } catch {
      error.textContent = "无法连接到服务，请稍后重试。";
    }
    error.hidden = false;
    button.disabled = false;
    button.textContent = "登录";
  });
});
