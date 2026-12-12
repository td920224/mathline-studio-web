'use strict';
// Evaluate the exact normalized quadratic model, never source image pixels.
(function(root){
 function bounds(r){const [l,t]=r.rings[0][0], [right,bottom]=r.rings[0][2];return [l,t,right,bottom];}
 function rgb(coeff,u,v){const basis=[1,u,v,u*u,u*v,v*v];return coeff.map(row=>Math.floor(Math.max(0,Math.min(255,row.reduce((s,a,i)=>s+a*basis[i],0)))+.5));}
 function pixels(r,w,h){const [l,t,R,B]=bounds(r);const left=Math.max(0,Math.ceil(l-.5)),top=Math.max(0,Math.ceil(t-.5)),right=Math.min(w,Math.ceil(R-.5)),bottom=Math.min(h,Math.ceil(B-.5));return [left,top,right,bottom];}
 function paint(ctx,r,w,h){const [l,t,R,B]=bounds(r), [left,top,right,bottom]=pixels(r,w,h),width=right-left, height=bottom-top;if(width<=0||height<=0)return;
  const c=r.surface.coeff,us=Float64Array.from({length:width},(_,i)=>2*(left+i+.5-l)/(R-l)-1);
  for(let row=0;row<height;row+=64){const rows=Math.min(64,height-row),im=ctx.createImageData(width,rows),data=im.data;
   for(let j=0;j<rows;j++){const v=2*(top+row+j+.5-t)/(B-t)-1;for(let i=0;i<width;i++){const u=us[i],k=4*(j*width+i);for(let ch=0;ch<3;ch++){const a=c[ch];data[k+ch]=Math.floor(Math.max(0,Math.min(255,a[0]+a[1]*u+a[2]*v+a[3]*u*u+a[4]*u*v+a[5]*v*v))+.5);}data[k+3]=255;}}
   ctx.putImageData(im,left,top+row);
  }
 }
 const api={bounds,rgb,pixels,paint};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.MathLineSurface=api;
})(typeof window!=='undefined'?window:globalThis);
