'use strict';
// Reserve the job before reading the file; terminate Worker to cancel synchronous WASM.
window.MathLineWeb = (()=>{
  const VERSION="1.0.0";
  let worker=null, pending=null, sequence=0, idleTimer=null;
  const now=()=>typeof performance!=='undefined'?performance.now():Date.now();
  const counts={started:0,succeeded:0,failed:0,cancelled:0,timedOut:0,workers:0};
  let last=null;
  function clearIdle(){clearTimeout(idleTimer);idleTimer=null;}
  function release(){clearIdle();const w=worker;worker=null;if(w)w.terminate();}
  function finish(p,status,value){
    if(pending!==p)return;
    pending=null;clearTimeout(p.timer);
    last={operation:p.op,status,elapsedMs:Math.round(now()-p.start),readMs:p.readMs,inputBytes:p.inputBytes,outputBytes:status==='succeeded'?value.byteLength:0,stages:p.stages.map(x=>({...x})),workerTimings:p.workerTimings||null};
    counts[status]++;
    if(status==='succeeded'){
      if(p.profile==='tablet')release();else{clearIdle();idleTimer=setTimeout(release,120000);}
      p.resolve(value);
    }else{release();p.reject(Error(value));}
  }
  function reset(message='運算已取消。',status='cancelled'){
    if(pending)finish(pending,status,message);else release();
  }
  function create(){
    clearIdle();const w=new Worker(new URL('worker.js?v='+VERSION,document.baseURI));worker=w;counts.workers++;
    w.onmessage=({data:m})=>{
      const p=pending;if(worker!==w||!p||!m||p.id!==m.id)return;
      if(m.version!==VERSION){finish(p,'failed','運算版本不一致，請重新載入。');return;}
      if(m.type==='progress'){
        if(!Number.isFinite(m.percent)||m.percent<0||m.percent>100||typeof m.stage!=='string')return;
        const stage=m.stage.slice(0,160);if(p.stages.length<64&&p.stages.at(-1)?.stage!==stage)p.stages.push({stage,elapsedMs:Math.round(now()-p.start)});
        p.onProgress?.(m.percent,stage);return;
      }
      if(m.type==='done'&&m.bytes instanceof ArrayBuffer){
        if(m.timings&&['bootMs','computeMs','transferMs'].every(k=>Number.isFinite(m.timings[k])&&m.timings[k]>=0))p.workerTimings=Object.fromEntries(['bootMs','computeMs','transferMs'].map(k=>[k,Math.round(m.timings[k])]));
        finish(p,'succeeded',m.bytes);
      }else finish(p,'failed',typeof m.message==='string'?m.message.slice(0,500):'運算失敗。');
    };
    w.onerror=()=>{if(worker===w)reset('無法啟動瀏覽器運算環境。請確認網路及瀏覽器相容性。','failed');};
    w.onmessageerror=()=>{if(worker===w)reset('運算資料傳輸失敗。','failed');};
  }
  function run(op,input,params={},onProgress){
    if(pending)return Promise.reject(Error('已有工作進行中。'));
    clearIdle();
    return new Promise((resolve,reject)=>{
      const p={id:++sequence,op,profile:params.profile,resolve,reject,onProgress,start:now(),readMs:0,inputBytes:0,stages:[]};pending=p;counts.started++;
      const minutes=params.profile==='research'&&['analyze','compare','batch','quality'].includes(op)?10:5;
      p.timer=setTimeout(()=>{if(pending===p)reset(`運算超過 ${minutes} 分鐘，請降低設定後重試。`,'timedOut');},minutes*60000);
      const send=bytes=>{
        if(pending!==p)return;
        try{
          if(!(bytes instanceof ArrayBuffer))throw Error('輸入資料格式無效。');
          p.readMs=Math.round(now()-p.start);p.inputBytes=bytes.byteLength;
          if(!worker)create();
          worker.postMessage({id:p.id,op,params,bytes,version:VERSION},[bytes]);
        }catch(e){finish(p,'failed',String(e));}
      };
      try{if(input instanceof ArrayBuffer)send(input);else Promise.resolve(input.arrayBuffer()).then(send,e=>finish(p,'failed',String(e)));}catch(e){finish(p,'failed',String(e));}
    });
  }
  function diagnostics(){return {version:VERSION,worker:worker?'allocated':'released',active:pending?.op||null,counts:{...counts},last:last?JSON.parse(JSON.stringify(last)):null};}
  function download(bytes,mime,name){
    const url=URL.createObjectURL(new Blob([bytes],{type:mime}));
    const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  return {run,reset,download,diagnostics,version:VERSION};
})();
