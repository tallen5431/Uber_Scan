"""The two installers in this lane, run from a checkout whose path has a space.

    python3 tools/test_installers.py

tools/install-sync.sh and lite/install.sh wrote the checkout's path bare into
the lines that start things: the sync unit's ExecStart= and ReadWritePaths=,
and lite's kiosk command, which goes into the labwc autostart (a shell line),
the desktop entry's Exec= (the XDG spec's quoting) and cage's unit's ExecStart=
(systemd's). Each reader splits at spaces, so a checkout under "Uber Scan" ran
python and bash on ".../Uber" and nothing said so: the sync timer failed every
run and the card never opened. rpi/test_service.py runs install-sync.sh for
its token; this runs both for the path. Each script is run as shipped, from a
stand-in checkout, with id, sudo, systemctl and the rest shadowed and /etc
pointed into a temp dir, test_service.py's own way, so nothing here touches
the machine. Asked of systemd itself where systemd-analyze is here.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

ok = bad = 0


def eq(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


def stubs(directory, extra=()):
    os.makedirs(directory)
    for name, body in (('id', '#!/bin/sh\necho 0\n'),
                       ('sudo', '#!/bin/sh\nwhile [ "$1" = "-u" ]; do shift 2; done\nexec "$@"\n'),
                       ('systemctl', '#!/bin/sh\nexit 0\n'),
                       ('curl', '#!/bin/sh\nexit 0\n'),
                       ('chown', '#!/bin/sh\nexit 0\n'),
                       ('usermod', '#!/bin/sh\nexit 0\n'),
                       ('logname', '#!/bin/sh\necho driver\n')) + tuple(extra):
        path = os.path.join(directory, name)
        with open(path, 'w') as fh:
            fh.write(body)
        os.chmod(path, 0o755)


def value(unit, key):
    """The value of the first `key=` line of a unit or desktop entry, or None."""
    for line in unit.splitlines():
        if line.startswith(key + '='):
            return line[len(key) + 1:]
    return None


def verify(path):
    """What systemd-analyze verify says of a unit, or None with none here."""
    if not shutil.which('systemd-analyze'):
        return None
    got = subprocess.run(['systemd-analyze', 'verify', path], capture_output=True, text=True,
                         timeout=60)
    return got.stdout + got.stderr


work = tempfile.mkdtemp()
try:
    # --- tools/install-sync.sh ---------------------------------------------------
    project = os.path.join(work, 'Uber Scan')
    os.makedirs(os.path.join(project, 'tools'))
    os.makedirs(os.path.join(project, 'rpi'))
    with open(os.path.join(project, 'rpi', 'sync.py'), 'w') as fh:
        fh.write('# stand-in\n')
    units = os.path.join(work, 'units')
    os.makedirs(units)
    with open(os.path.join(ROOT, 'tools', 'install-sync.sh')) as fh:
        src = fh.read()
    src = (src.replace('/etc/systemd/system/uberscan-sync.service',
                       os.path.join(units, 'uberscan-sync.service'))
           .replace('/etc/systemd/system/uberscan-sync.timer',
                    os.path.join(units, 'uberscan-sync.timer'))
           .replace("sys.exit(0 if isinstance(sync.far_end('$SYNC_TO'), dict) else 1)",
                    'sys.exit(0)'))
    script = os.path.join(project, 'tools', 'install-sync.sh')
    with open(script, 'w') as fh:
        fh.write(src)
    stubs(os.path.join(work, 'bin'))
    env = dict(os.environ, PATH=os.path.join(work, 'bin') + os.pathsep + os.environ.get('PATH', ''))
    got = subprocess.run(['bash', script, 'https://nuc.example.net', 'invented-token'], env=env,
                         capture_output=True, text=True, timeout=120)
    unit_path = os.path.join(units, 'uberscan-sync.service')
    ok_('[sync] the installer runs from a checkout with a space in its path (%r)'
        % got.stderr[-120:], os.path.exists(unit_path))
    unit = open(unit_path).read() if os.path.exists(unit_path) else ''
    exec_start = shlex.split(value(unit, 'ExecStart') or '')
    eq('[sync] ExecStart= hands python the whole path to sync.py, as one word',
       exec_start[1:], [os.path.join(project, 'rpi', 'sync.py'), '--quiet'])
    eq('[sync] ...and ReadWritePaths= is the whole rpi directory',
       shlex.split(value(unit, 'ReadWritePaths') or ''), [os.path.join(project, 'rpi')])
    said = verify(unit_path) if unit else None
    if said is None:
        print('  (no systemd-analyze here, so systemd was not asked directly)')
    else:
        # systemd's words for the bare path: "ReadWritePaths= path is not
        # absolute, ignoring: Scan/rpi".
        eq('[sync] ...and systemd-analyze verify finds nothing split off the path',
           [ln for ln in said.splitlines() if 'Scan' in ln or 'not absolute' in ln], [])

    # --- lite/install.sh -----------------------------------------------------------
    lite = os.path.join(work, 'Lite Rig')
    os.makedirs(os.path.join(lite, 'lite'))
    os.makedirs(os.path.join(lite, 'rpi'))
    with open(os.path.join(lite, 'rpi', 'install-service.sh'), 'w') as fh:
        fh.write('# stand-in: the service is not what is asked here\n')
    with open(os.path.join(lite, 'lite', 'kiosk.sh'), 'w') as fh:
        fh.write('# stand-in\n')
    home = os.path.join(work, 'home', 'driver')
    os.makedirs(home)
    kunits = os.path.join(work, 'kunits')
    os.makedirs(kunits)
    with open(os.path.join(ROOT, 'lite', 'install.sh')) as fh:
        lsrc = (fh.read().replace('/etc/systemd/system/uberscan-kiosk.service',
                                  os.path.join(kunits, 'uberscan-kiosk.service'))
                .replace('/etc/systemd/system/uberscan-screen.service',
                         os.path.join(kunits, 'uberscan-screen.service')))
    lscript = os.path.join(lite, 'lite', 'install.sh')
    with open(lscript, 'w') as fh:
        fh.write(lsrc)
    stubs(os.path.join(work, 'lbin'),
          (('getent', '#!/bin/sh\necho "driver:x:1000:1000::%s:/bin/bash"\n' % home),))
    lenv = dict(os.environ, APT='0', SUDO_USER='driver',
                PATH=os.path.join(work, 'lbin') + os.pathsep + os.environ.get('PATH', ''))
    kiosk = os.path.join(lite, 'lite', 'kiosk.sh')
    cmdline = os.path.join(work, 'cmdline.txt')
    with open(cmdline, 'w') as fh:
        fh.write('console=serial0,115200 console=tty1 root=PARTUUID=00000000-02 rootwait\n')
    lenv['CMDLINE'] = cmdline

    def install(mode, **extra):
        got = subprocess.run(['bash', lscript], env=dict(lenv, KIOSK=mode, **extra),
                             capture_output=True, text=True, timeout=120)
        eq('[lite] KIOSK=%s installs from a checkout with a space in its path (%r)'
           % (mode, got.stderr[-120:]), got.returncode, 0)
        return got

    # The desktop run first: the cage run after it takes the desktop entry away,
    # as a desktop run takes cage's unit away.
    install('desktop')
    autostart = os.path.join(home, '.config', 'labwc', 'autostart')
    line = open(autostart).read() if os.path.exists(autostart) else ''
    eq('[lite] the labwc autostart runs bash on the whole kiosk path, read as its shell reads it',
       shlex.split(line, comments=True), ['bash', kiosk, '&'])
    entry_path = os.path.join(home, '.config', 'autostart', 'uberscan-lite.desktop')
    entry = open(entry_path).read() if os.path.exists(entry_path) else ''
    eq('[lite] ...the desktop entry\'s Exec= the same, by the XDG spec\'s double quotes',
       shlex.split(value(entry, 'Exec') or ''), ['bash', kiosk])
    install('cage')
    kunit_path = os.path.join(kunits, 'uberscan-kiosk.service')
    kunit = open(kunit_path).read() if os.path.exists(kunit_path) else ''
    eq('[lite] ...and cage\'s unit\'s ExecStart= the same',
       shlex.split(value(kunit, 'ExecStart') or ''), ['/usr/bin/cage', '-s', '--', 'bash', kiosk])
    said = verify(kunit_path) if kunit else None
    if said is not None:
        eq('[lite] ...and systemd-analyze verify finds nothing split off the path',
           [ln for ln in said.splitlines() if 'Rig' in ln], [])

    # KIOSK=lcd, after both browser kiosks: neither is left to take the panel,
    # the painter's unit runs rpi/lite_screen.py on the whole path and blacks
    # the panel after any stop, the kernel line is added to once however many
    # times it is run, and the panel's config.txt lines are printed only for
    # a PANEL named.
    install('desktop')
    got = install('lcd')
    eq('[lite lcd] cage\'s unit is gone', os.path.exists(kunit_path), False)
    eq('[lite lcd] ...and the desktop entry', os.path.exists(entry_path), False)
    eq('[lite lcd] ...and the labwc autostart line',
       [ln for ln in open(autostart).read().splitlines() if 'kiosk.sh' in ln], [])
    sunit_path = os.path.join(kunits, 'uberscan-screen.service')
    sunit = open(sunit_path).read() if os.path.exists(sunit_path) else ''
    eq('[lite lcd] the painter\'s ExecStart= hands python the whole path',
       shlex.split(value(sunit, 'ExecStart') or ''),
       ['/usr/bin/python3', os.path.join(lite, 'rpi', 'lite_screen.py')])
    eq('[lite lcd] ...ExecStopPost= blacks the panel, whatever the stop',
       shlex.split((value(sunit, 'ExecStopPost') or '').lstrip('-')),
       ['/usr/bin/python3', os.path.join(lite, 'rpi', 'lite_screen.py'), '--blank'])
    eq('[lite lcd] ...after the server, restarted on failure, in the video group',
       [value(sunit, 'After'), value(sunit, 'Restart'), value(sunit, 'SupplementaryGroups')],
       ['uberscan.service', 'on-failure', 'video'])
    said = verify(sunit_path) if sunit else None
    if said is not None:
        eq('[lite lcd] ...and systemd-analyze verify finds nothing split off the path',
           [ln for ln in said.splitlines() if 'Rig' in ln], [])
    install('lcd')
    eq('[lite lcd] the kernel line gets consoleblank=0 and no cursor, once',
       open(cmdline).read(), 'console=serial0,115200 console=tty1 root=PARTUUID=00000000-02 '
       'rootwait consoleblank=0 vt.global_cursor_default=0\n')
    eq('[lite lcd] no PANEL: the choices, and no overlay line guessed',
       ('PANEL=st7796' in got.stdout, 'dtoverlay=' in got.stdout), (True, False))
    # --now, read off the script (the stand-in systemctl keeps no record):
    # the login stopped at once, not drawing over the card until a reboot.
    _lcd = open(lscript).read().split('elif [ "$KIOSK" = "lcd" ]; then', 1)[-1].split('\nfi\n', 1)[0]
    ok_('[lite lcd] the tty1 login is disabled --now, not left running till a reboot',
        'systemctl disable --now getty@tty1.service' in _lcd)
    got = install('lcd', PANEL='st7796')
    ok_('[lite lcd] PANEL=st7796: the mipi-dbi-spi lines at 480x320',
        'dtoverlay=mipi-dbi-spi,spi0-0' in got.stdout
        and 'dtparam=compatible=st7796s\\0panel-mipi-dbi-spi' in got.stdout
        and 'width=480,height=320' in got.stdout)
    got = install('lcd', PANEL='ili9341')
    ok_('[lite lcd] PANEL=ili9341: the kernel\'s own fbtft line, no init file to make',
        'dtoverlay=fbtft,spi0-0,ili9341' in got.stdout)
    bad_panel = subprocess.run(['bash', lscript], env=dict(lenv, KIOSK='lcd', PANEL='st7735'),
                               capture_output=True, text=True, timeout=60)
    eq('[lite lcd] a PANEL it has no lines for is refused, not guessed at',
       (bad_panel.returncode, 'PANEL is' in bad_panel.stderr), (1, True))
    install('cage')
    eq('[lite lcd] a later KIOSK=cage takes the painter\'s unit away',
       os.path.exists(sunit_path), False)

    # --- rpi/install-kiosk.sh: the full panel full screen at boot ----------------
    # The owner's snap of 5 Dec 2026: the panel in an ordinary window, the tab
    # strip and address bar taking 165 of 600 rows from the phone's picture.
    panel = os.path.join(work, 'Panel Rig')
    os.makedirs(os.path.join(panel, 'rpi'))
    os.makedirs(os.path.join(panel, 'lite'))
    shutil.copy(os.path.join(ROOT, 'rpi', 'install-kiosk.sh'), os.path.join(panel, 'rpi', 'install-kiosk.sh'))
    with open(os.path.join(panel, 'lite', 'kiosk.sh'), 'w') as fh:
        fh.write('# stand-in\n')
    phome = os.path.join(work, 'home', 'panel')
    os.makedirs(os.path.join(phome, '.config', 'labwc'))
    with open(os.path.join(phome, '.config', 'labwc', 'autostart'), 'w') as fh:
        fh.write('some-other-thing &\n')
    stubs(os.path.join(work, 'pbin'),
          (('getent', '#!/bin/sh\necho "panel:x:1000:1000::%s:/bin/bash"\n' % phome),
           ('raspi-config', '#!/bin/sh\necho "$@" >> "%s"\n' % os.path.join(work, 'raspi.log'))))
    penv = dict(os.environ, SUDO_USER='panel',
                PATH=os.path.join(work, 'pbin') + os.pathsep + os.environ.get('PATH', ''))
    pscript = os.path.join(panel, 'rpi', 'install-kiosk.sh')
    pkiosk = os.path.join(panel, 'lite', 'kiosk.sh')

    def kiosk_run(*args, **extra):
        return subprocess.run(['bash', pscript] + list(args), env=dict(penv, **extra),
                              capture_output=True, text=True, timeout=60)
    got = kiosk_run()
    eq('[panel kiosk] installs from a checkout with a space in its path (%r)' % got.stderr[-120:],
       got.returncode, 0)
    plabwc = os.path.join(phome, '.config', 'labwc', 'autostart')
    pentry = os.path.join(phome, '.config', 'autostart', 'uberscan-panel.desktop')
    plines = open(plabwc).read().splitlines()
    eq('[panel kiosk] the labwc autostart keeps its other lines and runs the launcher at live.html, '
       'the whole path one word',
       [shlex.split(ln, comments=True) for ln in plines],
       [['some-other-thing', '&'], ['env', 'URL=http://localhost:8080/live.html', 'bash', pkiosk, '&']])
    eq('[panel kiosk] ...the desktop entry\'s Exec= the same',
       shlex.split(value(open(pentry).read(), 'Exec') or ''),
       ['env', 'URL=http://localhost:8080/live.html', 'bash', pkiosk])
    raspi = open(os.path.join(work, 'raspi.log')).read().splitlines()
    # The owner's rig, 10 Dec 2026: the usual browser already on live.html
    # when the kiosk opened another, and every read slower. Said at install.
    ok_('[panel kiosk] ...and says the usual browser should not also show the panel (%r)'
        % got.stdout[-200:],
        'should not also show live.html' in got.stdout and '/api/status' in got.stdout)
    eq('[panel kiosk] ...desktop autologin on and blanking off', raspi,
       ['nonint do_boot_behaviour B4', 'nonint do_blanking 1'])
    kiosk_run(PORT='8081')
    eq('[panel kiosk] run again (another port): its own line replaced, not doubled',
       [shlex.split(ln, comments=True)[1] for ln in open(plabwc).read().splitlines()
        if 'uberscan-panel' in ln], ['URL=http://localhost:8081/live.html'])
    got = kiosk_run('off')
    eq('[panel kiosk] off: its line and its entry gone, the other line kept',
       (got.returncode, open(plabwc).read().splitlines(), os.path.exists(pentry)),
       (0, ['some-other-thing &'], False))
    eq('[panel kiosk] a port that is not a number is refused', kiosk_run(PORT='80; reboot').returncode != 0, True)
    kio = open(os.path.join(ROOT, 'lite', 'kiosk.sh')).read()
    ok_('[panel kiosk] the launcher opens a browser of its own (its own profile), so an open '
        'Chromium does not swallow --kiosk', '--user-data-dir="$PROFILE"' in kio and 'uberscan-kiosk-profile' in kio)

    # --- tools/food-refresh.sh (the review of 20 Dec 2026) -------------------------
    # The monthly restaurant index rebuild: its unit runs as the checkout's
    # owner with the path quoted, '--out PATH' is taken as the usage says,
    # nothing is restarted by default (the servers read the new file
    # themselves), and a short download or a thin build keeps the old index.
    fr = os.path.join(work, 'Food Box')
    os.makedirs(os.path.join(fr, 'tools'))
    fhome = os.path.join(work, 'fhome')
    os.makedirs(fhome)
    fetc = os.path.join(work, 'fetc')
    os.makedirs(os.path.join(fetc, 'systemd'))
    with open(os.path.join(ROOT, 'tools', 'food-refresh.sh')) as fh:
        fsrc = (fh.read().replace('/etc/uberscan', os.path.join(fetc, 'uberscan'))
                .replace('/etc/systemd/system', os.path.join(fetc, 'systemd'))
                .replace('home_of() { getent passwd "$1" | cut -d: -f6; }', 'home_of() { echo "$FAKE_HOME"; }')
                .replace('MIN_BYTES=50000000', 'MIN_BYTES=1000'))
    fscript = os.path.join(fr, 'tools', 'food-refresh.sh')
    with open(fscript, 'w') as fh:
        fh.write(fsrc)
    # The build: N places, N from the environment.
    with open(os.path.join(fr, 'tools', 'food_index.py'), 'w') as fh:
        fh.write('import json, os, sys\n'
                 'n = int(os.environ.get("FAKE_PLACES", "100"))\n'
                 'json.dump({"format": "uberscan-food/1", "places": [[0, 0, "x"]] * n}, open(sys.argv[2], "w"))\n'
                 'print("kept %d places; done" % n, file=sys.stderr)\n')
    restarts = os.path.join(work, 'restarts.log')
    stubs(os.path.join(work, 'fbin'), (
        ('curl', '#!/bin/sh\nwhile [ "$1" != "-o" ]; do shift; done\n'
                 'head -c "${FAKE_BYTES:-5000}" /dev/zero > "$2"\n'),
        ('osmium', '#!/bin/sh\nexit 0\n'),
        ('systemctl', '#!/bin/sh\necho "$@" >> %s\n' % restarts)))
    fenv = dict(os.environ, FAKE_HOME=fhome,
                PATH=os.path.join(work, 'fbin') + os.pathsep + os.environ.get('PATH', ''))
    out_path = os.path.join(fhome, 'food.json')
    got = subprocess.run(['bash', fscript, 'install', '--bbox=-85,33.5,-83.9,34.4', '--out', out_path],
                         env=fenv, capture_output=True, text=True, timeout=60)
    eq('[food] install takes --out PATH, as its usage says (%r)' % got.stderr[-120:], got.returncode, 0)
    funit = open(os.path.join(fetc, 'systemd', 'uberscan-food.service')).read()
    eq('[food] ...ExecStart= hands bash the whole path, as one word',
       shlex.split(value(funit, 'ExecStart') or ''), ['/bin/bash', fscript, 'run'])
    eq('[food] ...the run is the checkout\'s owner\'s (User=), not a bare root unit\'s',
       value(funit, 'User'), subprocess.run(['stat', '-c', '%U', fr], capture_output=True, text=True).stdout.strip())
    fenvf = open(os.path.join(fetc, 'uberscan', 'food-refresh.env')).read()
    ok_('[food] ...nothing restarted unless asked, and the path as given',
        'FOOD_RESTART=none' in fenvf and 'FOOD_OUT=' + out_path in fenvf)

    def food_run(**more):
        e = dict(fenv)
        e.update({'FOOD_BBOX': '-85,33.5,-83.9,34.4', 'FOOD_OUT': out_path, 'FOOD_RESTART': 'none'})
        e.update(more)
        return subprocess.run(['bash', fscript, 'run'], env=e, capture_output=True, text=True, timeout=60)
    st = os.path.join(fhome, '.food-refresh.status')
    got = food_run(FAKE_PLACES='100')
    eq('[food] a run builds the index (%r)' % got.stdout[-160:],
       (got.returncode, len(json.load(open(out_path))['places']), 'rebuilt: 100 places' in open(st).read()),
       (0, 100, True))
    got = food_run(FAKE_BYTES='10')
    eq('[food] a short download keeps the old index and says so',
       (got.returncode, len(json.load(open(out_path))['places']), 'too short' in open(st).read()), (1, 100, True))
    got = food_run(FAKE_PLACES='50')
    eq('[food] a build with far fewer places keeps the old index and says so',
       (got.returncode, len(json.load(open(out_path))['places']), 'too few to trust' in open(st).read()), (1, 100, True))
    eq('[food] ...and no run restarted anything', os.path.exists(restarts) and 'restart' in open(restarts).read(), False)
    ok_('[food] a changed food-refresh.sh is noted by the update, as the other installers are',
        'tools/food-refresh.sh; do' in open(os.path.join(ROOT, 'tools', 'autoupdate.sh')).read())
finally:
    shutil.rmtree(work, ignore_errors=True)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d installer checks passed' % ok)
sys.exit(1 if bad else 0)
