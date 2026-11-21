/* Shared backtest helpers for the dashboard and backtest pages.
   Round 77: btEscape and the pointwise-median computation existed as
   byte-identical copies in both pages (the median under two names);
   they live here now, loaded by both pages before their main scripts.
   The remaining renderers are parallel implementations with different
   names and validation contracts, not copies — see the Round 77 notes. */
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
