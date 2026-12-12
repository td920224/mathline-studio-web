'use strict';
// Uses the existing worker transport and raw image; no evaluated formula text.
(()=>{
 let result=null;
 const names={line:'直線',arc:'圓弧',poly2:'二次函數',poly3:'三次函數',param3:'三次參數曲線'};
 function reset(){result=null;$('labRows').replaceChildren();$('labModel').replaceChildren();$('labFormula').textContent='';$('labExport').disabled=true;$('labStatus').textContent='選取原圖後即可比較。';$('labPlot').getContext('2d').clearRect(0,0,640,320);}
 function enabled(){ $('labRun').disabled=!sourceFile||isGenerating||$('experienceMode').value!=='research';$('labExport').disabled=!result||isGenerating; }
 function render(){
   const model=result?.models.find(m=>m.kind===$('labModel').value); if(!model)return;
   $('labFormula').textContent=model.formula;
   const canvas=$('labPlot'),ctx=canvas.getContext('2d'),p=result.source,q=model.points,all=p.concat(q);
   const xs=all.map(x=>x[0]),ys=all.map(x=>x[1]),x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
   const scale=Math.min(580/Math.max(x1-x0,1e-6),260/Math.max(y1-y0,1e-6));
   const map=([x,y])=>[320+(x-(x0+x1)/2)*scale,160+(y-(y0+y1)/2)*scale];
   ctx.clearRect(0,0,640,320);ctx.strokeStyle='#aab3bd';ctx.lineWidth=1;
   p.forEach((x,i)=>{ctx.beginPath();ctx.moveTo(...map(x));ctx.lineTo(...map(q[i]));ctx.stroke();});
   ctx.strokeStyle='#d97706';ctx.lineWidth=2;ctx.beginPath();q.forEach((x,i)=>i?ctx.lineTo(...map(x)):ctx.moveTo(...map(x)));ctx.stroke();
   ctx.fillStyle='#2563eb';p.forEach(x=>{ctx.beginPath();ctx.arc(...map(x),3,0,2*Math.PI);ctx.fill();});
 }
 $('labRun').addEventListener('click',async()=>{
   if(!sourceFile||isGenerating||recordSession!==null)return;
   const contour=Number($('labContour').value),segment=Number($('labSegment').value);reset();setBusy(true);enabled();
   try{const params={...settings(),contour,segment};result=readJSON(await runJob('compare',sourceFile,params));result.settings=params;
     const rows=$('labRows');for(const m of result.models){const tr=document.createElement('tr');for(const v of [names[m.kind],m.parameters,m.rms.toFixed(4),m.max_error.toFixed(4)]){const td=document.createElement('td');td.textContent=v;tr.append(td);}rows.append(tr);const o=document.createElement('option');o.value=m.kind;o.textContent=names[m.kind];$('labModel').append(o);}
     $('labStatus').textContent=`輪廓 ${result.contour}/${result.contour_count}，片段 ${result.segment}/${result.segment_count}，${result.sample_count} 個原始取樣點。`;render();
   }catch(e){result=null;$('labStatus').textContent='比較失敗：'+e.message;}
   finally{setBusy(false);enabled();}
 });
 $('labModel').addEventListener('change',render);
 $('labExport').addEventListener('click',()=>{if(result)Web.download(JSON.stringify({version:$('appVersion').textContent.slice(1),...result},null,2),'application/json','MathLineStudio_model_comparison.json');});
 // Hook app lifecycle without depending on private DOM mutations.
 window.MathLineModelLab={reset,enabled};enabled();
})();
