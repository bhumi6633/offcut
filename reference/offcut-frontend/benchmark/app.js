const $ = id => document.getElementById(id);
const state = {view:'Layout', angle:180, locked:false, sheet:1, zoom:1, orbit:0, playing:false};
const base = 'M0 0H300V100H100V200H0Z';
const inverse = 'M300 0H400V200H100V100H300Z';
const titles = {'Layout':'Sheet layout','3D inspection':'Isometric inspection','Kerf detail':'Kerf inspection','Cut simulation':'Cut sequence'};
let timer;
function oneSheet(){return state.angle===180 && !state.locked}
function stop(){clearTimeout(timer);state.playing=false}
function info(message){$('status').textContent=message}
function part(path, name, x, y, color){
 return '<path d="'+path+'" fill="'+color+'" stroke="#38473b" stroke-width="1.5"/><path d="'+path+'" fill="url(#hatch)"/><text x="'+x+'" y="'+y+'" fill="#29372b" font-family="monospace" font-size="15" font-weight="bold">BRACKET '+name+'</text>';
}
function render(){
 const single=oneSheet(), mode=state.view;
 document.querySelectorAll('[data-view]').forEach(b=>{b.classList.toggle('on',b.dataset.view===mode);b.setAttribute('aria-pressed',b.dataset.view===mode)});
 document.querySelectorAll('[data-angle]').forEach(b=>{b.classList.toggle('on',Number(b.dataset.angle)===state.angle);b.disabled=state.locked});
 $('viewTitle').textContent=titles[mode];$('sheetLabel').textContent='SHEET 0'+state.sheet+' / 0'+(single?1:2);
 $('sheetTabs').innerHTML=single?'':[1,2].map(n=>'<button class="'+(state.sheet===n?'on':'')+'" data-sheet="'+n+'">Sheet '+n+'</button>').join('');
 $('count').textContent=single?'01':'02';$('coverage').textContent=single?'100%':'50%';$('zoom').textContent=Math.round(state.zoom*100)+'%';
 const aVisible=single||state.sheet===1,bVisible=single||state.sheet===2;
 const pathB=single?inverse:base;
 let parts=(aVisible?part(base,'A',30,54,'#e9a274'):'')+(bVisible?part(pathB,'B',single?240:30,single?156:54,'#97ad9c'):'');
 if(mode==='Kerf detail') parts+='<g fill="none" stroke="#b13d24" stroke-width="3" stroke-dasharray="4 3">'+(aVisible?'<path d="'+base+'"/>':'')+(bVisible?'<path d="'+pathB+'"/>':'')+'</g>';
 const iso=mode==='3D inspection';
 const plane=iso?'translate(85 71) matrix(.92 .21 -.42 .64 20 0) rotate('+state.orbit+' 200 100)':'translate(90 70)';
 const dims='<g fill="#566355" font-family="monospace" font-size="11" text-anchor="middle"><path d="M0 -12V-22M0 -17H400M400 -12V-22M-10 0H-20M-15 0V200M-10 200H-20" fill="none" stroke="#778575"/><text x="200" y="-24">400 mm</text><text transform="translate(-23 100) rotate(-90)">200 mm</text></g>';
 const cutPath=(aVisible?base:'')+(bVisible?(single?'M300 0H400V200H100':base):'');
 const trace=mode==='Cut simulation'&&state.playing?'<path d="'+cutPath+'" fill="none" stroke="#fff8c0" stroke-width="5" pathLength="1" stroke-dasharray="1" stroke-dashoffset="1"><animate attributeName="stroke-dashoffset" from="1" to="0" dur="4s" fill="freeze"/></path>':'';
 $('drawing').innerHTML='<defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M0 8L8 0" stroke="#27362c" opacity=".10" stroke-width=".65"/></pattern></defs><g transform="translate(290 170) scale('+state.zoom+') translate(-290 -170)"><g transform="'+plane+'">'+dims+(iso?'<rect y="5" width="400" height="200" fill="#455746"/>':'')+'<rect width="400" height="200" fill="#dce0d4" stroke="#748372"/>'+parts+trace+'</g></g>';
 const controls=$('viewCtrl');
 controls.innerHTML=iso?'<button data-action="orbit">Rotate view ↻</button>':mode==='Cut simulation'?'<button data-action="play">'+(state.playing?'Stop preview':'▶ Play sequence')+'</button>':mode==='Kerf detail'?'0.20 mm · outline enlarged for visibility':'Top view · XY';
}
document.addEventListener('click',event=>{
 const b=event.target.closest('button');if(!b)return;
 if(b.dataset.view){stop();state.view=b.dataset.view;info(titles[state.view]+' · JOB–4029')}
 if(b.dataset.angle!==undefined){stop();state.angle=Number(b.dataset.angle);state.sheet=1;info(oneSheet()?'180° rotation lets the two brackets interlock.':'These orientations require two sheets.')}
 if(b.dataset.sheet){stop();state.sheet=Number(b.dataset.sheet)}
 if(b.dataset.action==='orbit')state.orbit=(state.orbit+180)%360;
 if(b.dataset.action==='play'){if(state.playing){stop();info('Simulation stopped.')}else{state.playing=true;info('Playing illustrative cut sequence.');timer=setTimeout(()=>{stop();render();info('Illustrative cut sequence complete.')},4100)}}
 if(b.id==='plus'||b.id==='minus'||b.id==='zoom')state.zoom=b.id==='zoom'?1:Math.min(1.6,Math.max(.6,state.zoom+(b.id==='plus'?.2:-.2)));
 if(b.id==='nest'){stop();state.sheet=1;info('Nesting complete · 2 parts placed on '+(oneSheet()?'1 sheet.':'2 sheets.'))}
 if(b.id==='export'){const placements=[{part:'A',sheet:1,rotation:0,path:base},{part:'B',sheet:oneSheet()?1:2,rotation:oneSheet()?180:0,path:oneSheet()?inverse:base}];const report={job:'JOB-4029',units:'mm',sheet:{width:400,height:200,thickness:2},maxRotation:state.angle,grainLocked:state.locked,placements};const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='offcut-job-4029.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);info('Layout exported · JOB–4029.json')}
 render();
});
$('grain').onchange=e=>{stop();state.locked=e.target.checked;state.sheet=1;render();info(state.locked?'Grain lock keeps both brackets at their base orientation.':'Grain lock released. Selected rotations apply.')};
render();info('Nesting complete · Bracket B rotated 180°');
