"""The JavaScript executes inside the scanned browser page and returns JSON only.
These checks are deliberately a limited MVP, NOT a WCAG conformance certification.
"""
AUDIT_JS = r"""() => {
  const issues=[];
  const push=(id, persona, impact, title, element, help) => {
    if (issues.length >= 120) return;
    let selector='html';
    if (element && element.tagName) {
      const parts=[];
      let el=element;
      for(let depth=0; el && el.nodeType===1 && depth<5; depth++,el=el.parentElement){
        let item=el.tagName.toLowerCase();
        if(el.id && /^[a-zA-Z][\w-]*$/.test(el.id)){item += '#' + el.id; parts.unshift(item);break;}
        const peers=el.parentElement ? [...el.parentElement.children].filter(x=>x.tagName===el.tagName) : [];
        if(peers.length>1)item += `:nth-of-type(${peers.indexOf(el)+1})`;
        parts.unshift(item);
      }
      selector=parts.join(' > ');
    }
    issues.push({id,persona,impact,title,selector,help});
  };
  const visible=(el)=> { const c=getComputedStyle(el); const rect=el.getBoundingClientRect();
    return c.display!=='none' && c.visibility!=='hidden' && !el.hidden && rect.width>0 && rect.height>0;
  };
  const byId=(ids)=>ids.split(/\s+/).filter(Boolean).map(id=>document.getElementById(id)?.textContent?.trim()||'').join(' ').trim();
  const name=(el)=>{
    if(el.getAttribute('aria-label'))return el.getAttribute('aria-label').trim();
    if(el.getAttribute('aria-labelledby'))return byId(el.getAttribute('aria-labelledby'));
    if(el.labels?.length)return [...el.labels].map(l=>l.textContent.trim()).join(' ').trim();
    if(el.tagName==='IMG')return (el.getAttribute('alt')||'').trim();
    if(el.tagName==='INPUT' && ['button','submit','reset'].includes(el.type)) return (el.value||'').trim();
    return (el.innerText||el.textContent||el.getAttribute('title')||'').trim().slice(0,300);
  };
  if(!document.documentElement.getAttribute('lang')?.trim())
    push('html-lang','screen_reader','moderate','Document language not specified',document.documentElement,'Add a valid lang attribute to the html element.');
  [...document.querySelectorAll('img')].filter(visible).forEach(el=>{
    if(!el.hasAttribute('alt') && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby'))
      push('image-alt','screen_reader','serious','Image has no text alternative',el,'Provide descriptive alt text, or alt="" for decorative images.');
  });
  [...document.querySelectorAll('input,select,textarea')].filter(visible).forEach(el=>{
    if(['hidden','submit','button','reset','image'].includes((el.type||'').toLowerCase()))return;
    if(!name(el))push('form-label','screen_reader','serious','Form field has no accessible label',el,'Associate a label, or supply aria-label/aria-labelledby.');
  });
  [...document.querySelectorAll('button,a[href],[role="button"],[role="link"]')].filter(visible).forEach(el=>{
    if(!name(el))push('control-name','screen_reader','serious','Interactive control has no accessible name',el,'Add visible text or an appropriate accessible name.');
  });
  const seen=new Set();
  [...document.querySelectorAll('[id]')].forEach(el=>{
    if(seen.has(el.id))push('duplicate-id','screen_reader','moderate','Duplicate HTML id: '+el.id,el,'Use unique ids so labels and ARIA references target one element.');
    else seen.add(el.id);
  });
  const headings=[...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(visible);
  let level=0;
  headings.forEach(el=>{
    const next=Number(el.tagName.slice(1));
    if(level && next>level+1)push('heading-order','screen_reader','minor','Heading levels are skipped',el,'Use a logical heading hierarchy.');
    level=next;
  });
  [...document.querySelectorAll('[onclick]:not(a):not(button):not(input):not(select):not(textarea)')].filter(visible).forEach(el=>{
    const focusable=el.tabIndex>=0;
    if(!focusable || !['button','link','checkbox','menuitem','switch','tab'].includes(el.getAttribute('role')||''))
      push('custom-control','keyboard','moderate','Custom click target may not support keyboard access',el,'Use native button/link elements or proper role, tabindex and keyboard handlers.');
  });
  return {issues, heading_count:headings.length,
    interactive_count:[...document.querySelectorAll('a[href],button,input,select,textarea,[tabindex]')].filter(visible).length,
    page_title:document.title||'(untitled)',
    page_lang:document.documentElement.lang||'(missing)'};
}"""
