const colors = ['#79d2ff', '#ffac77'];
const svgNamespace = 'http://www.w3.org/2000/svg';

function svgElement(name, attributes, text) {
  const element = document.createElementNS(svgNamespace, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (text != null) element.textContent = text;
  return element;
}

export function renderHistory(container, series, label, start, end, timeLabel) {
  const points = series.flatMap(({items}) => items);
  if (!points.length) {
    container.textContent = 'No history in this window for the available cars.';
    return;
  }

  const values = points.map(point => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const spread = high - low || 1;
  const minimum = low - spread * .1;
  const maximum = high + spread * .1;
  const width = 520;
  const height = 190;
  const plot = {left: 64, top: 14, right: 506, bottom: 155};
  const chart = svgElement('svg', {
    viewBox: `0 0 ${width} ${height}`,
    role: 'img',
    'aria-label': `${label} history in ${points[0].unit} for ${series.map(row => row.car).join(' and ')}`,
  });
  const x = time => plot.left + (Date.parse(time) - start) / (end - start) * (plot.right - plot.left);
  const y = value => plot.bottom - (value - minimum) / (maximum - minimum) * (plot.bottom - plot.top);
  const timeAxis = new Intl.DateTimeFormat(undefined, {hour: '2-digit', minute: '2-digit'});
  const valueAxis = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});

  for (let tick = 0; tick <= 3; tick += 1) {
    const value = minimum + (maximum - minimum) * tick / 3;
    const at = y(value);
    chart.append(
      svgElement('line', {x1: plot.left, y1: at, x2: plot.right, y2: at, stroke: '#354153'}),
      svgElement('text', {x: plot.left - 7, y: at + 5, 'text-anchor': 'end'}, valueAxis.format(value)),
    );
  }
  chart.append(
    svgElement('text', {x: plot.left, y: 178}, timeAxis.format(start)),
    svgElement('text', {x: plot.right, y: 178, 'text-anchor': 'end'}, timeAxis.format(end)),
  );

  const legend = document.createElement('p');
  legend.className = 'legend';
  const histories = [];
  for (const {car, items, index} of series) {
    const color = colors[index];
    const coordinates = items.map(item => [x(item.observed_at), y(item.value)]);
    if (coordinates.length > 1) {
      chart.append(svgElement('polyline', {
        points: coordinates.map(point => point.join(',')).join(' '),
        fill: 'none',
        stroke: color,
        'stroke-width': 2.5,
        'stroke-dasharray': index === 1 ? '5 4' : '',
      }));
    }
    for (const [cx, cy] of coordinates) chart.append(svgElement('circle', {cx, cy, r: 2, fill: color}));

    const key = document.createElement('span');
    key.textContent = `${car}${items.length ? '' : ' · no readings'}`;
    key.style.color = color;
    legend.append(key);

    if (!items.length) continue;
    const detail = document.createElement('details');
    detail.dataset.car = car;
    detail.open = Boolean(container.querySelector(`details[data-car="${car}"][open]`));
    const summary = document.createElement('summary');
    summary.textContent = `${car} readings (${items.length})`;
    const list = document.createElement('ul');
    for (const item of [...items].reverse()) {
      const row = document.createElement('li');
      row.textContent = `${timeLabel(item.observed_at)} · ${item.value} ${item.unit} · ${item.event_id}`;
      list.append(row);
    }
    detail.append(summary, list);
    histories.push(detail);
  }
  const unit = document.createElement('span');
  unit.textContent = `${label} (${points[0].unit})`;
  legend.prepend(unit);
  container.replaceChildren(legend, chart, ...histories);
}
