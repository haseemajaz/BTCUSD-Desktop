"""Windows WebView2 app. Native execution needs local Windows/MT5 validation."""
from pathlib import Path
import ctypes
import logging
import os
import sys
import threading

APP = Path(__file__).resolve().parent
ROOT = APP.parent
ENGINE = APP / 'engine'
sys.path.insert(0, str(ENGINE))

try:
    from _version import DISPLAY_VERSION  # single source: engine/_version.py
except ImportError:  # engine not importable yet (e.g. isolated import in tests)
    DISPLAY_VERSION = "3.9.102"
try:
    from _build import BUILD_LABEL  # stamped by scripts/build_release.py
except ImportError:
    BUILD_LABEL = "dev"
WINDOW_TITLE = (f'BTCUSD Super Agent — Desktop {DISPLAY_VERSION}'
                + (f' ({BUILD_LABEL})' if BUILD_LABEL != "dev" else ''))


def message(title, text):
    if os.name == 'nt':
        ctypes.windll.user32.MessageBoxW(None, str(text), title, 0x10)
    else:
        print(f'{title}: {text}', file=sys.stderr)


class SingleInstance:
    """Non-blocking OS lock; stale lock files do not prevent a later launch."""
    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.path, 'a+b')
        try:
            self.handle.seek(0, 2)
            if self.handle.tell() == 0:
                self.handle.write(b'0');self.handle.flush()
            self.handle.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except Exception:
            self.handle.close();self.handle = None
            raise RuntimeError('BTCUSD is already running, or its instance lock is unavailable. Close the earlier app first.') from None
        return self

    def __exit__(self, *exc):
        if self.handle:
            self.handle.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle, fcntl.LOCK_UN)
            finally:
                self.handle.close();self.handle = None


class SetupAPI:
    """Exposed only to the small local settings popup, NOT dashboard pages."""
    def __init__(self, get_trader, stop=None, *, cancel_event=None):
        self._get_trader = get_trader
        self._stop = stop or (lambda: None)
        self._cancelled = threading.Event() if cancel_event is None else cancel_event
        self._committed = False
        self._active = True
        self._window = None
        self._lock = threading.RLock()

    def preview(self):
        with self._lock:
            if not self._active:
                return {'ok':False, 'error':'This setup popup is closed'}
            try:
                return {'ok':True, 'account':self._get_trader().preview()}
            except Exception as exc:
                return {'ok':False, 'error':str(exc)}

    def arm(self, payload):
        with self._lock:
            try:
                if not self._active or self._cancelled.is_set():
                    raise ValueError('Setup popup cancelled/stopped or no longer active')
                if not isinstance(payload, dict) or set(payload) != {'risk_pct','lot_cap','daily_loss_pct','max_trades','confirmation','news_reviewed'}:
                    raise ValueError('Incomplete or unexpected setup fields')
                from auto_trader import Limits
                # JS sends actual numeric values, not strings. Limits rejects
                # NaN, booleans and invalid integer trade counts.
                limits = Limits(payload['risk_pct'], payload['lot_cap'], payload['daily_loss_pct'], payload['max_trades'])
                result = self._get_trader().arm(limits, confirmation=payload['confirmation'], news_reviewed=payload['news_reviewed'], cancel_event=self._cancelled)
                if self._cancelled.is_set():
                    self._stop()
                    raise ValueError('Setup was closed; trading has been stopped')
                self._committed = True
                self._active = False  # single-use confirmation
                return {'ok':True, 'status':result}
            except Exception as exc:
                return {'ok':False, 'error':str(exc)}

    def cancel(self):
        self._deactivate()
        if self._window:
            self._window.destroy()

    def _revoke(self):
        self._cancelled.set()
        self._stop()

    def _deactivate(self):
        # Closing during an in-flight confirmation cancels it. Closing AFTER
        # committed success merely dismisses setup; the native STOP action or
        # main-window close stops the running session.
        if not self._committed:
            self._cancelled.set()
        with self._lock:
            self._active = False
            if not self._committed or self._cancelled.is_set():
                self._stop()


class SetupControl:
    """Tiny control lock only; never wait for broker/UI while holding it."""
    def __init__(self):
        self._lock = threading.Lock()
        self._current = None
        self._closed = False

    def new(self):
        with self._lock:
            if self._closed:
                raise RuntimeError('Application is closing')
            if self._current is not None:
                self._current.set()
            self._current = threading.Event()
            return self._current

    def revoke(self, *, closing=False):
        with self._lock:
            if closing:
                self._closed = True
            if self._current is not None:
                self._current.set()


def expose_setup(window, api):
    # Bound internals/window references are NOT passed as js_api. pywebview's
    # fallback getattr traversal receives None, not a privileged controller.
    def preview():
        return api.preview()
    def arm(payload):
        return api.arm(payload)
    def cancel():
        return api.cancel()
    window.expose(preview, arm, cancel)


def run(*, instance_owned=False):
    if os.name != 'nt':
        raise RuntimeError('Desktop/MT5 integration is supported on 64-bit Windows only. Offline tests are cross-platform.')
    runtime = ROOT / '.runtime'
    runtime.mkdir(exist_ok=True)
    from contextlib import nullcontext
    with (nullcontext() if instance_owned else SingleInstance(runtime/'desktop.lock')):
        os.chdir(ENGINE)
        import webview
        from webview.menu import Menu, MenuAction, MenuSeparator
        import server
        from desktop_host import DesktopHost, PublicationSource
        from auto_trader import AutoTrader, MT5Broker, Journal
        trader = None
        host = None
        popup = None
        main = None
        lifecycle = threading.RLock()
        setup_lifecycle = threading.Lock()
        control = SetupControl()
        closing = False
        errors = []
        def status():
            with lifecycle:
                return trader.status() if trader else dict(armed=False,mode='DEMO ONLY',reason='Not configured; use the Auto Trader menu')
        def get_trader():
            nonlocal trader
            with lifecycle:
                if closing:
                    raise RuntimeError('Application is closing')
                if trader is None:
                    snapshot, _ = server._capture_publication()
                    symbol = snapshot.get('symbol')
                    if not isinstance(symbol, str) or not symbol or not server._publication_gate(snapshot)['ready']:
                        raise RuntimeError('MT5/scanner not ready. Wait for a fresh completed scan, then configure again.')
                    broker = MT5Broker(symbol)
                    candidate = None
                    try:
                        journal = Journal(runtime/'trading'/'demo-execution.sqlite3')
                        candidate = AutoTrader(broker, PublicationSource(server), journal, ENGINE/'data')
                        candidate.start_worker()
                    except BaseException as primary:
                        try:
                            candidate.close() if candidate is not None else broker.close()
                        except BaseException as cleanup:
                            primary.add_note('Candidate cleanup failed: '+str(cleanup)[:200])
                        raise
                    trader = candidate  # publish only a successfully started owner
                return trader
        def configure():
            nonlocal popup
            with setup_lifecycle:
                permit = control.new()
                with lifecycle:
                    if closing:
                        return
                    current_trader, previous = trader, popup
                # Do not hold lifecycle while waiting on a popup's API lock.
                if current_trader:
                    current_trader.stop('Settings opened: disarmed until a fresh confirmation')
                if previous is not None:
                    previous.destroy()
                with lifecycle:
                    if closing:
                        return
                    def stop_setup():
                        with lifecycle:
                            current = trader
                        if current is not None:
                            current.stop_if_session(permit)
                    api = SetupAPI(get_trader, stop_setup, cancel_event=permit)
                    window = webview.create_window('BTCUSD — Demo auto-trader setup',
                        html=(APP/'trade_setup.html').read_text(encoding='utf-8'),
                        width=760, height=820, min_size=(390,480), on_top=False)
                    popup = window
                    api._window = window
                    expose_setup(window, api)
                    def ended():
                        nonlocal popup
                        api._deactivate()
                        with lifecycle:
                            if popup is window:
                                popup = None
                    window.events.closing += api._deactivate
                    window.events.closed += ended
        def stop():
            control.revoke()  # revoke queued/in-flight confirmations first
            with lifecycle:
                current = trader
            if current:
                current.stop()
        def show_status():
            import json
            main.create_confirmation_dialog('Auto Trader status', json.dumps(status(), indent=2)+'\n\nStatus only. OK/Cancel does not arm trading.')
        def calendar():
            path = ENGINE/'data'/'news_calendar.csv'
            try:
                with path.open('x', encoding='utf-8', newline='') as handle:
                    handle.write('time_utc,currency,impact,title\n')
            except FileExistsError:
                pass  # Never overwrite a reviewed calendar.
            os.startfile(str(path))
        def _bundle_dest(prefix):
            import time
            folder = Path.home()/'Desktop'
            if not folder.is_dir():
                folder = Path.home()
            return folder/f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        def backup_state():
            # Round 77: Round 76's verified state bundle was library-only;
            # this menu action is its user-reachable path (a CLI exists
            # too: python -m state_bundle). Restore is import-only into
            # empty state — see START_HERE's upgrade procedure.
            try:
                import state_bundle
                dest = _bundle_dest('BTCUSD-state-backup')
                manifest = state_bundle.export_bundle(
                    dest, data_dir=ENGINE/'data', runtime_dir=runtime)
                main.create_confirmation_dialog(
                    'State backup written',
                    f"{dest}\n\n{len(manifest['entries'])} state artifacts, "
                    "hash-verified.\nTreat this file as sensitive as the MT5 "
                    "account itself — it contains every database.")
            except Exception as exc:
                main.create_confirmation_dialog('State backup failed', str(exc)[:400])
        def save_support_bundle():
            try:
                import support_bundle
                dest = _bundle_dest('BTCUSD-support-bundle')
                summary = support_bundle.create_support_bundle(
                    dest, engine_dir=ENGINE, runtime_dir=runtime,
                    logs_dir=runtime/'logs')
                main.create_confirmation_dialog(
                    'Support bundle written',
                    f"{dest}\n\nVersions, integrity results and scrubbed "
                    f"logs ({', '.join(summary['logs_included'])}). "
                    "No databases or credentials are included.")
            except Exception as exc:
                main.create_confirmation_dialog('Support bundle failed', str(exc)[:400])
        def on_closing():
            nonlocal closing
            control.revoke(closing=True)
            with lifecycle:
                closing = True
                current_trader, current_popup = trader, popup
            if current_trader:
                current_trader.stop('Window closing: new entries disabled; existing positions remain in MT5')
            if current_popup:
                current_popup.destroy()
        primary = None
        try:
            host = DesktopHost(server, status)
            host.start()
            menus = [Menu('MT5 Demo Trader', [MenuAction('Configure / start DEMO…',configure),
                     MenuAction('STOP new entries',stop), MenuAction('Status',show_status),
                     MenuSeparator(), MenuAction('Review news calendar',calendar)]),
                     Menu('Backup && Support', [MenuAction('Back up state…',backup_state),
                     MenuAction('Save support bundle…',save_support_bundle)])]
            main = webview.create_window(WINDOW_TITLE, host.url,
                                         width=1440,height=950,min_size=(680,480))
            main.events.closing += on_closing
            # Round 76: pin the WebView policy explicitly instead of relying
            # on pywebview defaults surviving a future pin bump. Downloads
            # off (the app never downloads), remote debugging off, external
            # links to the system browser. ALLOW_FILE_URLS is deliberately
            # left at its default pending a native pass — the trade-setup
            # popup's local-asset behaviour can't be validated off Windows.
            try:
                webview.settings['ALLOW_DOWNLOADS'] = False
                webview.settings['REMOTE_DEBUGGING_PORT'] = None
                webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
            except Exception as exc:
                print(f'[Desktop] WebView settings pin skipped: {exc}')
            # Must stay on main thread; explicitly require WebView2, never fall
            # back to a browser or Internet Explorer renderer.
            webview.start(gui='edgechromium', menu=menus, private_mode=True,
                          storage_path=str(runtime/'webview'), debug=False)
        except BaseException as exc:
            primary = exc
            raise
        finally:
            try:on_closing()
            except Exception as exc:errors.append(f'Window cleanup: {exc}')
            if trader:
                try:trader.close()
                except Exception as exc:errors.append(f'Trader shutdown: {exc}')
            if host:
                try:host.close()
                except Exception as exc:errors.append(f'Server shutdown: {exc}')
            if errors:
                if primary is not None:
                    primary.add_note('Desktop cleanup: '+'; '.join(errors))
                else:
                    raise RuntimeError('; '.join(errors))


def main():
    if os.name != 'nt':
        message('BTCUSD', 'Desktop/MT5 requires 64-bit Windows; use offline tests here.')
        return 1
    try:
        with SingleInstance(ROOT/'.runtime'/'desktop.lock'):
            logs = ROOT/'.runtime'/'logs';logs.mkdir(parents=True,exist_ok=True)
            from logging.handlers import RotatingFileHandler
            handler = RotatingFileHandler(logs/'desktop.log', maxBytes=2_000_000, backupCount=3, encoding='utf-8')
            logger = logging.getLogger()
            logger.addHandler(handler);logger.setLevel(logging.INFO)
            previous = sys.stdout, sys.stderr
            # Round 76: rotate the previous session log instead of truncating
            # it — relaunching after a crash used to destroy the crashed
            # session's output, which is the evidence diagnosis needs.
            for src, dst in ((logs/'session.1.log', logs/'session.2.log'),
                             (logs/'session.log', logs/'session.1.log')):
                try:
                    if src.exists(): src.replace(dst)
                except OSError:
                    pass
            try:
                with (logs/'session.log').open('w', encoding='utf-8', buffering=1) as stream:
                    sys.stdout = sys.stderr = stream
                    try:
                        run(instance_owned=True)
                        return 0
                    except BaseException:
                        logging.exception('Desktop launch/runtime failure')
                        raise
                    finally:
                        sys.stdout, sys.stderr = previous
            finally:
                logger.removeHandler(handler);handler.close()
    except BaseException as exc:
        message('BTCUSD could not start or shut down cleanly',
                str(exc)[:240]+'\nSee .runtime\\logs\\desktop.log and session.log.\n'
                'Check Python, MT5 and Microsoft Edge WebView2 Runtime.\n'
                'No browser fallback is used. Check existing positions in MT5 before restarting.')
        return 1


if __name__ == '__main__':
    sys.exit(main())
