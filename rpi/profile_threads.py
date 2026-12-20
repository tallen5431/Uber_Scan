"""Where the scanner's processor time goes, on the rig, with nothing installed.

Asked for by a signal and nothing else: `kill -USR2 <scan_pi.py's pid>`
starts one 30-second look, written to /dev/shm/uberscan-profile.txt (RAM, not
the SD card) when it ends. Until then there is no thread and no cost.

Why this exists (the owner, 19 Dec 2026, a broader sweep for performance):
`ps` on the rig put scan_pi.py at 129% of the Pi's 400%, the panel's browser
at 54% and the server at 10%, and stopped there. Every Python thread is
"python3" to `top`, so which of the loop, the reader's engines, the map band
or picamera2's own threads spent it could not be read off the Pi, and the
rig has no profiler. A sweep chosen without that would be a guess.

Two measures, because one alone misleads:
- each thread's processor time over the look, from the kernel's own count
  (/proc/self/task/<tid>/stat, utime + stime), named by Python's thread name
  where it is a Python thread and by the kernel's (`comm`) where it is not;
- for the Python threads, where they were found: every SAMPLE_S, the
  innermost frame of each thread, counted. A thread blocked in a wait is
  found there as often as one working, so a line is only worth reading
  beside its thread's processor time; frames in the waits below are counted
  apart, as "waiting".

It reads and counts only: no frame is changed, nothing about an offer is
seen, and the file holds function names, file names and line numbers.
"""

import collections
import os
import sys
import threading
import time

LOOK_S = 30.0
SAMPLE_S = 0.01
OUT = '/dev/shm/uberscan-profile.txt'
TOP_LINES = 12
# Functions a thread sits in while waiting rather than working. Counted, and
# said, as waiting; never left out silently.
WAITS = frozenset(('wait', 'get', 'acquire', 'select', 'sleep', 'poll',
                   'recv', 'recv_into', 'read', 'readline', 'accept', '_wait_for_tstate_lock',
                   'join', 'capture_request', 'wait_for', 'epoll'))

_running = threading.Lock()


def _ticks():
    """{tid: (comm, utime + stime in clock ticks)} for this process's threads."""
    out = {}
    base = '/proc/self/task'
    try:
        tids = os.listdir(base)
    except OSError:
        return out
    for tid in tids:
        try:
            with open(os.path.join(base, tid, 'stat')) as fh:
                raw = fh.read()
        except OSError:
            continue
        # comm is in brackets and may hold spaces; the fields after it are fixed.
        try:
            comm = raw[raw.index('(') + 1:raw.rindex(')')]
            rest = raw[raw.rindex(')') + 2:].split()
            out[int(tid)] = (comm, int(rest[11]) + int(rest[12]))
        except (ValueError, IndexError):
            continue
    return out


def _where(frame):
    code = frame.f_code
    return '%s %s:%d' % (code.co_name, os.path.basename(code.co_filename), frame.f_lineno)


def look(seconds=LOOK_S, every=SAMPLE_S, out=OUT, clock=time.monotonic, nap=time.sleep):
    """One look; returns the report's text and writes it to `out` (None: not written)."""
    hz = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100
    before, t0 = _ticks(), clock()
    found = collections.defaultdict(collections.Counter)
    waiting = collections.Counter()
    samples = 0
    me = threading.get_ident()
    while clock() - t0 < seconds:
        names = {t.ident: t.name for t in threading.enumerate()}
        for ident, frame in sys._current_frames().items():
            if ident == me:
                continue
            name = names.get(ident, 'thread %s' % ident)
            if frame.f_code.co_name in WAITS:
                waiting[name] += 1
            else:
                found[name][_where(frame)] += 1
        samples += 1
        nap(every)
    took = max(clock() - t0, 1e-6)
    after = _ticks()
    native = {t.native_id: t.name for t in threading.enumerate()
              if getattr(t, 'native_id', None) is not None}

    rows = []
    for tid, (comm, ticks) in after.items():
        spent = ticks - before.get(tid, (comm, 0))[1]
        rows.append((spent / float(hz) / took * 100, native.get(tid) or comm, tid))
    rows.sort(reverse=True)

    lines = ['uberscan profile: %.0f s, %d samples, pid %d' % (took, samples, os.getpid()),
             'total %.0f%% of one core across %d threads' % (sum(r[0] for r in rows), len(rows)),
             '', 'processor time by thread (kernel count):']
    for pct, name, tid in rows:
        if pct >= 0.5:
            lines.append('  %6.1f%%  %s (tid %d)' % (pct, name, tid))
    lines += ['', 'where each Python thread was found (share of its samples):']
    for name in sorted(set(found) | set(waiting),
                       key=lambda n: -(sum(found[n].values()) + waiting[n])):
        total = sum(found[name].values()) + waiting[name]
        if not total:
            continue
        lines.append('  %s: %d samples, %.0f%% waiting' % (name, total, 100.0 * waiting[name] / total))
        for where, n in found[name].most_common(TOP_LINES):
            lines.append('    %5.1f%%  %s' % (100.0 * n / total, where))
    text = '\n'.join(lines) + '\n'
    if out:
        try:
            tmp = out + '.tmp'
            with open(tmp, 'w') as fh:
                fh.write(text)
            os.replace(tmp, out)
        except OSError:
            pass
    return text


def start(seconds=None, out=None, log=None):
    """A look on a thread of its own; False when one is already running.

    LOOK_S and OUT are read here, not when this was defined, so a suite can
    make the look short and its file its own.
    """
    if not _running.acquire(False):
        return False
    seconds = LOOK_S if seconds is None else seconds
    out = OUT if out is None else out

    def run():
        # Said from this thread, not from start(): start() runs inside the
        # signal handler, and the scanner's log() is a write to the stdout
        # pipe server.js reads. A handler that lands while the main thread is
        # blocked in that same write raised "reentrant call inside
        # BufferedWriter" in the loop, an unclean crash (the code review of 20
        # Dec 2026). A handler that only starts a thread does no I/O.
        if log:
            log('profile: looking for %.0f s' % seconds)
        try:
            look(seconds, out=out)
            if log:
                log('profile: written to %s' % out)
        except Exception as e:                      # a look must never take the scanner down
            if log:
                log('profile: failed (%s: %s)' % (type(e).__name__, e))
        finally:
            _running.release()

    threading.Thread(target=run, name='profile', daemon=True).start()
    return True


def on_signal(log=None):
    """SIGUSR2 starts a look. Nothing else is done at start."""
    import signal
    if not hasattr(signal, 'SIGUSR2'):
        return False

    def handler(signum, frame):
        start(log=log)

    try:
        signal.signal(signal.SIGUSR2, handler)
        return True
    except (ValueError, OSError):
        return False
