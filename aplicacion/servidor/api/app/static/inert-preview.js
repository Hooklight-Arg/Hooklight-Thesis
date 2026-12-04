/* Inert mail previews under the panel CSP. Scripts, navigation and network
   resources are removed before insertion. CSS is applied by trusted CSSOM
   calls, never parsed as inline style in the active iframe document. */
(() => {
  const remote=value=>/\b(?:url|image-set)\s*\(|expression\s*\(/i.test(value);
  function declarations(style){
    return [...style].map(name=>[name,style.getPropertyValue(name),style.getPropertyPriority(name)])
      .filter(([name,value])=>!remote(value)&&!['behavior','-moz-binding'].includes(name));
  }
  function inertAttributes(html){
    return html.replace(/<(?:[^>"']|"[^"]*"|'[^']*')*>/g,tag=>tag
      .replace(/\sdata-preview-css\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi,'')
      .replace(/(\s)style(\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))/gi,'$1data-preview-css$2'));
  }
  function parseStyle(value){
    const style=document.createElement('span').style;style.cssText=value||'';return declarations(style);
  }
  function apply(node,values){for(const [name,value,priority] of values)node.style.setProperty(name,value,priority);}
  function prune(sheet){
    for(let i=sheet.cssRules.length-1;i>=0;i--){
      const rule=sheet.cssRules[i];
      if(rule.type===3||rule.type===5){sheet.deleteRule(i);continue;} // imports and remote fonts
      if(rule.style)for(const name of [...rule.style])if(remote(rule.style.getPropertyValue(name)))rule.style.removeProperty(name);
      if(rule.cssRules)prune(rule);
    }
  }
  function mount(frame,html){
    const template=document.createElement('template');
    template.innerHTML=inertAttributes(String(html||'').replace(/\{\{TRACKING_LINK\}\}/g,'#'));
    const styles=[...template.content.querySelectorAll('style')].map(node=>node.textContent);
    const plans=[];
    template.content.querySelectorAll('script,style,link,meta,base,noscript,iframe,frame,object,embed,applet,portal,source,video,audio,animate,animateMotion,animateTransform,set').forEach(node=>node.remove());
    for(const node of template.content.querySelectorAll('*')){
      const dataImage=node.tagName==='IMG'&&/^data:image\/(?:png|jpe?g|gif|webp);base64,[a-z0-9+/=\s]+$/i.test(node.getAttribute('src')||'');
      if(node.tagName==='IMG'&&!dataImage){node.remove();continue;}
      for(const attribute of [...node.attributes])if(/^on/i.test(attribute.name)||['srcset','href','xlink:href','action','formaction','poster','background','data','data-preview-style'].includes(attribute.name)||attribute.name==='src'&&!dataImage)node.removeAttribute(attribute.name);
      if(node.hasAttribute('data-preview-css')){plans.push(parseStyle(node.getAttribute('data-preview-css')));node.removeAttribute('data-preview-css');node.setAttribute('data-preview-style',String(plans.length-1));}
      if(['INPUT','BUTTON','SELECT','TEXTAREA'].includes(node.tagName))node.disabled=true;
    }
    // Preserve common full-document body styles, which fragment parsing omits.
    const bodyTemplate=document.createElement('template');
    const bodyTag=String(html||'').match(/<body\b(?:[^>"']|"[^"]*"|'[^']*')*>/i)?.[0];
    bodyTemplate.innerHTML=bodyTag?inertAttributes(bodyTag.replace(/^<body/i,'<div'))+'</div>':'<div></div>';
    const bodyStyle=parseStyle(bodyTemplate.content.firstElementChild.getAttribute('data-preview-css'));
    frame.setAttribute('sandbox','allow-same-origin'); // Deliberately NEVER allow-scripts.
    return new Promise(resolve=>{
      frame.onload=()=>{
        frame.onload=null;
        const doc=frame.contentDocument;
        if(!doc){resolve(false);return;}
        apply(doc.body,bodyStyle);
        for(const node of doc.querySelectorAll('[data-preview-style]')){apply(node,plans[Number(node.dataset.previewStyle)]||[]);node.removeAttribute('data-preview-style');}
        const sheets=[];
        for(const css of styles){
          const sheet=new frame.contentWindow.CSSStyleSheet();sheet.replaceSync(css);prune(sheet);sheets.push(sheet);
        }
        doc.adoptedStyleSheets=sheets;
        frame.dataset.previewReady='true';resolve(true);
      };
      delete frame.dataset.previewReady;
      frame.srcdoc='<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'none\'; img-src data:; base-uri \'none\'; form-action \'none\'"></head><body>'+template.innerHTML+'</body></html>';
    });
  }
  function clear(frame){frame.onload=null;delete frame.dataset.previewReady;frame.srcdoc='';}
  window.HooklightInertPreview={mount,clear};
})();
