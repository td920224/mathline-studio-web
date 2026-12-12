'use strict';
// Pure comparison functions; no DOM, network or persistent storage.
(function(root){
 const fields={map_policy:"地圖辨識方式",brush_finish:"筆觸質感",brush_density:"筆觸密度",brush_length:"筆觸長度",brush_swirl:"旋渦強度",brush_preserve:"輪廓保留",curve_policy:'曲線品質',stroke_style:'線條外觀',coverage:'色彩覆蓋模式',style:'前處理風格',style_strength:'風格強度',style_simplify:'色彩簡化',style_glow:'星光暈染',budget:'目標曲線數',size:'分析尺寸',colors:'目標色數',threshold:'邊緣靈敏度',mode:'線條來源',detail:'色塊精細度',precision:'曲線精細度',line_width:'線寬',colored:'彩色重建',min_contour:'短線過濾'};
 const tasks={coverage:'色彩重建方法如何影響色塊數與色彩分布？',curve_policy:'偏離防護如何影響實際曲線數？',stroke_style:'原圖取樣與固定線條有何差異？',budget:'增加目標曲線數，是否一定增加實際方程式？',threshold:'改變邊緣靈敏度，輪廓數與曲線數會如何改變？',colors:'改變目標色數，實際色盤與色塊數會如何改變？',size:'提高分析尺寸，曲線數與運算時間會如何變化？',detail:'色塊精細度如何影響區域與色彩解析度？',precision:'曲線精細度如何影響輪廓與擬合誤差？'};
 const finite=x=>Number.isFinite(x)?x:null;
 function snapshot(p,params,seconds){
   const s=p.stats||{};
   return {params:{...params},width:p.width,height:p.height,curves:p.strokes.length,regions:p.fills.length,palette:p.palette.length,
     colorResolution:s.color_resolution??null,rms:finite(s.rms_mean_px),contours:finite(s.contours_used),seconds:finite(seconds),mapConflicts:s.color_mode==='four_color_map'?finite(s.map_conflicts):null,
     types:Object.fromEntries(['line','arc','poly2','poly3','param3'].map(t=>[t,p.strokes.filter(x=>x.type===t).length]))};
 }
 function compare(a,b,task){
   if(!a||!b)return null;
   const changed=Object.keys(fields).filter(k=>a.params[k]!==b.params[k]);
   const profileChanged=a.params.profile!==b.params.profile;
   const algorithmChanged=(a.params.colors===4)!==(b.params.colors===4);
   const valid=changed.length===1&&changed[0]===task&&!profileChanged&&!(task==='colors'&&(algorithmChanged||!a.params.colored||!b.params.colored));
   const notes=[];
   if(changed.length!==1||changed[0]!==task)notes.push('這不是指定的單一變因比較：'+(changed.map(k=>fields[k]).join('、')||'沒有變因改變')+'。');
   if(profileChanged)notes.push('使用模式不同，請在同一模式完成兩次實驗。');
   if(a.width!==b.width||a.height!==b.height)notes.push('分析畫布尺寸不同，像素 RMS 不可直接比較。');
   if((a.params.colors===4)!==(b.params.colors===4))notes.push('4 色為地圖著色，其他色數為照片量化；不是單純色數變化。');
   if(!a.params.colored||!b.params.colored)notes.push('至少一組關閉彩色重建，色盤結果不宜解讀為色數效果。');
   notes.push('時間含套件啟動與資料傳輸；第一次可能較慢。RMS 為曲線擬合誤差，不是整張圖片重建誤差。');
   return {changed,valid,notes};
 }
 const api={fields,tasks,snapshot,compare};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.MathLineInquiry=api;
})(typeof window!=='undefined'?window:globalThis);
