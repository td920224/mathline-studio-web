'use strict';
// Native-resolution, deterministic timeline + minimal VP8 WebM container.
// All frames are generated from project geometry, never from source pixels.
(function(root){
 const LIMIT=256*1024*1024;
 function timeline(fps,seconds,hold){
   if(![24,30,60].includes(fps)||![15,30,60,120,300].includes(seconds)||![0,3,5,10].includes(hold))throw Error('影片時間設定無效。');
   return {fps,drawing:fps*seconds,total:fps*(seconds+hold),seconds,hold};
 }
 function targets(i,t,ns,nf,order){
   if(!['lineFirst','colorFirst','together'].includes(order))throw Error('未知繪製順序。');
   // First frame blank, final drawing frame complete. Hold uses identical art.
   const p=Math.max(0,Math.min(1,i/Math.max(1,t.drawing-1)));
   if(order==='together')return [Math.floor(ns*p),Math.floor(nf*p)];
   const total=ns+nf,done=Math.floor(total*p);
   return order==='lineFirst'?[Math.min(ns,done),Math.max(0,done-ns)]:[Math.max(0,done-nf),Math.min(nf,done)];
 }
 function stamp(i,fps){return Math.round(i*1e6/fps);}
 function uint(v){if(!Number.isSafeInteger(v)||v<0)throw Error('Invalid EBML integer');let n=1;while(v>=256**n)n++;const a=new Uint8Array(n);for(let i=n-1;i>=0;i--){a[i]=v%256;v=Math.floor(v/256);}return a;}
 function size(v){let n=1;while(v>=2**(7*n)-1)n++;const a=new Uint8Array(n);for(let i=n-1;i>=0;i--){a[i]=v%256;v=Math.floor(v/256);}a[0]|=1<<(8-n);return a;}
 function hex(v){return Uint8Array.from(v.match(/../g),x=>parseInt(x,16));}
 function bytes(s){return new TextEncoder().encode(s);}
 function float(v){const a=new Uint8Array(8);new DataView(a.buffer).setFloat64(0,v);return a;}
 // Blob parts are retained without repeatedly copying the full encoded movie.
 function el(id,...parts){const n=parts.reduce((s,p)=>s+(p.size??p.byteLength),0);return new Blob([hex(id),size(n),...parts]);}
 const ui=(id,v)=>el(id,uint(v)),str=(id,v)=>el(id,bytes(v));
 function mux(chunks,w,h,fps,total){
   if(chunks.length!==total||!chunks[0]?.key)throw Error('編碼器未輸出完整影格，請降低負載或改用即時錄影。');
   const header=el('1a45dfa3',ui('4286',1),ui('42f7',1),ui('42f2',4),ui('42f3',8),str('4282','webm'),ui('4287',4),ui('4285',2));
   const info=el('1549a966',ui('2ad7b1',1000000),str('4d80','MathLine Studio'),str('5741','MathLine Studio'),el('4489',float(total*1000/fps)));
   const tracks=el('1654ae6b',el('ae',ui('d7',1),ui('73c5',1),ui('83',1),ui('9c',0),str('86','V_VP8'),ui('23e383',Math.round(1e9/fps)),el('e0',ui('b0',w),ui('ba',h))));
   let clusters=[],blocks=[],start=0,used=0;
   const close=()=>{if(blocks.length)clusters.push(el('1f43b675',ui('e7',start),...blocks));blocks=[];};
   for(let i=0;i<chunks.length;i++){
     const c=chunks[i];if(c.timestamp!==stamp(i,fps)||!c.data?.byteLength)throw Error('影格時間戳不連續。');
     const ms=Math.round(c.timestamp/1000);if(i===0||ms-start>=5000){close();start=ms;}
     const offset=ms-start,head=Uint8Array.of(0x81,offset>>8,offset&255,c.key?0x80:0);
     used+=c.data.byteLength+16;if(used>LIMIT)throw Error('影片超過 256 MiB，請降低解析度或時間。');
     blocks.push(el('a3',head,c.data));
   }
   close();const blob=new Blob([header,el('18538067',info,tracks,...clusters)],{type:'video/webm'});if(blob.size>LIMIT)throw Error('影片超過 256 MiB。');return blob;
 }
 function createRenderer(project,w,h,view,makeCanvas){
   const make=makeCanvas||(()=>document.createElement('canvas'));
   const canvas=make(),paint=make(),lines=make();for(const c of [canvas,paint,lines]){c.width=w;c.height=h;}
   const out=canvas.getContext('2d'),pc=paint.getContext('2d',{willReadFrequently:true}),lc=lines.getContext('2d');
   const sx=w/project.width,sy=h/project.height;pc.fillStyle='white';pc.fillRect(0,0,w,h);pc.scale(sx,sy);lc.scale(sx,sy);lc.lineCap='round';lc.lineJoin='round';
   const fills=view==='line'?[]:project.fills,strokes=view==='pure'?[]:project.strokes;
   let s=0,f=0;
   function fill(r){
     if(r.triangle){const rr={...r,rings:r.rings.map(ring=>ring.map(([x,y])=>[x*sx,y*sy]))};root.MathLineTriangle.paint(pc,rr,w,h);return;}
     if(r.surface){const rr={...r,rings:r.rings.map(ring=>ring.map(([x,y])=>[x*sx,y*sy]))};root.MathLineSurface.paint(pc,rr,w,h);return;}
     pc.fillStyle=r.color;
     if(r.gradient){const g=r.gradient,gr=pc.createLinearGradient(...g.start,...g.end);gr.addColorStop(0,g.colors[0]);gr.addColorStop(1,g.colors[1]);pc.fillStyle=gr;}
     const point=project.stats?.map_geometry==='shared_grid_v1'?([x,y])=>[Math.round(x*sx)/sx,Math.round(y*sy)/sy]:p=>p;
     pc.beginPath();for(const ring of r.rings){if(ring.length<3)continue;pc.moveTo(...point(ring[0]));for(let k=1;k<ring.length;k++)pc.lineTo(...point(ring[k]));pc.closePath();}pc.fill('evenodd');
   }
   function stroke(r){lc.strokeStyle=r.color||'#27272a';lc.lineWidth=r.width||project.line_width||1.05;lc.beginPath();lc.moveTo(...r.points[0]);for(let k=1;k<r.points.length;k++)lc.lineTo(...r.points[k]);lc.stroke();}
   function draw(ns,nf){if(ns<s||nf<f||ns>strokes.length||nf>fills.length)throw Error('非單調繪製進度');while(f<nf)fill(fills[f++]);while(s<ns)stroke(strokes[s++]);out.fillStyle='white';out.fillRect(0,0,w,h);if(view!=='line')out.drawImage(paint,0,0);if(view!=='pure')out.drawImage(lines,0,0);return canvas;}
   return {canvas,draw,ns:strokes.length,nf:fills.length,dispose(){for(const c of [canvas,paint,lines]){c.width=1;c.height=1;}}};
 }
 const yieldUI=()=>new Promise(r=>setTimeout(r,0));
 async function encode(project,opt,signal,onProgress){
   if(!root.VideoEncoder||!root.VideoFrame||!root.isSecureContext)throw Error('逐影格輸出需支援 WebCodecs 的 HTTPS／localhost 瀏覽器，請改用 Edge、Chrome 或即時錄影。');
   const {w,h,fps,seconds,hold,view,order}=opt,t=timeline(fps,seconds,hold);
   if(w*h*t.total>90_000_000_000)throw Error('總影格像素工作量過大，請降低影片解析度、FPS 或時間。');
   const config={codec:'vp8',width:w,height:h,framerate:fps,bitrate:Math.min(24_000_000,Math.max(1_000_000,Math.round(w*h*fps*.08))),latencyMode:'quality'};
   const supported=await root.VideoEncoder.isConfigSupported(config);if(!supported.supported)throw Error('此裝置不支援所選 VP8 編碼規格，請降低解析度或使用即時錄影。');
   if(signal.aborted)throw Error('已取消逐影格輸出。');
   let renderer,encoder,err,bytes=0;const chunks=[];
   try{
     renderer=createRenderer(project,w,h,view);
     encoder=new root.VideoEncoder({output(c){if(err)return;bytes+=c.byteLength;if(bytes>LIMIT){err=Error('影片超過 256 MiB。');return;}const data=new Uint8Array(c.byteLength);c.copyTo(data);chunks.push({data,timestamp:c.timestamp,key:c.type==='key'});},error(e){err=e;}});
     encoder.configure(config);
     for(let i=0;i<t.total;i++){
       if(signal.aborted)throw Error('已取消逐影格輸出。');if(err)throw err;
       const [ns,nf]=targets(i,t,renderer.ns,renderer.nf,order),canvas=renderer.draw(ns,nf);
       const frame=new root.VideoFrame(canvas,{timestamp:stamp(i,fps),duration:stamp(i+1,fps)-stamp(i,fps)});
       try{encoder.encode(frame,{keyFrame:i%(fps*2)===0});}finally{frame.close();}
       // Bounded encode queue; yield between batches so cancel works.
       if(encoder.encodeQueueSize>=8)await encoder.flush();
       if(i%4===0){onProgress?.(i+1,t.total);await yieldUI();}
     }
     await encoder.flush();if(signal.aborted)throw Error('已取消逐影格輸出。');if(err)throw err;onProgress?.(t.total,t.total);
     return mux(chunks,w,h,fps,t.total);
   }finally{if(encoder&&encoder.state!=='closed')encoder.close();renderer?.dispose();}
 }
 const api={timeline,targets,stamp,mux,createRenderer,encode};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.MathLineFrameVideo=api;
})(typeof window!=='undefined'?window:globalThis);
