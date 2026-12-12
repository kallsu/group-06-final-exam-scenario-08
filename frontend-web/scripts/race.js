import {request} from './http.js';
import {renderHistory} from './race-history.js';

const sensors = {
  speed: 'Speed',
  throttle: 'Throttle',
  brake_pressure: 'Brake pressure',
  engine_temperature: 'Engine temperature',
  tyre_temperature: 'Tyre temperature',
  battery_charge: 'Battery charge',
};
const actions = ['enable overtake', 'deactivate overtake', 'increase cooling', 'show warning'];
const carIds = ['CAR-01', 'CAR-02'];
const select = document.querySelector('#history-sensor');
const runForm = document.querySelector('#run-form');
const runInput = document.querySelector('#run-id');
const accessForm = document.querySelector('#access-form');
const tokenInput = document.querySelector('#access-token');
const logout = document.querySelector('#logout');
const accessStatus = document.querySelector('#access-status');
const historyStatus = document.querySelector('#history-status');
const historyResults = document.querySelector('#history-results');
let run;
let token = '';

const formatTime = new Intl.DateTimeFormat(undefined, {dateStyle: 'short', timeStyle: 'medium'});
const timeLabel = value => formatTime.format(new Date(value));
const sensorLabel = field => sensors[field] ?? field;
const title = action => action[0].toUpperCase() + action.slice(1);

function node(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function timestamp(value) {
  const time = node('time', timeLabel(value));
  time.dateTime = value;
  time.title = value;
  return time;
}

function makeCar(id) {
  const article = document.querySelector('#car-template').content.firstElementChild.cloneNode(true);
  article.querySelector('h2').textContent = id;
  const buttons = actions.map(action => {
    const button = node('button', title(action));
    button.type = 'button';
    button.addEventListener('click', () => sendCommand(run, cars.get(id), action));
    article.querySelector('.command-buttons').append(button);
    return button;
  });
  const readings = Object.fromEntries(Object.entries(sensors).map(([field, label]) => {
    const group = document.createElement('div');
    const value = document.createElement('dd');
    group.append(node('dt', label), value);
    article.querySelector('.readings').append(group);
    return [field, value];
  }));
  document.querySelector('#cars').append(article);
  return [id, {id, article, buttons, readings}];
}

const cars = new Map(carIds.map(makeCar));
for (const [field, label] of Object.entries(sensors)) select.add(new Option(label, field));
select.value = 'engine_temperature';

function carRequest(car, suffix, params, options = {}) {
  return request(`/cars/${car}/${suffix}`, params, {
    cache: 'no-store',
    signal: AbortSignal.timeout(5000),
    ...options,
  });
}

function errorText(error) {
  if (error.code === 'publication_failed') return 'Command publication could not be confirmed. Check the car before sending again.';
  if (error.status === 503) return 'Service temporarily unavailable. Try again shortly.';
  if (error.status === 401) return 'Enter a valid control token.';
  if (error.status === 403) return 'This token cannot send commands. Use an operator token.';
  if (error.status === 404) return 'This record is unavailable for the selected car and run.';
  if (error.status === 409) return error.message;
  if (error.status === 400 || error.status === 422) return 'Check the run ID and request parameters.';
  return 'Could not reach the service. Check the local connection.';
}

function renderButtons(car) {
  for (const button of car.buttons) {
    button.disabled = !token || !car.data?.data_fresh || Boolean(car.error)
      || car.sending || car.command?.record?.state === 'pending';
  }
}

function renderCar(car) {
  const {article, data, error} = car;
  const fresh = data?.data_fresh && !error;
  const badge = article.querySelector('.freshness');
  badge.textContent = error ? 'Unavailable' : fresh ? 'Fresh' : data ? 'Stale or incomplete' : 'Waiting for readings';
  badge.dataset.state = fresh ? 'fresh' : data || error ? 'stale' : '';
  const status = [];
  if (error) status.push(error);
  if (data?.last_observed_at) status.push(`Last observation: ${timeLabel(data.last_observed_at)}`);
  if (data?.missing_readings?.length) status.push(`Missing: ${data.missing_readings.map(sensorLabel).join(', ')}`);
  if (data?.stale_readings?.length) status.push(`Stale: ${data.stale_readings.map(sensorLabel).join(', ')}`);
  article.querySelector('.reading-status').textContent = status.join(' · ');
  for (const [field, cell] of Object.entries(car.readings)) {
    const reading = data?.readings[field];
    cell.replaceChildren(node('strong', reading ? `${reading.value} ${reading.unit}` : '—'));
    if (reading) cell.append(
      node('small', error ? 'Last saved reading' : reading.fresh ? 'Fresh' : 'Stale', 'secondary'),
      timestamp(reading.observed_at),
      node('small', `Event: ${reading.event_id}`, 'secondary'),
    );
  }
  const eligible = data?.overtake?.eligible;
  const cooling = data?.cooling_required;
  const tyre = data?.tyre_warning;
  const indicators = [
    node('li', `Overtake: ${eligible == null ? 'Unknown' : eligible ? 'Eligible' : 'Ineligible'}`),
    node('li', `Cooling: ${cooling == null ? 'Unknown' : cooling ? 'Cooling required' : 'Normal'}`),
    node('li', `Tyres: ${tyre == null ? 'Unknown' : tyre ? 'Temperature warning' : 'Within range'}`),
  ];
  indicators[1].dataset.warning = String(cooling === true);
  indicators[2].dataset.warning = String(tyre === true);
  article.querySelector('.indicators').replaceChildren(...indicators);
  article.querySelector('.reasons').replaceChildren(...(data?.overtake?.reasons ?? [])
    .map(reason => node('li', reason)));
  renderButtons(car);
}

async function refreshReadings(selection) {
  if (selection.reading) return;
  selection.reading = true;
  await Promise.all([...cars.values()].map(async car => {
    try {
      const data = await carRequest(car.id, 'readings', {run_id: selection.id});
      if (run !== selection) return;
      car.data = data;
      car.error = '';
    } catch (error) {
      if (run !== selection) return;
      if (error.code === 'reading_not_found') car.data = null;
      car.error = error.code === 'reading_not_found'
        ? 'No readings saved for this car and run.' : errorText(error);
    }
    renderCar(car);
  }));
  selection.reading = false;
}

async function historyPages(carId, query) {
  const items = [];
  let bounds = query;
  while (true) {
    const page = await carRequest(carId, 'history', {...bounds, limit: 100, offset: items.length});
    items.push(...page.items);
    if (items.length >= page.total) return items;
    if (page.items.length === 0) throw new Error('Incomplete history');
    bounds = {...query, start: page.start, end: page.end};
  }
}

async function refreshHistory(selection) {
  const field = select.value;
  if (selection.history?.field === field) return;
  const load = {field};
  selection.history = load;
  const end = new Date();
  const start = new Date(end.getTime() - 300000);
  const query = {run_id: selection.id, sensor_field: field, start: start.toISOString(), end: end.toISOString()};
  const results = await Promise.allSettled(carIds.map(id => historyPages(id, query)));
  if (run !== selection || selection.history !== load || select.value !== field) return;
  selection.history = null;
  const errors = [];
  const series = results.flatMap((result, index) => {
    const car = carIds[index];
    if (result.status === 'fulfilled') return [{car, items: result.value, index}];
    errors.push(`${car}: ${errorText(result.reason)}`);
    return [];
  });
  historyStatus.textContent = errors.join(' ');
  if (!series.length) historyResults.replaceChildren();
  else renderHistory(historyResults, series, sensorLabel(field), start, end, timeLabel);
}

function commandView(car, message, id = '') {
  car.article.querySelector('.command-status').textContent = message;
  car.article.querySelector('.command-id').textContent = id ? `Command ID: ${id}` : '';
  renderButtons(car);
}

function reportEffect(effect) {
  if (!effect) return '';
  if (effect.cooling) return ` Engine: ${effect.engine_before_deg_c} → ${effect.engine_after_deg_c} °C.`;
  if (effect.overtake === 'enabled') return ` At confirmation: +${effect.acceleration_boost_mps2} m/s².`;
  if (effect.overtake === 'disabled') return ' Overtake deactivated at confirmation.';
  if (effect.tyre_warning) return ` Tyre warning reported at ${effect.tyre_temperature_deg_c} °C.`;
  return '';
}

function showCommand(car, record) {
  const state = {
    pending: 'Pending — waiting for the car’s report.',
    confirmed: `Applied — confirmed by the car.${reportEffect(record.report?.effect)}`,
    no_change: 'No change — the car reported no change.',
    timed_out: 'Timed out — no matching report. Check the car before sending again.',
    publication_failed: 'Command publication could not be confirmed. Check the car before sending again.',
  }[record.state] ?? 'Unknown command status.';
  commandView(car, `${title(record.command)}: ${state}`, record.command_id);
}

async function sendCommand(selection, car, action) {
  if (!token || !car.data?.data_fresh || car.error || car.sending || car.command?.record?.state === 'pending') return;
  car.sending = true;
  const sent = {};
  car.command = sent;
  commandView(car, `Sending ${action}…`);
  try {
    const record = await carRequest(car.id, 'commands', {}, {
      method: 'POST',
      headers: {Authorization: `Bearer ${token}`, 'Content-Type': 'application/json'},
      body: JSON.stringify({run_id: selection.id, command: action}),
    });
    if (run !== selection || car.command !== sent) return;
    car.sending = false;
    sent.record = record;
    showCommand(car, record);
  } catch (error) {
    if (run !== selection || car.command !== sent) return;
    car.sending = false;
    const prefix = [400, 401, 403, 409, 422].includes(error.status) ? 'Denied' : 'Outcome unavailable';
    commandView(car, `${prefix}: ${errorText(error)}`);
    if (error.code === 'stale_data') refreshReadings(selection);
  }
}

async function pollCommand(selection, car) {
  const command = car.command;
  const record = command?.record;
  if (!token || record?.state !== 'pending' || command.polling) return;
  const credential = token;
  command.polling = true;
  try {
    const status = await carRequest(car.id, `commands/${encodeURIComponent(record.command_id)}`, {run_id: selection.id}, {
      headers: {Authorization: `Bearer ${credential}`},
    });
    if (run !== selection || car.command !== command || token !== credential) return;
    command.record = status;
    showCommand(car, status);
  } catch (error) {
    if (run !== selection || car.command !== command || token !== credential) return;
    if ([400, 404, 422].includes(error.status)) command.record = null;
    commandView(car, `Command status unavailable. ${errorText(error)}`, record.command_id);
  } finally {
    command.polling = false;
  }
}

function loadRun(id) {
  run = {id};
  document.querySelector('#run-status').textContent = `Showing run: ${id}`;
  for (const car of cars.values()) {
    Object.assign(car, {data: null, error: '', command: null, sending: false});
    renderCar(car);
    commandView(car, '');
  }
  historyStatus.textContent = 'Loading history…';
  historyResults.replaceChildren();
  refreshReadings(run);
  refreshHistory(run);
}

runForm.addEventListener('submit', event => {
  event.preventDefault();
  loadRun(runInput.value);
});
select.addEventListener('change', () => {
  run.history = null;
  historyStatus.textContent = 'Loading history…';
  historyResults.replaceChildren();
  refreshHistory(run);
});
accessForm.addEventListener('submit', event => {
  event.preventDefault();
  token = tokenInput.value.trim();
  tokenInput.value = '';
  logout.hidden = !token;
  accessStatus.textContent = token ? 'Token loaded. The server checks access when you send a command.' : '';
  cars.forEach(renderButtons);
});
logout.addEventListener('click', () => {
  token = '';
  tokenInput.value = '';
  logout.hidden = true;
  accessStatus.textContent = 'Token cleared.';
  cars.forEach(car => {
    car.command = null;
    car.sending = false;
    commandView(car, '');
  });
});
loadRun(runInput.value);
setInterval(() => {
  refreshReadings(run);
  refreshHistory(run);
}, 5000);
setInterval(() => cars.forEach(car => pollCommand(run, car)), 1000);
