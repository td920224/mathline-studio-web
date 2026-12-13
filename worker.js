'use strict';
// All file contents are transferred to this local worker, never to fetch().
const RUNTIME='https://cdn.jsdelivr.net/pyodide/v0.28.3/full/';
const VERSION='1.0.0';
const SOURCES=['version.py','four_color.py','engine.py','project_io.py','web_limits.py','web_bridge.py','model_lab.py','adaptive_color.py','curve_quality.py','color_models.py','painterly.py','map_topology.py','boundary_map.py','surface_models.py','triangle_mesh.py','quality_lab.py','hybrid_color.py','image_guard.py'];
let runtimePromise;
let busy=false;
function progress(id,percent,stage){self.postMessage({id,type:'progress',version:VERSION,percent,stage});}
function resource(name){const url=new URL(name,self.location.href);url.searchParams.set('v',VERSION);return url;}
async function fetchLocal(name){const response=await fetch(resource(name),{cache:'no-cache',credentials:'omit',redirect:'error'});if(!response.ok)throw Error('無法載入 '+name);return response;}
async function verifiedSources(py){
  if(!self.crypto?.subtle)throw Error('無法進行模組完整性驗證，請使用 HTTPS 或 localhost。');
  const manifest=await (await fetchLocal('source_manifest.json')).json();
  if(manifest?.version!==VERSION||!manifest.sha256||Object.keys(manifest.sha256).length!==SOURCES.length||SOURCES.some(n=>typeof manifest.sha256[n]!=='string'||!/^[a-f0-9]{64}$/.test(manifest.sha256[n])))throw Error('Python 模組清單版本不一致或格式無效。');
  for(const name of SOURCES){
    const bytes=await (await fetchLocal('python/'+name)).arrayBuffer();
    const hash=Array.from(new Uint8Array(await self.crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
    if(hash!==manifest.sha256[name])throw Error('Python 模組完整性驗證失敗：'+name+'，請重新載入。');
    py.FS.writeFile('/mathline/'+name,new Uint8Array(bytes));
  }
}
// Match the audited package inventory; mismatch fails before user bytes enter Python.
const EXPECTED_RUNTIME = Object.freeze({pyodide:'0.28.3',pillow:'11.3.0',numpy:'2.2.5',opencv:'4.11.0'});
function verifyRuntime(actual){
  for(const [name,expected] of Object.entries(EXPECTED_RUNTIME)){
    if(actual?.[name]!==expected)throw Error('運算套件版本不符：'+name+'（預期 '+expected+'），請停止測試並檢查相依清單。');
  }
}
function boot(id){
  if(!runtimePromise) runtimePromise=(async()=>{
    progress(id,0,'載入 Python / WebAssembly（首次需下載運算套件）');
    importScripts(RUNTIME+'pyodide.js');
    const py=await loadPyodide({indexURL:RUNTIME});
    progress(id,1,'自動載入 NumPy、Pillow、OpenCV，無須安裝');
    await py.loadPackage(['numpy','pillow','opencv-python']);
    py.FS.mkdir('/mathline');
    progress(id,1,'驗證 Python 模組版本與 SHA-256');
    await verifiedSources(py);
    py.runPython("import sys\nsys.path.insert(0,'/mathline')\nimport cv2, numpy, PIL, web_bridge");
    const versions=JSON.parse(py.runPython("import json\njson.dumps({'pillow':PIL.__version__,'numpy':numpy.__version__,'opencv':cv2.__version__})"));
    verifyRuntime({...versions,pyodide:py.version});
    const actual=py.runPython('web_bridge.APP_VERSION');
    if(actual!==VERSION)throw Error('Python 版本不一致，請重新載入網頁。');
    progress(id,2,'運算環境已就緒 · '+actual);
    return py;
  })();
  return runtimePromise;
}
self.onmessage=async({data:m})=>{
  const {id,op,params,bytes}=m;
  if(busy){self.postMessage({id,type:'error',version:VERSION,message:'已有運算進行中。'});return;}
  busy=true;
  let py;
  const started=performance.now();
  try{
    if(m.version!==VERSION)throw Error('前端與 Worker 版本不一致，請重新載入網頁。');
    py=await boot(id);
    const ready=performance.now();
    py.FS.writeFile('/input.bin',new Uint8Array(bytes));
    py.globals.set('web_op',op);
    py.globals.set('web_params',JSON.stringify(params||{}));
    py.globals.set('web_progress',(n,s)=>progress(id,n,s));
    py.runPython("import json\nwith open('/input.bin','rb') as f: raw=f.read()\ntry:\n    result=web_bridge.dispatch(web_op,raw,json.loads(web_params),web_progress)\n    with open('/output.bin','wb') as f: f.write(result)\nfinally:\n    del raw\n    globals().pop('result',None)");
    const computed=performance.now();
    const output=py.FS.readFile('/output.bin').slice();
    const timings={bootMs:ready-started,computeMs:computed-ready,transferMs:performance.now()-computed};
    self.postMessage({id,type:'done',version:VERSION,timings,bytes:output.buffer},[output.buffer]);
  }catch(e){
    const message=String(e?.message||e).trim().split('\n').filter(Boolean).at(-1);
    self.postMessage({id,type:'error',version:VERSION,message:message||'運算失敗。'});
    if(!py)runtimePromise=undefined;
  }finally{
    if(py){for(const name of ['/input.bin','/output.bin']){try{py.FS.unlink(name);}catch{}}; for(const key of ['web_op','web_params','web_progress']){try{py.globals.delete(key);}catch{}} }
    busy=false;
  }
};
