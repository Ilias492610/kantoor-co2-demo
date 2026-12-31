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

const stateLabels = {
  disabled: 'Uitgeschakeld',
  'sensor-error': 'Sensorfout',
  waiting: 'Wacht op eerste meting',
  stale: 'Verouderd',
  warning: 'Tijd om te verluchten',
  live: 'Actueel'
};

function makeCard(id) {
  const card = byId('device-card').content.firstElementChild.cloneNode(true);
  card.querySelector('a').href = '/devices/' + encodeURIComponent(id) + '/settings';
  return card;
}

function updateCard(card, device) {
  const state = readingState(device);
  const last = device.last_measurement;
  const badge = card.querySelector('.badge');
  card.querySelector('h2').textContent = device.name;
  badge.textContent = stateLabels[state];
  badge.className = 'badge ' + state;
  card.querySelector('.simulation').hidden = !device.simulated && !last?.simulated;
  card.querySelector('[data-co2]').textContent = last ? numberFormat.format(last.co2_ppm) : '-';
  card.querySelector('[data-temperature]').textContent = last ? numberFormat.format(last.temp_c) : '-';
  const received = last ? 'Laatste meting op ' + dateLabel(last.received_at) : 'Nog geen meting ontvangen';
  const fault = state === 'stale' && device.last_sensor_status === 'error';
  card.querySelector('[data-received]').textContent = received + (fault ? '. De sensor gaf laatst een fout.' : '');
  card.querySelector('[data-limit]').textContent = 'CO₂-grens ' + numberFormat.format(device.co2_limit_ppm) + ' ppm';
}

function startDashboard() {
  const cards = new Map();
  const panel = byId('history');
  const historySelect = byId('history-device');
  const historyRows = byId('history-rows');
  let optionsKey = '';
  let historyRequest = 0;
  let polling = false;

  async function loadHistory(clear = false) {
    const id = historySelect.value;
    const request = ++historyRequest;
    if (clear || !id) historyRows.replaceChildren();
    if (!id) return;
    try {
      const data = await api('/devices/' + encodeURIComponent(id) + '/measurements?limit=20');
      if (request !== historyRequest) return;
      const rows = data.items.map(reading => {
        const row = element('tr');
        for (const value of [dateLabel(reading.received_at), numberFormat.format(reading.co2_ppm) + ' ppm',
          numberFormat.format(reading.temp_c) + ' °C', reading.simulated ? 'Simulatie' : 'Sensor']) {
          row.append(element('td', value));
        }
        return row;
      });
      historyRows.replaceChildren(...rows);
      byId('history-message').textContent = rows.length ? '' : 'Geen metingen in de afgelopen 24 uur.';
    } catch {
      if (request !== historyRequest) return;
      byId('history-message').textContent = 'Metingen konden niet opnieuw worden opgehaald.';
    }
  }

  async function refresh() {
    if (polling || document.hidden) return;
    polling = true;
    try {
      const {items} = await api('/devices');
      byId('dashboard-status').textContent = items.length ? '' : 'Er zijn geen meters aan je account toegewezen.';
      const ids = new Set(items.map(device => device.id));
      for (const [id, card] of cards) {
        if (!ids.has(id)) {
          card.remove();
          cards.delete(id);
        }
      }
      for (const device of items) {
        if (!cards.has(device.id)) {
          const card = makeCard(device.id);
          byId('devices').append(card);
          cards.set(device.id, card);
        }
        updateCard(cards.get(device.id), device);
      }
      const nextOptions = JSON.stringify(items.map(device => [device.id, device.name]));
      const selection = historySelect.value;
      if (optionsKey !== nextOptions) {
        historySelect.replaceChildren(...items.map(device => new Option(device.name, device.id)));
        if (ids.has(selection)) historySelect.value = selection;
        optionsKey = nextOptions;
      }
      panel.hidden = !items.length;
      await loadHistory(selection !== historySelect.value);
    } catch {
      byId('dashboard-status').textContent = 'Verbinding verbroken. De getoonde waarden zijn de laatst opgehaalde waarden.';
      byId('history-message').textContent = 'Overzicht tijdelijk niet bijgewerkt.';
      for (const card of cards.values()) {
        const badge = card.querySelector('.badge');
        badge.textContent = 'Verbinding verbroken';
        badge.className = 'badge stale';
      }
    } finally {
      polling = false;
    }
  }

  historySelect.addEventListener('change', () => loadHistory(true));
  document.addEventListener('visibilitychange', refresh);
  setInterval(refresh, 5000);
  refresh();
}

function startSettings() {
  const id = document.body.dataset.deviceId;
  const form = byId('settings-form');
  const save = form.querySelector('button');
  const limit = form.elements.limit;
  const reload = byId('reload-settings');
  let version;

  async function load() {
    save.disabled = true;
    limit.disabled = true;
    reload.disabled = true;
    setError();
    byId('settings-status').textContent = '';
    try {
      const {items} = await api('/devices');
      const device = items.find(item => item.id === id);
      if (!device) throw new Error('Deze meter is niet beschikbaar.');
      byId('settings-device').textContent = device.name;
      limit.value = device.co2_limit_ppm;
      version = device.config_version;
      limit.disabled = false;
      save.disabled = false;
    } catch (error) {
      setError(error.message);
    } finally {
      reload.disabled = false;
    }
  }

  bindForm(form, async fields => {
    byId('settings-status').textContent = '';
    reload.disabled = true;
    limit.disabled = true;
    try {
      const result = await api('/devices/' + encodeURIComponent(id) + '/config', 'PATCH', {
        version, co2_limit_ppm: Number(fields.get('limit'))
      });
      version = result.config_version;
      byId('settings-status').textContent = 'Nieuwe grens opgeslagen.';
    } finally {
      limit.disabled = false;
      reload.disabled = false;
    }
  }, error => {
    setError(error.code === 'CONFIG_CONFLICT'
      ? 'Deze instelling is gewijzigd. Haal de laatste instelling op en probeer opnieuw.'
      : error.message);
  });

  reload.addEventListener('click', load);
  load();
}

function updateDeviceForm(form, device) {
  form.querySelector('h3').textContent = device.name;
  form.elements.name.value = device.name;
  form.elements.owner_id.value = device.owner_id;
  form.elements.enabled.checked = device.enabled;

  const system = device.system;
  const contact = system?.last_contact_at ? dateLabel(system.last_contact_at) : 'nog geen';
  const count = system?.measurement_count;
  const fault = {READ_FAILED: 'sensor kon niet worden gelezen', OUT_OF_RANGE: 'meting buiten bereik'}[system?.last_sensor_error];
  form.querySelector('[data-contact]').textContent = 'Laatste contact ' + contact +
    (Number.isInteger(count) ? ' · ' + count + ' opgeslagen metingen' : '') +
    (fault ? ' · Laatste fout: ' + fault : '');
}

function makeDeviceForm(device, users) {
  const form = byId('admin-device').content.firstElementChild.cloneNode(true);
  const fields = form.elements;
  const feedback = form.querySelector('[role="status"]');
  for (const user of users) {
    fields.owner_id.add(new Option(user.email, user.id));
  }
  let saved = device;
  updateDeviceForm(form, saved);

  bindForm(form, async data => {
    const edits = {};
    const name = data.get('name').trim();
    const owner = data.get('owner_id');
    const enabled = data.has('enabled');
    if (name !== saved.name) edits.name = name;
    if (owner !== saved.owner_id) edits.owner_id = owner;
    if (enabled !== saved.enabled) edits.enabled = enabled;
    if (!Object.keys(edits).length) {
      feedback.textContent = 'Er zijn geen wijzigingen.';
      return;
    }
    feedback.textContent = '';
    const inputs = [fields.name, fields.owner_id, fields.enabled];
    inputs.forEach(input => { input.disabled = true; });
    try {
      saved = await api('/admin/devices/' + encodeURIComponent(device.id), 'PATCH', edits);
      updateDeviceForm(form, saved);
      feedback.textContent = 'Wijziging opgeslagen.';
    } finally {
      inputs.forEach(input => { input.disabled = false; });
    }
  });
  return form;
}

async function startAdmin() {
  const status = byId('admin-status');
  const deviceList = byId('admin-devices');

  bindForm(byId('account-form'), async (fields, form) => {
    const feedback = byId('account-status');
    feedback.textContent = '';
    const user = await api('/admin/users', 'POST', Object.fromEntries(fields));
    for (const select of deviceList.querySelectorAll('select[name="owner_id"]')) {
      select.add(new Option(user.email, user.id));
    }
    form.reset();
    feedback.textContent = 'Account aangemaakt.';
  });

  try {
    const [devices, users] = await Promise.all([api('/devices'), api('/admin/users')]);
    status.textContent = devices.items.length ? '' : 'Nog geen meters ingesteld.';
    deviceList.replaceChildren(...devices.items.map(device => makeDeviceForm(device, users.items)));
  } catch (error) {
    status.textContent = 'Meters en accounts konden niet worden opgehaald.';
    setError(error.message);
  }
}

byId('logout')?.addEventListener('click', async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await api('/auth/logout', 'POST', {});
    location.assign('/login');
  } catch (error) {
    setError(error.message);
    button.disabled = false;
  }
});

switch (document.body.dataset.page) {
  case 'login':
    bindForm(byId('login-form'), async (fields, form) => {
      try {
        await api('/auth/login', 'POST', Object.fromEntries(fields));
        location.assign('/dashboard');
      } finally {
        form.elements.password.value = '';
      }
    });
    break;
  case 'dashboard': startDashboard(); break;
  case 'settings': startSettings(); break;
  case 'admin': startAdmin(); break;
}
