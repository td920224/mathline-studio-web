'use strict';
// One in-flight operation, cancellation by terminating the dedicated worker.
window.MathLineWeb = (()=>{
  const VERSION="0.10.0";
  let worker=null, pending=null, sequence=0, epoch=0;
  function reset(message='運算已取消。'){
    epoch++;if(worker)worker.terminate(); worker=null;
    if(pending){const p=pending;pending=null;clearTimeout(p.timer);p.reject(Error(message));}
  }
  function create(){
    worker=new Worker(new URL('worker.js?v='+VERSION,document.baseURI));
    worker.onmessage=({data:m})=>{
      if(!pending||pending.id!==m.id)return;
      if(m.type==='progress'){pending.onProgress?.(m.percent,m.stage);return;}
      const p=pending;pending=null;clearTimeout(p.timer);
      if(m.type==='done'&&m.version===VERSION)p.resolve(m.bytes);else if(m.type==='done'){reset();p.reject(Error('運算版本不一致，請重新載入。'));}else{reset();p.reject(Error(m.message||'運算失敗。'));}
    };
    worker.onerror=()=>reset('無法啟動瀏覽器運算環境。請確認網路及瀏覽器相容性。');
    worker.onmessageerror=()=>reset('運算資料傳輸失敗。');
  }
  async function run(op,input,params={},onProgress){
    if(pending)throw Error('已有工作進行中。');
    const generation=epoch;
    const bytes=input instanceof ArrayBuffer?input:await input.arrayBuffer();
    if(generation!==epoch)throw Error('運算已取消。');
    if(pending)throw Error('已有工作進行中。');
    if(!worker)create();
    return new Promise((resolve,reject)=>{
      const id=++sequence;
      const minutes=params.profile==='research'&&['analyze','compare','batch'].includes(op)?10:5;
      pending={id,resolve,reject,onProgress,timer:setTimeout(()=>reset(`運算超過 ${minutes} 分鐘，請降低設定後重試。`),minutes*60000)};
      try{worker.postMessage({id,op,params,bytes,version:VERSION},[bytes]);}catch(e){reset(String(e));}
    });
  }
  function download(bytes,mime,name){
    const url=URL.createObjectURL(new Blob([bytes],{type:mime}));
    const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  return {run,reset,download,version:VERSION};
})();
