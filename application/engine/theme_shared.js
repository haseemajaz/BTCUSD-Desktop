/* Shared theme core (Round 80): the persisted light/dark toggle
   and the design-token palette read live here once, served at
   /theme-shared.js. Each served view loads this file and
   registers its own refresh tail via window.__onThemeToggle.
   trade_setup.html is a standalone document with its own token
   block and keeps a local toggle by design. */
function readPalette(){
  const s=getComputedStyle(document.documentElement);
  const g=function(k){return s.getPropertyValue(k).trim();};
  return{green:g('--green'),red:g('--red'),amber:g('--amber'),blue:g('--blue'),cyan:g('--cyan'),bitcoin:g('--Bitcoin'),muted:g('--muted2')};
}
function themeChartDefaults(){
  if(window.Chart){const s=getComputedStyle(document.documentElement);Chart.defaults.color=s.getPropertyValue('--muted').trim();Chart.defaults.borderColor=s.getPropertyValue('--bdr').trim();}
}
function toggleTheme(){
  const light=document.documentElement.classList.toggle('light');
  try{localStorage.setItem('btcusd_theme',light?'light':'dark');}catch(e){}
  if(typeof window.__onThemeToggle==='function')window.__onThemeToggle();
}
