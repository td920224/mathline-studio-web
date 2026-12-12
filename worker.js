'use strict';
// All file contents are transferred to this local worker, never to fetch().
const RUNTIME='https://cdn.jsdelivr.net/pyodide/v0.28.3/full/';
const VERSION='0.10.0';
const SOURCES=['version.py','four_color.py','engine.py','project_io.py','web_limits.py','web_bridge.py','model_lab.py','adaptive_color.py','curve_quality.py','color_models.py','painterly.py','map_topology.py','boundary_map.py','surface_models.py'];
let runtimePromise;
let busy=false;
function progress(id,percent,stage){self.postMessage({id,type:'progress',percent,stage});}
function boot(id){
  if(!runtimePromise) runtimePromise=(async()=>{
    progress(id,0,'載入 Python / WebAssembly（首次需下載運算套件）');
    importScripts(RUNTIME+'pyodide.js');
    const py=await loadPyodide({indexURL:RUNTIME});
    progress(id,1,'自動載入 NumPy、Pillow、OpenCV，無須安裝');
    await py.loadPackage(['numpy','pillow','opencv-python']);
    py.FS.mkdir('/mathline');
    for(const name of SOURCES){
      const url=new URL('python/'+name,self.location.href);url.searchParams.set('v',VERSION);
      const res=await fetch(url,{cache:'no-cache'});
      if(!res.ok) throw Error('無法載入 '+name);
      py.FS.writeFile('/mathline/'+name,await res.text());
    }
    py.runPython("import sys\nsys.path.insert(0,'/mathline')\nimport cv2, numpy, PIL, web_bridge");
    const actual=py.runPython('web_bridge.APP_VERSION');
    if(actual!==VERSION)throw Error('Python 版本不一致，請重新載入網頁。');
    progress(id,2,'運算環境已就緒 · '+actual);
    return py;
  })();
  return runtimePromise;
}
self.onmessage=async({data:m})=>{
  const {id,op,params,bytes}=m;
  if(busy){self.postMessage({id,type:'error',message:'已有運算進行中。'});return;}
  busy=true;
  let py;
  try{
    if(m.version!==VERSION)throw Error('前端與 Worker 版本不一致，請重新載入網頁。');
    py=await boot(id);
    py.FS.writeFile('/input.bin',new Uint8Array(bytes));
    py.globals.set('web_op',op);
    py.globals.set('web_params',JSON.stringify(params||{}));
    py.globals.set('web_progress',(n,s)=>progress(id,n,s));
    py.runPython("import json\nwith open('/input.bin','rb') as f: raw=f.read()\ntry:\n    result=web_bridge.dispatch(web_op,raw,json.loads(web_params),web_progress)\n    with open('/output.bin','wb') as f: f.write(result)\nfinally:\n    del raw\n    globals().pop('result',None)");
    const output=py.FS.readFile('/output.bin').slice();
    self.postMessage({id,type:'done',version:VERSION,bytes:output.buffer},[output.buffer]);
  }catch(e){
    const message=String(e?.message||e).trim().split('\n').filter(Boolean).at(-1);
    self.postMessage({id,type:'error',message:message||'運算失敗。'});
    if(!py)runtimePromise=undefined;
  }finally{
    if(py){for(const name of ['/input.bin','/output.bin']){try{py.FS.unlink(name);}catch{}}; for(const key of ['web_op','web_params','web_progress']){py.globals.delete(key);} }
    busy=false;
  }
};
