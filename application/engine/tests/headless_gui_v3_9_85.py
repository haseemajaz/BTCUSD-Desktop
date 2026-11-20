"""Execute packaged GUI code with only Tk imports replaced by widget doubles."""
import ast,sys,copy,threading,time
from pathlib import Path
from types import SimpleNamespace as NS
from datetime import datetime,timezone

class Widget:
    def __init__(self,parent=None,**kwargs):
        self.props=dict(kwargs);self.text=kwargs.get('text','');self.entries={};self.children=[];self.parent=parent;self.callbacks=[]
        if parent is not None:parent.children.append(self)
    def config(self,**kwargs):
        self.props.update(kwargs)
        if 'text' in kwargs:self.text=kwargs['text']
    configure=config
    def set(self,value):self.text=value
    def get(self):return self.text
    def pack(self,**kwargs):pass
    def winfo_children(self):return list(self.children)
    def destroy(self):
        if self.parent and self in self.parent.children:self.parent.children.remove(self)
    def get_children(self):return tuple(self.entries)
    def delete(self,*args):
        if args and args[0]=='1.0':self.text=''
        else:
            for key in args:self.entries.pop(key,None)
    def insert(self,*args,**kwargs):
        if args[0]=='end':self.text+=str(args[1])
        else:self.entries[str(len(self.entries)+1)]=kwargs
    def after(self,ms,callback):self.callbacks.append((ms,callback))

LABELS='lbl_price lbl_spread lbl_chg lbl_time lbl_scans lbl_uptime lbl_acc lbl_bias lbl_bias_counts lbl_intel lbl_psych lbl_sources lbl_status lbl_logfile guide_direction guide_reason guide_context best_sig best_name best_tf'.split()
VARS='_b_entry _b_sl _b_tp _b_rr _b_conf'.split()

def load_gui(root,clock):
    root=Path(root);sys.path[:0]=[str(root),str(root/'tests')]
    source=root/'gui_dashboard.py';tree=ast.parse(source.read_text());body=[]
    for node in tree.body:
        if isinstance(node,ast.Import) and any(a.name=='tkinter' for a in node.names):continue
        if isinstance(node,ast.ImportFrom) and node.module=='tkinter':continue
        if isinstance(node,ast.If) and isinstance(node.test,ast.Compare) and isinstance(node.test.left,ast.Name) and node.test.left.id=='__name__':continue
        body.append(node)
    env={'__name__':'headless_gui_under_test','tk':NS(Frame=Widget,Label=Widget),'ttk':NS(),'font':NS(),'messagebox':NS()}
    exec(compile(ast.Module(body=body,type_ignores=[]),str(source),'exec'),env)
    from live_safety import validate_live_quote,evidence_freshness
    env['validate_live_quote']=lambda tick:validate_live_quote(tick,as_of=clock[0])
    env['evidence_freshness']=lambda packet:evidence_freshness(packet,as_of=clock[0])
    return env['GUIDashboard'],env

def dashboard(root,clock):
    cls,env=load_gui(root,clock);obj=cls();obj.root=Widget()
    for name in LABELS+VARS:setattr(obj,name,Widget())
    obj.tree=Widget();obj.tf_box=Widget();obj.hist_text=Widget()
    from patterns import PatternType
    obj._stat_vars={kind:Widget() for kind in PatternType}
    return obj,env

def inputs(root,now):
    sys.path[:0]=[str(root),str(Path(root)/'tests')]
    from console_fixtures_v3_9_84 import fixtures
    from patterns import Pattern,Direction,PatternType
    p=Pattern(name='CURRENT_PATTERN_MARKER',ptype=PatternType.CHART,direction=Direction.BULLISH,confidence=80.,timeframe='M15',timestamp=now,entry=100.,stop_loss=99.,take_profit=102.,notes='Synthetic headless fixture')
    data=fixtures()
    for packet in data.values():packet['generated_utc']=now.isoformat()
    tick={'bid':100.,'ask':101.,'mid':100.5,'spread':1.,'time':now}
    account={'equity':10000.,'profit':5.,'free_margin':8000.,'server':'SYNTHETIC','leverage':100}
    return tick,{'M15':[p]},account,{},data['intelligence'],data['radar'],data['candle_matrix']

def observe(obj):
    return {'price':obj.lbl_price.text,'account':obj.lbl_acc.text,'best_name':obj.best_name.text,'entry':obj._b_entry.text,'context':obj.guide_context.text,'status':obj.lbl_status.text,'intelligence':obj.lbl_intel.text,'signals':len(obj.tree.entries),'radar_marker':'REAL_SAVED_SETUP' in obj.hist_text.text,'history_marker':'CURRENT_PATTERN_MARKER' in obj.hist_text.text,'scheduled':len(obj.root.callbacks)}
