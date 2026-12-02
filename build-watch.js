/* Whether the page on screen is older than the server it talks to, and when
 * it may load the new one — for the two panels, live.html and lite/lite.html.
 *
 * WHY. tools/autoupdate.sh pulls new code and restarts the server, and the
 * kiosk only where lite's cage unit holds it. The full rig's panel browser,
 * a desktop-autostart lite kiosk and any phone page stayed on the old HTML,
 * card-words.js and map-view.js, their stream reconnecting to the new server:
 * a commit that changes a message and the renderer that reads it together
 * was half applied until somebody pressed F5, on a panel with no keyboard
 * (the codebase review of Dec 2026, autoupdate-stale-panel-pages). The
 * hands-free rule is that nobody has to remember that step.
 *
 * HOW. The server stamps its build once at boot (server.js BUILD_ID, the
 * checkout's commit) and /api/status carries it. A page remembers the first
 * one it is told; a different one later is a newer server, and the page asks
 * for itself once — when ITS idle test says so, never under a card or a
 * press. Both pages already ask /api/status whenever their stream comes back,
 * which a restart always makes it do, so this adds no poll and no timer: a
 * string compare on an answer already fetched, and a call on a tick each
 * page already runs.
 *
 * NO LOOP, by two rules. The first build seen is the page's own, so a page
 * just loaded is never behind. And each build is tried at most once per tab
 * (sessionStorage, which a reload keeps): a server that flips between two
 * builds — an update rolled back and taken again — costs one load of each,
 * and after that the page says "new version — reload" and stays. Storage that
 * cannot be written is no load at all, only the note: a reload that could not
 * be remembered is the one that could repeat.
 *
 * NOTHING HERE DECIDES ANYTHING about an offer. A UMD like card-words.js,
 * touching no browser global at load, so the node suites can ask it. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BuildWatch = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // The words, one copy for both panels.
  var NEW_VERSION_SAID = 'new version — reload';
  // Where the builds already tried are kept, newest last, and how many.
  // Eight: a tab that has met more distinct builds than that in one session
  // is a test bench, and forgetting the oldest only allows one more load.
  var TRIED_KEY = 'uberscan-build-tried';
  var TRIED_MAX = 8;

  function tried(store) {
    try {
      var v = JSON.parse(store.getItem(TRIED_KEY) || '[]');
      return Array.isArray(v) ? v : [];
    } catch (e) {
      return null;
    }
  }

  /* `store` is sessionStorage, or a stand-in with getItem/setItem; a missing
   * one is a page that may never reload, only say so. */
  function watch(store) {
    var first = null;     // the build this page came from
    var behind = null;    // a newer server's build, or null

    return {
      // An id off /api/status. None (a server from before the stamp, or one
      // that could not read its build) is nothing to compare, never a change.
      seen: function (id) {
        if (typeof id !== 'string' || !id) return;
        if (first === null) { first = id; return; }
        behind = id === first ? null : id;
      },
      // Whether to load the page again NOW, given the page's own answer to
      // "is anything on screen or under way". True at most once per build,
      // and only once the try is written down.
      due: function (idle) {
        if (!behind || !idle || !store) return false;
        var done = tried(store);
        if (!done || done.indexOf(behind) >= 0) return false;
        done.push(behind);
        try {
          store.setItem(TRIED_KEY, JSON.stringify(done.slice(-TRIED_MAX)));
        } catch (e) {
          return false;
        }
        var back = tried(store);
        return !!back && back.indexOf(behind) >= 0;
      },
      // The note while the page knows it is behind: deferred, or given up.
      note: function () { return behind ? NEW_VERSION_SAID : null; },
      first: function () { return first; },
      behind: function () { return behind; }
    };
  }

  return { watch: watch, NEW_VERSION_SAID: NEW_VERSION_SAID, TRIED_KEY: TRIED_KEY,
           TRIED_MAX: TRIED_MAX };
}));
