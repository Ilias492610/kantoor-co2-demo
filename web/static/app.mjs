import {readingState} from './dashboard-state.mjs';

const byId = id => document.getElementById(id);
const dateFormat = new Intl.DateTimeFormat('nl-BE', {dateStyle: 'short', timeStyle: 'medium'});
const numberFormat = new Intl.NumberFormat('nl-BE', {maximumFractionDigits: 1});

function dateLabel(value) {
  return value ? dateFormat.format(new Date(value)) : 'Nog geen meting';
}

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function setError(text = '') {
  const alert = byId('page-error');
  alert.textContent = text;
  alert.hidden = !text;
}

class ApiError extends Error {
  constructor(error) {
    super(error?.message || 'De aanvraag is mislukt.');
    this.code = error?.code;
  }
}

async function api(path, method = 'GET', body) {
  const headers = {'Accept': 'application/json'};
  if (method !== 'GET') {
    const cookie = document.cookie.split('; ').find(value => value.startsWith('csrf_token='));
    headers['Content-Type'] = 'application/json';
    if (cookie) headers['X-CSRF-Token'] = decodeURIComponent(cookie.slice('csrf_token='.length));
  }
  const response = await fetch('/api/v1' + path, {
    method, headers, credentials: 'same-origin', cache: 'no-store',
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && document.body.dataset.page !== 'login') location.assign('/login');
    throw new ApiError(data?.error);
  }
  return data;
}

function bindForm(form, onSubmit, onError = error => setError(error.message)) {
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"], button:not([type])');
    if (button.disabled) return;
    button.disabled = true;
    setError();
    try {
      await onSubmit(new FormData(form), form);
    } catch (error) {
      onError(error);
    } finally {
      button.disabled = false;
    }
  });
}
