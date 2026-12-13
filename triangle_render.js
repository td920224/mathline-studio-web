'use strict';
(function(root){
 function weights(p,x,y){const [a,b,c]=p,d=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);const v=((x-a[0])*(c[1]-a[1])-(y-a[1])*(c[0]-a[0]))/d,z=((b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0]))/d;return [1-v-z,v,z];}
 function color(c,t){return c[0].map((_,j)=>Math.floor(Math.max(0,Math.min(255,t[0]*c[0][j]+t[1]*c[1][j]+t[2]*c[2][j]))+.5));}
 function paint(ctx,r,w,h){const p=r.rings[0],c=r.triangle.colors,xs=p.map(q=>q[0]),ys=p.map(q=>q[1]);const l=Math.max(0,Math.ceil(Math.min(...xs)-.5)),t=Math.max(0,Math.ceil(Math.min(...ys)-.5)),R=Math.min(w,Math.floor(Math.max(...xs)-.5)+1),B=Math.min(h,Math.floor(Math.max(...ys)-.5)+1);if(l>=R||t>=B)return;
  const [a,b,c0]=p,dx1=b[0]-a[0],dy1=b[1]-a[1],dx2=c0[0]-a[0],dy2=c0[1]-a[1],det=dx1*dy2-dy1*dx2;
  for(let top=t;top<B;top+=64){const rows=Math.min(64,B-top),ww=R-l,im=ctx.getImageData(l,top,ww,rows),data=im.data;
   for(let j=0;j<rows;j++)for(let i=0;i<ww;i++){const x=l+i+.5-a[0],y=top+j+.5-a[1],v=(x*dy2-y*dx2)/det,z=(dx1*y-dy1*x)/det,u=1-v-z;if(u< -1e-9||v< -1e-9||z< -1e-9)continue;const k=4*(j*ww+i);for(let ch=0;ch<3;ch++)data[k+ch]=Math.floor(Math.max(0,Math.min(255,u*c[0][ch]+v*c[1][ch]+z*c[2][ch]))+.5);data[k+3]=255;}ctx.putImageData(im,l,top);
  }
 }
 const api={weights,color,paint};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.MathLineTriangle=api;
})(typeof window!=='undefined'?window:globalThis);
