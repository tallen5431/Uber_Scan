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
print('\n%d passed, %d FAILED' % (passed, failed) if failed
      else '\nAll %d profile checks passed' % passed)
sys.exit(1 if failed else 0)
