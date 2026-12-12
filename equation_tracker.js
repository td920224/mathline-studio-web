/** Formula classification and factual geometry metrics for 1.4.2.
 * Pure calculations on stored, equation-generated sample points.
 * No image refitting, no invented intermediate solver steps.
 */
'use strict';
(function(root) {
  const MODEL_NAMES = Object.freeze({line:'一次函數',arc:'圓弧',poly2:'二次多項式',poly3:'三次多項式',param3:'三次參數式'});
  const MODEL_FORMS = Object.freeze({
    line:'y = mx + b  或  x = my + b',
    arc:'x = a + r cos θ；y = b + r sin θ',
    poly2:'y = ax² + bx + c（或 x = f(y)）',
    poly3:'y = ax³ + bx² + cx + d（或 x = f(y)）',
    param3:'x(t) = a₃t³ + a₂t² + a₁t + a₀；y(t) 同式'
  });
  function getModels(strokes) {
    const counts = {};
    for (const stroke of strokes || []) counts[stroke.type]=(counts[stroke.type]||0)+1;
    return Object.keys(counts).map(type=>({type,label:MODEL_NAMES[type]||type,form:MODEL_FORMS[type]||'其他曲線模型',count:counts[type]}));
  }
  const finite = v => typeof v === 'number' && Number.isFinite(v);
  const format = n => Number.isFinite(n) ? Number(n).toFixed(2) : '—';
  function curveMeasurements(stroke) {
    if (!stroke || !Array.isArray(stroke.points) || stroke.points.length<2) return null;
    const points=stroke.points;
    if (!points.every(p=>Array.isArray(p)&&p.length===2&&finite(p[0])&&finite(p[1]))) return null;
    const a=points[0], b=points[points.length-1];
    const dx=b[0]-a[0],dy=b[1]-a[1];
    const chord=Math.hypot(dx,dy);
    let sampledLength=0;
    for(let i=1;i<points.length;i++)sampledLength+=Math.hypot(points[i][0]-points[i-1][0],points[i][1]-points[i-1][1]);
    const mid=points[Math.floor((points.length-1)/2)];
    return {start:a.slice(),end:b.slice(),mid:mid.slice(),dx,dy,chord,sampledLength,
      rms:finite(stroke.rms)?stroke.rms:null,pointCount:points.length};
  }
  function playbackMetrics(project,position) {
    if(!project)return {phase:'idle',drawn:0,total:0,percent:0};
    const strokes=project.strokes||[],fills=project.fills||[],total=strokes.length+fills.length;
    const drawn=Math.min(total,Math.max(0,Math.floor(position||0)));
    const percent=total===0?100:drawn/total*100;
    if(drawn===0)return {phase:'ready',drawn,total,percent,strokeCount:strokes.length,fillCount:fills.length};
    if(drawn<=strokes.length) {
      const stroke=strokes[drawn-1];
      return {phase:'stroke',drawn,total,percent,strokeIndex:drawn,strokeCount:strokes.length,
        fillCount:fills.length,type:stroke.type,formula:stroke.formula,geometry:curveMeasurements(stroke)};
    }
    const fillIndex=drawn-strokes.length-1,fill=fills[fillIndex]||{};
    return {phase:'fill',drawn,total,percent,strokeCount:strokes.length,fillCount:fills.length,
      fillIndex:fillIndex+1,color:fill.color||'—',area:finite(fill.area)?fill.area:null,
      ringCount:Array.isArray(fill.rings)?fill.rings.length:0};
  }
  const api={MODEL_NAMES,MODEL_FORMS,getModels,curveMeasurements,playbackMetrics,format};
  if(typeof module!=='undefined' && module.exports)module.exports=api;
  if(root)root.MathLineEquationTracker=api;
})(typeof window !== 'undefined' ? window : null);
