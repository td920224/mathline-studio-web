'use strict';
(function(root){
 function dimensions(w,h,longSide){const s=longSide/Math.max(w,h);const even=n=>Math.max(2,Math.round(n/2)*2);return [even(w*s),even(h*s)];}
 function target(elapsed,seconds,total){return Math.max(0,Math.min(total,Math.floor(elapsed/seconds*total)));}
 function candidates(preference){const mp4=['video/mp4;codecs="avc1.42E01E"','video/mp4'],webm=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'];return preference==='webm'?webm:preference==='mp4'?mp4:[...mp4,...webm];}
 const api={dimensions,target,candidates};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.MathLineAnimation=api;
})(typeof window!=='undefined'?window:globalThis);
