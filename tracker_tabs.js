/** v1.4.3: accessible 3-page equation tracker, display-only. */
'use strict';
(function() {
  const names=['Models','Formulas','Data'];
  const tabs=names.map(name=>document.getElementById('tab'+name));
  const panels=names.map(name=>document.getElementById('panel'+name));
  function selectTab(index, focus=false) {
    tabs.forEach((tab,i)=>{
      const selected=i===index;
      tab.setAttribute('aria-selected',String(selected));
      tab.tabIndex=selected?0:-1;
      panels[i].hidden=!selected;
    });
    if(focus)tabs[index].focus();
  }
  tabs.forEach((tab,index)=>{
    tab.addEventListener('click',()=>selectTab(index));
    tab.addEventListener('keydown',event=>{
      let target=null;
      if(event.key==='ArrowRight')target=(index+1)%tabs.length;
      if(event.key==='ArrowLeft')target=(index+tabs.length-1)%tabs.length;
      if(event.key==='Home')target=0;
      if(event.key==='End')target=tabs.length-1;
      if(target!==null){event.preventDefault();selectTab(target,true);}
    });
  });
  selectTab(0);
  // Playback updates all three content areas even when their page is hidden.
})();
