"""
database.py — SQLite + JSON storage for BTCUSD Scanner.
Stores: all signals, best setups, price ticks.
Resolves setup outcomes via MT5 bars or live tick tracking.
Auto-exports JSON to data/ folder every hour.
"""

import sqlite3, json, time, threading, os, math, hashlib, uuid
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager, closing
from numbers import Real
from decimal import Decimal
from data_manager import TIMEFRAME_MINUTES, normalize_ohlc, inspect_quality, assert_usable
from runtime_utils import aware_utc, strict_json_loads, strict_json_read, process_file_lock, atomic_json_write
from live_safety import validate_live_quote

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH  = DATA_DIR / "scanner.db"
_lock    = threading.Lock()


def _atomic_json(path, payload):
    # Preserve this legacy helper's cwd-relative path meaning; callers still
    # publish their snapshot manifest last and validate the full generation.
    return atomic_json_write(Path(path).absolute(), payload)

SCHEMA = """
CREATE TABLE IF NOT EXISTS setups (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    fired_at        TEXT NOT NULL, fired_ts REAL NOT NULL,
    name            TEXT NOT NULL, pattern_type TEXT NOT NULL DEFAULT '',
    direction       TEXT NOT NULL, timeframe TEXT NOT NULL,
    entry           REAL NOT NULL, stop_loss REAL NOT NULL,
    take_profit     REAL NOT NULL, rr REAL NOT NULL DEFAULT 0,
    confidence      REAL NOT NULL, grade TEXT NOT NULL DEFAULT 'C',
    confluence_score INTEGER NOT NULL DEFAULT 0,
    confluence_cats TEXT NOT NULL DEFAULT '[]',
    session_name    TEXT NOT NULL DEFAULT '',
    notes           TEXT NOT NULL DEFAULT '',
    outcome         TEXT NOT NULL DEFAULT 'pending',
    exit_price      REAL NOT NULL DEFAULT 0,
    exit_ts         TEXT NOT NULL DEFAULT '',
    pnl_r           REAL NOT NULL DEFAULT 0,
    bars_to_exit    INTEGER NOT NULL DEFAULT 0,
    max_favorable   REAL NOT NULL DEFAULT 0,
    max_adverse     REAL NOT NULL DEFAULT 0,
    resolution_method TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS all_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fired_at TEXT NOT NULL, fired_ts REAL NOT NULL,
    name TEXT NOT NULL, pattern_type TEXT NOT NULL DEFAULT '',
    direction TEXT NOT NULL, timeframe TEXT NOT NULL,
    entry REAL NOT NULL, stop_loss REAL NOT NULL,
    take_profit REAL NOT NULL, rr REAL NOT NULL DEFAULT 0,
    confidence REAL NOT NULL, signal TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS price_ticks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL, price REAL NOT NULL,
    bid REAL NOT NULL DEFAULT 0, ask REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_setups_fired   ON setups(fired_ts);
CREATE INDEX IF NOT EXISTS idx_setups_outcome ON setups(outcome);
CREATE INDEX IF NOT EXISTS idx_signals_fired  ON all_signals(fired_ts);
CREATE INDEX IF NOT EXISTS idx_ticks_ts       ON price_ticks(ts);
"""

def _cleanup_note(primary, action, cleanup):
    """A secondary diagnostic must never replace the active operation error."""
    try:
        primary.add_note(f"SQLite {action} failed: {type(cleanup).__name__}")
    except BaseException:
        pass


def _close_connection(conn, primary=None):
    try:
        conn.close()
    except BaseException as exc:
        if primary is None:
            raise
        _cleanup_note(primary, "cleanup", exc)


def get_conn():
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn
    except BaseException as exc:
        _close_connection(conn,exc)
        raise


@contextmanager
def _owned_connection():
    """Own close/failed-operation rollback; writers retain explicit commits."""
    conn=get_conn()
    primary=None
    try:
        yield conn
    except BaseException as exc:
        primary=exc
        try:
            conn.rollback()
        except BaseException as cleanup:
            _cleanup_note(exc, "rollback", cleanup)
        raise
    finally:
        _close_connection(conn,primary)


def _numeric(value,label):
    # Retain supported numeric strings/Decimal/Real callers, never bool aliases.
    if isinstance(value,bool) or not isinstance(value,(Real,Decimal,str)):
        raise ValueError(f"{label} is invalid: numeric value required")
    try:
        result=float(value)
    except (TypeError,ValueError,OverflowError) as exc:
        raise ValueError(f"{label} is invalid: numeric value required") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label} is invalid: finite numeric value required")
    return result


def _text(value,label,*,required=False,limit=None):
    if not isinstance(value,str) or (required and not value.strip()):
        raise ValueError(f"{label} is invalid: text required")
    if limit is not None and len(value)>limit:
        raise ValueError(f"{label} is invalid: text exceeds {limit} characters")
    return value.strip() if required else value


def _identity(value,label,choices):
    normalized=_text(value,label,required=True).upper()
    if normalized not in choices:
        raise ValueError(f"{label} is invalid: unsupported value")
    return normalized


def _setup_fields(row,*,signal=False):
    if not isinstance(row,dict):
        raise ValueError("Setup/signal payload is invalid: dictionary required")
    try:
        name=_text(row['name'],'Setup/signal name',required=True,limit=160)
        direction=_identity(row['direction'],'Direction',{'BULLISH','BEARISH'} if signal else {'BUY','SELL'})
        timeframe=_identity(row['timeframe'],'Timeframe',TIMEFRAME_MINUTES)
        values=[_numeric(row[k],f'Setup/signal {k}') for k in ('entry','sl','tp','confidence')]
        side=_identity(row['signal'],'Signal',{'BUY','SELL'}) if signal else direction
    except KeyError as exc:
        raise ValueError("Setup/signal payload is incomplete") from exc
    entry,stop,target,confidence=values
    if (not all(v>0 for v in (entry,stop,target)) or not 0<=confidence<=100
            or (signal and ((direction=='BULLISH') != (side=='BUY')))
            or (side=='BUY' and not stop<entry<target)
            or (side=='SELL' and not target<entry<stop)):
        raise ValueError("Setup/signal payload has invalid geometry or score")
    rr=abs(target-entry)/abs(entry-stop)
    if not math.isfinite(rr) or rr<=0:
        raise ValueError("Setup/signal derived R:R is invalid")
    pattern_type=_text(row.get('type' if signal else 'pattern_type',''),'Pattern type',limit=160)
    notes=_text(row.get('notes',''),'Notes')[:200]
    return name,direction,timeframe,entry,stop,target,confidence,side,rr,pattern_type,notes


def init_db():
    with _lock, _owned_connection() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(SCHEMA)
        conn.commit()
    print(f"[DB] Ready → {DB_PATH}")

def save_setup(s: dict) -> int:
    name,direction,timeframe,entry,stop,target,confidence,_,rr,pattern_type,notes=_setup_fields(s)
    grade=_identity(s.get('grade','C'),'Grade',{'A','B','C','D'})
    confluence_score=s.get('confluence_score',0)
    if (not isinstance(confluence_score,int) or isinstance(confluence_score,bool)
            or not 0<=confluence_score<=2**63-1):
        raise ValueError("Setup payload has invalid confluence")
    cats=s.get('confluence_cats',[])
    if not isinstance(cats,list) or any(not isinstance(c,str) or not c.strip() for c in cats):
        raise ValueError("Setup confluence categories are invalid: list of nonblank text required")
    categories=json.dumps(cats,allow_nan=False)
    session_name=_text(s.get('session_name',''),'Session name',limit=160)
    now = datetime.now(timezone.utc)
    with _lock, _owned_connection() as conn:
        cur = conn.execute("""
            INSERT INTO setups (fired_at,fired_ts,name,pattern_type,direction,timeframe,
              entry,stop_loss,take_profit,rr,confidence,grade,confluence_score,
              confluence_cats,session_name,notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (now.isoformat(),now.timestamp(),name,pattern_type,direction,timeframe,
              entry,stop,target,rr,confidence,grade,confluence_score,categories,session_name,notes))
        rid=cur.lastrowid
        conn.commit()
    return rid


def save_all_signal(sig: dict):
    name,direction,timeframe,entry,stop,target,confidence,side,rr,pattern_type,notes=_setup_fields(sig,signal=True)
    now=datetime.now(timezone.utc)
    cutoff=now.timestamp()-900
    with _lock, _owned_connection() as conn:
        # Serialize the dedup check + insert across cooperating SQLite writers.
        conn.execute('BEGIN IMMEDIATE')
        ex=conn.execute("SELECT id FROM all_signals WHERE name=? AND direction=? AND timeframe=? AND fired_ts>? LIMIT 1",
                        (name,direction,timeframe,cutoff)).fetchone()
        if not ex:
            conn.execute("""INSERT INTO all_signals
                (fired_at,fired_ts,name,pattern_type,direction,timeframe,
                 entry,stop_loss,take_profit,rr,confidence,signal,notes)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (now.isoformat(),now.timestamp(),name,pattern_type,direction,timeframe,
                 entry,stop,target,rr,confidence,side,notes))
        conn.commit()


def setup_already_fired(name, direction, tf, entry, window=900):
    name=_text(name,'Deduplication name',required=True,limit=160)
    direction=_identity(direction,'Deduplication direction',{'BUY','SELL'})
    tf=_identity(tf,'Deduplication timeframe',TIMEFRAME_MINUTES)
    entry,window=_numeric(entry,'Deduplication entry'),_numeric(window,'Deduplication window')
    if entry<=0 or window<=0:
        raise ValueError("Deduplication entry and window are invalid")
    cutoff=time.time()-window
    if not math.isfinite(cutoff):raise ValueError("Deduplication cutoff is invalid")
    with _lock, _owned_connection() as conn:
        row=conn.execute("SELECT id FROM setups WHERE name=? AND direction=? AND timeframe=? AND ABS(entry-?)<5 AND fired_ts>? LIMIT 1",
                         (name,direction,tf,entry,cutoff)).fetchone()
    return row is not None


def save_tick(price, bid=0, ask=0):
    price,bid,ask=(_numeric(v,'Tick value') for v in (price,bid,ask))
    if (price<=0 or bid<0 or ask<0
            or ((bid>0 or ask>0) and (bid<=0 or ask<=0 or ask<bid))):
        raise ValueError("Tick values must be finite, positive, and uncrossed")
    now=_numeric(time.time(),'Tick timestamp')
    if now<0:raise ValueError("Tick timestamp is invalid")
    with _lock, _owned_connection() as conn:
        conn.execute("INSERT INTO price_ticks (ts,price,bid,ask) VALUES (?,?,?,?)",(now,price,bid,ask))
        conn.execute("DELETE FROM price_ticks WHERE ts < ?",(now-86400,))
        conn.commit()


def get_pending_setups():
    with _lock, _owned_connection() as conn:
        rows = conn.execute("SELECT * FROM setups WHERE outcome='pending' ORDER BY fired_ts ASC").fetchall()
    return [dict(r) for r in rows]

def resolve_setup(sid, outcome, exit_price, pnl_r, bars=0, max_fav=0, max_adv=0, method="live"):
    if not isinstance(sid,int) or isinstance(sid,bool) or not 1<=sid<=2**63-1:
        raise ValueError("Setup resolution ID is invalid: positive SQLite-range integer required")
    outcome=_text(outcome,'Setup outcome',required=True).lower()
    if outcome not in {'win','loss','expired','error'}:
        raise ValueError("Setup resolution outcome is invalid")
    exit_price,pnl_r,max_fav,max_adv=(_numeric(v,'Setup resolution value') for v in (exit_price,pnl_r,max_fav,max_adv))
    if (not isinstance(bars,int) or isinstance(bars,bool) or not 0<=bars<=2**63-1
            or exit_price<0 or max_fav<0 or max_adv<0
            or (outcome in {'win','loss'} and exit_price<=0)
            or (outcome=='win' and pnl_r<=0) or (outcome=='loss' and pnl_r>=0)):
        raise ValueError("Setup resolution values are invalid")
    method=_text(method,'Resolution method',required=True)[:80]
    now=datetime.now(timezone.utc).isoformat()
    with _lock, _owned_connection() as conn:
        cur=conn.execute("UPDATE setups SET outcome=?,exit_price=?,exit_ts=?,pnl_r=?,bars_to_exit=?,max_favorable=?,max_adverse=?,resolution_method=? WHERE id=? AND outcome='pending'",
                         (outcome,exit_price,now,pnl_r,bars,max_fav,max_adv,method,sid))
        conn.commit()
    return cur.rowcount>0


def get_ticks_since(ts):
    ts=_numeric(ts,'Tick query timestamp')
    if ts<0:raise ValueError("Tick query timestamp is invalid")
    with _lock, _owned_connection() as conn:
        rows=conn.execute("SELECT ts,price,bid,ask FROM price_ticks WHERE ts>? ORDER BY ts ASC",(ts,)).fetchall()
    return [dict(r) for r in rows]


def _legacy_exit(entry,stop,target,risk,side,op,hi,lo,count,mxf,mxa,method):
    """One executable surface; conservative stop-first and capped targets."""
    sign=1 if side=='BUY' else -1
    stop_gap=op<=stop if side=='BUY' else op>=stop
    target_gap=op>=target if side=='BUY' else op<=target
    stop_hit=lo<=stop if side=='BUY' else hi>=stop
    target_hit=hi>=target if side=='BUY' else lo<=target
    if stop_gap:
        price=op;outcome='loss';method+='_gap' if method!='live' else ''
        mxa=max(mxa,sign*(entry-price))
    elif target_gap:
        price=target;outcome='win';method+='_gap' if method!='live' else ''
        mxf=max(mxf,sign*(op-entry))
    elif stop_hit:
        price=stop;outcome='loss';mxa=max(mxa,risk)
    elif target_hit:
        price=target;outcome='win';mxf=max(mxf,sign*(target-entry))
    else:
        return None,max(mxf,sign*((hi if side=='BUY' else lo)-entry),0),max(mxa,sign*(entry-(lo if side=='BUY' else hi)),0)
    pnl=_numeric(sign*(price-entry)/risk,'Derived legacy outcome R')
    if (outcome=='win' and pnl<=0) or (outcome=='loss' and pnl>=0):
        raise ValueError('Derived legacy outcome sign is invalid')
    return (outcome,price,pnl,count,max(mxf,0),max(mxa,0),method),mxf,mxa


def _legacy_bar_candidate(df,plan,cutoff,spread_proxy):
    import pandas as pd
    if df is None:raise ValueError('Historical bars unavailable')
    df=normalize_ohlc(df)
    assert_usable(inspect_quality(df,plan['timeframe']))
    fired=pd.Timestamp(datetime.fromtimestamp(plan['fired_ts'],tz=timezone.utc))
    duration=pd.Timedelta(TIMEFRAME_MINUTES[plan['timeframe']], unit='min')
    # OHLC cannot locate pre-entry versus post-entry extremes inside a candle.
    if fired not in df.index:
        raise ValueError('History does not include an exact firing-bar open; intrabar entry cannot be resolved from OHLC')
    eligible=df[(df.index>=fired)&(df.index+duration<=pd.Timestamp(cutoff))]
    if eligible.empty:raise ValueError('No fully closed post-entry candles')
    if eligible.index[0]!=fired:raise ValueError('Post-entry bar coverage is incomplete')
    if plan['direction']=='SELL' and spread_proxy is None:
        raise ValueError('SELL bars require a valid fresh bid/ask spread proxy')
    spread=0.0 if plan['direction']=='BUY' else spread_proxy
    surface=[]
    for row in eligible.itertuples():
        values=tuple(_numeric(float(v)+spread,'Executable bar price') for v in (row.Open,row.High,row.Low))
        if not all(v>0 for v in values):raise ValueError('Executable bar prices are invalid')
        surface.append(values)
    method='mt5_bars' if plan['direction']=='BUY' else 'mt5_bars_spread_proxy'
    mxf=mxa=0.0
    for count,(op,hi,lo) in enumerate(surface,1):
        candidate,mxf,mxa=_legacy_exit(plan['entry'],plan['sl'],plan['tp'],plan['risk'],plan['direction'],op,hi,lo,count,mxf,mxa,method)
        if candidate:return candidate
    return None


def _legacy_tick_candidate(ticks,plan,cutoff_ts):
    mxf=mxa=0.0;processed=0;invalid=0
    for row in ticks:
        try:
            ts,price,bid,ask=(_numeric(row[k],'Stored tick value') for k in ('ts','price','bid','ask'))
            if (not plan['fired_ts']<ts<=cutoff_ts or price<=0 or bid<=0 or ask<=0 or ask<bid):
                raise ValueError('Stored tick is outside the evaluation window or non-executable')
        except (KeyError,TypeError,ValueError,OverflowError):
            invalid+=1;continue
        processed+=1;p=bid if plan['direction']=='BUY' else ask
        candidate,mxf,mxa=_legacy_exit(plan['entry'],plan['sl'],plan['tp'],plan['risk'],plan['direction'],p,p,p,processed,mxf,mxa,'live')
        if candidate:return candidate,invalid
    return None,invalid


def resolve_pending_via_ticks(feed=None,*,as_of=None):
    """Resolve from eligible closed bars or sampled executable ticks.

    Returns bounded evidence diagnostics. SQLite persistence errors propagate;
    malformed/unavailable feed evidence may fall back to valid retained quotes.
    This remains modeled/sampled research, not broker fill reconstruction.
    """
    now=aware_utc(datetime.now(timezone.utc) if as_of is None else as_of,'Legacy outcome evaluation time')
    now_ts=now.timestamp();pending=get_pending_setups()
    report={'checked':len(pending),'resolved':0,'expired':0,'invalid_setups':0,'ignored_ticks':0,'evidence_blocks':[]}
    def blocked(sid,source,reason):
        if len(report['evidence_blocks'])<100:
            report['evidence_blocks'].append({'id':sid,'source':source,'reason':str(reason)[:240]})
    spread_proxy=None
    if feed is not None and any(s.get('direction')=='SELL' for s in pending):
        try:
            tick=feed.get_tick()
            gate=validate_live_quote(tick,as_of=now)
            if gate['accepted']:spread_proxy=float(tick['ask'])-float(tick['bid'])
            else:blocked(None,'spread_quote',gate['reason'])
        except Exception as exc:
            blocked(None,'spread_quote',f'Quote acquisition failed: {type(exc).__name__}')
    for stored in pending:
        sid=stored['id']
        try:
            side=stored['direction'];tf=stored['timeframe']
            entry,stop,target,fired_ts=(_numeric(stored[k],'Stored setup value') for k in ('entry','stop_loss','take_profit','fired_ts'))
            if (side not in {'BUY','SELL'} or tf not in TIMEFRAME_MINUTES or not all(v>0 for v in (entry,stop,target,fired_ts))
                    or (side=='BUY' and not stop<entry<target) or (side=='SELL' and not target<entry<stop)):
                raise ValueError('Stored setup geometry/timeframe/chronology is invalid')
            _fired=datetime.fromtimestamp(fired_ts,tz=timezone.utc)  # validates the stored timestamp converts
            if fired_ts>now_ts:
                blocked(sid,'stored_setup','Firing timestamp is after evaluation; left pending')
                continue  # Clock rollback must not permanently rewrite the setup.
            risk=_numeric(abs(entry-stop),'Stored setup risk')
            if risk<=0:raise ValueError('Stored setup risk is invalid')
            deadline=fired_ts+86400
            cutoff_ts=min(now_ts,deadline)
            cutoff=datetime.fromtimestamp(cutoff_ts,tz=timezone.utc)
            plan={'entry':entry,'sl':stop,'tp':target,'risk':risk,'direction':side,'timeframe':tf,'fired_ts':fired_ts}
        except (KeyError,TypeError,ValueError,OverflowError) as exc:
            blocked(sid,'stored_setup',exc)
            if resolve_setup(sid,'error',0,0,method='invalid_stored_setup'):report['invalid_setups']+=1
            continue
        candidate=None
        if feed is not None:
            try:
                df=feed.get_ohlcv(tf,bars=100)
            except Exception as exc:
                blocked(sid,'bars',f'History acquisition failed: {type(exc).__name__}')
            else:
                try:candidate=_legacy_bar_candidate(df,plan,cutoff,spread_proxy)
                except (TypeError,ValueError,OverflowError) as exc:blocked(sid,'bars',exc)
        if candidate is None:
            # SQL read and outcome writes are deliberately outside feed catches.
            candidate,ignored=_legacy_tick_candidate(get_ticks_since(fired_ts),plan,cutoff_ts)
            report['ignored_ticks']+=ignored
        if candidate is not None:
            outcome,price,pnl,count,mxf,mxa,method=candidate
            if resolve_setup(sid,outcome,price,pnl,count,mxf,mxa,method):report['resolved']+=1
        elif now_ts>=deadline:
            # Replay eligible retained evidence first; late checks cannot erase
            # an observed in-window exit, or include quotes after expiry.
            if resolve_setup(sid,'expired',0,0,method='timeout'):report['expired']+=1
    return report

def _analytics_row(stored,now):
    row=dict(stored)
    sid=row['id'];outcome=row['outcome']
    if not isinstance(sid,int) or isinstance(sid,bool) or not 1<=sid<=2**63-1:
        raise ValueError('Invalid setup ID')
    if outcome not in {'pending','win','loss','expired'}:
        raise ValueError('Unknown or ERROR setup requires reconciliation')
    fields={'name':row['name'],'direction':row['direction'],'timeframe':row['timeframe'],
            'entry':row['entry'],'sl':row['stop_loss'],'tp':row['take_profit'],
            'confidence':row['confidence'],'pattern_type':row['pattern_type'],'notes':row['notes']}
    name,side,tf,entry,stop,target,confidence,_,rr,_,_=_setup_fields(fields)
    grade=_identity(row['grade'],'Stored grade',{'A','B','C','D'})
    stored_rr=_numeric(row['rr'],'Stored R:R')
    if stored_rr<=0 or not math.isclose(rr,stored_rr,rel_tol=1e-10,abs_tol=2*max(math.ulp(rr),math.ulp(stored_rr))):
        raise ValueError('Stored R:R disagrees with geometry')
    for key in ('bars_to_exit','confluence_score'):
        if not isinstance(row[key],int) or isinstance(row[key],bool) or not 0<=row[key]<=2**63-1:
            raise ValueError('Stored count is invalid')
    cats=strict_json_loads(_text(row['confluence_cats'],'Stored category JSON'),require_object=False)
    if not isinstance(cats,list) or any(not isinstance(c,str) or not c.strip() for c in cats):
        raise ValueError('Stored confluence categories are invalid')
    _text(row['session_name'],'Stored session',limit=160)
    fired_ts=_numeric(row['fired_ts'],'Stored firing timestamp')
    fired=aware_utc(datetime.fromisoformat(row['fired_at']),'Stored firing time')
    if fired_ts<=0 or abs(fired.timestamp()-fired_ts)>1e-6 or fired>now:
        raise ValueError('Stored firing chronology is invalid')
    pnl=_numeric(row['pnl_r'],'Stored outcome R')
    exit_price=_numeric(row['exit_price'],'Stored exit price')
    for key in ('max_favorable','max_adverse'):
        if _numeric(row[key],'Stored excursion')<0:raise ValueError('Stored excursion is invalid')
    if outcome=='pending':
        if row['exit_ts'] or exit_price!=0 or pnl!=0:
            raise ValueError('Pending row carries terminal evidence')
        closed=None
    else:
        closed=aware_utc(datetime.fromisoformat(row['exit_ts']),'Stored resolution time')
        if not fired<=closed<=now:raise ValueError('Stored resolution chronology is invalid')
        _text(row['resolution_method'],'Stored resolution method',required=True,limit=80)
        if outcome=='expired':
            if exit_price!=0 or pnl!=0:raise ValueError('Legacy expiry must carry zero return/exit marker')
        else:
            derived=_numeric((1 if side=='BUY' else -1)*(exit_price-entry)/abs(entry-stop),'Exit-derived outcome R')
            # Historical legacy wins rounded to 2 decimals, gap losses to 4.
            tolerance=(.005 if outcome=='win' else .00005)+2*max(math.ulp(derived),math.ulp(pnl))
            if (exit_price<=0 or (outcome=='win' and (pnl<=0 or derived<=0))
                    or (outcome=='loss' and (pnl>=0 or derived>=0))
                    or abs(derived-pnl)>tolerance):
                raise ValueError('Stored outcome disagrees with exit geometry/sign')
    row.update(name=name,direction=side,timeframe=tf,entry=entry,stop_loss=stop,take_profit=target,
               confidence=confidence,rr=stored_rr,grade=grade,pnl_r=pnl,exit_price=exit_price,
               fired_at=fired.isoformat(),exit_ts='' if closed is None else closed.isoformat(),_closed=closed)
    return row


def _finite_sum(values):
    try:return _numeric(math.fsum(values),'Aggregate R')
    except OverflowError as exc:raise ValueError('Aggregate R exceeds finite numeric range') from exc


def _analytics_group(rows,*,losses=False):
    total=len(rows);wins=sum(r['outcome']=='win' for r in rows);value=_finite_sum(r['pnl_r'] for r in rows)
    result={'total':total,'wins':wins,'win_rate':round(wins/total*100,1),'total_r':round(value,2)}
    if losses:result.update(losses=total-wins,avg_r=round(value/total,2))
    return result


def get_backtest_analytics(*,as_of=None):
    now=aware_utc(datetime.now(timezone.utc) if as_of is None else as_of,'Analytics evaluation time')
    with _lock, _owned_connection() as conn:
        stored=[dict(r) for r in conn.execute('SELECT * FROM setups ORDER BY id ASC').fetchall()]
    return _analytics_from_rows(stored,now)


def _analytics_from_rows(stored,now):
    total=len(stored);pending=sum(t['outcome']=='pending' for t in stored)
    resolved=total-pending
    base={'ready':False,'total':total,'pending':pending,'resolved_records':resolved}
    if not total:return {**base,'message':'No setups stored yet. Setups are saved automatically as the scanner runs.'}
    trades=[];invalid=[];bad_completed=bad_pending=0
    for row in stored:
        try:trades.append(_analytics_row(row,now))
        except (KeyError,TypeError,ValueError,OverflowError) as exc:
            if row.get('outcome')=='pending':bad_pending+=1
            else:bad_completed+=1
            if len(invalid)<100:invalid.append({'id':row.get('id'),'reason':str(exc)[:200]})
    if invalid:
        return {**base,'invalid_completed_records':bad_completed,'invalid_pending_records':bad_pending,
                'validation_errors':invalid,'message':'Stored setup evidence failed validation; review history before using metrics.'}
    decided=sorted((r for r in trades if r['outcome'] in {'win','loss'}),key=lambda r:(r['_closed'],r['id']))
    expired=sum(r['outcome']=='expired' for r in trades)
    if not decided:return {**base,'expired':expired,'message':'No validated win/loss outcomes available.'}
    wins=[r for r in decided if r['outcome']=='win'];losses=[r for r in decided if r['outcome']=='loss']
    try:
        value=_finite_sum(r['pnl_r'] for r in decided)
        gw=_finite_sum(r['pnl_r'] for r in wins);gl=abs(_finite_sum(r['pnl_r'] for r in losses))
        wr=len(wins)/len(decided)*100
        pf=None if gl==0 else _numeric(gw/gl,'Profit factor')
        awr=gw/max(len(wins),1);alr=-gl/max(len(losses),1)
        # Compensated running totals preserve small contributions after large
        # cancellation without quadratic prefix re-summing.
        running=correction=peak=mdd=0.;curve=[]
        for row in decided:
            r=row['pnl_r'];updated=_numeric(running+r,'Running equity')
            correction=_numeric(correction+((running-updated)+r if abs(running)>=abs(r) else (r-updated)+running),'Equity compensation')
            running=updated;equity=_numeric(running+correction,'Compensated equity')
            peak=max(peak,equity);mdd=max(mdd,_numeric(peak-equity,'Drawdown'))
            curve.append({'ts':row['exit_ts'],'cum_r':round(equity,3),'outcome':row['outcome'],'id':row['id']})
        groups={}
        for key,fn in [('by_strategy',lambda r:_sn(r['name'])),('by_grade',lambda r:r['grade']),('by_timeframe',lambda r:r['timeframe'])]:
            buckets={}
            for row in decided:buckets.setdefault(fn(row),[]).append(row)
            ordered=sorted(buckets.items(),key=lambda kv:(-len(kv[1]),kv[0]))
            groups[key]={name:_analytics_group(rows,losses=key=='by_strategy') for name,rows in ordered}
        recent=[]
        for row in sorted((r for r in trades if r['outcome']!='pending'),key=lambda r:(r['_closed'],r['id']),reverse=True)[:50]:
            recent.append({'id':row['id'],'name':row['name'],'direction':row['direction'],'timeframe':row['timeframe'],
                           'grade':row['grade'],'confidence':row['confidence'],'entry':row['entry'],'sl':row['stop_loss'],
                           'tp':row['take_profit'],'rr':row['rr'],'outcome':row['outcome'],'pnl_r':round(row['pnl_r'],2),
                           'fired_at':row['fired_at'],'exit_ts':row['exit_ts'],'method':row['resolution_method']})
        result={'ready':True,'generated':now.isoformat(),'total_trades':len(decided),'resolved_records':resolved,
                'pending':pending,'wins':len(wins),'losses':len(losses),'expired':expired,'win_rate':round(wr,1),
                'total_r':round(value,2),'avg_win_r':round(awr,2),'avg_loss_r':round(alr,2),
                'profit_factor':None if pf is None else round(pf,2),'expectancy':round(value/len(decided),3),
                'max_drawdown_r':round(mdd,2),**groups,'equity_curve':curve[-200:],'recent_trades':recent,
                'equity_order':'resolution timestamp UTC; ties ordered by setup ID; not broker fill time',
                'metric_scope':'validated WIN/LOSS outcomes; zero-return expiry excluded'}
        json.dumps(result,allow_nan=False)
        return result
    except (TypeError,ValueError,OverflowError) as exc:
        return {**base,'invalid_aggregate_values':True,'message':f'Analytics aggregate is outside finite range: {type(exc).__name__}'}

def _sn(name):
    for k in ["Resistance-Flip","Support-Flip"]:
        if k in name: return "S/R Flip Retest"
    if "Consolidation Breakout" in name: return "Consolidation Breakout"
    if "EMA Trend Pullback" in name: return "EMA Trend Continuation"
    if "Stop-Hunt Reversal" in name: return "Stop-Hunt Reversal"
    if "CHoCH" in name: return "CHoCH"
    if "Order Block" in name: return "Order Block"
    if "FVG" in name: return "FVG"
    if "OTE Zone" in name: return "ICT OTE"
    if "Alligator" in name: return "Alligator"
    if "EMA " in name: return "EMA Signal"
    if "RSI" in name: return "RSI Signal"
    if "MACD" in name: return "MACD Signal"
    if "Volume Spike" in name: return "Volume Spike"
    if "Engulfing" in name: return "Engulfing"
    return name[:32]

def _capture_export(conn,backup):
    setups=[dict(r) for r in conn.execute('SELECT * FROM setups ORDER BY fired_ts DESC,id DESC').fetchall()]
    signals=[dict(r) for r in conn.execute('SELECT * FROM all_signals ORDER BY fired_ts DESC,id DESC'+('' if backup else ' LIMIT 10000')).fetchall()]
    ticks=[dict(r) for r in conn.execute('SELECT * FROM price_ticks ORDER BY ts ASC,id ASC').fetchall()] if backup else []
    counts={t:conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('setups','all_signals','price_ticks')}
    now=datetime.now(timezone.utc)
    return {'snapshot_id':uuid.uuid4().hex,'exported_at':now.isoformat(),'setups':setups,'signals':signals,
            'ticks':ticks,'source_counts':counts,'analytics':_analytics_from_rows(setups,now)}


def _file_digest(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def verify_export_snapshot(directory):
    """Reject incomplete/mixed publications; local hashes are not signatures."""
    directory=Path(directory);manifest=strict_json_read(directory/'export_manifest.json')
    backup=manifest.get('backup');version=manifest.get('schema_version')
    if type(version) is not int or version!=1 or type(backup) is not bool or manifest.get('complete') is not True:
        raise ValueError('Export manifest is incomplete or unsupported')
    generation=manifest.get('snapshot_id')
    if not isinstance(generation,str) or len(generation)!=32 or any(c not in '0123456789abcdef' for c in generation):raise ValueError('Export snapshot ID is invalid')
    expected={'setups_export.json','signals_export.json','analytics_export.json'}
    if backup:expected|={'price_ticks_export.json','scanner_snapshot.sqlite3'}
    files=manifest.get('files');counts=manifest.get('source_counts')
    if not isinstance(files,dict) or set(files)!=expected:raise ValueError('Export manifest file set is invalid')
    if not isinstance(counts,dict) or set(counts)!={'setups','all_signals','price_ticks'} or any(type(n) is not int or n<0 for n in counts.values()):raise ValueError('Export row counts are invalid')
    payloads={}
    for name,entry in files.items():
        path=directory/name
        if path.is_symlink() or not path.is_file() or not isinstance(entry,dict):raise ValueError('Export file is unavailable or unsafe')
        if name.endswith('.json'):
            content=path.read_bytes()
            size,digest=len(content),hashlib.sha256(content).hexdigest()
        else:
            size,digest=path.stat().st_size,_file_digest(path)
        if type(entry.get('bytes')) is not int or entry['bytes']<0 or entry['bytes']!=size or entry.get('sha256')!=digest:raise ValueError('Export file hash/size mismatch')
        if name.endswith('.json'):
            payload=strict_json_loads(content.decode('utf-8'))
            if payload.get('snapshot_id')!=generation:raise ValueError('Export mixes snapshot identities')
            payloads[name]=payload
    for table,name,key in [('setups','setups_export.json','setups'),('all_signals','signals_export.json','signals')]+([('price_ticks','price_ticks_export.json','ticks')] if backup else []):
        payload=payloads[name]
        if not isinstance(payload.get(key),list) or type(payload.get('total')) is not int or payload['total']!=len(payload[key]):raise ValueError('Export payload count is invalid')
        expected_count=counts[table] if backup or table!='all_signals' else min(counts[table],10000)
        if payload['total']!=expected_count or payload.get('truncated') is not (expected_count<counts[table]):raise ValueError('Export truncation/count contract is invalid')
    analytics=payloads['analytics_export.json']
    total=analytics.get('total',analytics.get('resolved_records',0)+analytics.get('pending',0))
    if type(total) is not int or total!=counts['setups']:raise ValueError('Analytics and exported setups disagree')
    if backup:
        with closing(sqlite3.connect((directory/'scanner_snapshot.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as image:
            if image.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('SQLite backup integrity failure')
            for table in counts:
                if image.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]!=counts[table]:raise ValueError('SQLite backup row count mismatch')
    return {**manifest,'payloads':payloads}


def _publish_export(captured,destination,backup):
    destination=Path(destination)
    common={k:captured[k] for k in ('snapshot_id','exported_at')}
    counts=captured['source_counts']
    payloads={
        'setups_export.json':{**common,'total':len(captured['setups']),'truncated':False,'setups':captured['setups']},
        'signals_export.json':{**common,'total':len(captured['signals']),'truncated':len(captured['signals'])<counts['all_signals'],'signals':captured['signals']},
        'analytics_export.json':{**captured['analytics'],**common}}
    if backup:payloads['price_ticks_export.json']={**common,'total':len(captured['ticks']),'truncated':False,'ticks':captured['ticks']}
    # Validate all JSON before replacing any aliases. SQLite image is the
    # faithful recovery artifact; JSON remains a human-readable projection.
    for payload in payloads.values():strict_json_loads(json.dumps(payload,default=str,allow_nan=False))
    for name,payload in payloads.items():_atomic_json(destination/name,payload)
    names=set(payloads)|({'scanner_snapshot.sqlite3'} if backup else set())
    manifest={'schema_version':1,'complete':True,'backup':backup,**common,'source_counts':counts,
              'files':{n:{'bytes':(destination/n).stat().st_size,'sha256':_file_digest(destination/n)} for n in sorted(names)}}
    _atomic_json(destination/'export_manifest.json',manifest)
    verify_export_snapshot(destination)
    result={'backup':backup,'directory':str(destination),**common,'verified':True,
            'setups':{'path':str(destination/'setups_export.json'),'count':len(captured['setups'])},
            'signals':{'path':str(destination/'signals_export.json'),'count':len(captured['signals']),'truncated':len(captured['signals'])<counts['all_signals']},
            'analytics':{'path':str(destination/'analytics_export.json')},'manifest':{'path':str(destination/'export_manifest.json')}}
    if backup:result.update(ticks={'path':str(destination/'price_ticks_export.json'),'count':len(captured['ticks'])},database={'path':str(destination/'scanner_snapshot.sqlite3')})
    return result


def _sync_backup_directory(destination):
    # Windows directory fsync is not supplied by this Linux implementation.
    if os.name=='posix':
        for path in (destination,destination.parent,destination.parent.parent):
            fd=os.open(path,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)


def _create_backup(conn):
    """Caller holds BEGIN IMMEDIATE with no modifications yet."""
    captured=_capture_export(conn,True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    destination=DATA_DIR/'backups'/f'clear-backup-{stamp}-{captured["snapshot_id"]}'
    destination.mkdir(parents=True,exist_ok=False)
    image=destination/'scanner_snapshot.sqlite3'
    # A second reader sees committed data while the owner's write reservation
    # prevents all concurrent commits. Never call backup on the active writer.
    with _owned_connection() as source,closing(sqlite3.connect(str(image))) as target:
        source.backup(target)
        target.execute('PRAGMA journal_mode=DELETE')
        target.commit()
    # Writable handle also supports Windows file-buffer synchronization.
    with image.open('rb+') as f:os.fsync(f.fileno())
    result=_publish_export(captured,destination,True)
    _sync_backup_directory(destination)
    return result


def export_to_json(backup=False):
    if type(backup) is not bool:raise ValueError('Export backup flag must be a boolean')
    if backup:
        with _lock,_owned_connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            result=_create_backup(conn)
            conn.commit()
    else:
        # Serialize cooperating publishers, not all filesystem readers.
        with process_file_lock(DATA_DIR/'legacy_export'):
            with _lock,_owned_connection() as conn:
                conn.execute('BEGIN')
                captured=_capture_export(conn,False)
                conn.commit()
            result=_publish_export(captured,DATA_DIR,False)
    print(f'[DB] JSON export → {result["directory"]}')
    return result


def backup_and_clear():
    """Back up exactly the reserved committed database, then clear in one TX."""
    with _lock,_owned_connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        backup=_create_backup(conn)
        if backup.get('verified') is not True:raise ValueError('Clear requires a verified backup')
        verify_export_snapshot(backup['directory'])
        for table in ('setups','all_signals','price_ticks'):conn.execute(f'DELETE FROM {table}')
        # Preserve AUTOINCREMENT high-water marks: stale in-flight row IDs must
        # not alias a new row created after clearing.
        conn.commit()
    return {'ok':True,'backup':backup,'cleared':['setups','all_signals','price_ticks'],'ids_reset':False}

def auto_export_json():
    try: export_to_json()
    except Exception as e: print(f"[DB] Export error: {e}")

class SignalEvidenceError(ValueError):
    def __init__(self,ids):
        super().__init__('Stored signal evidence failed validation; review history')
        self.invalid_count=len(ids);self.invalid_ids=list(ids)[:100]


def get_recent_signals(limit=200,timeframe='',*,as_of=None):
    if type(limit) is not int or not 1<=limit<=1000:
        raise ValueError('Signal limit must be an integer from 1 to 1000')
    if not isinstance(timeframe,str):raise ValueError('Signal timeframe must be text')
    timeframe=timeframe.strip().upper()
    if timeframe and timeframe not in TIMEFRAME_MINUTES:raise ValueError('Unsupported signal timeframe')
    if as_of is not None:as_of=aware_utc(as_of,'Signal read evaluation time')
    with _lock,_owned_connection() as conn:
        where=' WHERE UPPER(TRIM(timeframe))=?' if timeframe else ''
        params=(timeframe,limit) if timeframe else (limit,)
        rows=[dict(r) for r in conn.execute('SELECT * FROM all_signals'+where+' ORDER BY fired_ts DESC,id DESC LIMIT ?',params).fetchall()]
    now=aware_utc(datetime.now(timezone.utc) if as_of is None else as_of,'Signal read evaluation time')
    normalized=[];bad=[]
    for row in rows:
        try:
            sid=row['id']
            if type(sid) is not int or not 1<=sid<=2**63-1:raise ValueError('Invalid stored signal ID')
            name,direction,tf,entry,stop,target,confidence,side,rr,pattern_type,notes=_setup_fields({
                'name':row['name'],'direction':row['direction'],'timeframe':row['timeframe'],
                'entry':row['entry'],'sl':row['stop_loss'],'tp':row['take_profit'],
                'confidence':row['confidence'],'signal':row['signal'],'type':row['pattern_type'],'notes':row['notes']},signal=True)
            _text(row['notes'],'Stored signal notes',limit=200)
            stored_rr=_numeric(row['rr'],'Stored signal R:R')
            if stored_rr<=0 or not math.isclose(rr,stored_rr,rel_tol=1e-10,abs_tol=2*max(math.ulp(rr),math.ulp(stored_rr))):raise ValueError('Stored signal R:R is incoherent')
            fired_ts=_numeric(row['fired_ts'],'Stored signal time')
            fired=aware_utc(datetime.fromisoformat(row['fired_at']),'Stored signal timestamp')
            if fired_ts<=0 or abs(fired.timestamp()-fired_ts)>1e-6 or fired>now:raise ValueError('Stored signal chronology is invalid')
            normalized.append({'id':sid,'name':name,'direction':direction,'timeframe':tf,'signal':side,
                'entry':entry,'stop_loss':stop,'take_profit':target,'confidence':confidence,'rr':stored_rr,
                'pattern_type':pattern_type,'notes':notes,'fired_at':fired.isoformat(),'fired_ts':fired_ts})
        except (KeyError,TypeError,ValueError,OverflowError):bad.append(row.get('id'))
    if bad:raise SignalEvidenceError(bad)
    return normalized


def get_db_stats():
    # One SQL statement observes one SQLite snapshot across both tables.
    with _lock,_owned_connection() as conn:
        row=conn.execute("""SELECT COUNT(*) AS total,
            COUNT(CASE WHEN outcome='pending' THEN 1 END) AS pending,
            COUNT(CASE WHEN outcome='win' THEN 1 END) AS wins,
            COUNT(CASE WHEN outcome='loss' THEN 1 END) AS losses,
            COUNT(CASE WHEN outcome='expired' THEN 1 END) AS expired,
            COUNT(CASE WHEN outcome='error' THEN 1 END) AS errors,
            (SELECT COUNT(*) FROM all_signals) AS all_signals FROM setups""").fetchone()
        values=dict(row)
    if any(type(v) is not int or v<0 for v in values.values()):raise ValueError('Database counters are invalid')
    values['unknown_outcomes']=values['total']-sum(values[k] for k in ('pending','wins','losses','expired','errors'))
    if values['unknown_outcomes']<0:raise ValueError('Database counters are incoherent')
    return {**values,'db_path':str(DB_PATH),'scope':'raw row/status counts; not validated performance'}
