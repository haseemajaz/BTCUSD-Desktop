'use strict';
const assert=require('node:assert/strict');
const api=require('../publication_guard.js');
let wall=Date.parse('2026-10-14T12:00:00Z'),mono=100000,cases=0;
const g=api.create(()=>wall,()=>mono);
const packet=()=>({generated_utc:new Date(wall).toISOString(),publication_gate:{ready:true,age_seconds:0,quote_age_seconds:0},evidence_freshness:{ready:true,role:'live_analysis'}});
function check(v,expected=true){assert.equal(v,expected);cases++}
check(g.packet(packet()),false);
let p=g.mark(packet());check(g.packet(p));p.ready=true;check(g.packet(p));
for(const value of [false,null,0,1,'false','true',[],{}]){check(g.packet(g.mark({...packet(),ready:value})),false)}
for(const value of [null,[],1,'true',{}])check(g.packet(g.mark({...packet(),publication_gate:value})),false);
check(g.packet(g.mark({...packet(),cached_previous_analysis:true})),false);
check(g.packet(g.mark({...packet(),evidence_freshness:{ready:true,role:'historical_research'}})),false);
for(const sec of [-3,31,86400])check(g.packet(g.mark({...packet(),generated_utc:new Date(wall-sec*1000).toISOString()})),false);
for(const stamp of ['2026-10-14T12:00:00','invalid',null,123])check(g.packet(g.mark({...packet(),generated_utc:stamp})),false);
for(const key of ['age_seconds','quote_age_seconds'])for(const value of [null,NaN,Infinity,'0',true]){p=packet();p.publication_gate[key]=value;check(g.packet(g.mark(p)),false)}
p=g.mark(packet());mono+=24001;check(g.packet(p),false);mono=100000;
p=g.mark(packet());wall+=31000;check(g.packet(p),false);wall-=31000;
const state=()=>({...packet(),connected:true,quote_time_utc:new Date(wall).toISOString(),price:100});
check(g.state(g.mark(state())));
for(const changes of [{connected:1},{connected:false},{quote_time_utc:null},{quote_time_utc:'2026-10-14T12:00:00'},{quote_time_utc:new Date(wall-31000).toISOString()}])check(g.state(g.mark({...state(),...changes})),false);
for(const n of [0,50,100])check(g.oscillator(n),n);
for(const n of [null,undefined,'0',-1,101,NaN,Infinity,true])check(g.oscillator(n),null);
let rows=[{t:'2026-01-01T00:00:00Z',o:100,h:101,l:99,c:100,v:0}];check(g.candles(rows));check(g.candles([]));
for(const value of [null,{},[null],[{...rows[0],o:true}],[{...rows[0],h:98}],[{...rows[0],t:'naive'}],[rows[0],rows[0]]])check(g.candles(value),false);
check(g.signal({expires_utc:new Date(wall+1000).toISOString()}));
check(g.signal({expires_utc:new Date(wall).toISOString()}));
for(const value of [null,'bad','2026-10-14T12:00:00',new Date(wall-1).toISOString()])check(g.signal({expires_utc:value}),false);
p=packet();g.mark(p,mono-25000);check(g.packet(p),false);
p=packet();g.mark(p,mono+1);check(g.packet(p),false);
p=packet();g.mark(p,NaN);check(g.packet(p),false);
console.log(cases+' browser contract assertions passed');
