'use strict';

const byId = (id) => document.getElementById(id);
const setText = (id, text) => { byId(id).textContent = text; };
const field = (value) => typeof value === 'string' && value.length ? value.slice(0, 256) : null;
const display = (value) => field(value) ?? 'Unavailable';
const responseList = byId('responses');
const tokenInput = byId('token');
const configured = document.body.dataset.experiments === 'enabled';
let experimentMissing = false;
let experimentBusy = false;
let readiness = null;

async function api(path, options = {}) {
  const controller = new AbortController();
  const start = performance.now();
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch(path, {
      cache: 'no-store', credentials: 'same-origin', redirect: 'error', ...options,
      headers: { Accept: 'application/json', ...options.headers }, signal: controller.signal,
    });
    let data = null;
    if (response.headers.get('Content-Type')?.includes('application/json')) {
      try {
        const body = await response.json();
        if (body && typeof body === 'object' && !Array.isArray(body)) data = body;
      } catch (error) {
        if (controller.signal.aborted) throw error;
      }
    }
    return {
      ok: response.ok && data !== null, status: response.status, data,
      requestId: response.headers.get('X-Request-ID'), latency: performance.now() - start,
      message: response.ok && data === null ? 'Unexpected response format' : null,
    };
  } catch {
    return { ok: false, status: null, latency: performance.now() - start,
      message: controller.signal.aborted ? 'Request timed out' : 'Network error' };
  } finally {
    clearTimeout(timeout);
  }
}

function badge(id, label, tone) {
  setText(id, label);
  byId(id).dataset.tone = tone;
}

function elapsed(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return 'Unavailable';
  const total = Math.floor(seconds);
  const days = Math.floor(total / 86400);
  const hours = Math.floor(total / 3600) % 24;
  const minutes = Math.floor(total / 60) % 60;
  if (days) return `${days}d ${hours}h`;
  if (hours) return `${hours}h ${minutes}m`;
  return minutes ? `${minutes}m ${total % 60}s` : `${total}s`;
}

function latency(result) {
  return `${result.latency.toFixed(1)} ms`;
}

function addResponse(action, result, details = {}) {
  const now = new Date();
  const item = document.createElement('li');
  const disclosure = document.createElement('details');
  const summary = document.createElement('summary');
  const timestamp = document.createElement('time');
  const label = document.createElement('span');
  const status = document.createElement('span');
  const body = document.createElement('pre');
  timestamp.dateTime = now.toISOString();
  timestamp.textContent = now.toLocaleTimeString(undefined, { hour12: false });
  label.textContent = action;
  status.className = 'result-status';
  status.dataset.tone = result.ok ? 'good' : 'bad';
  status.textContent = result.status ?? result.message;
  body.textContent = JSON.stringify({
    status: result.status, latency: latency(result), requestId: field(result.requestId),
    ...details, ...(result.message ? { message: result.message } : {}),
  }, null, 2);
  summary.append(timestamp, label, status);
  disclosure.append(summary, body);
  item.append(disclosure);
  responseList.prepend(item);
  if (responseList.children.length > 25) responseList.lastElementChild.remove();
  byId('console-empty').hidden = true;
  byId('clear').disabled = false;
  setText('console-announcement', `${action} · ${status.textContent}`);
}

const probes = {
  health: { path: '/healthz', expected: 'ok', success: 'Healthy', failure: 'Unhealthy' },
  ready: { path: '/readyz', expected: 'ready', success: 'Ready', failure: 'Not ready' },
};

async function checkProbe(id, record = false) {
  const button = byId(id);
  if (button.disabled) return;
  button.disabled = true;
  const probe = probes[id];
  try {
    const result = await api(probe.path);
    const success = result.ok && result.data.status === probe.expected;
    const label = success ? probe.success : result.message ? 'Unavailable' : probe.failure;
    const tone = success ? 'good' : result.message ? 'warning' : 'bad';
    badge(`${id}-state`, label, tone);
    if (id === 'ready') {
      readiness = success;
      setText('deployment-label', label);
      byId('deployment-status').dataset.tone = tone;
      updateExperimentControls();
    }
    if (record) addResponse(`GET ${probe.path}`, { ...result, ok: success }, {
      result: label, probeStatus: field(result.data?.status),
    });
  } finally {
    button.disabled = false;
  }
}

async function refreshOverview() {
  const button = byId('refresh');
  if (button.disabled) return;
  button.disabled = true;
  try {
    const [runtimeResult, versionResult] = await Promise.all([
      api('/api/runtime'), api('/version'), checkProbe('health'), checkProbe('ready'),
    ]);
    const runtime = runtimeResult.ok ? runtimeResult.data : {};
    const version = versionResult.ok ? versionResult.data : {};
    setText('platform', display(runtime.platform));
    setText('environment', display(runtime.environment));
    setText('release', display(version.version));
    setText('uptime', elapsed(runtime.uptimeSeconds));
    setText('hostname', display(runtime.hostname));
    const identity = [field(runtime.instanceId), field(runtime.podName)].filter(Boolean);
    setText('instance', identity.length ? identity.join(' / ') : 'Unavailable');
    setText('region', display(runtime.region));
    setText('zone', display(runtime.availabilityZone));
    setText('revision', display(version.gitSha));
    setText('release-source', version.hostname && version.hostname !== runtime.hostname
      ? `· reported by ${display(version.hostname)}` : '');
    const failures = [runtimeResult.ok ? null : '/api/runtime', versionResult.ok ? null : '/version'].filter(Boolean);
    byId('snapshot-error').hidden = failures.length === 0;
    setText('snapshot-error', failures.length ? `Could not load ${failures.join(' and ')}. Try refreshing the overview.` : '');
  } finally {
    button.disabled = false;
  }
}

async function sendRequest() {
  const button = byId('send');
  button.disabled = true;
  setText('responding-instance', 'Sending…');
  for (const id of ['request-id', 'routing-status', 'latency']) setText(id, '—');
  try {
    const result = await api('/api/runtime');
    const data = result.ok ? result.data : {};
    setText('responding-instance', display(data.respondingInstance));
    setText('request-id', display(data.requestId ?? result.requestId));
    setText('routing-status', result.status ?? result.message);
    setText('latency', latency(result));
    addResponse('GET /api/runtime', result, {
      respondingInstance: field(data.respondingInstance), hostname: field(data.hostname),
      instanceId: field(data.instanceId), podName: field(data.podName),
    });
  } finally {
    button.disabled = false;
  }
}

const experimentControls = {
  cpu: { input: 'duration', param: 'durationMs' },
  logs: { input: 'count', param: 'count' },
};

function validInput(input) {
  return input.value !== '' && input.validity.valid;
}

function updateExperimentControls() {
  const available = configured && !experimentMissing && readiness === true;
  const canSend = available && !experimentBusy && /^[A-Za-z0-9._~+/=-]{32,256}$/.test(tokenInput.value);
  byId('experiment-inputs').disabled = !available || experimentBusy;
  for (const [id, control] of Object.entries(experimentControls)) {
    byId(id).disabled = !canSend || !validInput(byId(control.input));
  }
  if (!configured) badge('experiment-state', 'Disabled', 'neutral');
  else if (experimentBusy) badge('experiment-state', 'Running', 'warning');
  else if (available) badge('experiment-state', 'Enabled', 'good');
  else badge('experiment-state', readiness === null ? 'Checking' : 'Unavailable', 'warning');
}

async function runExperiment(id) {
  if (byId(id).disabled) return;
  const control = experimentControls[id];
  const input = byId(control.input);
  const authorization = `Bearer ${tokenInput.value}`;
  tokenInput.value = '';
  experimentBusy = true;
  updateExperimentControls();
  const path = `/api/experiments/${id}`;
  try {
    const result = await api(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: authorization },
      body: JSON.stringify({ [control.param]: input.valueAsNumber }),
    });
    const messages = { 401: 'Bearer token was rejected.', 404: 'Experiments are unavailable on this deployment.',
      429: 'Experiment limit reached. Wait at least five seconds before retrying.',
      503: 'Deployment is unready or the workload was interrupted.' };
    if (result.status === 404) experimentMissing = true;
    setText('experiment-note', result.ok ? 'Supply a bearer token for each run.'
      : messages[result.status] ?? result.message ?? `Experiment returned HTTP ${result.status}.`);
    addResponse(`POST ${path}`, result, {
      experimentStatus: field(result.data?.status),
      records: Number.isInteger(result.data?.records) ? result.data.records : undefined,
      error: messages[result.status],
    });
    if (result.status === 503) await checkProbe('ready');
  } finally {
    experimentBusy = false;
    updateExperimentControls();
  }
}

byId('theme').addEventListener('click', () => {
  const light = document.documentElement.dataset.theme !== 'light';
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  byId('theme').setAttribute('aria-pressed', String(light));
  byId('theme').firstElementChild.textContent = light ? '☾' : '☼';
});
byId('refresh').addEventListener('click', refreshOverview);
byId('send').addEventListener('click', sendRequest);
for (const id of Object.keys(probes)) byId(id).addEventListener('click', () => checkProbe(id, true));
for (const [id, control] of Object.entries(experimentControls)) {
  byId(control.input).addEventListener('input', updateExperimentControls);
  byId(id).addEventListener('click', () => runExperiment(id));
}
tokenInput.addEventListener('input', updateExperimentControls);
window.addEventListener('pagehide', () => {
  tokenInput.value = '';
  updateExperimentControls();
});
byId('clear').addEventListener('click', () => {
  responseList.replaceChildren();
  byId('console-empty').hidden = false;
  byId('clear').disabled = true;
  setText('console-announcement', 'Responses cleared');
});

async function poll(remaining) {
  if (!document.hidden) await refreshOverview();
  if (remaining > 1) setTimeout(() => poll(remaining - 1), 15000);
}

poll(12);
