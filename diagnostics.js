'use strict';
// Read-only local diagnostics. No filenames, image content, IDs, user agent or network calls.
(()=>{
  const $=id=>document.getElementById(id), web=window.MathLineWeb;
  const support=()=>({webAssembly:typeof WebAssembly==='object',worker:typeof Worker==='function',canvas:!!document.createElement('canvas').getContext('2d'),webCodecs:typeof VideoEncoder==='function'&&typeof VideoFrame==='function',mediaRecorder:typeof MediaRecorder==='function',secureContext:window.isSecureContext===true});
  function snapshot(){
    const canvasPixels=['paintLayer','strokeLayer','recordCanvas'].reduce((sum,id)=>{const c=$(id);return sum+c.width*c.height;},0);
    return {...web.diagnostics(),capabilities:support(),profile:$('experienceMode').value,canvasPixels,estimatedRgbaBytes:canvasPixels*4};
  }
  const labels={succeeded:'成功',failed:'失敗',cancelled:'取消',timedOut:'逾時'};
  function refresh(){
    const d=snapshot();const rows=[['版本',d.version],['運算環境',d.worker==='allocated'?'已配置 Worker':'未配置／已釋放'],['目前工作',d.active||'無'],['工作統計',`成功 ${d.counts.succeeded}／失敗 ${d.counts.failed}／取消 ${d.counts.cancelled}／逾時 ${d.counts.timedOut}`],['Worker 啟動次數',d.counts.workers],['畫布 RGBA 理論容量',`${(d.estimatedRgbaBytes/1048576).toFixed(2)} MiB`],...Object.entries(d.capabilities).map(([k,v])=>[k,v?'支援／可偵測':'未偵測到'])];
    if(d.last){const l=d.last;rows.push(['上次工作',`${l.operation} · ${labels[l.status]||l.status}`],['總時間',`${l.elapsedMs} ms`],['讀取輸入',`${l.readMs} ms`],['輸入／輸出大小',`${l.inputBytes} / ${l.outputBytes} bytes`]);if(l.workerTimings){rows.push(['環境準備',`${l.workerTimings.bootMs} ms`],['Python 工作（含檔案 I/O）',`${l.workerTimings.computeMs} ms`],['讀出結果',`${l.workerTimings.transferMs} ms`]);}for(const s of l.stages)rows.push([s.stage,`累計 ${s.elapsedMs} ms`]);}
    $('diagnosticRows').replaceChildren(...rows.map(([k,v])=>{const tr=document.createElement('tr'),a=document.createElement('td'),b=document.createElement('td');a.textContent=k;b.textContent=String(v);tr.append(a,b);return tr;}));
    $('diagnosticRelease').disabled=!!d.active;
  }
  $('diagnosticRefresh').addEventListener('click',refresh);
  $('diagnosticRelease').addEventListener('click',()=>{if(!web.diagnostics().active){web.reset();refresh();}});
  $('diagnosticExport').addEventListener('click',()=>web.download(JSON.stringify(snapshot(),null,2),'application/json','MathLineStudio_diagnostics.json'));
  $('diagnosticPanel').addEventListener('toggle',()=>{if($('diagnosticPanel').open)refresh();});
  window.MathLineDiagnostics={refresh,snapshot};
})();
