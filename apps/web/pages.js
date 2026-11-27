'use strict';
const group = document.body.dataset.pageGroup;
const key = 'offcut-section-inputs-' + group;
const fields = [...document.querySelectorAll('main input, main select, main textarea')]
  .filter((field) => !field.closest('#nesting-form, #nesting-inspector, #stock-filters, #sheet-form, #jobs-panel, #remnant-review, #background-submit, #background-job'));
try {
  const saved = JSON.parse(sessionStorage.getItem(key) || '{}');
  fields.forEach((field, index) => {
    const value = saved[field.id || String(index)];
    if (value === undefined || field.type === 'file') return;
    if (field.type === 'checkbox' || field.type === 'radio') field.checked = value;
    else field.value = value;
    field.dispatchEvent(new Event('change', { bubbles: true }));
  });
} catch {}
function saveInputs() {
  const values = {};
  fields.forEach((field, index) => {
    if (field.type === 'file') return;
    values[field.id || String(index)] = ['checkbox', 'radio'].includes(field.type) ? field.checked : field.value;
  });
  try { sessionStorage.setItem(key, JSON.stringify(values)); } catch {}
}
document.addEventListener('input', saveInputs);
document.addEventListener('change', saveInputs);
if (group === 'stock') {
  document.getElementById('btn-open-scanner')?.addEventListener('click', () => {
    location.href = 'stock-register.html';
  });
}
const header = document.querySelector('body > header');
if (header) {
  new ResizeObserver(() => {
    const height = header.getBoundingClientRect().height;
    document.querySelector('main').style.paddingTop = height + 'px';
    const rail = document.querySelector('body > aside');
    if (rail) rail.style.top = height + 'px';
  }).observe(header);
}

const statusButton = document.querySelector('[data-system-status]');
if (statusButton) {
  const dialog = document.createElement('dialog');
  dialog.className = 'm-auto max-w-[calc(100%-2rem)] rounded-lg bg-surface-container-high p-5 text-on-surface backdrop:bg-black/70';
  dialog.setAttribute('aria-labelledby', 'system-status-title');
  dialog.innerHTML = `
    <h2 id="system-status-title" class="font-bold">System Status</h2>
    <p role="status" class="my-3"></p>
    <form method="dialog"><button class="rounded bg-surface-container-highest px-3 py-1" autofocus>Close</button></form>
  `;
  document.body.append(dialog);
  const message = dialog.querySelector('[role="status"]');
  let check;
  dialog.addEventListener('close', () => {
    if (!dialog.open) check?.abort();
  });
  statusButton.addEventListener('click', async () => {
    check?.abort();
    const request = new AbortController();
    check = request;
    message.textContent = 'Checking API and database…';
    dialog.showModal();
    try {
      const response = await fetch('/ready', { signal: request.signal, cache: 'no-store' });
      message.textContent = response.ok ? 'API and database are ready.' : 'Readiness check failed. Check the local API and database.';
    } catch {
      if (!request.signal.aborted) message.textContent = 'Could not reach the API. Check that the local app is running.';
    }
  });
}

const codeSearch = document.getElementById('gcode-search');
const searchStatus = document.getElementById('gcode-search-status');
if (codeSearch && searchStatus) {
  const rows = document.querySelectorAll('#gcode-scroll-body > div > div');
  const filter = () => {
    const query = codeSearch.value.trim().toLowerCase();
    let matches = 0;
    for (const row of rows) {
      row.hidden = !row.textContent.toLowerCase().includes(query);
      if (!row.hidden) matches += 1;
    }
    searchStatus.textContent = query
      ? (matches ? `${matches} matching sample lines` : 'No matching sample lines')
      : '';
    searchStatus.hidden = !query;
  };
  codeSearch.addEventListener('input', filter);
  filter();
}

function updateSettingsLinks() {
  let draftJob;
  try { draftJob = JSON.parse(sessionStorage.getItem('offcut-job-draft') || 'null')?.id; } catch {}
  const job = document.getElementById('background-job')?.value ||
    new URLSearchParams(location.search).get('job') || draftJob;
  for (const link of document.querySelectorAll('[data-solver-settings]')) {
    link.href = 'solver-settings.html' + (job ? '?job=' + encodeURIComponent(job) : '');
  }
}
updateSettingsLinks();
document.addEventListener('offcut:draft-change', updateSettingsLinks);
document.addEventListener('change', (event) => {
  if (event.target.id === 'background-job') updateSettingsLinks();
});
document.addEventListener('click', (event) => {
  if (event.target.closest('[data-solver-settings]')) updateSettingsLinks();
});
window.addEventListener('pageshow', updateSettingsLinks);
