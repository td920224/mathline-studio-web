'use strict';
const $ = id => document.getElementById(id);
const fmtNum = n => Math.round(n).toLocaleString('zh-TW');
const els = {
  file:$('file'),drop:$('dropzone'),preview:$('sourcePreview'),sourceName:$('sourceName'),
  generate:$('generate'),batchStart:$('batchStart'),notice:$('notice'),budget:$('budget-number'),threshold:$('threshold'),
  mode:$('mode'),size:$('size'),colors:$('colors-number'),colored:$('colored'),
  stylePreset:$('stylePreset'),styleControls:$('styleControls'),styleStrength:$('styleStrength'),styleSimplify:$('styleSimplify'),styleGlow:$('styleGlow'),
  detail:$('detail'),lineWidth:$('line_width'),exportScale:$('exportScale'),
  speed:$('speed'),minContour:$('min_contour'),stage:$('stage'),counter:$('counter'),
  timeline:$('timeline'),play:$('play'),reset:$('reset'),skip:$('skip'),
  paint:$('paintLayer'),stroke:$('strokeLayer'),record:$('record'),
  recordCanvas:$('recordCanvas'),equations:$('equations'),artboard:$('artboard')
};
let sourceFile=null,sourceUrl=null,project=null,position=0,playing=false,
    lastTime=0,fraction=0,showColor=false,showLines=true,recording=null,recordSession=null;
// Used only for read-only presentation of the existing v1.4.1 curve data.
const EquationTracker=window.MathLineEquationTracker;
let equationModels=[];
let previousEquationIndex=-1;
let activeJobId=null,activeJobStatus=null,jobStartedAt=0;
const jobPanel=$('jobPanel');
function reportJob(status){
  activeJobStatus=status;
  jobPanel.hidden=false;
  $('jobPercent').textContent=`${status.percent||0}%`;
  $('jobProgress').value=status.percent||0;
  $('jobStage').textContent=status.stage||'運算中';
  $('cancelJob').disabled=status.status==='cancelling';
  updateLiveCalculations();
}
const Web=window.MathLineWeb;
const RELEASE_OK=Web.version===$('appVersion').textContent.slice(1);
if(!RELEASE_OK)throw Error('頁面與控制器版本不一致，請重新載入。');
const readJSON=bytes=>JSON.parse(new TextDecoder().decode(bytes));
async function runJob(op,file,params={}){
  jobStartedAt=performance.now();activeJobId=op;
  reportJob({status:'running',percent:0,stage:'準備本機瀏覽器運算'});
  try{return await Web.run(op,file,params,(percent,stage)=>reportJob({status:'running',percent,stage}));}
  finally{activeJobId=null;activeJobStatus=null;jobPanel.hidden=true;updateLiveCalculations();if($('diagnosticPanel').open)window.MathLineDiagnostics?.refresh();}
}
$('cancelJob').addEventListener('click',()=>{if(activeJobId){reportJob({status:'cancelling',percent:activeJobStatus?.percent||0,stage:'正在取消'});Web.reset();}});
let strokeCtx=els.stroke.getContext('2d');
let paintCtx=els.paint.getContext('2d',{willReadFrequently:true});
let captureCtx=els.recordCanvas.getContext('2d');
const limits=window.MathLineLimits;
const currentLimits=()=>limits.profiles[$('experienceMode').value];
const settings=()=>({profile:$('experienceMode').value,budget:Number(els.budget.value),threshold:Number(els.threshold.value),mode:els.mode.value,
  size:Number(els.size.value),colors:Number(els.colors.value),detail:els.detail.value,precision:$('precision').value,line_width:Number(els.lineWidth.value),
  colored:els.colored.checked,min_contour:Number(els.minContour.value),coverage:$('coverageMode').value,map_policy:$('mapPolicy').value,curve_policy:$('curvePolicy').value,stroke_style:$('strokeStyle').value,style:els.stylePreset.value,
  style_strength:Number(els.styleStrength.value),style_simplify:Number(els.styleSimplify.value),style_glow:Number(els.styleGlow.value),brush_density:Number($('brushDensity').value),brush_length:Number($('brushLength').value),brush_swirl:Number($('brushSwirl').value),brush_preserve:Number($('brushPreserve').value),brush_finish:$('brushFinish').value});
function notice(text,error=false){els.notice.textContent=text;els.notice.classList.toggle('error',error)}
// Logarithmic budget slider keeps small targets usable with the Web Edition cap.
let MAX_BUDGET=5000, MAX_COLORS=256; const MIN_BUDGET=100;
const budgetSlider=$('budget'),colorSlider=$('colors');
const budgetSliderToValue=t=>Math.max(MIN_BUDGET,Math.min(MAX_BUDGET,
  Math.round(Math.exp(Math.log(MIN_BUDGET)+Number(t)/1000*(Math.log(MAX_BUDGET)-Math.log(MIN_BUDGET))))));
const budgetValueToSlider=v=>Math.round(1000*(Math.log(v)-Math.log(MIN_BUDGET))/(Math.log(MAX_BUDGET)-Math.log(MIN_BUDGET)));
const clampExact=(value,min,max,fallback)=>{
  const n=Number(value);
  return Number.isFinite(n)&&value!=='' ? Math.max(min,Math.min(max,Math.round(n))) : fallback;
};
function updateValues(){
  $('budget-value').textContent=fmtNum(Number(els.budget.value));
  $('threshold-value').textContent=$('threshold').value;
  $('colors-value').textContent=fmtNum(Number(els.colors.value))+(Number(els.colors.value)===4?' · 四色地圖':'');
  $('speed-value').textContent=fmtNum(Number(els.speed.value))+' 條/秒';
  $('styleStrength-value').textContent=els.styleStrength.value;
  $('styleSimplify-value').textContent=els.styleSimplify.value;
  $('styleGlow-value').textContent=els.styleGlow.value;
  for(const id of ['brushDensity','brushLength','brushSwirl','brushPreserve'])$(id+'-value').textContent=$(id).value;
}
function syncStyleUI(){
  const enabled=els.stylePreset.value!=='none';
  els.styleControls.hidden=!enabled;
  $('brushControls').hidden=els.stylePreset.value!=='painterly';
  for(const id of ['brushDensity','brushLength','brushSwirl','brushPreserve','brushFinish'])$(id).disabled=$('brushControls').hidden;
  for(const id of ['styleStrength','styleSimplify','styleGlow']) $(id).disabled=!enabled;
  updateValues();
}
function syncBudget(fromSlider=false){
  if(fromSlider)els.budget.value=budgetSliderToValue(budgetSlider.value);
  else{
    els.budget.value=clampExact(els.budget.value,MIN_BUDGET,MAX_BUDGET,1800);
    budgetSlider.value=budgetValueToSlider(Number(els.budget.value));
  }
  updateValues();
}
function syncColors(fromSlider=false){
  if(fromSlider)els.colors.value=colorSlider.value;
  else{
    els.colors.value=clampExact(els.colors.value,4,MAX_COLORS,24);
    colorSlider.value=els.colors.value;
  }
  updateValues();
}
budgetSlider.addEventListener('input',()=>syncBudget(true));
els.budget.addEventListener('change',()=>syncBudget(false));
els.budget.addEventListener('input',()=>{if(els.budget.validity.valid)syncBudget(false)});
colorSlider.addEventListener('input',()=>syncColors(true));
els.colors.addEventListener('change',()=>syncColors(false));
els.colors.addEventListener('input',()=>{if(els.colors.validity.valid)syncColors(false)});
for(const id of ['threshold','speed','styleStrength','styleSimplify','styleGlow','brushDensity','brushLength','brushSwirl','brushPreserve'])$(id).addEventListener('input',updateValues);
els.stylePreset.addEventListener('change',syncStyleUI);
function applyProfile(){
  const lim=currentLimits(),research=$('experienceMode').value==='research',tablet=$('experienceMode').value==='tablet';
  for(const [id,max] of [['exportScale',2],['videoSize',1280],['videoFPS',30],['videoDuration',60]]){const el=$(id);for(const option of el.options)option.disabled=tablet&&Number(option.value)>max;if(tablet&&Number(el.value)>max)el.value=String(max);}
  $('deviceHint').textContent=(!window.WebAssembly||!window.Worker)?'此瀏覽器缺少 WebAssembly 或 Worker 支援，請改用新版獨立瀏覽器。':tablet?'平板模式限制分析與輸出；若 Notion 內嵌無法執行，請開啟獨立瀏覽器。':'';
  if(project)updateExportDimensions();
  MAX_BUDGET=lim.budget;MAX_COLORS=lim.colors;
  els.budget.max=String(lim.budget);
  for(const id of ['detail','precision']){const sel=$(id);sel.querySelector('option[value=ultra]').disabled=!research;if(!research&&sel.value==='ultra')sel.value=id==='detail'?'fine':'standard';}
  $('modelLab').hidden=!research;$('maxPreset').hidden=!research; els.colors.max=colorSlider.max=String(lim.colors);
  for(const option of els.size.options){option.disabled=Number(option.value)>lim.size;}
  if(Number(els.size.value)>lim.size)els.size.value=String(lim.size);
  syncBudget(false);syncColors(false);
  $('budgetLimit').textContent=fmtNum(lim.budget)+' · 設定上限';
  $('budgetWarning').textContent=`目標不等於實際曲線數；本模式目標上限 ${fmtNum(lim.budget)} 條，實際數量依圖片輪廓而定。`;
  $('colorLimit').textContent=fmtNum(lim.colors)+' · 高色彩';
  $('uploadLimit').textContent=`單張 ${lim.file_mib} MiB／${lim.source_pixels/10000} 萬像素`;
  $('batchLimit').textContent=`將最多 ${lim.batch} 張圖片（ZIP ${lim.file_mib} MiB，解壓合計 ${lim.batch_mib} MiB）壓縮成 ZIP，批次輸出 SVG 與方程式。`;
  $('profileNote').textContent=research?'高運算模式：建議逐步增加參數，複雜圖片可能消耗大量記憶體。此模式不是權限驗證。':tablet?'平板模式：2500 條／850 px／128 色；建議先用 550 px。':'學生模式：保留 0.1.0 的安全運算上限。';
  $('inquiryTitle').textContent=research?'教師／學術研究工作區':'學生數學探究';
  $('inquiryModeBadge').textContent=research?'研究模式':'學生模式';
  $('inquiryGuide').textContent=research?'使用相同圖片進行 A/B 參數比較，檢查曲線分類、RMS、色塊及運算時間；記錄模型限制。':'先預測，再使用同一張圖片完成兩次運算；只改一個指定變因，最後依數據形成結論。';
  $('researchNotes').hidden=!research;syncStyleUI();renderInquiry();window.MathLineModelLab?.enabled();window.MathLineQuality?.sync();
}
const Inquiry=window.MathLineInquiry;
let lastSample=null, sampleA=null, sampleB=null;
function renderInquiry(){
  const task=$('inquiryTask').value, comparison=Inquiry.compare(sampleA,sampleB,task);
  $('inquiryQuestion').textContent=Inquiry.tasks[task];
  $('sampleA').disabled=!lastSample||isGenerating;$('sampleB').disabled=!lastSample||!sampleA||isGenerating;
  $('exportInquiry').disabled=!sampleA||!sampleB||isGenerating;
  $('inquiryStatus').textContent=sampleB?'A、B 已記錄；可重新指定任一組。':sampleA?'A 已記錄。只改指定變因、重新生成，再記錄 B。':lastSample?'已取得最新運算數據，可記錄為 A。':'完成一次圖片分析後即可記錄。';
  const rows=[['使用模式',x=>x.params.profile==='research'?'研究':'學生'],['指定變因',x=>x.params[task]],['實際尺寸',x=>`${x.width} × ${x.height}`],['實際方程式',x=>x.curves],['來源輪廓',x=>x.contours],['平均 RMS (px)',x=>x.rms],['實際色數',x=>x.palette],['色塊分析尺寸',x=>x.colorResolution?.join(' × ')],['色塊',x=>x.regions],['共邊衝突（四色圖）',x=>x.mapConflicts],['端到端耗時 (s)',x=>x.seconds?.toFixed(2)]];
  if($('experienceMode').value==='research')for(const [k,label] of Object.entries({line:'線段',arc:'圓弧',poly2:'二次多項式',poly3:'三次多項式',param3:'參數曲線'}))rows.push([label,x=>x.types[k]]);
  const body=$('inquiryRows');body.replaceChildren();
  for(const [label,get] of rows){const tr=document.createElement('tr');for(const value of [label,sampleA?get(sampleA):null,sampleB?get(sampleB):null]){const td=document.createElement('td');td.textContent=value??'—';tr.append(td);}body.append(tr);}
  $('inquiryFeedback').textContent=comparison?((comparison.valid?'指定變因檢查通過。':'控制變因檢查未通過。')+'\n'+comparison.notes.join('\n')):'';
}
function resetInquiry(clearLatest=true){if(clearLatest){window.MathLineModelLab?.reset();window.MathLineQuality?.reset(true);}sampleA=null;sampleB=null;if(clearLatest)lastSample=null;$('prediction').value='';$('conclusion').value='';renderInquiry();}
$('inquiryTask').addEventListener('change',renderInquiry);
$('experienceMode').addEventListener('change',applyProfile);
$('maxPreset').addEventListener('click',()=>{if(isGenerating||$('experienceMode').value!=='research')return;const lim=currentLimits();els.budget.value=lim.budget;els.colors.value=lim.colors;els.size.value=lim.size;els.detail.value='ultra';$('precision').value='ultra';els.minContour.value='4';els.threshold.value='45';els.lineWidth.value='0.65';els.colored.checked=true;syncBudget(false);syncColors(false);notice('已套用極致設定；按生成開始，複雜圖片可取消或調低參數。');});
$('sampleA').addEventListener('click',()=>{if(lastSample){sampleA=lastSample;sampleB=null;renderInquiry();}});
$('sampleB').addEventListener('click',()=>{if(sampleA&&lastSample){sampleB=lastSample;renderInquiry();}});
$('resetInquiry').addEventListener('click',()=>resetInquiry(false));
$('exportInquiry').addEventListener('click',()=>{if(!sampleA||!sampleB)return;const task=$('inquiryTask').value;const record={version:$('appVersion').textContent.slice(1),kind:'mathline-inquiry',task,question:Inquiry.tasks[task],prediction:$('prediction').value,conclusion:$('conclusion').value,A:sampleA,B:sampleB,comparison:Inquiry.compare(sampleA,sampleB,task)};Web.download(JSON.stringify(record,null,2),'application/json','MathLineStudio_inquiry.json');});
function setSource(file){
  if(!file)return;
  if(isGenerating||recordSession!==null){notice('請先完成或取消目前運算與錄影。',true);return;}
  if(!/\.(jpg|jpeg|png|webp|bmp)$/i.test(file.name) || (file.type && !['image/jpeg','image/png','image/webp','image/bmp','image/x-ms-bmp'].includes(file.type))){
    notice('請選擇圖片檔案，不支援影片直接轉換。',true);return;
  }
  if(file.size>currentLimits().file_mib*1024*1024){notice(`圖片不能超過 ${currentLimits().file_mib} MiB。`,true);return;}
  resetInquiry();
  if(sourceUrl)URL.revokeObjectURL(sourceUrl);
  resetProjectPresentation();
  sourceFile=file;
  // Only decode the source preview after the worker has validated its format and pixel count.
  sourceUrl=null;els.preview.removeAttribute('src');els.preview.hidden=true;
  $('drop-placeholder').hidden=false;
  els.sourceName.textContent=file.name;
  els.sourceName.hidden=false;
  els.generate.disabled=false;window.MathLineModelLab?.enabled();window.MathLineQuality?.sync();
  notice(`已載入「${file.name}」，可開始產生數學曲線。`);
}
els.drop.addEventListener('click',()=>els.file.click());
els.drop.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();els.file.click()}});
els.file.addEventListener('change',e=>{const file=e.target.files?.[0];e.target.value='';setSource(file);});
for(const e of ['dragenter','dragover'])els.drop.addEventListener(e,ev=>{ev.preventDefault();els.drop.classList.add('drag')});
for(const e of ['dragleave','drop'])els.drop.addEventListener(e,ev=>{ev.preventDefault();els.drop.classList.remove('drag')});
els.drop.addEventListener('drop',e=>setSource(e.dataTransfer.files?.[0]));
function totalSteps(){return project?project.strokes.length+project.fills.length:0;}
function resizeCanvases(){
  if(!project)return;
  const {width:w,height:h}=project;
  els.artboard.style.aspectRatio=`${w} / ${h}`;
  for(const canvas of [els.stroke,els.paint]){
    canvas.width=w;canvas.height=h;
  }
  els.recordCanvas.width=1;els.recordCanvas.height=1;
  strokeCtx=els.stroke.getContext('2d');
  paintCtx=els.paint.getContext('2d',{willReadFrequently:true});
  captureCtx=els.recordCanvas.getContext('2d');
  strokeCtx.lineWidth=project.line_width||1.05;
  strokeCtx.lineCap='round';strokeCtx.lineJoin='round';strokeCtx.strokeStyle='#27272a';
  paintCtx.fillStyle='#fff';paintCtx.fillRect(0,0,w,h);
  els.paint.style.display=showColor?'block':'none';
  els.stroke.style.display=showLines?'block':'none';
}
function drawStroke(s){
  if(!s || !s.points || s.points.length<2)return;
  strokeCtx.strokeStyle=s.color||'#27272a';
  strokeCtx.lineWidth=s.width||project.line_width||1.05;
  strokeCtx.beginPath();
  const pts=s.points;
  strokeCtx.moveTo(pts[0][0],pts[0][1]);
  for(let i=1;i<pts.length;i++)strokeCtx.lineTo(pts[i][0],pts[i][1]);
  strokeCtx.stroke();
}
function drawFill(f){
  if(f.triangle){window.MathLineTriangle.paint(paintCtx,f,project.width,project.height);return;}
  if(f.surface){window.MathLineSurface.paint(paintCtx,f,project.width,project.height);return;}
  paintCtx.fillStyle=f.color;
  if(f.gradient){const g=f.gradient;const gradient=paintCtx.createLinearGradient(...g.start,...g.end);gradient.addColorStop(0,g.colors[0]);gradient.addColorStop(1,g.colors[1]);paintCtx.fillStyle=gradient;}
  paintCtx.beginPath();
  const shared=project.stats.map_geometry==='shared_grid_v1';
  const point=p=>shared?window.MathLineMap.gridPoint(p):p;
  for(const ring of f.rings){
    if(!ring||ring.length<3)continue;
    paintCtx.moveTo(...point(ring[0]));
    for(let i=1;i<ring.length;i++)paintCtx.lineTo(...point(ring[i]));
    paintCtx.closePath();
  }
  paintCtx.fill('evenodd');
}
function drawSteps(from,to){
  const strokeLength=project.strokes.length;
  for(let i=from;i<to;i++){
    if(i<strokeLength)drawStroke(project.strokes[i]);
    else drawFill(project.fills[i-strokeLength]);
  }
}
function drawTo(target){
  if(!project)return;
  target=Math.max(0,Math.min(totalSteps(),Math.floor(target)));
  if(target<position){
    strokeCtx.clearRect(0,0,project.width,project.height);
    paintCtx.fillStyle='#fff';paintCtx.fillRect(0,0,project.width,project.height);
    drawSteps(0,target);
  }else if(target>position){drawSteps(position,target)}
  position=target;
  updateProgress();
  updateEquations();
  updateCapture();
}
function updateProgress(){
  if(!project)return;
  const s=project.strokes.length,total=totalSteps();
  if(position<s)els.stage.textContent='正在繪製線條 · 數學方程式';
  else if(position<total)els.stage.textContent='正在填入色彩 · 向量多邊形';
  else els.stage.textContent='繪製完成';
  els.counter.textContent=fmtNum(position)+' / '+fmtNum(total);
  els.timeline.value=total?Math.round(position/total*1000):0;
  $('eq-count').textContent=fmtNum(Math.min(position,s));
  els.play.textContent=playing?'Ⅱ 暫停':(position===total?'↻ 重播':'▶ 播放');
}
function addText(container,className,text) {
  const el=document.createElement('div');el.className=className;el.textContent=String(text);container.appendChild(el);return el;
}
function updateModelOverview() {
  const root=$('equationModels');root.replaceChildren();
  equationModels=EquationTracker.getModels(project?.strokes||[]);
  $('modelCount').textContent=equationModels.length+' 種';
  if(!equationModels.length){addText(root,'eq-empty','尚無可使用的方程式模型。');return;}
  for(const model of equationModels) {
    const card=document.createElement('div');card.className='model-card';
    const heading=document.createElement('div');heading.className='model-heading';
    addText(heading,'model-name',model.label);
    addText(heading,'model-count',fmtNum(model.count)+' 條');
    card.appendChild(heading);addText(card,'model-math',model.form);root.appendChild(card);
  }
}
function updateEquations(){
  if(!project)return;
  const end=Math.min(position,project.strokes.length);
  // The upper list shows bounded recent formulas, not every item on each animation frame.
  const start=Math.max(0,end-16),fragment=document.createDocumentFragment();
  if(end===0)addText(fragment,'eq-empty','開始播放後，這裡會顯示最近繪製的公式。');
  for(let i=start;i<end;i++) {
    const item=project.strokes[i],line=document.createElement('div');
    line.className='eq-item'+(i===end-1?' current':'');
    const num=document.createElement('span');num.className='eq-no';num.textContent=String(i+1).padStart(5,'0');
    const div=document.createElement('div');div.className='eq-formula';
    const tag=document.createElement('span');tag.className='eq-type';
    tag.textContent=EquationTracker.MODEL_NAMES[item.type]||item.type;
    const f=document.createElement('span');f.textContent=item.formula;
    div.append(tag,f);line.append(num,div);fragment.appendChild(line);
  }
  els.equations.replaceChildren(fragment);
  if(end!==previousEquationIndex){
    els.equations.scrollTop=els.equations.scrollHeight;
    previousEquationIndex=end;
  }
  const filling=position>project.strokes.length;
  $('activeEquationNumber').textContent=filling?'已完成':end>0?'#'+fmtNum(end):'—';
  $('activeEquation').textContent=filling?'曲線已完成：目前為彩色色塊填充階段，不新增方程式。':end>0?project.strokes[end-1].formula:'尚未開始繪製線條。';
  updateLiveCalculations();
}
function addMetric(root,label,value,unit='') {
  const item=document.createElement('div');item.className='calc-metric';
  addText(item,'calc-label',label);addText(item,'calc-value',String(value)+(unit?' '+unit:''));root.appendChild(item);
}
function updateLiveCalculations() {
  const root=$('liveCalculations');root.replaceChildren();
  // The backend reports real analysis-stage percentages. It does not stream
  // per-curve optimizer coefficients; do not pretend those are available.
  if(activeJobStatus) {
    const job=activeJobStatus;
    $('calcState').textContent='圖片運算中';
    const progress=document.createElement('div');progress.className='calc-progress';
    addText(progress,'calc-label','瀏覽器運算進度');
    addText(progress,'calc-progress-value',EquationTracker.format(Number(job.percent)||0)+'%');
    const bar=document.createElement('progress');bar.max=100;bar.value=Number(job.percent)||0;
    bar.setAttribute('aria-label','瀏覽器圖片運算進度');progress.append(bar);root.append(progress);
    const grid=document.createElement('div');grid.className='calc-grid';
    addMetric(grid,'運算階段',job.stage||'準備中');
    addMetric(grid,'工作狀態',job.status||'queued');
    addMetric(grid,'已經過時間',EquationTracker.format((performance.now()-jobStartedAt)/1000),'秒');
    root.append(grid);
    addText(root,'calc-explanation','這些是本機 Worker 提供的真實工作進度；曲線座標、幾何數值及方程式會在分析完成後配合動畫逐條顯示。');
    return;
  }
  const m=EquationTracker.playbackMetrics(project,position);
  $('calcState').textContent=m.phase==='stroke'?'線條繪製':m.phase==='fill'?'色彩填充':m.phase==='ready'?'準備中':'待機';
  if(m.phase==='idle'){addText(root,'eq-empty','載入圖片後即可查看計算數據。');return;}
  const progress=document.createElement('div');progress.className='calc-progress';
  addText(progress,'calc-label','繪製進度');addText(progress,'calc-progress-value',fmtNum(m.drawn)+' / '+fmtNum(m.total)+' · '+EquationTracker.format(m.percent)+'%');
  const bar=document.createElement('progress');bar.max=100;bar.value=m.percent;bar.setAttribute('aria-label','即時運算進度');progress.append(bar);root.append(progress);
  if(m.phase==='ready'){addText(root,'calc-explanation','尚未繪製曲線。點選「播放」，或拖曳中央進度條。');return;}
  if(m.phase==='fill') {
    addText(root,'calc-explanation','目前處理色塊填充，不是曲線方程式求解。');
    const grid=document.createElement('div');grid.className='calc-grid';
    addMetric(grid,'目前色塊',fmtNum(m.fillIndex)+' / '+fmtNum(m.fillCount));
    addMetric(grid,'填入顏色',m.color);
    addMetric(grid,'輪廓環數量',m.ringCount);
    addMetric(grid,'區域面積',m.area===null?'—':EquationTracker.format(m.area),'px²');root.append(grid);
    return;
  }
  const g=m.geometry;
  if(!g){addText(root,'eq-empty','目前曲線沒有足夠的合法座標資料可計算。');return;}
  addText(root,'calc-focus',`第 ${fmtNum(m.strokeIndex)} / ${fmtNum(m.strokeCount)} 條 · ${EquationTracker.MODEL_NAMES[m.type]||m.type}`);
  const grid=document.createElement('div');grid.className='calc-grid';
  addMetric(grid,'起點 (x₁,y₁)',`(${EquationTracker.format(g.start[0])}, ${EquationTracker.format(g.start[1])})`);
  addMetric(grid,'終點 (x₂,y₂)',`(${EquationTracker.format(g.end[0])}, ${EquationTracker.format(g.end[1])})`);
  addMetric(grid,'取樣中點',`(${EquationTracker.format(g.mid[0])}, ${EquationTracker.format(g.mid[1])})`);
  addMetric(grid,'擬合 RMS',g.rms===null?'—':EquationTracker.format(g.rms),'px');
  addMetric(grid,'弦長',EquationTracker.format(g.chord),'px');
  addMetric(grid,'取樣折線長度',EquationTracker.format(g.sampledLength),'px');
  addMetric(grid,'取樣座標數',fmtNum(g.pointCount));
  root.append(grid);
  const proof=document.createElement('div');proof.className='calc-proof';
  addText(proof,'calc-proof-title','實際座標代入與計算');
  addText(proof,'calc-proof-line',`Δx = ${EquationTracker.format(g.end[0])} − (${EquationTracker.format(g.start[0])}) = ${EquationTracker.format(g.dx)}`);
  addText(proof,'calc-proof-line',`Δy = ${EquationTracker.format(g.end[1])} − (${EquationTracker.format(g.start[1])}) = ${EquationTracker.format(g.dy)}`);
  addText(proof,'calc-proof-line',`弦長 = √(Δx² + Δy²) = ${EquationTracker.format(g.chord)} px`);
  addText(proof,'calc-proof-line',`取樣曲線長 ≈ Σ√[(Δxᵢ)²+(Δyᵢ)²] = ${EquationTracker.format(g.sampledLength)} px`);
  root.append(proof);
  addText(root,'calc-explanation','以上數值根據原版擬合後的取樣座標即時統計；並非重新計算擬合係數。');
}
function updateCapture(){
  if(!recordSession||recordSession.exact||!project)return;
  const w=els.recordCanvas.width,h=els.recordCanvas.height;
  captureCtx.fillStyle='white';captureCtx.fillRect(0,0,w,h);
  if(recordSession.view!=='line')captureCtx.drawImage(els.paint,0,0,w,h);
  if(recordSession.view!=='pure')captureCtx.drawImage(els.stroke,0,0,w,h);
}
function setView(mode){
  showColor=mode!=='line';showLines=mode!=='pure';
  els.paint.style.display=showColor?'block':'none';
  els.stroke.style.display=showLines?'block':'none';
  $('viewLine').classList.toggle('active',mode==='line');
  $('viewColor').classList.toggle('active',mode==='color');
  $('viewPure').classList.toggle('active',mode==='pure');
  updateCapture();
}
$('viewLine').addEventListener('click',()=>setView('line'));
$('viewColor').addEventListener('click',()=>setView('color'));
$('viewPure').addEventListener('click',()=>setView('pure'));
function updateExportDimensions(){
  if(!project){$('exportDimensions').textContent='—';return;}
  const scale=Number(els.exportScale.value),w=project.width*scale,h=project.height*scale;
  const tooBig=($('experienceMode').value==='tablet'&&scale>2)||Math.max(w,h)>limits.global.png_side||w*h>limits.global.png_pixels;
  $('exportDimensions').textContent=`${fmtNum(w)} × ${fmtNum(h)} px${tooBig?' · 超過限制':''}`;
  $('exportDimensions').classList.toggle('error',tooBig);
  $('exportPNG').disabled=tooBig||isGenerating||!!recordSession;
}
els.exportScale.addEventListener('change',updateExportDimensions);
function setRunning(value){playing=value;lastTime=0;fraction=0;updateProgress()}
function tick(now){
  requestAnimationFrame(tick);
  if(recordSession&&recording?.state==='recording'){
    const s=recordSession;
    if(s.start===null)s.start=now;
    const elapsed=(now-s.start)/1000;
    const target=s.offset+window.MathLineAnimation.target(elapsed,s.duration,s.steps);
    if(target>position)drawTo(target);
    else updateCapture();
    $('videoStatus').textContent=`錄影 ${Math.min(elapsed,s.duration+s.hold).toFixed(1)} / ${s.duration+s.hold} 秒`;
    if(elapsed>=s.duration&&s.finished===null)s.finished=now;
    if(s.finished!==null&&(now-s.finished)/1000>=s.hold)stopVideo();
    return;
  }
  if(!playing||!project)return;
  if(lastTime===0){lastTime=now;return;}
  const elapsed=Math.min((now-lastTime)/1000,0.18);lastTime=now;
  fraction+=elapsed*Number(els.speed.value);
  const n=Math.min(450,Math.floor(fraction));
  if(n>0){fraction-=n;drawTo(position+n)}
  if(position>=totalSteps())setRunning(false);
}
requestAnimationFrame(tick);
els.play.addEventListener('click',()=>{
  if(!project||recordSession)return;
  if(position>=totalSteps())drawTo(0);
  setRunning(!playing);
});
els.reset.addEventListener('click',()=>{if(!project||recordSession)return;setRunning(false);drawTo(0)});
els.skip.addEventListener('click',()=>{if(!project||recordSession)return;setRunning(false);drawTo(totalSteps())});
els.timeline.addEventListener('input',()=>{
  if(!project||recordSession)return;
  setRunning(false);
  drawTo(Math.round(Number(els.timeline.value)/1000*totalSteps()));
});
function enableExports(on){
  for(const id of ['exportPNG','exportSVG','exportTXT','exportJSON','reset','play','skip'])$(id).disabled=!on;
  els.timeline.disabled=!on;
  if(on)updateExportDimensions();
  els.record.disabled=!on||(!$('videoEngine').value.includes('frames')&&(!window.MediaRecorder||!els.recordCanvas.captureStream));
}
function refreshMapLab(reset=false){
  const st=project?.stats, isMap=st?.color_mode==='four_color_map';
  $('mapLab').hidden=!isMap;
  $('mapLabControls').hidden=!isMap||!st.map_verified;
  $('mapNeighbors').replaceChildren();
  if(!isMap)return;
  $('mapAuditStatus').textContent=st.map_verified?'幾何覆蓋及共邊鄰接驗證通過。':'舊版地圖只保存歷史統計，沒有可重新驗證的共用邊界。請使用原圖重新生成。';
  if(!st.map_verified)return;
  $('mapAuditSummary').textContent=`格網 ${st.map_resolution.join(' × ')}；${fmtNum(st.map_regions)} 個區域；${fmtNum(st.map_edges)} 組鄰接；${st.map_used_colors} 種實際區域色${st.map_background_separate?"＋獨立白背景":""}；覆蓋 100%；衝突 ${st.map_conflicts}；1–4 格小區域 ${fmtNum(st.map_small_regions)} 個。`;
  const el=$('mapRegion');el.max=String(st.map_regions);if(reset)el.value='1';
  const id=Number(el.value)-1;const r=window.MathLineMap.inspect(st.map_topology,id);
  if(!r){$('mapRegionInfo').textContent='請輸入有效區域編號。';$('mapNeighborNote').textContent='';return;}
  $('mapRegionInfo').textContent=`區域 ${r.id+1} · 色 ${r.color+1}（${project.palette[r.color]}）· 面積 ${fmtNum(r.area)} 格 · 鄰居 ${r.neighbors.length} 個`;
  for(const n of r.neighbors.slice(0,30)){
    const tr=document.createElement('tr');for(const val of [n.id+1,n.color+1,n.units]){const td=document.createElement('td');td.textContent=String(val);tr.append(td);} $('mapNeighbors').append(tr);
  }
  $('mapNeighborNote').textContent=r.neighbors.length>30?'顯示前 30 個鄰居；完整資料請匯出 JSON。':r.neighbors.length===0?'此區域沒有其他相鄰區域。':'';
}
$('mapRegion').addEventListener('input',()=>refreshMapLab());
$('exportMapGraph').addEventListener('click',()=>{
  if(!project?.stats?.map_verified)return;
  const st=project.stats;Web.download(JSON.stringify({version:Web.version,kind:'mathline-map-graph',resolution:st.map_resolution,palette:project.palette,region_id_base:0,regions:st.map_topology.regions,edges:st.map_topology.edges,columns:{regions:['id','color_index','area_cells'],edges:['region_a','region_b','shared_edge_units']}},null,2),'application/json','MathLineStudio_map_graph.json');
});
function populateStats(){
  if(!project)return;
  const st=project.stats;
  $('stat-equations').textContent=fmtNum(st.equations);
  $('stat-contours').textContent=Number.isFinite(st.contours_used)?fmtNum(st.contours_used):'—';
  $('stat-error').textContent=st.rms_mean_px==null?'—':st.rms_mean_px+' px';
  $('stat-colors').textContent=fmtNum(st.palette_size)+' 色 / '+fmtNum(st.filled_regions)+' 區'+(st.color_mode==='four_color_map'?(st.map_verified?' · 共邊衝突 '+fmtNum(st.map_conflicts):' · 舊地圖未重新驗證'):'')+(st.brush_regions?' · 筆觸 '+fmtNum(st.brush_regions):'');
  $('curveQualityStatus').textContent=st.curve_policy==='guarded'?`略過 ${fmtNum(st.rejected_segments||0)} 個超出偏離容許值的區段。`:'原版分段或舊專案。';
  $('coverageStatus').textContent=['adaptive','gradient','surface','mesh','hybrid'].includes(st.coverage_mode)?`自適應底層 ${fmtNum(st.base_regions||0)} 區；三角網格 ${fmtNum(st.mesh_regions||0)} 區；二次曲面 ${fmtNum(st.surface_regions||0)} 區；漸層 ${fmtNum(st.gradient_regions||0)} 區；細節 ${fmtNum(st.detail_regions||0)} 區。${st.coverage_mode==='hybrid'?`局部補強 ${fmtNum(st.hybrid_patches||0)} 組（僅在有剩餘色塊預算時接受降低 1× 純彩色誤差的區域）。`:''}` : '傳統色塊／四色模式';
  $('paletteCount').textContent=fmtNum(st.palette_size)+' 種色彩（預覽最多 128 色）'+(st.color_resolution?' · 色塊 '+st.color_resolution.join(' × ')+' px':'');
  $('paletteStrip').replaceChildren(...(project.palette||[]).slice(0,128).map(hex=>{const el=document.createElement('span');el.style.backgroundColor=hex;el.title=hex;return el}));
  updateExportDimensions();refreshMapLab(true);
}
let isGenerating=false;
if((navigator.maxTouchPoints>1&&/Mac|iPad|Android/i.test(navigator.platform+' '+navigator.userAgent))||/iPad|Android/i.test(navigator.userAgent)){ $('experienceMode').value='tablet';els.size.value='550';els.budget.value='1000';els.colors.value='64'; }
applyProfile();
function setBusy(on){
  isGenerating=on;els.generate.disabled=on||!sourceFile;els.batchStart.disabled=on;
  $('openProject').disabled=on;$('clearProject').disabled=on;els.file.disabled=on;$('experienceMode').disabled=on;$('maxPreset').disabled=on;
  for(const id of ['budget','budget-number','size','mode','threshold','min_contour','colored','colors','colors-number','detail','precision','line_width','coverageMode','mapPolicy','stylePreset','curvePolicy','strokeStyle'])$(id).disabled=on;
  for(const id of ['styleStrength','styleSimplify','styleGlow'])$(id).disabled=on||els.stylePreset.value==='none';
  for(const id of ['brushDensity','brushLength','brushSwirl','brushPreserve','brushFinish'])$(id).disabled=on||els.stylePreset.value!=='painterly';
  renderInquiry();
  if(on){setRunning(false);enableExports(false);}else enableExports(!!project);window.MathLineModelLab?.enabled();window.MathLineQuality?.sync();
}
// Shared reset for clearing a project and replacing the source image.
function resetProjectPresentation(){
  project=null;position=0;equationModels=[];previousEquationIndex=-1;setRunning(false);
  $('emptyState').hidden=false;
  for(const layer of [els.paint,els.stroke,els.recordCanvas]){layer.width=1;layer.height=1;}
  els.artboard.style.aspectRatio='4 / 3';$('paletteStrip').replaceChildren();$('paletteCount').textContent='尚未產生';
  $('coverageStatus').textContent='尚未產生色彩重建結果。';$('curveQualityStatus').textContent='尚未產生曲線。';
  $('equationModels').replaceChildren();els.equations.replaceChildren();$('liveCalculations').replaceChildren();
  $('activeEquation').textContent='播放時會顯示正在繪製的公式。';$('activeEquationNumber').textContent='—';$('modelCount').textContent='0 種';
  for(const id of ['stat-equations','stat-contours','stat-error','stat-colors','exportDimensions'])$(id).textContent='—';
  $('exportDimensions').classList.remove('error');
  $('eq-count').textContent='0';$('calcState').textContent='待機';els.stage.textContent='尚未產生曲線';els.counter.textContent='0 / 0';els.timeline.value=0;els.play.textContent='▶ 播放';
  refreshMapLab(true);enableExports(false);
}
function clearProject(){
  if(isGenerating||recordSession!==null){notice('請先停止錄影或取消運算。',true);return;}
  Web.reset();resetInquiry();resetProjectPresentation();sourceFile=null;
  if(sourceUrl)URL.revokeObjectURL(sourceUrl);sourceUrl=null;
  els.file.value='';$('projectInput').value='';$('batchInput').value='';els.preview.removeAttribute('src');els.preview.hidden=true;
  els.sourceName.textContent='';els.sourceName.hidden=true;$('drop-placeholder').hidden=false;
  els.generate.disabled=true;window.MathLineModelLab?.enabled();window.MathLineQuality?.sync();notice('已清除本頁圖片、專案及運算環境；已下載檔案不會刪除。');
}
$('clearProject').addEventListener('click',clearProject);
function applyProject(result,fromSaved=false){
  if(result.version!==Web.version)throw Error('專案回傳版本不一致');
  window.MathLineQuality?.reset(false);project=result;position=0;showColor=project.fills.length>0;showLines=true;
  setRunning(false);resizeCanvases();$('emptyState').hidden=true;
  setView(showColor?(project.stats.map_verified?'pure':'color'):'line');populateStats();enableExports(true);previousEquationIndex=-1;updateModelOverview();updateProgress();updateEquations();
  const name=fromSaved?'已重新開啟':'已建立';
  const styleNote=project?.stats?.source_style && project.stats.source_style!=='none' ? ` 已套用「${project.stats.source_style_label||project.stats.source_style}」前處理。` : '';
  notice(`${name} ${fmtNum(project.strokes.length)} 條曲線、${fmtNum(project.stats.palette_size)} 種顏色、${fmtNum(project.fills.length)} 個色塊。` + (project.stats.safety_limit_applied?' 提醒：目標已依引擎安全限額處理。':'') + styleNote);
}
els.generate.addEventListener('click',async()=>{
  if(!sourceFile||isGenerating||recordSession!==null)return;
  setBusy(true);els.generate.textContent='正在運算…';notice('正在本機分析圖片。');
  try{const params=settings(),started=performance.now();if(params.style==='painterly'&&params.colored&&(params.colors===4||params.coverage==='legacy'))throw Error('數學油畫請選 5 色以上與自適應色彩底層。');const result=readJSON(await runJob('analyze',sourceFile,params));applyProject(result);
    lastSample=Inquiry.snapshot(result,params,(performance.now()-started)/1000);renderInquiry();
    if(!sourceUrl&&sourceFile){sourceUrl=URL.createObjectURL(sourceFile);els.preview.src=sourceUrl;els.preview.hidden=false;$('drop-placeholder').hidden=true;}
    setRunning(true);}
  catch(e){notice('產生失敗：'+e.message,true);}
  finally{setBusy(false);els.generate.textContent='✦ 重新生成數學曲線';}
});
$('openProject').addEventListener('click',()=>$('projectInput').click());
$('projectInput').addEventListener('change',async event=>{
  const file=event.target.files?.[0];event.target.value='';if(!file||isGenerating||recordSession!==null)return;
  if(file.size>($('experienceMode').value==='tablet'?16:limits.global.json_mib)*1024*1024){notice(`專案 JSON 不得超過 ${$('experienceMode').value==='tablet'?16:limits.global.json_mib} MiB。`,true);return;}
  setBusy(true);
  try{
    const data=readJSON(await runJob('load',file,{profile:$('experienceMode').value}));
    if(sourceUrl){URL.revokeObjectURL(sourceUrl);sourceUrl=null;}
    sourceFile=null;els.file.value='';els.preview.removeAttribute('src');els.preview.hidden=true;$('drop-placeholder').hidden=false;els.sourceName.hidden=true;els.sourceName.textContent='';
    resetInquiry();applyProject(data,true);drawTo(totalSteps());
  }catch(e){notice('開啟專案失敗：'+e.message,true);}
  finally{setBusy(false);}
});
$('batchStart').addEventListener('click',()=>{if(!isGenerating)$('batchInput').click()});
$('batchInput').addEventListener('change',async event=>{
  const file=event.target.files?.[0];event.target.value='';if(!file||isGenerating||recordSession!==null)return;
  if(!/\.zip$/i.test(file.name)||file.size>currentLimits().file_mib*1024*1024){notice(`請選擇不超過 ${currentLimits().file_mib} MiB 的 ZIP。`,true);return;}
  setBusy(true);
  try{const result=await runJob('batch',file,settings());Web.download(result,'application/zip','MathLineStudio_batch.zip');notice('批次運算完成，已要求瀏覽器下載 ZIP。');}
  catch(e){notice('批次失敗：'+e.message,true);}
  finally{setBusy(false);}
});
async function downloadExport(format){
  if(!project||isGenerating||recordSession!==null)return;
  const scale=Number(els.exportScale.value);
  if(format==='png'&&(project.width*project.height*scale**2>limits.global.png_pixels||Math.max(project.width,project.height)*scale>limits.global.png_side)){notice('PNG 超出像素或邊長上限。',true);return;}
  setBusy(true);
  try{
    const payload=new TextEncoder().encode(JSON.stringify(project));
    const bytes=await runJob('export',payload.buffer,{format,color:showColor,lines:showLines,scale,profile:$('experienceMode').value});
    const mime={png:'image/png',svg:'image/svg+xml',txt:'text/plain;charset=utf-8',json:'application/json'}[format];
    Web.download(bytes,mime,'MathLineStudio_'+(format==='png'?`${project.width*scale}x${project.height*scale}`:'project')+'.'+format);
    notice('匯出完成，已要求瀏覽器下載。');
  }catch(e){notice('匯出失敗：'+e.message,true);}
  finally{setBusy(false);}
}
for(const fmt of ['PNG','SVG','TXT','JSON'])$('export'+fmt).addEventListener('click',()=>downloadExport(fmt.toLowerCase()));
const videoControls=['videoSize','videoFPS','videoDuration','videoHold','videoFormat','videoView','videoEngine','videoOrder'];
let frameCancel=null;
$('videoEngine').addEventListener('change',()=>{const exact=$('videoEngine').value==='frames';$('videoFormat').disabled=exact;$('videoOrder').disabled=!exact;if(exact)$('videoFormat').value='webm';enableExports(!!project&&!isGenerating);});
$('videoOrder').disabled=true;
function stopVideo(){if(frameCancel){frameCancel.abort();els.record.disabled=true;return;}if(recording&&recording.state!=='inactive'){setRunning(false);recording.stop();els.record.disabled=true;}}
function lockVideo(on){
  for(const id of [...videoControls,'reset','play','skip','timeline','viewLine','viewColor','viewPure','generate','batchStart','openProject','clearProject','file','experienceMode','maxPreset','labRun'])$(id).disabled=on;
  if(on){for(const id of ['exportPNG','exportSVG','exportTXT','exportJSON'])$(id).disabled=true;}
  window.MathLineQuality?.sync();if(!on){els.generate.disabled=!sourceFile;enableExports(!!project);window.MathLineModelLab?.enabled();const exact=$('videoEngine').value==='frames';$('videoFormat').disabled=exact;$('videoOrder').disabled=!exact;}
}
async function exportFrames(){
  const [w,h]=window.MathLineAnimation.dimensions(project.width,project.height,Number($('videoSize').value));
  const fps=Number($('videoFPS').value),seconds=Number($('videoDuration').value),hold=Number($('videoHold').value),view=$('videoView').value,order=$('videoOrder').value;
  if($('experienceMode').value==='tablet'&&(Math.max(w,h)>1280||fps>30||seconds>60)){notice('平板逐影格上限 HD／30 FPS／60 秒。',true);return;}
  if(view!=='line'&&!project.fills.length){notice('沒有彩色區域，請選純線稿。',true);return;}
  setRunning(false);frameCancel=new AbortController();recordSession={view,exact:true};lockVideo(true);els.record.textContent='■ 取消逐影格輸出';
  $('videoStatus').textContent='準備逐影格編碼…';
  try{const blob=await window.MathLineFrameVideo.encode(project,{w,h,fps,seconds,hold,view,order},frameCancel.signal,(n,total)=>{$('videoStatus').textContent=`逐影格 ${n} / ${total}（${Math.floor(n/total*100)}%）`;});
    Web.download(blob,'video/webm','MathLineStudio_frames.webm');notice('逐影格影片已產生，已要求瀏覽器下載。');$('videoStatus').textContent='逐影格輸出完成';
  }catch(e){notice('逐影格輸出：'+e.message,true);$('videoStatus').textContent='輸出未完成';}
  finally{frameCancel=null;recordSession=null;lockVideo(false);els.record.textContent='開始純繪圖錄影';}
}
els.record.addEventListener('click',()=>{
  if(recordSession){stopVideo();return;}
  if(!project||isGenerating)return;
  if($('videoEngine').value==='frames'){void exportFrames();return;}
  if(!window.MediaRecorder||!els.recordCanvas.captureStream)return;
  let stream;
  try{
    const mime=window.MathLineAnimation.candidates($('videoFormat').value).find(x=>MediaRecorder.isTypeSupported(x));
    if(!mime)throw Error('不支援所選影片格式，請切換自動或 WebM。');
    const [w,h]=window.MathLineAnimation.dimensions(project.width,project.height,Number($('videoSize').value));
    const fps=Number($('videoFPS').value),duration=Number($('videoDuration').value),hold=Number($('videoHold').value),view=$('videoView').value;
    if($('experienceMode').value==='tablet'&&(Math.max(w,h)>1280||fps>30||duration>60))throw Error('平板模式錄影上限 HD／30 FPS／60 秒。');
    if(view!=='line'&&!project.fills.length)throw Error('沒有彩色區域，請選純線稿。');
    setRunning(false);drawTo(view==='pure'?project.strokes.length:0);
    els.recordCanvas.width=w;els.recordCanvas.height=h;captureCtx=els.recordCanvas.getContext('2d');
    const chunks=[];let bytes=0,failed=false;
    stream=els.recordCanvas.captureStream(fps);
    const rec=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:Math.min(24_000_000,Math.max(2_000_000,Math.round(w*h*fps*.10)))});
    recording=rec;recordSession={start:null,finished:null,duration,hold,view,offset:view==='pure'?project.strokes.length:0,steps:view==='pure'?project.fills.length:view==='line'?project.strokes.length:totalSteps()};
    rec.ondataavailable=e=>{if(e.data.size>0){bytes+=e.data.size;if(bytes>256*1024*1024){failed=true;notice('影片超過 256 MiB，請降低解析度或長度。',true);stopVideo();}else chunks.push(e.data);}};
    rec.onerror=()=>{failed=true;notice('瀏覽器錄影失敗，請降低解析度或改用其他格式。',true);stopVideo();};
    rec.onstop=()=>{
      stream.getTracks().forEach(t=>t.stop());
      const type=rec.mimeType||mime,extension=type.includes('mp4')?'mp4':'webm';
      if(!failed&&chunks.length){Web.download(new Blob(chunks,{type}),type,'MathLineStudio_animation.'+extension);notice('已要求瀏覽器下載 '+extension.toUpperCase()+' 純繪圖影片。');}
      recordSession=null;recording=null;lockVideo(false);els.record.textContent='開始純繪圖錄影';$('videoStatus').textContent=failed?'錄影未完成':'錄影已結束';
      els.recordCanvas.width=1;els.recordCanvas.height=1;captureCtx=els.recordCanvas.getContext('2d');
    };
    updateCapture();rec.start(1000);lockVideo(true);els.record.textContent='■ 停止錄製';
    notice(`正在錄製 ${w} × ${h} / ${fps} FPS 目標影片；請保持分頁在前景。`);
  }catch(e){stream?.getTracks().forEach(t=>t.stop());els.recordCanvas.width=1;els.recordCanvas.height=1;recordSession=null;recording=null;lockVideo(false);notice('錄影失敗：'+e.message,true);}
});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&recordSession){notice('分頁離開前景，已停止錄影。',true);stopVideo();}});
// Release label is generated from python/version.py by scripts/check_release.py.
window.addEventListener('pagehide',()=>Web.reset());
