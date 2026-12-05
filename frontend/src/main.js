import './style.css';
import { createApp } from 'vue';
import LoginPage from './pages/LoginPage.vue';
import RegisterPage from './pages/RegisterPage.vue';

function readJsonScript(id, fallback) {
  const el = document.getElementById(id);
  if (!el) return fallback;
  try {
    return JSON.parse(el.textContent);
  } catch {
    return fallback;
  }
}

function mountAuthPage(selector, Component) {
  const target = document.querySelector(selector);
  if (!target) return;

  const initial = readJsonScript('auth-initial-data', {});
  const serverErrors = readJsonScript('auth-server-errors', {});
  const roleChoices = readJsonScript('auth-role-choices', []);

  createApp(Component, {
    csrfToken: target.dataset.csrfToken || '',
    actionUrl: target.dataset.actionUrl || '',
    registerUrl: target.dataset.registerUrl || '',
    loginUrl: target.dataset.loginUrl || '',
    nextUrl: target.dataset.nextUrl || '',
    initial,
    serverErrors,
    roleChoices,
  }).mount(target);
}

mountAuthPage('#login-app', LoginPage);
mountAuthPage('#register-app', RegisterPage);
