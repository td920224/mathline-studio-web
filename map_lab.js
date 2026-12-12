'use strict';
// Pure helpers shared by the topology panel and tests. No HTML injection.
(function(root){
  function inspect(topology,id){
    if(!topology||!Array.isArray(topology.regions)||!Array.isArray(topology.edges)||!Number.isInteger(id)||id<0||id>=topology.regions.length)return null;
    const region=topology.regions[id];if(!region||region[0]!==id)return null;
    const neighbors=[];
    for(const [u,v,n] of topology.edges){const other=u===id?v:v===id?u:null;if(other!==null)neighbors.push({id:other,color:topology.regions[other][1],units:n});}
    return {id,color:region[1],area:region[2],neighbors:neighbors.sort((a,b)=>a.id-b.id)};
  }
  function gridPoint(point){return point.map(v=>Math.round(v));}
  const api={inspect,gridPoint};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.MathLineMap=api;
})(typeof window==='object'?window:globalThis);
