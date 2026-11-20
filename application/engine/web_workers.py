"""Cooperative ownership of standalone web workers; no import-time threads."""
import threading
import time
from runtime_utils import finite_number


def error_text(exc):
    try:
        message = str(exc)[:240]
    except BaseException:
        message = '<unavailable error message>'
    return f'{type(exc).__name__}: {message}'


class WebWorkers:
    def __init__(self, jobs, *, stop_event=None, on_failure=None, on_stop=None):
        if (not isinstance(jobs, dict) or not jobs
                or any(not isinstance(k,str) or not k.strip() or not callable(v) for k,v in jobs.items())):
            raise ValueError('Web worker jobs require nonblank names and callable targets')
        if any(callback is not None and not callable(callback) for callback in (on_failure,on_stop)):
            raise ValueError('Web worker callbacks must be callable')
        if stop_event is not None and not isinstance(stop_event,threading.Event):
            raise ValueError('Web worker stop control must be a threading.Event')
        self.jobs = dict(jobs)
        self.stop_event = threading.Event() if stop_event is None else stop_event
        self.on_failure, self.on_stop = on_failure,on_stop
        self.lock = threading.RLock()
        self.threads = []
        self.failures = []
        self.stop_errors = []
        self._started = False
        self._stopping = False
        self._auxiliary_busy = threading.Event()

    @property
    def auxiliary_busy(self):
        """Reservation spans target cleanup, diagnostics and startup acknowledgement."""
        return self._auxiliary_busy.is_set()

    def _run_auxiliary(self, target):
        try:
            self._run('backtest', target, auxiliary=True)
        finally:
            # Startup owns this lock until Thread.start/failure reporting has
            # completed. A very fast target cannot release its reservation
            # before the starter acknowledges the owned generation.
            with self.lock:
                self._auxiliary_busy.clear()

    def _failure(self, name, exc):
        message = error_text(exc)
        with self.lock:
            self.failures.append((name,message))
        if self.on_failure is not None:
            try:
                self.on_failure(name,message)
            except BaseException as callback_error:
                self.stop_event.set()  # Unknown diagnostic state cannot remain current.
                with self.lock:
                    self.failures.append(('failure_callback',error_text(callback_error)))

    def _run(self, name, target, *, auxiliary=False):
        try:
            if auxiliary:
                target()
            else:
                target(self.stop_event)
                if not self.stop_event.is_set():
                    raise RuntimeError(f'{name} worker exited unexpectedly')
        except BaseException as exc:
            self._failure(name,exc)

    def start(self):
        with self.lock:
            if self._stopping:
                raise RuntimeError('Web worker shutdown is in progress')
            alive = any(t.is_alive() for t in self.threads)
            if self.stop_event.is_set() and alive:
                raise RuntimeError('Previous web workers are still stopping')
            if self._started and not self.stop_event.is_set():
                return False  # Never revive a failed generation without explicit stop.
            if alive:
                raise RuntimeError('Existing auxiliary workers must finish before startup')
            self.threads = []
            self._auxiliary_busy.clear()  # Restart only after prior owners drained.
            self.failures = []; self.stop_errors = []
            self.stop_event.clear()
            self._started = True
            try:
                for name,target in self.jobs.items():
                    t = threading.Thread(target=lambda n=name,f=target:self._run(n,f),
                                         daemon=True,name=f'btc-web-{name}')
                    self.threads.append(t)  # Own it before Thread.start can fail/interruption.
                    t.start()
            except BaseException as exc:
                self.stop_event.set()
                self._failure('startup',exc)
                raise
        return True

    def start_auxiliary(self, target):
        if not callable(target):
            raise ValueError('Auxiliary worker target must be callable')
        with self.lock:
            if self._stopping or self.stop_event.is_set():
                raise RuntimeError('Web server is stopping or stopped')
            if self.auxiliary_busy:
                raise RuntimeError('Previous auxiliary worker is still running or draining')
            self.threads = [t for t in self.threads if t.is_alive()]
            self._auxiliary_busy.set()
            t = None
            try:
                t = threading.Thread(target=lambda:self._run_auxiliary(target),
                                     daemon=True,name='btc-web-backtest')
                self.threads.append(t)  # Own before start can fail after spawning.
                t.start()
            except BaseException as primary:
                try:
                    self._failure('backtest_startup',primary)
                except BaseException as diagnostic:
                    try:primary.add_note('Auxiliary startup diagnostics failed: '+type(diagnostic).__name__)
                    except BaseException:pass
                alive = t is not None
                if t is not None:
                    try:alive = t.is_alive()
                    except BaseException as diagnostic:
                        # Unknown worker state is not proof of completed cleanup.
                        try:primary.add_note('Auxiliary startup worker-state check failed: '+type(diagnostic).__name__)
                        except BaseException:pass
                if not alive:
                    self._auxiliary_busy.clear()
                raise
            return t

    @staticmethod
    def _clock():
        value=time.monotonic()
        if not finite_number(value) or value < 0:
            raise ValueError('Web shutdown clock is invalid')
        return float(value)

    def stop(self, timeout=5.0):
        if not finite_number(timeout) or not 0 <= timeout <= 60:
            raise ValueError('Web shutdown timeout must be a real number from 0 to 60 seconds')
        with self.lock:
            self.stop_event.set()
            if self._stopping:
                return False
            self._stopping=True
            threads=list(self.threads)
        errors=[]
        try:
            if self.on_stop is not None:
                try:self.on_stop()
                except Exception as exc:errors.append(('stop_callback',error_text(exc)))
            try:
                observed=self._clock();deadline=observed+float(timeout)
                if not finite_number(deadline):raise ValueError('Web shutdown deadline is invalid')
            except Exception as exc:
                errors.append(('clock',error_text(exc)));deadline=None
            # Do not hold the owner lock while joining: exiting workers need it
            # to publish failures. This is one shared budget, not one per thread.
            for t in threads:
                try:
                    if not t.is_alive():continue
                    if t is threading.current_thread():
                        raise RuntimeError('Cannot join the current web worker')
                    if deadline is None:continue
                    current=self._clock()
                    if current < observed:raise ValueError('Web shutdown clock regressed')
                    observed=current
                    t.join(max(0.0,deadline-current))
                except Exception as exc:errors.append((getattr(t,'name','worker'),error_text(exc)))
            for t in threads:
                try:
                    if t.is_alive():errors.append((getattr(t,'name','worker'),'Worker still alive after shutdown budget'))
                except Exception as exc:errors.append(('worker_state',error_text(exc)))
        finally:
            with self.lock:
                self.stop_errors=errors
                self._stopping=False
        with self.lock:
            return not errors and not self.failures
