/* Shared theme core (Round 80): the persisted light/dark toggle
   and the design-token palette read live here once, served at
   /theme-shared.js. Each served view loads this file and
   registers its own refresh tail via window.__onThemeToggle.
   trade_setup.html is a standalone document with its own token
   block and keeps a local toggle by design. */
function readPalette(){
  const s=getComputedStyle(document.documentElement);
  const g=function(k){return s.getPropertyValue(k).trim();};
  return{green:g('--green'),red:g('--red'),amber:g('--amber'),blue:g('--blue'),cyan:g('--cyan'),bitcoin:g('--Bitcoin'),muted:g('--muted2'),bg0:g('--bg0'),purple:g('--purple'),onAccent:g('--on-accent'),orange:g('--orange'),onRed:g('--on-red'),grid:g('--chart-line'),chipHtf:g('--chip-htf'),chartUp:g('--chart-up'),chartDown:g('--chart-down'),candleDown:g('--candle-down')};
}
/* rgba() form of a #rrggbb palette colour (Round 83): canvas code that
   needs an alpha variant of a token colour derives it from the palette
   instead of carrying a frozen rgba literal. */
function paletteRgba(hex,alpha){
  const m=/^#([0-9a-fA-F]{6})$/.exec(String(hex||'').trim());
  if(!m)return hex;
  const n=parseInt(m[1],16);
  return 'rgba('+((n>>16)&255)+','+((n>>8)&255)+','+(n&255)+','+alpha+')';
}
function themeChartDefaults(){
  if(window.Chart){const s=getComputedStyle(document.documentElement);Chart.defaults.color=s.getPropertyValue('--muted').trim();Chart.defaults.borderColor=s.getPropertyValue('--bdr').trim();}
}
function toggleTheme(){
  const light=document.documentElement.classList.toggle('light');
  try{localStorage.setItem('btcusd_theme',light?'light':'dark');}catch(e){}
  if(typeof window.__onThemeToggle==='function')window.__onThemeToggle();
}
/* Round 94 shared view helpers: validated filter persistence with a
   storage-failure warning (mirroring the terminal pattern) and a
   shortcut-help dialog. Display state only; callers validate every
   restored value against their own allowlists before applying it. */
function viewStorageWarning(message){
  let el=document.getElementById('view-storage-warning');
  if(!el){
    el=document.createElement('div');
    el.id='view-storage-warning';
    el.setAttribute('role','status');
    el.style.cssText='margin:12px 16px;padding:12px 16px;border:1px solid var(--amber);border-radius:8px;background:var(--panel);color:var(--amber);font-size:var(--fs-14)';
    document.body.prepend(el);
  }
  el.textContent=message;
  el.hidden=false;
}
function readViewPrefs(key){
  try{
    const raw=localStorage.getItem(key);
    if(!raw)return null;
    const parsed=JSON.parse(raw);
    return parsed&&typeof parsed==='object'&&!Array.isArray(parsed)?parsed:null;
  }catch(e){
    viewStorageWarning('Browser storage unavailable: saved view filters may not load; changes may not be saved.');
    return null;
  }
}
function writeViewPrefs(key,value){
  try{
    localStorage.setItem(key,JSON.stringify(value));
    return true;
  }catch(e){
    viewStorageWarning('Browser storage unavailable: filter changes in this tab are not saved.');
    return false;
  }
}
function clearViewPrefs(key){
  try{
    localStorage.removeItem(key);
    return true;
  }catch(e){
    viewStorageWarning('Browser storage unavailable: saved view filters could not be cleared.');
    return false;
  }
}
function installShortcutHelp(title,entries){
  let dialog=document.getElementById('shortcut-help-dialog');
  if(!dialog){
    dialog=document.createElement('dialog');
    dialog.id='shortcut-help-dialog';
    dialog.className='shortcut-help-dialog';
    dialog.style.cssText='background:var(--panel);color:var(--text);border:1px solid var(--line2);border-radius:12px;padding:24px;width:min(440px,calc(100vw - 32px));max-height:calc(100dvh - 40px);overflow:auto';
    const heading=document.createElement('h2');
    heading.textContent=title;
    dialog.appendChild(heading);
    const list=document.createElement('dl');
    for(const entry of entries){
      const row=document.createElement('div');
      row.style.cssText='display:flex;justify-content:space-between;align-items:center;gap:16px;padding:10px 0;border-bottom:1px solid var(--line)';
      const dt=document.createElement('dt');
      dt.textContent=entry[1];
      const dd=document.createElement('dd');
      dd.style.margin='0';
      const kbd=document.createElement('kbd');
      kbd.textContent=entry[0];
      kbd.style.cssText='padding:4px 8px;border:1px solid var(--line2);border-radius:4px;background:var(--panel2)';
      dd.appendChild(kbd);
      row.appendChild(dt);
      row.appendChild(dd);
      list.appendChild(row);
    }
    dialog.appendChild(list);
    const close=document.createElement('button');
    close.type='button';
    close.textContent='Close';
    close.style.cssText='width:100%;min-height:44px;margin-top:16px';
    close.addEventListener('click',function(){dialog.close();});
    dialog.appendChild(close);
    document.body.appendChild(dialog);
  }
  document.addEventListener('keydown',function(event){
    const target=event.target;
    const typing=target&&(target.tagName==='INPUT'||target.tagName==='TEXTAREA'||target.tagName==='SELECT'||target.isContentEditable);
    if(event.key==='?'&&!typing&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
      event.preventDefault();
      if(typeof dialog.showModal==='function'&&!dialog.open)dialog.showModal();
    }
  });
  return dialog;
}
function showShortcutHelp(){
  const dialog=document.getElementById('shortcut-help-dialog');
  if(dialog&&typeof dialog.showModal==='function'&&!dialog.open)dialog.showModal();
}
