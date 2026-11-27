/* Evaluate the exact packaged helpers; no reimplementation of their logic. */
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('node:assert/strict');
const root=path.join(__dirname,'..'),html=fs.readFileSync(path.join(root,'market_terminal.html'),'utf8');
function source(name){const from=html.indexOf('function '+name+'(');assert(from>=0);const to=html.indexOf('\nfunction ',from+1);return html.slice(from,to<0?undefined:to)}
const sandbox={Date,Number,Array,Object,JSON,C:{all:[],drawings:[],pending:null}};vm.createContext(sandbox);const colorConsts=html.match(/const DRAW_COLOR='#[0-9a-f]+',FIB_COLOR='#[0-9a-f]+';/);assert(colorConsts,'stored-data colour constants present');vm.runInContext(colorConsts[0],sandbox);vm.runInContext(source('normalizeDrawing'),sandbox);const normalize=sandbox.normalizeDrawing;let checks=0;
function eq(actual,expected){assert.deepEqual(JSON.parse(JSON.stringify(actual)),expected);checks++}
function yes(v){assert(v);checks++}
for(const v of [null,[],1,'bad',true,{}, {type:'unknown'}])eq(normalize(v),null);
for(const p of [null,'100',false,0,-1,NaN,Infinity])eq(normalize({type:'hline',a:{p}}),null);
eq(normalize({type:'hline',a:{p:100}}),{type:'hline',a:{p:100},color:'#45d5f5'});
for(const type of ['trend','rect','fib']){
 eq(normalize({type,a:{p:100,i:0}}),null);
 eq(normalize({type,a:{p:100,i:0},b:'bad'}),null);
 eq(normalize({type,a:{p:100,i:0},b:{p:101,i:1}})?.type,type);
 for(const i of [-1,.5,'1',null,Infinity])eq(normalize({type,a:{p:100,i},b:{p:101,i:1}}),null);
}
for(const t of ['bad','2026-01-01T00:00:00','2026-01-01',42])eq(normalize({type:'trend',a:{p:100,t},b:{p:101,i:1}}),null);
for(const t of ['2026-01-01T00:00:00Z','2026-01-01T05:00:00+05:00'])yes(normalize({type:'trend',a:{p:100,t},b:{p:101,i:1}})?.a.t===t);
for(const color of ['red','<img>',null,{},'#fff'])eq(normalize({type:'fib',a:{p:100,i:0},b:{p:101,i:1},color})?.color,'#f2b84b');
const original={type:'trend',a:{p:100,i:0,extra:'discard'},b:{p:101,i:1},color:'#ABC123',extra:'discard'},copy=normalize(original);yes(copy!==original&&copy.a!==original.a);eq(Object.keys(copy).sort(),['a','b','color','type']);eq(copy.a,{p:100,i:0});eq(copy.color,'#ABC123');
vm.runInContext(source('drawObjects'),sandbox);
sandbox.C.drawings=[{type:'trend',a:{p:100,t:'2026-01-01T00:00:00Z'},b:{p:101,t:'2026-01-01T00:15:00Z'}}];
sandbox.drawObjects({},[],{}, {start:0});checks++; // no canvas operations for unmappable anchors
sandbox.themeColor=color=>color; // Dark-theme mock; real theme mapping remains covered by browser tests.
sandbox.C.all=[{t:'2026-01-01T00:00:00Z'},{t:'2026-01-01T00:15:00Z'}];let strokes=0;
const ctx={rect(){},clip(){},save(){},restore(){},beginPath(){},moveTo(){},lineTo(){},stroke(){strokes++}};
sandbox.drawObjects(ctx,[],{x:i=>i,y:p=>p},{start:0});eq(strokes,1);
console.log(JSON.stringify({assertions:checks,allPassed:true}));
