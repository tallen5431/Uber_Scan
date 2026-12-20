"""rpi/profile_threads.py: the scanner's on-request look at where its time goes.

Run: python3 rpi/test_profile_threads.py
"""
import os
import signal
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile_threads as P  # noqa: E402

passed = failed = 0


def ok_(what, cond):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL  ' + what)


stop = threading.Event()


def busy():
    x = 0
    while not stop.is_set():
        x += sum(range(2000))


def idle():
    while not stop.is_set():
        stop.wait(0.05)


threading.Thread(target=busy, name='busy-one', daemon=True).start()
threading.Thread(target=idle, name='idle-one', daemon=True).start()

text = P.look(1.0, out=None)
rows = [l for l in text.splitlines() if l.startswith('   ') and '%' in l and '(tid' in l]
ok_('a thread that works is counted by the kernel and named as Python names it (%r)' % rows,
    any('busy-one' in l and float(l.split('%')[0]) > 30 for l in rows))
ok_('...and its line is where it was found', 'busy test_profile_threads.py:' in text)
ok_('a thread that only waits is said to be waiting, not left out (%r)' % text,
    'idle-one:' in text and '100% waiting' in text.split('idle-one:')[1].splitlines()[0])
ok_('...and no line of it is counted as work',
    'idle test_profile_threads.py' not in text)

# One look at a time, and the next once it ends.
P.LOOK_S = 0.3
tmp = tempfile.mkdtemp(prefix='prof-')
P.OUT = os.path.join(tmp, 'profile.txt')
said = []
ok_('a look starts', P.start(log=said.append))
ok_('...and a second while it runs is refused', not P.start())
deadline = time.time() + 5
while not os.path.exists(P.OUT) and time.time() < deadline:
    time.sleep(0.05)
time.sleep(0.1)
ok_('...and it writes its file when it ends', os.path.exists(P.OUT))
ok_('...and says so in the log (%r)' % said, any('written to' in s for s in said))

# Asked by the signal and nothing else: nothing runs until it comes.
os.remove(P.OUT)
ok_('SIGUSR2 is taken', P.on_signal(log=said.append))
time.sleep(0.4)
ok_('...and nothing is looked at before it comes', not os.path.exists(P.OUT))
os.kill(os.getpid(), signal.SIGUSR2)
deadline = time.time() + 5
while not os.path.exists(P.OUT) and time.time() < deadline:
    time.sleep(0.05)
ok_('...and one signal is one look, written', os.path.exists(P.OUT))

# The scanner takes the signal at start, before anything else can block.
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scan_pi.py')).read()
main = src[src.index('def main():'):]
ok_('scan_pi.py takes SIGUSR2 for a look as main() starts',
    'profile_threads' in main[:600] and 'on_signal' in main[:600])

stop.set()
# --- a request that arrives early, and a handler that writes nothing --------
# SIGUSR2's default action ends the process, and scan_pi.py caught it only
# once main() ran, seconds of imports in: a USR2 then stopped the scanner. And
# start() said "looking for" from inside the handler, a write to the pipe the
# main thread may be blocked writing (the code review of 20 Dec 2026).
import subprocess
_here = os.path.dirname(os.path.abspath(__file__))
_early = subprocess.run(
    [sys.executable, '-c',
     'import os, signal, sys; sys.path.insert(0, %r); import scan_pi as SP; '
     'os.kill(os.getpid(), signal.SIGUSR2); print(SP._EARLY_PROFILE)' % _here],
    capture_output=True, text=True, timeout=120)
ok_('a USR2 once scan_pi.py has begun does not end it, and is kept for main() '
    '(%r %r)' % (_early.returncode, _early.stdout.strip()),
    _early.returncode == 0 and _early.stdout.strip() == '[%d]' % int(signal.SIGUSR2))
_ap = subprocess.run(
    [sys.executable, '-c',
     'import os, signal, sys; sys.path.insert(0, %r); import autopilot; '
     'os.kill(os.getpid(), signal.SIGUSR2); print("alive")' % _here],
    capture_output=True, text=True, timeout=120)
ok_('...nor the autopilot before it hands over (%r)' % _ap.returncode,
    _ap.returncode == 0 and 'alive' in _ap.stdout)
_said_in_call = []
_t0 = threading.active_count()
PT_start_ok = P.start(seconds=0.2, out=os.path.join(tempfile.mkdtemp(), 'p.txt'),
                       log=lambda m: _said_in_call.append((threading.current_thread().name, m)))
time.sleep(1.0)
ok_('start() itself writes nothing; the look says it from its own thread (%r)'
    % _said_in_call, PT_start_ok and _said_in_call
    and all(name == 'profile' for name, m in _said_in_call))

print('\n%d passed, %d FAILED' % (passed, failed) if failed
      else '\nAll %d profile checks passed' % passed)
sys.exit(1 if failed else 0)
