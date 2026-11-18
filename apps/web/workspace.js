const plate = document.querySelector('svg[viewBox="0 0 540 270"]');
let zoom = 1;
let iso = false;
function updateCamera(){
  plate.style.transform = (iso ? 'perspective(650px) rotateX(32deg) rotateZ(-10deg) ' : '') + 'scale(' + zoom + ')';
}
if(plate){
  plate.style.transition='transform 240ms ease';
  document.querySelector('#btn-isometric').addEventListener('click',()=>{iso=true;updateCamera()});
  document.querySelector('#btn-ortho').addEventListener('click',()=>{iso=false;plate.style.filter='';updateCamera()});
  document.querySelector('#btn-kerf').addEventListener('click',()=>{iso=false;plate.style.filter='drop-shadow(0 0 2px #00d2ff)';updateCamera()});
  document.querySelector('[title="Zoom In"]').onclick=()=>{zoom=Math.min(2,zoom+.15);updateCamera()};
  document.querySelector('[title="Zoom Out"]').onclick=()=>{zoom=Math.max(.55,zoom-.15);updateCamera()};
  for(const b of document.querySelectorAll('button')){
    if(b.textContent.includes('Fit Bed')||b.title==='Reset Origin')b.onclick=()=>{zoom=1;iso=false;updateCamera();document.querySelector('#btn-ortho').click()};
  }
}
