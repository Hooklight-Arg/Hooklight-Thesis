/* Numeric chart dimensions and validated palette colors via CSSOM, under CSP.
   Templates carry data, never executable CSS declarations. */
(() => {
  const attributes=['width','left','height','donut','color','background','avatar'];
  const selector=attributes.map(key=>'[data-ui-'+key+']').join(',');
  function apply(root) {
    const nodes=[...(root.matches?.(selector)?[root]:[]),...root.querySelectorAll?.(selector)||[]];
    for(const node of nodes)for(const key of attributes){
      const name='data-ui-'+key,value=node.getAttribute(name);if(value===null)continue;
      if(['width','left','height','donut'].includes(key)){
        const number=Number(value);
        if(Number.isFinite(number))node.style.setProperty(key==='donut'?'--donut-value':key,Math.max(0,Math.min(100,number))+(key==='height'?'px':'%'));
      }else if(value.length<160&&CSS.supports('color',value)){
        node.style.setProperty(key==='avatar'?'--org-avatar-color':key,value);
      }
      node.removeAttribute(name);
    }
  }
  new MutationObserver(records=>{for(const record of records)for(const node of record.addedNodes)if(node.nodeType===1)apply(node);})
    .observe(document.documentElement,{childList:true,subtree:true});
  apply(document.documentElement);
})();
