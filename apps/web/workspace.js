'use strict';

const plate = document.querySelector('svg[viewBox="0 0 540 270"]');
const readout = document.getElementById('demo-zoom');
if (plate && readout) {
  const views = {
    flat: document.getElementById('btn-ortho'),
    isometric: document.getElementById('btn-isometric'),
    kerf: document.getElementById('btn-kerf'),
  };
  let zoom = 100;
  let mode = 'flat';

  function updateCamera() {
    const perspective = mode === 'isometric' ? 'perspective(650px) rotateX(32deg) rotateZ(-10deg) ' : '';
    plate.style.transform = perspective + 'scale(' + zoom / 100 + ')';
    plate.style.filter = mode === 'kerf' ? 'drop-shadow(0 0 2px #00d2ff)' : '';
    readout.value = zoom + '%';
    for (const [view, button] of Object.entries(views)) {
      button.setAttribute('aria-pressed', String(view === mode));
      button.classList.toggle('bg-surface-container-high', view === mode);
      button.classList.toggle('text-secondary-fixed', view === mode);
    }
  }

  plate.style.transition = 'transform 240ms ease';
  for (const [view, button] of Object.entries(views)) {
    button.addEventListener('click', () => {
      mode = view;
      updateCamera();
    });
  }
  document.querySelector('[aria-label="Zoom In"]').addEventListener('click', () => {
    zoom = Math.min(200, zoom + 15);
    updateCamera();
  });
  document.querySelector('[aria-label="Zoom Out"]').addEventListener('click', () => {
    zoom = Math.max(55, zoom - 15);
    updateCamera();
  });
  function fitBed() {
    zoom = 100;
    mode = 'flat';
    updateCamera();
  }
  document.getElementById('demo-fit-bed').addEventListener('click', fitBed);
  document.querySelector('[aria-label="Reset Origin"]').addEventListener('click', fitBed);
}
