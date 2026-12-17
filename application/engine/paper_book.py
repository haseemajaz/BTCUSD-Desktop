"""Automatic local quote-sampled simulation. This module never calls a broker.
Returns are in R, not money; spread is included, fees and intratick paths are not.
A missing quote interval >30s closes an open simulation as INCONCLUSIVE, not a win.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import math
import sqlite3
from runtime_utils import aware_utc, finite_number
from live_safety import validate_live_quote, publication_readiness
from patterns import Pattern, PatternType, Direction
from signal_lifecycle import qualify_live_pattern, TIMEFRAME_SECONDS
from journal_insights import (filter_trades, format_journal_csv,
    format_journal_text, normalize_tags, parse_filter_date, summarize,
    trade_tags, validate_note)

UTC=timezone.utc

class PaperBook:
    MAX_GAP=30
    # Round 91 equity snapshots: at most one per minute unless the
    # realised total or open count changed; retention capped.
    SNAPSHOT_MIN_INTERVAL=60
    SNAPSHOT_RETENTION=10000
    # Round 95: journal-event markers on the equity curve are
    # capped; denser ranges cluster instead of dropping silently.
    JOURNAL_MARKER_CAP=120
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db(create=True) as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS paper_trades (
              id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, event_id TEXT NOT NULL,
              side TEXT NOT NULL, timeframe TEXT NOT NULL, pattern TEXT NOT NULL,
              opened_utc TEXT NOT NULL, entry REAL NOT NULL, sl REAL NOT NULL, tp REAL NOT NULL,
              status TEXT NOT NULL, last_quote_utc TEXT NOT NULL, current_price REAL NOT NULL,
              closed_utc TEXT, exit_price REAL, pnl_r REAL, reason TEXT NOT NULL,
              UNIQUE(symbol,event_id));
            CREATE TABLE IF NOT EXISTS paper_quotes (
              symbol TEXT PRIMARY KEY, observed_utc TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS paper_events (
              id INTEGER PRIMARY KEY, trade_id INTEGER NOT NULL, observed_utc TEXT NOT NULL,
              kind TEXT NOT NULL, details TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS paper_status ON paper_trades(status);
            CREATE TABLE IF NOT EXISTS paper_equity_snapshots (
              id INTEGER PRIMARY KEY, observed_utc TEXT NOT NULL,
              realized_r REAL NOT NULL, open_r REAL NOT NULL,
              equity_r REAL NOT NULL, open_trades INTEGER NOT NULL,
              context_key TEXT);
            CREATE INDEX IF NOT EXISTS paper_equity_observed
              ON paper_equity_snapshots(observed_utc);
            ''')
            # Serialize additive migration with other app processes/HTTP readers.
            # Legacy OPEN rows have unknown provenance; never silently bind them
            # to the next account and invent a continuous quote path.
            tables=('paper_trades','paper_quotes')
            # Round 92: journal note/tags columns on paper_trades.
            journal_columns=('journal_note','journal_tags')
            def _columns(table):
                return {r[1] for r in db.execute('PRAGMA table_info('+table+')')}
            needs_migration=(any('context_key' not in _columns(table) for table in tables)
                             or any(c not in _columns('paper_trades') for c in journal_columns))
            if needs_migration:
                db.execute('BEGIN IMMEDIATE')
                for table in tables:
                    # Recheck after acquiring the lock: another owner may have
                    # completed the same migration while this caller waited.
                    columns=_columns(table)
                    if 'context_key' not in columns:
                        db.execute('ALTER TABLE '+table+' ADD COLUMN context_key TEXT')
                columns=_columns('paper_trades')
                for column in journal_columns:
                    if column not in columns:
                        db.execute('ALTER TABLE paper_trades ADD COLUMN '+column
                                   +" TEXT NOT NULL DEFAULT ''")
            if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Paper database integrity failure')

    @contextmanager
    def db(self,*,create=False):
        # Only initial setup may create storage. A missing established database
        # is a fault, not permission to replace all saved history with emptiness.
        uri=self.path.resolve().as_uri()+('?mode=rwc' if create else '?mode=rw')
        db=sqlite3.connect(uri,uri=True,timeout=5);db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:yield db
        finally:db.close()

    @staticmethod
    def timestamp(value):
        return aware_utc(datetime.fromisoformat(value),'Paper timestamp')

    def process(self,snapshot,*,now=None):
        explicit_now=now
        now=aware_utc(now or datetime.now(UTC),'Paper evaluation')
        if not publication_readiness(snapshot)['ready']:return False
        symbol=snapshot.get('symbol')
        if not isinstance(symbol,str) or not symbol or len(symbol)>80:return False
        account=snapshot.get('account')
        if not isinstance(account,dict):return False
        login,server,currency=account.get('login'),account.get('server'),account.get('currency')
        if (type(login) is not int or login<=0 or not isinstance(server,str) or not server.strip()
            or not isinstance(currency,str) or not currency.strip()):return False
        context=json.dumps([symbol,login,server,currency],separators=(',',':'))
        tick=dict(bid=snapshot.get('bid'),ask=snapshot.get('ask'),time=self.timestamp(snapshot['quote_time_utc']))
        if not validate_live_quote(tick,as_of=now,max_age=5)['accepted']:return False
        stamp=tick['time'].isoformat()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            # SQLite can wait for another writer. Revalidate at the point where
            # this transaction can actually change the journal, not before wait.
            now=aware_utc(explicit_now if explicit_now is not None else datetime.now(UTC),'Paper evaluation')
            if not publication_readiness(snapshot)['ready'] or not validate_live_quote(tick,as_of=now,max_age=5)['accepted']:return False
            previous=db.execute('SELECT observed_utc,context_key FROM paper_quotes WHERE symbol=?',(symbol,)).fetchone()
            if previous and previous['context_key']==context and tick['time']<=self.timestamp(previous['observed_utc']):return False
            db.execute('INSERT OR REPLACE INTO paper_quotes(symbol,observed_utc,context_key) VALUES (?,?,?)',(symbol,stamp,context))
            opened=db.execute("SELECT * FROM paper_trades WHERE symbol=? AND status='OPEN'",(symbol,)).fetchall()
            for trade in opened:
                self.validate_record(trade)
                gap=(tick['time']-self.timestamp(trade['last_quote_utc'])).total_seconds()
                if trade['context_key']==context and gap<=0:raise ValueError('Invalid paper quote order; history requires review')
                price=tick['bid'] if trade['side']=='BUY' else tick['ask']
                status='OPEN';exit_price=pnl=None;reason='Monitoring sampled bid/ask'
                if trade['context_key']!=context:
                    status='INCONCLUSIVE';reason='Quote source account/contract changed or legacy source unknown; path not comparable'
                elif gap>self.MAX_GAP:
                    status='INCONCLUSIVE';reason=f'Quote gap {gap:.1f}s; path unknown, no invented outcome'
                else:
                    stop_hit=price<=trade['sl'] if trade['side']=='BUY' else price>=trade['sl']
                    target_hit=price>=trade['tp'] if trade['side']=='BUY' else price<=trade['tp']
                    if stop_hit:status='LOSS';exit_price=price;reason='Stop reached on sampled exit-side quote'
                    elif target_hit:status='WIN';exit_price=trade['tp'];reason='Target reached on sampled exit-side quote'
                    if exit_price is not None:
                        pnl=(exit_price-trade['entry'])*(1 if trade['side']=='BUY' else -1)/abs(trade['entry']-trade['sl'])
                        if not finite_number(pnl):raise ValueError('Derived paper return is not finite; transaction unchanged')
                candidate=dict(trade)
                candidate.update(status=status,last_quote_utc=stamp,current_price=price,closed_utc=stamp if status!='OPEN' else None,exit_price=exit_price,pnl_r=pnl,reason=reason)
                self.validate_record(candidate)
                db.execute('UPDATE paper_trades SET status=?,last_quote_utc=?,current_price=?,closed_utc=?,exit_price=?,pnl_r=?,reason=? WHERE id=?',
                    (status,stamp,price,stamp if status!='OPEN' else None,exit_price,pnl,reason,trade['id']))
                if status!='OPEN':db.execute('INSERT INTO paper_events(trade_id,observed_utc,kind,details) VALUES (?,?,?,?)',(trade['id'],stamp,status,reason))
            if db.execute("SELECT 1 FROM paper_trades WHERE symbol=? AND status='OPEN'",(symbol,)).fetchone():
                self._snapshot_equity(db,stamp,context);return True
            vote=snapshot.get('diag',{}).get('final_vote',{})
            if (vote.get('side') not in ('BUY','SELL') or vote.get('conflict') is not False
                or type(vote.get('agreeing_groups')) is not int or vote['agreeing_groups']<2):
                self._snapshot_equity(db,stamp,context);return True
            for row in snapshot.get('signals',[]):
                try:
                    event=row['event_id']
                    if not isinstance(event,str) or not 1<=len(event)<=400:continue
                    if row.get('signal')!=vote['side'] or row.get('grade') not in ('A','B'):continue
                    if not finite_number(row.get('confidence')) or not 72<=row['confidence']<=100:continue
                    if row.get('lifecycle_status')!='ACTIONABLE' or self.timestamp(row['expires_utc'])<now:continue
                    if db.execute('SELECT 1 FROM paper_trades WHERE symbol=? AND event_id=?',(symbol,event)).fetchone():continue
                    direction=Direction(row['direction'])
                    if row['signal']!=('BUY' if direction==Direction.BULLISH else 'SELL'):continue
                    p=Pattern(row['name'],PatternType(row['type']),direction,row['confidence'],row['timeframe'],
                        self.timestamp(row['signal_time']),row['setup_entry'],row['sl'],row['tp'],
                        setup_atr=row.get('setup_atr'),entry_mode=row.get('entry_mode',''))
                    live,_=qualify_live_pattern(p,bid=tick['bid'],ask=tick['ask'],as_of=now)
                    if live is None:continue
                    values=[live.entry,live.stop_loss,live.take_profit]
                    if not all(finite_number(v) and v>0 for v in values):continue
                    entry=tick['ask'] if row['signal']=='BUY' else tick['bid']
                    if not (live.stop_loss<entry<live.take_profit if row['signal']=='BUY' else live.take_profit<entry<live.stop_loss):continue
                    cursor=db.execute('''INSERT INTO paper_trades(symbol,event_id,side,timeframe,pattern,opened_utc,entry,sl,tp,status,last_quote_utc,current_price,reason,context_key)
                        VALUES (?,?,?,?,?,?,?,?,?,'OPEN',?,?,?,?)''',
                        (symbol,event,row['signal'],row['timeframe'],row['name'],stamp,entry,live.stop_loss,live.take_profit,stamp,
                         tick['bid'] if row['signal']=='BUY' else tick['ask'],'Automatic paper entry; no MT5 order',context))
                    db.execute('INSERT INTO paper_events(trade_id,observed_utc,kind,details) VALUES (?,?,?,?)',(cursor.lastrowid,stamp,'OPEN','One R simulation; no money or broker execution'))
                    break
                except (KeyError,TypeError,ValueError,OverflowError):continue
            self._snapshot_equity(db,stamp,context)
        return True

    def _snapshot_equity(self,db,stamp,context):
        """Record one paper-equity (R) snapshot inside the caller's
        transaction. Cadence-capped; retention-capped. Display data
        only — no gate or execution path reads it."""
        realized=db.execute("SELECT COALESCE(SUM(pnl_r),0) FROM paper_trades WHERE status IN ('WIN','LOSS')").fetchone()[0]
        open_rows=db.execute("SELECT side,entry,sl,current_price FROM paper_trades WHERE status='OPEN'").fetchall()
        open_r=0.0
        for row in open_rows:
            risk=abs(row['entry']-row['sl'])
            if risk>0:
                open_r+=(row['current_price']-row['entry'])*(1 if row['side']=='BUY' else -1)/risk
        equity=realized+open_r
        if not all(finite_number(v) for v in (realized,open_r,equity)):
            raise ValueError('Paper equity snapshot is not finite; transaction unchanged')
        last=db.execute('SELECT * FROM paper_equity_snapshots ORDER BY id DESC LIMIT 1').fetchone()
        if last is not None and last['context_key']==context:
            age=(self.timestamp(stamp)-self.timestamp(last['observed_utc'])).total_seconds()
            unchanged=(last['open_trades']==len(open_rows)
                       and math.isclose(last['realized_r'],realized,rel_tol=0,abs_tol=1e-12))
            if age<self.SNAPSHOT_MIN_INTERVAL and unchanged:
                return False
        db.execute('INSERT INTO paper_equity_snapshots(observed_utc,realized_r,open_r,equity_r,open_trades,context_key) VALUES (?,?,?,?,?,?)',
                   (stamp,realized,open_r,equity,len(open_rows),context))
        db.execute('DELETE FROM paper_equity_snapshots WHERE id NOT IN '
                   '(SELECT id FROM paper_equity_snapshots ORDER BY id DESC LIMIT ?)',
                   (self.SNAPSHOT_RETENTION,))
        return True

    def _equity_rows(self,range_name,now=None):
        """Full validated snapshot series for a range, with running
        peak/drawdown computed over every snapshot."""
        spans={'session':86400,'week':7*86400,'all':None}
        if range_name not in spans:raise ValueError('Invalid equity range')
        now=aware_utc(now or datetime.now(UTC),'Paper equity read')
        with self.db() as db:
            db.execute('BEGIN')
            rows=[dict(r) for r in db.execute(
                'SELECT observed_utc,realized_r,open_r,equity_r,open_trades '
                'FROM paper_equity_snapshots ORDER BY observed_utc ASC, id ASC')]
        for row in rows:
            self.timestamp(row['observed_utc'])
            if not all(finite_number(row[k]) for k in ('realized_r','open_r','equity_r')):
                raise ValueError('Invalid paper equity snapshot; history requires review')
        span=spans[range_name]
        if span is not None:
            rows=[r for r in rows
                  if (now-self.timestamp(r['observed_utc'])).total_seconds()<=span]
        # Drawdown from the running peak within this range (range-local:
        # the peak resets at the window edge; the UI caption says so).
        peak=None;max_drawdown=0.0
        for row in rows:
            peak=row['equity_r'] if peak is None else max(peak,row['equity_r'])
            row['peak_r']=peak
            row['drawdown_r']=row['equity_r']-peak
            max_drawdown=min(max_drawdown,row['drawdown_r'])
        return rows,max_drawdown

    @staticmethod
    def _sample_equity(rows,cap=1000):
        """Min/max-preserving display sampling (Round 93): per-bucket
        equity extremes plus the global peak, trough and deepest
        drawdown points always survive, so the chart can never
        understate the drawdown figure printed beside it."""
        total=len(rows)
        if total<=cap:return rows
        keep={0,total-1}
        keep.add(max(range(total),key=lambda i:rows[i]['equity_r']))
        keep.add(min(range(total),key=lambda i:rows[i]['equity_r']))
        keep.add(min(range(total),key=lambda i:rows[i]['drawdown_r']))
        buckets=max(1,(cap-4)//2)
        size=(total+buckets-1)//buckets
        for start in range(0,total,size):
            window=range(start,min(start+size,total))
            keep.add(max(window,key=lambda i:rows[i]['equity_r']))
            keep.add(min(window,key=lambda i:rows[i]['equity_r']))
        return [rows[i] for i in sorted(keep)]

    def _journal_markers(self,range_name,now):
        """Round 95: paper-trade open/close markers for the equity
        curve, range-scoped like the snapshots and built from the
        same validated records the journal uses. Display only:
        markers never alter the series, sampling, or drawdown.
        Dense ranges cluster into at most JOURNAL_MARKER_CAP
        buckets with explicit counts — nothing drops silently."""
        spans={'session':86400,'week':7*86400,'all':None}
        span=spans[range_name]
        cutoff=None
        if span is not None:
            from datetime import timedelta
            cutoff=now-timedelta(seconds=span)
        with self.db() as db:
            db.execute('BEGIN')
            trades=[dict(r) for r in db.execute(
                'SELECT * FROM paper_trades ORDER BY id ASC')]
        events=[]
        for trade in trades:
            self.validate_record(trade)
            opened=self.timestamp(trade['opened_utc'])
            if cutoff is None or opened>=cutoff:
                events.append(dict(time_utc=trade['opened_utc'],
                                   kind='open',trade_id=trade['id'],
                                   status=trade['status'],
                                   pattern=trade['pattern'],count=1,
                                   opens=1,closes=0,wins=0,losses=0,
                                   inconclusive=0))
            if trade['status']!='OPEN' and trade['closed_utc']:
                closed=self.timestamp(trade['closed_utc'])
                if cutoff is None or closed>=cutoff:
                    events.append(dict(
                        time_utc=trade['closed_utc'],kind='close',
                        trade_id=trade['id'],status=trade['status'],
                        pattern=trade['pattern'],count=1,opens=0,
                        closes=1,
                        wins=1 if trade['status']=='WIN' else 0,
                        losses=1 if trade['status']=='LOSS' else 0,
                        inconclusive=1 if trade['status']=='INCONCLUSIVE'
                        else 0))
        events.sort(key=lambda e:(e['time_utc'],e['trade_id'],
                                 0 if e['kind']=='open' else 1))
        total=len(events)
        # Round 97: count events dated after the read instant
        # (clock skew at record time, or a careful hand-edit).
        # They stay in their buckets and in markers_total — the
        # canvas clamp is the right failure mode; the UI just
        # needs the honest count so it can label them.
        future=sum(1 for e in events
                   if self.timestamp(e['time_utc'])>now)
        if total<=self.JOURNAL_MARKER_CAP:
            return events,total,False,future
        first=self.timestamp(events[0]['time_utc'])
        last=self.timestamp(events[-1]['time_utc'])
        span_seconds=max(1.0,(last-first).total_seconds())
        width=span_seconds/self.JOURNAL_MARKER_CAP
        buckets={}
        for event in events:
            offset=(self.timestamp(event['time_utc'])-first).total_seconds()
            index=min(self.JOURNAL_MARKER_CAP-1,int(offset/width))
            bucket=buckets.get(index)
            if bucket is None:
                bucket=dict(time_utc=event['time_utc'],kind='cluster',
                            trade_id=None,status=None,pattern=None,
                            count=0,opens=0,closes=0,wins=0,losses=0,
                            inconclusive=0)
                buckets[index]=bucket
            for key in ('count','opens','closes','wins','losses',
                        'inconclusive'):
                bucket[key]+=event[key]
        return [buckets[i] for i in sorted(buckets)],total,True,future

    def _retention_state(self):
        """Round 108 A1: whether the snapshot store has discarded
        rows at the retention cap, and the oldest retained stamp.
        The cap keeps the latest SNAPSHOT_RETENTION rows by id, so
        the store is truncated exactly when it sits at the cap and
        its smallest id is above 1 (rows were discarded); exactly
        SNAPSHOT_RETENTION rows recorded from a fresh store still
        have min id 1 and nothing missing."""
        with self.db() as db:
            db.execute('BEGIN')
            count, min_id, oldest = db.execute(
                'SELECT COUNT(*), MIN(id), MIN(observed_utc) '
                'FROM paper_equity_snapshots').fetchone()
        truncated = (count >= self.SNAPSHOT_RETENTION
                     and min_id is not None and min_id > 1)
        return truncated, (oldest if truncated else None)

    def equity_series(self,range_name="session",*,now=None):
        """Snapshot points for session (24h) / week (7d) / all."""
        now=aware_utc(now or datetime.now(UTC),'Paper equity read')
        rows,max_drawdown=self._equity_rows(range_name,now=now)
        retention_truncated,retention_oldest=\
            self._retention_state()
        markers,markers_total,markers_clustered,markers_future=\
            self._journal_markers(range_name,now)
        total=len(rows)
        sampled=self._sample_equity(rows)
        latest=rows[-1] if rows else None
        return dict(range=range_name,
                    range_label={'session':'Last 24 hours','week':'Last 7 days',
                                 'all':'All snapshots'}[range_name],
                    points=sampled,total_points=total,
                    sampled_points=len(sampled),
                    max_drawdown_r=max_drawdown if total else None,
                    current_drawdown_r=rows[-1]['drawdown_r'] if total else None,
                    latest=latest,
                    change_r=(rows[-1]['equity_r']-rows[0]['equity_r']) if len(rows)>1 else None,
                    drawdown_scope='within the selected range',
                    retention_truncated=retention_truncated,
                    retention_oldest_utc=retention_oldest,
                    retention_cap=self.SNAPSHOT_RETENTION,
                    journal_markers=markers,
                    markers_total=markers_total,
                    markers_clustered=markers_clustered,
                    markers_future=markers_future,
                    mode='PAPER ONLY',
                    model='Cumulative simulated R (realised + open mark); not account equity.')

    def equity_csv(self,range_name="session",*,now=None):
        """Full-series CSV export (no silent cap; retention bounds
        the store). Formula-safe: every text cell is neutralised
        like the journal CSV, and the row count is stated up top."""
        import csv as _csv
        import io as _io
        rows,_max_dd=self._equity_rows(range_name,now=now)
        retention_truncated,retention_oldest=\
            self._retention_state()
        buffer=_io.StringIO()
        header=(f"# BTCUSD paper equity (simulated R, not account "
                f"equity): {len(rows)} snapshots, range={range_name}; "
                f"drawdown is within the selected range.")
        if range_name in ("all", "week") and retention_truncated:
            # Round 108 A1: the "All snapshots" label would
            # otherwise claim the full history while the store
            # holds only the latest retained window. Round 113 A2:
            # the "Week" range can be truncated too, so it carries
            # the same note; "session" cannot (max 1,440 snapshots
            # in 24h) and stays ungated.
            header+=(f" Retention: only the latest "
                      f"{self.SNAPSHOT_RETENTION} snapshots are "
                      f"retained (oldest available "
                      f"{retention_oldest}).")
        buffer.write(header+"\n")
        writer=_csv.writer(buffer,lineterminator="\n")
        writer.writerow(("observed_utc","realized_r","open_r","equity_r",
                         "open_trades","peak_r","drawdown_r"))
        for row in rows:
            stamp=str(row['observed_utc'])
            if stamp[:1] in ("=","+","-","@","\t","\r"):stamp="'"+stamp
            writer.writerow((stamp,row['realized_r'],row['open_r'],
                             row['equity_r'],row['open_trades'],
                             row['peak_r'],row['drawdown_r']))
        return buffer.getvalue()

    @classmethod
    def validate_record(cls,row,*,journal_fields=True):
        """Logical validation for the records being used/read, not auto-repair."""
        try:
            # IDs must survive JSON/JavaScript review without rounding. Invalid
            # off-page metadata must not contribute to verified global totals.
            if type(row['id']) is not int or not 1<=row['id']<=9007199254740991:raise ValueError('record ID')
            if row['timeframe'] not in TIMEFRAME_SECONDS:raise ValueError('timeframe')
            if row['side'] not in ('BUY','SELL') or row['status'] not in ('OPEN','WIN','LOSS','INCONCLUSIVE'):
                raise ValueError('side/outcome')
            for key in ('symbol','event_id','timeframe','pattern','reason'):
                if not isinstance(row[key],str) or not row[key].strip():raise ValueError('text')
            # Round 92 journal fields: absent in pre-migration dicts,
            # length/charset-capped when present. Corrupt stored values
            # fail validation like any other record fault (no repair).
            def _field(key):
                try:return row[key]
                except (KeyError,IndexError,TypeError):return None
            note=_field('journal_note');tags=_field('journal_tags')
            if journal_fields and note is not None:validate_note(note)
            if journal_fields and tags is not None and normalize_tags(tags)!=(
                    [t for t in tags.split(',') if t] if isinstance(tags,str) else tags):
                raise ValueError('journal tags not normalized')
            for key in ('entry','sl','tp','current_price'):
                if not finite_number(row[key]) or row[key]<=0:raise ValueError('price')
            if not (row['sl']<row['entry']<row['tp'] if row['side']=='BUY' else row['tp']<row['entry']<row['sl']):
                raise ValueError('risk geometry')
            opened=cls.timestamp(row['opened_utc']);last=cls.timestamp(row['last_quote_utc'])
            if last<opened:raise ValueError('quote precedes entry')
            status=row['status']
            if status=='OPEN':
                if any(row[k] is not None for k in ('closed_utc','exit_price','pnl_r')):raise ValueError('open outcome')
            else:
                closed=cls.timestamp(row['closed_utc'])
                if closed<opened or closed!=last:raise ValueError('invalid close chronology')
                if status=='INCONCLUSIVE':
                    if row['exit_price'] is not None or row['pnl_r'] is not None:raise ValueError('unknown outcome')
                else:
                    if not finite_number(row['exit_price']) or row['exit_price']<=0 or not finite_number(row['pnl_r']):raise ValueError('return')
                    if not (row['pnl_r']>0 if status=='WIN' else row['pnl_r']<0):raise ValueError('return sign')
                    if status=='WIN' and row['exit_price']!=row['tp']:raise ValueError('win does not match sampled target')
                    if status=='LOSS' and not (row['exit_price']<=row['sl'] if row['side']=='BUY' else row['exit_price']>=row['sl']):raise ValueError('loss does not reach sampled stop')
                    # The closing sampled exit-side quote is retained as
                    # current_price. Wins settle at the target, but that quote
                    # must actually have touched it. Losses settle at that
                    # same sampled quote, including adverse slippage.
                    if status=='WIN' and not (row['current_price']>=row['tp'] if row['side']=='BUY' else row['current_price']<=row['tp']):raise ValueError('sampled quote does not reach target')
                    if status=='LOSS' and row['current_price']!=row['exit_price']:raise ValueError('loss exit differs from sampled quote')
                    expected=(row['exit_price']-row['entry'])*(1 if row['side']=='BUY' else -1)/abs(row['entry']-row['sl'])
                    if not finite_number(expected) or not math.isclose(expected,row['pnl_r'],rel_tol=1e-9,abs_tol=1e-9):raise ValueError('return disagrees with recorded prices')
        except (KeyError,IndexError,TypeError,ValueError,OverflowError) as exc:
            raise ValueError('Invalid paper record; history requires review (no automatic repair)') from exc

    def history(self,*,limit=50,offset=0,selected_id=None,outcome="ALL",
                query="",setup="",timeframe="",date_from=None,date_to=None,
                tag=""):
        if type(limit) is not int or not 1<=limit<=200 or type(offset) is not int or not 0<=offset<=10000000:raise ValueError('Invalid history page')
        if selected_id is not None and (type(selected_id) is not int or not 1<=selected_id<=9223372036854775807):raise ValueError('Invalid selected trade ID')
        if outcome not in ('ALL','OPEN','WIN','LOSS','INCONCLUSIVE'):raise ValueError('Invalid outcome filter')
        # Round 91 journal-review filters (read-only).
        if not isinstance(query,str) or len(query)>120:raise ValueError('Invalid journal search')
        if not isinstance(setup,str) or len(setup)>120:raise ValueError('Invalid journal setup filter')
        if timeframe not in ('',)+tuple(TIMEFRAME_SECONDS):raise ValueError('Invalid journal timeframe filter')
        tag=normalize_tags(tag)
        if len(tag)>1:raise ValueError('Invalid journal tag filter')
        tag=tag[0] if tag else ''
        date_from=parse_filter_date(date_from,'from');date_to=parse_filter_date(date_to,'to')
        if date_from and date_to and date_from>date_to:raise ValueError('Journal date range is reversed')
        with self.db() as db:
            # All rows, aggregates and events must describe one generation.
            # sqlite3 SELECTs alone do not start a transaction in legacy mode.
            db.execute('BEGIN')
            # Read the rows first: the first SELECT establishes the WAL
            # read snapshot, so a concurrent writer cannot slip a newer
            # generation into the counters below.
            all_rows=[dict(r) for r in db.execute('SELECT * FROM paper_trades ORDER BY id DESC')]
            totals={r[0]:r[1] for r in db.execute('SELECT status,COUNT(*) FROM paper_trades GROUP BY status')}
            pnl=db.execute('SELECT COALESCE(SUM(pnl_r),0) FROM paper_trades').fetchone()[0]
            events=[dict(r) for r in db.execute('SELECT * FROM paper_events ORDER BY id DESC LIMIT 20')]
            selected=db.execute('SELECT * FROM paper_trades WHERE id=?',(selected_id,)).fetchone() if selected_id is not None else None
            # Verify every record contributing to the global counters/return,
            # including off-page and filtered-out rows. Never label unchecked
            # aggregates as verified.
            for row in all_rows:self.validate_record(row)
            if selected is not None:self.validate_record(selected)
            if any(status not in ('OPEN','WIN','LOSS','INCONCLUSIVE') for status in totals):raise ValueError('Invalid paper record outcome in totals')
            if not finite_number(pnl):raise ValueError('Paper return total is not finite; history requires review')
        matched=[r for r in all_rows if outcome=='ALL' or r['status']==outcome]
        matched=filter_trades(matched,query=query,setup=setup,timeframe=timeframe,
                              date_from=date_from,date_to=date_to,tag=tag)
        insights=summarize(matched)
        filters=dict(outcome=outcome,query=query,setup=setup,timeframe=timeframe,
                     date_from=date_from or '',date_to=date_to or '',tag=tag)
        return dict(selected_trade=dict(selected) if selected is not None else None,
                    trades=matched[offset:offset+limit],total=sum(totals.values()),
                    offset=offset,limit=limit,counts=totals,pnl_r=pnl,events=events,
                    matched_total=len(matched),outcome=outcome,mode='PAPER ONLY',
                    model='Quote-sampled, spread included; no fees. Gaps >30s are inconclusive.',
                    insights=insights,filters=filters,
                    setups=sorted({r['pattern'] for r in all_rows}),
                    tags=sorted({t for r in all_rows for t in trade_tags(r)}),
                    journal_text=format_journal_text(matched,insights,filters),
                    journal_csv=format_journal_csv(matched))

    def update_journal(self,trade_id,*,note=None,tags=None):
        """Round 92/93: edit a paper trade's journal note/tags.
        Partial semantics: None means unchanged, explicit empty
        ("" / []) clears. Self-heal: when only the stored note/tags
        are corrupt, the editor that owns those fields may repair
        them (an unchanged corrupt field resets to empty); any other
        record corruption still fails closed. Paper store only.
        Raises ValueError for bad input, LookupError if unknown."""
        if type(trade_id) is not int or not 1<=trade_id<=9223372036854775807:
            raise ValueError('Invalid trade ID')
        clean_note=validate_note(note) if note is not None else None
        clean_tags=','.join(normalize_tags(tags)) if tags is not None else None
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM paper_trades WHERE id=?',(trade_id,)).fetchone()
            if row is None:raise LookupError('Paper trade not found')
            # Everything except the journal fields must be sound;
            # corrupt note/tags alone must not brick their own editor.
            self.validate_record(row,journal_fields=False)
            if clean_note is None:
                try:clean_note=validate_note(row['journal_note'])
                except ValueError:clean_note=''  # heal corrupt stored note
            if clean_tags is None:
                stored=row['journal_tags']
                try:
                    parsed=normalize_tags(stored)
                    if parsed!=([t for t in stored.split(',') if t]
                                if isinstance(stored,str) else stored):
                        raise ValueError('journal tags not normalized')
                    clean_tags=','.join(parsed)
                except ValueError:clean_tags=''  # heal corrupt stored tags
            db.execute('UPDATE paper_trades SET journal_note=?,journal_tags=? WHERE id=?',
                       (clean_note,clean_tags,trade_id))
            updated=db.execute('SELECT * FROM paper_trades WHERE id=?',(trade_id,)).fetchone()
            self.validate_record(updated)  # healing write re-validated
            return dict(updated)
