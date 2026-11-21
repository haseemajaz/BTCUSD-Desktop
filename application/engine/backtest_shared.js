/* Shared backtest helpers for the dashboard and backtest pages.
   Round 77: btEscape and the pointwise-median computation existed as
   byte-identical copies in both pages (the median under two names);
   they live here now, loaded by both pages before their main scripts.
   The remaining renderers are parallel implementations with different
   names and validation contracts, not copies — see the Round 77 notes.
   Round 78: the pairs that were the same logic under two names are
   unified below — btFR/btCol (the strict contracts), btValidateSummary
   (the union validation; the stored summary's single producer emits
   every field it requires), btEquityValues, btMcMetadataValid +
   btMcEvidence (Monte Carlo validation and note), and
   btRenderRegimeInto (the regime renderer, parameterised by each
   page's element id and class names). Page chart tails, the
   strategies tables (different verdict contracts), and page-specific
   DOM writes stay in the pages. */
function btEscape(value){
  return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function btPointwiseMedian(curves){
  if(!Array.isArray(curves)) throw new Error('Bootstrap sample paths must be arrays');
  if(!curves.length) return [];
  const length=curves[0]?.length;
  if(!Number.isInteger(length)||length<1||!Array.from(curves).every(c=>Array.isArray(c)&&c.length===length&&Array.from(c).every(v=>Number.isFinite(v)&&v>=0)))
    throw new Error('Bootstrap sample paths require complete finite non-negative points');
  return Array.from({length},(_,i)=>{
    const values=curves.map(c=>c[i]).sort((a,b)=>a-b);
    const middle=Math.floor(values.length/2);
    const value=values.length%2?values[middle]:values[middle-1]/2+values[middle]/2;
    return Number(value.toFixed(2));
  });
}

function mcPointwiseMedian(curves){
  return btPointwiseMedian(curves);
}

function btFR(v){
  if(!Number.isFinite(v))throw new Error('Invalid stored R metric');
  return (v>=0?'+':'')+v.toFixed(2)+'R';
}

function btCol(v,g,y){ return v >= g ? 'var(--green)' : v >= y ? 'var(--Bitcoin)' : 'var(--red)'; }

function btValidateSummary(d){
  if(!d||typeof d!=='object')throw new Error('Invalid or missing summary');
  for(const name of ['total_trades','wins','losses','expired']){
    if(!Number.isSafeInteger(d[name])||d[name]<0)throw new Error('Invalid or missing summary count: '+name);
  }
  if(Object.hasOwn(d,'breakeven')&&(!Number.isSafeInteger(d.breakeven)||d.breakeven<0))throw new Error('Invalid or missing summary breakeven count');
  for(const name of ['win_rate','total_r','expectancy','avg_win_r','avg_loss_r','max_drawdown_r']){
    if(!Number.isFinite(d[name]))throw new Error('Invalid or missing summary metric: '+name);
  }
  if(d.win_rate<0||d.win_rate>100||d.max_drawdown_r<0)throw new Error('Summary metric out of range');
  if(!Object.hasOwn(d,'profit_factor')||(d.profit_factor!==null&&(!Number.isFinite(d.profit_factor)||d.profit_factor<0)))throw new Error('Invalid or missing profit factor');
  if(typeof d.generated!=='string'||!d.generated.trim())throw new Error('Invalid or missing generated label');
}

function btEquityValues(d){
  const curve=d.equity_curve===undefined?[]:d.equity_curve;
  if(!Array.isArray(curve)||curve.some(p=>!p||!Number.isFinite(p.cum_r)))throw new Error('Invalid stored equity curve');
  return curve.map(p=>p.cum_r);
}

function btMcMetadataValid(m){
  if(!m||typeof m!=='object'||Array.isArray(m))return false;
  const count=v=>Number.isSafeInteger(v)&&v>=0;
  if(!count(m.n_simulations)||m.n_simulations<1)return false;
  for(const name of ['n_trades','historical_trades','block_size'])if(Object.hasOwn(m,name)&&(!count(m[name])||(name!=='historical_trades'&&m[name]<1)))return false;
  const percentiles=['p5','p50','p95'];
  if(!percentiles.every(name=>Number.isFinite(m[name])&&m[name]>=0))return false;
  const ordered=['p5','p25','p50','p75','p95'].filter(name=>Object.hasOwn(m,name)).map(name=>m[name]);
  if(!ordered.every((v,i)=>Number.isFinite(v)&&v>=0&&(i===0||v>=ordered[i-1])))return false;
  if(!Number.isFinite(m.prob_profit)||m.prob_profit<0||m.prob_profit>100)return false;
  const half=Object.hasOwn(m,'prob_terminal_half_loss')?m.prob_terminal_half_loss:m.prob_ruin;
  if(!Number.isFinite(half)||half<0||half>100)return false;
  for(const name of ['prob_ruin','prob_terminal_half_loss','max_drawdown_pct_p50','max_drawdown_pct_p95'])if(Object.hasOwn(m,name)&&(!Number.isFinite(m[name])||m[name]<0||m[name]>100))return false;
  for(const name of ['method','model_limits'])if(Object.hasOwn(m,name)&&(typeof m[name]!=='string'||!m[name].trim()))return false;
  return true;
}

function btMcEvidence(mc){
  const curves=mc&&typeof mc==='object'&&Object.hasOwn(mc,'sample_curves')?mc.sample_curves:[];
  const medians=btPointwiseMedian(curves);
  if(!btMcMetadataValid(mc))return null;
  const method=Object.hasOwn(mc,'method')?mc.method:'Method not recorded';
  const detail=[mc.n_simulations+' simulated paths',method];
  if(Object.hasOwn(mc,'historical_trades'))detail.push(mc.historical_trades+' observed trades');
  if(Object.hasOwn(mc,'block_size'))detail.push('block size '+mc.block_size);
  const noteHtml='<strong>'+detail.map(btEscape).join(' · ')+'</strong><br>'+ 
    'Best (95th): <span style="color:var(--green)">$'+Math.round(mc.p95).toLocaleString()+'</span> · '+
    'Median: <span style="color:var(--Bitcoin)">$'+Math.round(mc.p50).toLocaleString()+'</span> · '+
    'Worst (5th): <span style="color:var(--red)">$'+Math.round(mc.p5).toLocaleString()+'</span><br>'+ 
    'Terminal profit probability: <span style="color:var(--cyan)">'+btEscape(mc.prob_profit)+'%</span> · '+
    'Terminal balance &lt;50% of initial: <span style="color:var(--red)">'+btEscape(Object.hasOwn(mc,'prob_terminal_half_loss')?mc.prob_terminal_half_loss:mc.prob_ruin)+'%</span><br>'+ 
    (mc.model_limits?'<span>'+btEscape(mc.model_limits)+'</span><br>':'')+
    '<em>NOT a prediction. Small or biased samples remain unreliable. Overlay: displayed-path pointwise median, not the full simulation population median.</em>'+
    (!window.Chart?' Chart library unavailable; curves omitted.':'');
  return {curves:curves,medians:medians,noteHtml:noteHtml};
}

function btRenderRegimeInto(data,recommendations,ui){
  function recordedRows(observations,recommendations){
    const group=value=>{
      if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('Invalid recorded regime group');
      return value;
    };
    const normalize=value=>{
      const row=typeof value==='string'?{regime:value}:value;
      if(!row||typeof row!=='object'||Array.isArray(row))throw new Error('Invalid recorded regime row');
      for(const field of ['regime','description'])if(Object.hasOwn(row,field)&&(typeof row[field]!=='string'||(field==='regime'&&!row[field].trim())))throw new Error('Invalid recorded regime text: '+field);
      for(const field of ['adx','confidence_adj'])if(Object.hasOwn(row,field)&&(!Number.isFinite(row[field])||(field==='adx'&&(row[field]<0||row[field]>100))))throw new Error('Invalid recorded regime measurement: '+field);
      for(const field of ['best','avoid','best_strategies','avoid_strategies'])if(Object.hasOwn(row,field)&&(!Array.isArray(row[field])||!row[field].every(value=>typeof value==='string')))throw new Error('Invalid recorded regime strategies: '+field);
      return row;
    };
    const raw=group(observations),recs=recommendations===undefined?{}:group(recommendations);
    return [...new Set([...Object.keys(raw),...Object.keys(recs)])].map(tf=>{
      const observation=Object.hasOwn(raw,tf)?normalize(raw[tf]):{};
      const recommendation=Object.hasOwn(recs,tf)?normalize(recs[tf]):{};
      for(const field of ['regime','adx','confidence_adj'])if(Object.hasOwn(observation,field)&&Object.hasOwn(recommendation,field)&&observation[field]!==recommendation[field])throw new Error('Conflicting recorded regime evidence: '+field);
      const row={...observation,...recommendation};
      if(Object.hasOwn(observation,'description'))row.description=observation.description;
      for(const [field,alias] of [['best','best_strategies'],['avoid','avoid_strategies']]){
        row[field]=Object.hasOwn(recommendation,field)?recommendation[field]:Object.hasOwn(recommendation,alias)?recommendation[alias]:Object.hasOwn(observation,field)?observation[field]:Object.hasOwn(observation,alias)?observation[alias]:[];
      }
      return [tf,row];
    });
  }
  const el=document.getElementById(ui.container);
  const rows=recordedRows(data,recommendations);
  const cols={TRENDING_UP:'var(--green)',TRENDING_DOWN:'var(--red)',RANGING:'var(--Bitcoin)',VOLATILE:'var(--orange)',BREAKOUT:'var(--cyan)',NEUTRAL:'var(--muted2)'};
  el.innerHTML=rows.map(([tf,r])=>{
    const rname=Object.hasOwn(r,'regime')?r.regime:'Regime not recorded';
    const rdesc=r.description||'';
    const color=Object.hasOwn(cols,rname)?cols[rname]:'var(--white)';
    const metrics=[];
    if(Object.hasOwn(r,'adx'))metrics.push('ADX:'+btEscape(r.adx));
    if(Object.hasOwn(r,'confidence_adj'))metrics.push('Confidence adjustment:'+(r.confidence_adj>=0?'+':'')+btEscape(r.confidence_adj)+'%');
    const best=r.best.map(s=>`<span class="${ui.pill}" style="color:var(--green);border-color:var(--green);background:var(--g3)">${btEscape(s)}</span>`).join('');
    const avoid=r.avoid.map(s=>`<span class="${ui.pill}" style="color:var(--red);border-color:var(--red);background:var(--r3)">${btEscape(s)}</span>`).join('');
    return `<div class="${ui.card}">
      <div class="${ui.tf}">${btEscape(tf)}</div>
      <div class="${ui.name}" style="color:${color}">${btEscape(rname)}</div>
      <div class="${ui.desc}">${btEscape(rdesc)}</div>
      ${metrics.length?`${ui.metricsOpen}${metrics.join(' · ')}</div>`:''}
      ${best?`${ui.bestLabel}${best}`:''}
      ${avoid?`${ui.avoidLabel}${avoid}`:''}
    </div>`;
  }).join('')||ui.empty;
}
