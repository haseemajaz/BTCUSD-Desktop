from pathlib import Path
from datetime import datetime,timezone,timedelta
import sys,copy
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from headless_gui_v3_9_85 import dashboard,inputs,observe  # noqa: F401  (re-exported for test modules)
from patterns import Pattern,Direction,PatternType
from signal_lifecycle import qualify_live_pattern,TIMEFRAME_SECONDS
NOW=datetime(2026,10,15,12,tzinfo=timezone.utc)
def fresh_data(root,now=NOW,tf='M1',delay=14,side='BUY'):
 data=list(copy.deepcopy(inputs(root,now)));buy=side=='BUY';entry=100.;stop=99. if buy else 101.;target=102. if buy else 98.
 tick={'bid':99.95 if buy else 100.,'ask':100. if buy else 100.05,'mid':99.975 if buy else 100.025,'spread':.05,'time':now}
 p=Pattern('Synthetic Hammer' if buy else 'Synthetic Shooting Star',PatternType.CANDLE,Direction.BULLISH if buy else Direction.BEARISH,80.,tf,now-timedelta(seconds=TIMEFRAME_SECONDS[tf]+delay),entry,stop,target,notes='Synthetic closed confirmation',entry_mode='CONFIRMED_MARKET')
 live,decision=qualify_live_pattern(p,bid=tick['bid'],ask=tick['ask'],as_of=now);assert live is not None,decision
 data[0]=tick;data[1]={tf:[live]};return data

def dashboard_at(root,clock):
 obj,env=dashboard(root,clock)
 class ClockDateTime(datetime):
  @classmethod
  def now(cls,tz=None):return clock[0].astimezone(tz) if tz else clock[0].replace(tzinfo=None)
 env['datetime']=ClockDateTime
 return obj,env

from types import SimpleNamespace as NS
from headless_gui_v3_9_85 import load_gui,Widget
class UIWidget(Widget):
 def pack_propagate(self,*a,**k):self.props['pack_propagate']=(a,k)
 def grid(self,**k):self.props['grid']=k
 def columnconfigure(self,*a,**k):self.props.setdefault('columns',[]).append((a,k))
 def rowconfigure(self,*a,**k):self.props.setdefault('rows',[]).append((a,k))
 def heading(self,*a,**k):self.props.setdefault('headings',{})[a[0]]=k
 def column(self,*a,**k):self.props.setdefault('treecolumns',{})[a[0]]=k
 def tag_configure(self,*a,**k):self.props.setdefault('tags',{})[a[0]]=k
 def yview(self,*a):pass
 def bind(self,event,callback):self.props.setdefault('bindings',{})[event]=callback
 def selection(self):return getattr(self,'selected',())
 def item(self,key):return self.entries[key]
 def exists(self,key):return key in self.entries
class Var(Widget):
 def __init__(self,value=''):super().__init__(text=value)
class Style:
 def theme_use(self,*a):pass
 def configure(self,*a,**k):pass
 def map(self,*a,**k):pass
def build(root,clock):
 cls,env=load_gui(root,clock);env['tk']=NS(Frame=UIWidget,Label=UIWidget,Button=UIWidget,Scrollbar=UIWidget,Text=UIWidget,StringVar=Var);env['ttk']=NS(Style=Style,Treeview=UIWidget,Scrollbar=UIWidget)
 obj=cls();obj.root=UIWidget();obj._build_ui();return obj,env
