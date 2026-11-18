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
