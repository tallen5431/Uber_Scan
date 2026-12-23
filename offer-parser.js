/* Turns the raw text of an Uber offer card into pay / minutes / miles / items.
   Shared by the camera scanner and the test suite so both agree exactly.

   Written to survive OCR, which is why it is forgiving about lookalike
   characters, stray punctuation and words glued together. Real cards look like:

     $7.09  Guaranteed (incl. tip)   6 items (6 units)   34 min (3.6 mi) total
     $12.45   5 min (1.2 mi) away    23 min (8.4 mi) trip
     $18.20   1 hr 4 min (26.1 mi) total
*/

(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.OfferParser = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // Characters OCR routinely swaps for digits, but only ever applied inside a
  // token we already believe is a number.
  var DIGIT_FIX = {
    O: '0', o: '0', Q: '0', D: '0',
    l: '1', I: '1', i: '1', '|': '1', '!': '1',
    S: '5', s: '5',
    B: '8', b: '6',
    Z: '2', z: '2',
    g: '9', G: '6', T: '7'
  };

  function fixDigits(token) {
    var out = '';
    for (var i = 0; i < token.length; i++) {
      var c = token[i];
      out += DIGIT_FIX.hasOwnProperty(c) ? DIGIT_FIX[c] : c;
    }
    return out;
  }

  // The whole token has to be the number, not just the start of it.
  //
  // This is where the two parsers came apart. `parseFloat` reads a leading
  // number and silently discards whatever follows, while Python's `float()`
  // rejects the lot — so on text an OCR engine really produces they disagreed
  // about the money. Fuzzed over 4000 damaged cards, 36000 field comparisons,
  // 317 disagreements: "53L min" was 53 minutes here and no leg at all there,
  // turning one card into a 62-minute job on the phone and a 9-minute one on
  // the Pi. "18.^6 mi" read as 18.8 on one side and was dropped on the other.
  //
  // The strict reading is the one to keep. A digit string with rubbish stuck to
  // it is not a number that happens to have a typo, it is a measurement nobody
  // should be acting on — and dropping it leaves the reading incomplete, which
  // the rest of this already handles properly by refusing to call it whole.
  var NUMERIC = /^[+-]?(\d+(\.\d*)?|\.\d+)$/;

  function toNumber(token) {
    if (token === undefined || token === null) return null;
    // OCR often reads a decimal point as a comma, and thousands separators
    // never appear on these cards, so a comma is always a decimal point.
    var s = fixDigits(String(token)).replace(',', '.').trim();
    if (!NUMERIC.test(s)) return null;
    var n = parseFloat(s);
    return isFinite(n) ? n : null;
  }

  // A run of apostrophe marks between two letters is one ASCII apostrophe:
  // "<Name>’'s Tavern", the reader seeing the glyph twice on the owner's
  // DoorDash card of 22 Dec, beside "<Name>’s" on the other frames. See
  // APOSTROPHES in offer_parser.py. A capture rather than a lookbehind, which
  // older browsers refuse.
  var APOSTROPHES = /([A-Za-z])['‘’“”´`]+(?=[A-Za-z])/g;

  function oneApostrophe(text) {
    return String(text || '').replace(APOSTROPHES, "$1'");
  }

  // Flatten whatever the OCR engine produced into one forgiving line.
  function normalize(text) {
    return oneApostrophe(text)
      .replace(/[‘’“”]/g, "'")
      .replace(/[–—−]/g, '-')
      .replace(/ /g, ' ')
      // The UNION of what the two languages call whitespace. Python's \s is
      // Unicode and JavaScript's is not; they disagree about U+001C-U+001F and
      // U+0085 (Python only) and U+FEFF (JavaScript only). Six invisible
      // characters that decide whether a map screen is rated as an offer - see
      // WHITESPACE in offer_parser.py, which adds U+FEFF at the other end.
      .replace(/[\s\u001c-\u001f\u0085]+/g, ' ')
      .trim();
  }

  /* Where the reader began each line after the first, as offsets into
     normalize(rawText). normalize() throws the line breaks away and one rule
     needs them — where an address ends at its town, see PLACE_ENDS_AT_TOWN.
     By construction: each line normalized on its own, the empty ones dropped,
     joined with the one space normalize() would have put there, which is
     normalize(rawText) exactly. tests/parser.test.js holds it to that over the
     corpus. See line_starts in offer_parser.py. */
  function lineStarts(rawText) {
    var starts = [], at = null;
    String(rawText || '').split(/[\r\n]+/).forEach(function (line) {
      var part = normalize(line);
      if (!part) return;
      if (at === null) {
        at = part.length;
      } else {
        starts.push(at + 1);
        at += 1 + part.length;
      }
    });
    return starts;
  }

  /* ---------- pay ---------- */

  // Digits as OCR may render them. Kept narrow on purpose: letters like G and T
  // are corrected inside a confirmed number but are too risky to match on.
  var DC = '[\\dOoQlIiSsBbZz]';

  // A dollar sign is often read as S, 5 or §. Require a currency-ish marker so
  // that bare numbers (item counts, addresses, times) can never be mistaken for pay.
  var MONEY_STRICT = new RegExp('\\$\\s*(' + DC + '{1,4}(?:[.,]' + DC + '{1,2})?)', 'g');
  // The fallback insists on cents, which every Uber payout has. Without that it
  // will invent one: "E 61 St & S Rhodes Ave" came back from a real card as
  // "S 4S Rhodes", which this read as a $45.00 offer — a confident ACCEPT on a
  // $7 job. Guessing the currency symbol is already one guess; allowing a
  // digits-only amount on top of it is two, and addresses are full of tokens
  // that survive two guesses.
  var MONEY_LOOSE = new RegExp('(?:^|[\\s(])[$S5§]\\s?(' + DC + '{1,4}[.,]' + DC + '{2})', 'g');

  /* A component of the payout, printed beside it, and never the payout.
   *
   * Uber puts a chip under the headline — "+$0.50 included", "+$2.39 included
   * for priority" — saying what part of the total came from where. findPay
   * takes the LARGEST dollar figure, on the stated reasoning that the headline
   * is the biggest number on the card. That premise holds until the chip loses
   * its decimal point, which is the first thing a decimal does through a lens.
   *
   * On this driver's own shift "+$050 included" was read as FIFTY DOLLARS
   * twice, on cards whose real payouts were $13.08 and $21.06, and both were
   * rated ACCEPT at $71/hr and $68/hr. Nothing caught them: the sane-rate
   * ceiling only fires above $200/hr. Eight cards in 309 took a chip as pay.
   *
   * Decided by the card's own grammar, like LEG_TAIL: a PLUS, an amount, and
   * the word the card prints to say what the amount is, with nothing between
   * them. That last part keeps it off the headline, which reads "$11.42
   * Guaranteed (incl. tip)" — "incl" is there too, but "Guaranteed" is in the
   * way. DC is spliced as an alternation, not nested in brackets, because the
   * two languages disagree about what a nested class means.
   *
   * The amount may arrive in two pieces, for the same reason a headline can:
   * see PAY_SPLIT. A chip reading "+$5 0.00 included" over a real $13.08
   * headline is the same fifty-dollar lie as "+$050 included", so the chip has
   * to cover the split form too — otherwise the rule that puts split numbers
   * back together would hand it straight back as the payout.
   */
  var PAY_CHIP = new RegExp(
    '\\+\\s*[$S5§]?\\s*((?:' + DC + '|[.,])+(?:\\s(?:' + DC + '|[.,])+)?)'
    + '\\s*incl(?:uded)?\\b', 'gi');

  /* ...and the same for the other things a card says a part of its pay came
   * from: a tip, a promotion, a boost, a surge, a bonus, an extra, DoorDash's
   * Peak Pay. Where the
   * headline is in the text these never mattered; where the drawn box cut it
   * off, the largest figure left was one of these, and it was the payout:
   * "Includes $3.00 tip" inside the box under a cut-off $14.48 read $3.00,
   * PASS at $5.1/hr, and "+$2.00 promo" $2.00 at $3.4/hr, each on 8 of 8
   * rendered frames. By grammar, in four shapes and never a word on one side
   * alone — "+$2.00 promo", "Boost +$3.00", "Includes $3.00 tip", "Surge
   * $1.50 extra" — so "$14.48 Includes expected tip", "$11.42 Guaranteed
   * (incl. tip)" and "$16.05 Promo" keep their headline. The Python twin,
   * PAY_PART, says the rest. */
  var PART_WORD = '(?:tips?|promo(?:tion)?s?|boost|surge|bonus|extra|peak\\s*pay)\\b';
  var PART_AMOUNT = '[$S5§]\\s*(?:' + DC + '|[.,])+';
  var PAY_PART = new RegExp(
    '\\+\\s*' + PART_AMOUNT + '\\s*' + PART_WORD
    + '|\\b' + PART_WORD + '\\s*[:\\-•]?\\s*\\+\\s*' + PART_AMOUNT
    + '|\\bincl(?:udes?|uded|\\.)?\\s*' + PART_AMOUNT + '\\s*(?:expected\\s+)?' + PART_WORD
    + '|\\b' + PART_WORD + '\\s*' + PART_AMOUNT + '\\s*extra\\b'
    // Uber's Boost+ card (17 Nov 2026): "$1.68 Boost+ included" under the
    // headline is part of it, never the pay — see rpi/offer_parser.py.
    // (Seven characters at most: unbounded, a 4 kB run of "S" took 459 ms.)
    + '|[$S5§]\\s*(?:' + DC + '|[.,]){1,7}\\s*' + PART_WORD + '\\s*\\+?\\s*incl(?:uded|\\.)?\\b'
    // ...and the same for any one word that is not the headline's own label,
    // "included" spelled out: the next chip's name is not known yet.
    + '|[$S5§]\\s*(?:' + DC + '|[.,]){1,7}\\s*(?!guarant|includ|incl\\b)[A-Za-z]{3,12}\\s*\\+?\\s*included\\b', 'gi');

  /* One payout, cut in half by the reader.
   *
   * The headline is the biggest type on the card and the crop's own edge runs
   * through it: the space between the dollars and the cents comes back wider
   * than it is, and "$18.75" arrives as "$1 8.75". findPay then reads the
   * largest dollar figure it can see, which is $1.
   *
   * Nine of this driver's 309 cards, four distinct offers, and the worst of
   * them is an offer worth $38.52/hr shown as a red DECLINE. It is worse than
   * a wrong number: some frames of the same card read the headline whole and
   * some split it, so the accumulator — which keys a card by its payout —
   * files one physical offer as two, and the panel alternates between two
   * verdicts while the driver is looking at it. One card in the export
   * flickers between $28.85/hr and $1.54/hr five times in seventeen seconds.
   *
   * Glued only where the card's own label follows, and that is the whole
   * safety of it. A payout says what it is — "Guaranteed", "Includes expected
   * tip" — and gluing on the digits alone would read "$8 5.00" on a ride card,
   * where the 5.00 is the driver's star rating, as an eighty-five dollar
   * offer. That is the one direction this project will not go: a fabricated
   * payout that is LARGER reads as a green light. With the label required it
   * fires on all nine real cards, changes no payout that was already right,
   * and matches none of the 140 texts in the shared corpus.
   *
   * Only a plain space may sit between the halves, because that space IS the
   * defect: one number printed with too wide a gap. Anything else between them
   * means they are two different things, and this driver's cards are full of
   * stray marks that would happily glue an $8 offer into an $85 one — 60 of
   * the 420 texts on file change what they match if the gap may hold junk.
   */
  // What a HEADLINE looks like, as against a figure that merely passed
  // findPay. Asked only of the figures that could be the NEXT card's headline,
  // never of the payout being priced. See findPay.
  //
  // A headline prints to the cent, or it is followed at once by what the card
  // prints after its headline: `Guaranteed` (DoorDash), `Includes expected tip`
  // (Uber Eats — PAY_SPLIT's two words), or the rider's star (a ride, `$18 *
  // 5.00`). "Both apps print a payout to the cent" is what this said first, and
  // row 475 reads `$6 Guaranteed (incl. tip)` on all seven frames: cents alone
  // let a whole-dollar card below this one run into it. On the week none of
  // the 121 cents-less figures findPay accepted and did not choose is followed
  // at once by a label or a star, so the map glyphs stay out. A second card
  // with neither is still summed in, which errs long; the Python twin has the
  // measurements.
  //
  // ...and DoorDash's `incl. tips`, its newer card's label right after the
  // figure (`$14.10 incl. tips`), which `includ` never matched: a whole-dollar
  // `$14 incl. tips` was a figure with no label, and the Pi held its read off
  // the panel for a second frame. The word `tip` at once, so Uber's `incl. $3
  // tip` chip is not it. A label never chooses or lets through a figure:
  // CENTS_LOST still refuses `$14:10 incl. tips`. The Python twin has the
  // measurements.
  var CENTS = new RegExp('[.,]' + DC + '{2}$');
  var HEADLINE_LABEL = /^\s*(?:guarant|includ|incl[.,:]?\s?tips?\b|\*)/i;
  // The label a headline is printed over, and the stretch under it — from the
  // label to the journey's first "min", "mi" or "hr" — where a figure is a
  // part of the pay, never the pay, unless a label follows it at once. A new
  // chip with a word nobody has listed ("$11.68 Turbo included" under
  // "$9.09 / Guaranteed (incl. tip)") was the largest figure and the pay. A
  // figure before the label, or past the journey (the next card), is a
  // candidate as before. Named apart from the address rule's LABEL_WORD
  // below, which a `var` of the same name would overwrite. The Python twin
  // has the measurements.
  var HEADLINE_WORD = /guarant|includes?\s*expected|incl[.,:]?\s?tips?\b/gi;
  var HEADLINE_ZONE_END = /\d\s*(?:m[il1|]n|mi\b|hrs?\b)/gi;
  var HEADLINE_AFTER = /^(?:\s*(?:[^\w\s$]|[A-Za-z](?![A-Za-z]))){0,3}?\s*(?:guarant|includes?\s*expected|incl[.,:]?\s?tips?\b|\*)/i;

  // A split headline joined to $100 or more is a candidate but not a printed
  // payout — held off the panel until a second frame agrees. The twin of
  // offer_parser.JOIN_UNSURE_AT, which says why.
  var JOIN_UNSURE_AT = 100;
  var PAY_SPLIT = new RegExp(
    '\\$\\s*(' + DC + '{1,3})\\s+(' + DC + '{1,2}[.,]' + DC + '{2})'
    + '\\s*(?=guarant|includ)', 'gi');

  /* ...and the other place the reader cuts it: between the dollars and the
     cents. "$12 6 8" for $12.68 and "$12. 78" for $12.78, both read as $12.00
     on the 12 Oct shift. Two real digits, the second optionally a space away,
     and nothing after them that makes them a number of their own: no decimal
     point, no third digit even a space away ("$1 1 1 5" is $11.15 cut three
     times), and no unit ("$12 68 min" is a payout beside a duration). The
     Python twin, PAY_CENTS_SPLIT, has the measurements. Nor a count: "$7 12
     items" is a whole-dollar card over its item line, not $7.12. */
  var PAY_CENTS_SPLIT = new RegExp(
    '\\$\\s*(' + DC + '{1,3})[.,]?\\s+(\\d)\\s?(\\d)(?![.,])(?!\\s?\\d)'
    + '(?!\\s*m(?:i|[il1|]n))(?!\\s*(?:items?|stops?|units?|orders?)\\b)', 'gi');

  /* ...and the cents the card printed and the reader did not: a decimal point
     with nothing after it ("$4. io 1" for $4.21), or a mark where the point
     goes with the digits still behind it ("$4:21", "$4°21", "$16\".l87"),
     or a space read in front of the point ("$7 .09"),
     after a whole-dollar figure MONEY_STRICT took. Not the rider's star ("$18
     * 5.00"), and not two digits that are a leg's minutes ("$19|20 min").
     MONEY_STRICT stopped at the mark and handed back $4.00 for a $4.21 card,
     on both frames of a read, which locked it. Refused, not mended, and only
     as the largest figure: it still competes, a larger figure still wins, and
     a smaller one never wins in its place. The Python twin, CENTS_LOST, has
     the measurements. */
  var CENTS_LOST = new RegExp(
    '^(?:[.,](?!' + DC + ')'
    + '|(?:[^\\w\\s$.,*]{1,2}[.,]?|\\s+[.,]\\s?)(?:\\d' + DC + '|' + DC + '\\d)'
    + '(?!\\d*\\s*m(?:i|[il1|]n)))', 'i');

  /* A number that is a duration or a distance, wearing a dollar sign.
   *
   * The rig photographs whatever is on the phone, and between jobs that is the
   * map. One screen off this driver's own shift:
   *
   *   The Townes at Morvaine ... Windsor Drive ... 3min  11 min  $ 22min
   *   3 min (1.0 mi)  Fastest route now due to traffic conditions
   *
   * Route alternatives, with a map glyph in front of one that read as a dollar
   * sign. findPay took $22, the four times added to 39 minutes, and the panel
   * showed a green ACCEPT at $33.38/hr for a road - journalled as an offer and
   * counted in the medians as a rate.
   *
   * The grammar is the card's own and needs no list of screens: a payout says
   * what it is, or says nothing, but it is never glued to a unit. "$13.05 ...
   * $ 12 min (6.3 mi)" is a real card off the same shift, where a stray glyph
   * sits in front of the leg - the $12 is refused and the $13.05 headline is
   * untouched, which is the whole test of whether this rule is narrow enough. */
  // Only the abbreviations these screens actually print - "min", "mins", "mi" -
  // and not the spelled-out forms LEG tolerates. A merchant is what sits next to
  // a payout when the label between them does not read, and "$12 Minute Maid
  // Park" would lose its payout to a rule that accepts "minute". "Mi Casa" is
  // the collision that remains, and it is the safe direction: no payout, so no
  // verdict, rather than the wrong one.
  var PAY_IS_A_DURATION = new RegExp(
    '\\$\\s*(?:' + DC + '{1,4}(?:[.,]' + DC + '{1,2})?)\\s*'
    + '(?:m[il1|]ns?|mi)\\b', 'gi');

  /* ...and a number that is a bonus on every order, wearing a dollar sign.
   *
   * The app asks the driver to change zones with a prompt of its own — "GA:
   * Harrowen North / Switch to this zone / with peak pay! / +$1.00/order until
   * 8:20 PM / Avg. offer wait / 1min / Don't switch" — and five of them on the
   * owner's week were journalled as offers: the bonus read as the payout and
   * the zone's average wait as the job's duration, $12.00/hr PASS, $20.00/hr
   * twice, one withheld as `time`, $10.91/hr. A verdict on the panel for a
   * screen that offers no job.
   *
   * Refused by the grammar above: a payout is never glued to a unit, and
   * "/order" is one. It is the only money on all 29 of the prompt's frames on
   * file and on no other frame or text of the week, so refusing it leaves no
   * payout and the prompt reads as a screen with no offer on it. The FIGURE is
   * refused, not the screen: anchoring on "Switch to this zone" would refuse a
   * card in the same crop too. The fourteen real offers with a "Busy + Peak
   * Pay" banner print no amount and no "/order" and do not move. The Python
   * twin, PAY_IS_PER_ORDER, has the rows. */
  var PAY_IS_PER_ORDER = new RegExp(
    '\\$\\s*(?:' + DC + '{1,4}(?:[.,]' + DC + '{1,2})?)\\s*'
    + '/\\s*order\\b', 'gi');

  /* The offer's headline payout, and — if asked — where every headline was.
   *
   * `where` is filled with {value, at} for the chosen payout and every other
   * figure that looks like a headline. parse() needs it to know where one card
   * stops: Uber's Trip Radar screen lists offers, so the top of the NEXT card
   * shows below the first, and the only thing marking the boundary is where
   * the next headline starts. Gathered here rather than re-derived by the
   * caller so there is one rule for what counts as a headline rather than two
   * that can drift.
   *
   * It used to hold every figure that passed this filter, which is every
   * figure that could be the payout. On the owner's week 71 figures other than
   * the chosen payout armed a second-card boundary, on 47 rows, and 69 printed
   * no cents — `$3`/`$4`/`$5` glyphs off the map; the `$1` fragment a split
   * headline is joined from armed it too, on 30 frames. Inside a card, one
   * cut it short: row 505's frame lost its minutes, miles and Kroger, and row
   * 2's first two reads put $188.10/hr on the panel off an 8-minute
   * approach. The 2 with cents are row 410's `$6.53`, the week's one real
   * second card. A figure without cents still counts when the card's label or
   * the rider's star follows it at once — see HEADLINE_LABEL. The Python twin
   * says the rest.
   *
   * `printed`, when given an array, has one flag pushed: whether the payout
   * chosen is printed the way a card prints its headline — to the cent, or
   * followed at once by its label or the rider's star. The same test `where`
   * applies to the figures NOT chosen, asked of the one that is. Only
   * payIsPrinted asks it.
   *
   * `pointed`, when given an array, has one flag pushed: whether the payout
   * chosen was READ with its decimal point and both cents in its own figure
   * ("$7.10", never a join of two pieces), parse()'s `payPoint`. See the
   * Python twin. */
  function findPay(text, where, printed, labelled, pointed) {
    var chips = collect(text, PAY_CHIP).concat(collectSpans(text, PAY_PART));
    var units = collectSpans(text, PAY_IS_A_DURATION)
      .concat(collectSpans(text, PAY_IS_PER_ORDER));
    var all = collect(text, MONEY_STRICT);
    if (!all.length) all = collect(text, MONEY_LOOSE);

    // A headline the reader cut in half. See PAY_SPLIT: the halves are put
    // back together only where the card's own label follows them, and the
    // joined figure then competes as an ordinary candidate. It always beats
    // the "$1" fragment it was built from — joining digits can only make a
    // number larger — so the largest-figure rule picks it up with no special
    // standing of its own.
    var joined = collectPair(text, PAY_SPLIT);
    all = all.concat(joined);
    // ...and the cents cut off by a space. See PAY_CENTS_SPLIT.
    var m2;
    PAY_CENTS_SPLIT.lastIndex = 0;
    while ((m2 = PAY_CENTS_SPLIT.exec(text)) !== null) {
      all.push({ value: m2[1] + '.' + m2[2] + m2[3], index: m2.index, match: m2[0],
                 halves: [m2[1], m2[2] + m2[3]] });
      if (m2.index === PAY_CENTS_SPLIT.lastIndex) PAY_CENTS_SPLIT.lastIndex++;
    }
    if (!all.length) return null;

    // Cards can show a promo or a struck-through figure alongside the real
    // payout; the offer headline is the largest dollar figure on the card.
    // Where the card's headline label is, outside any chip, and where the
    // journey after it starts. See HEADLINE_WORD.
    var journey = collectSpans(text, HEADLINE_ZONE_END).map(function (j) { return j.index; });
    var next = 0;
    var labels = collectSpans(text, HEADLINE_WORD).filter(function (lab) {
      for (var c = 0; c < chips.length; c++) {
        if (chips[c].index <= lab.index
            && lab.index + lab.match.length <= chips[c].index + chips[c].match.length) return false;
      }
      return true;
    }).map(function (lab) {
      var lo = lab.index + lab.match.length;
      // Labels arrive in order, so the walk along the journey only goes on.
      while (next < journey.length && journey[next] < lo) next++;
      return { lo: lo, hi: next < journey.length ? journey[next] : text.length };
    });
    var best = null, found = [];
    for (var i = 0; i < all.length; i++) {
      // ...unless it is inside a chip, which is part of the payout rather than
      // a candidate to be it. See PAY_CHIP.
      var inChip = false;
      for (var c = 0; c < chips.length; c++) {
        if (chips[c].index <= all[i].index
            && all[i].index + all[i].match.length
               <= chips[c].index + chips[c].match.length) {
          inChip = true;
          break;
        }
        // ...nor a join whose first half is a chip's own figure: "Peak Pay
        // +$1 12.50 Guaranteed" joined the chip's $1 to the headline for
        // $112.50. A lone `$1` with no chip ("$1 11.47") is still joined.
        // See the Python twin.
        if (all[i].split && chips[c].index <= all[i].first
            && all[i].first < chips[c].index + chips[c].match.length) {
          inChip = true;
          break;
        }
      }
      if (inChip) continue;
      // ...and a figure that is really a duration or a distance is not a
      // candidate either, nor a bonus per order. See PAY_IS_A_DURATION and
      // PAY_IS_PER_ORDER.
      var inUnit = false;
      for (var u = 0; u < units.length; u++) {
        if (units[u].index <= all[i].index
            && all[i].index + all[i].match.length
               <= units[u].index + units[u].match.length) {
          inUnit = true;
          break;
        }
      }
      if (inUnit) continue;
      // An amount has to contain a real digit. DC lets a letter stand in for a
      // digit inside a number that is otherwise confirmed, which is right — but
      // a token made ENTIRELY of those stand-ins is not a number that lost a
      // character, it is a word.
      //
      // "$ Bound Ct & Shoals" came off a real card. B reads as 8, o reads as 0,
      // and a street name two lines under the headline became an EIGHTY DOLLAR
      // payout on a $9.03 delivery, published at $153.52/hr — the highest
      // ACCEPT of that shift. The dollar sign was real; every digit after it
      // was a guess. This is the rule findLegs already applies to a duration,
      // in the same words, and the split-headline join needs both halves to
      // pass it because joining two guesses is the same two guesses stacked.
      var parts = all[i].halves || [all[i].value], allDigits = true;
      for (var h = 0; h < parts.length; h++) {
        if (!/\d/.test(parts[h])) { allDigits = false; break; }
      }
      if (!allDigits) continue;
      var v = toNumber(all[i].value);
      if (v !== null && v > 0 && v < 2000) {
        found.push({ value: v, at: all[i].index,
                     // A join of $100 or more is not printed on one frame:
                     // see JOIN_UNSURE_AT in offer_parser.py.
                     headline: all[i].split ? v < JOIN_UNSURE_AT
                       : !!all[i].halves || CENTS.test(all[i].value)
                       || HEADLINE_LABEL.test(text.slice(all[i].index
                                                         + all[i].match.length)),
                     // ...whose cents the reader lost: a whole-dollar figure
                     // with the point, or a mark where the point goes, after
                     // it. See CENTS_LOST.
                     lost: !all[i].halves && !/[.,]/.test(all[i].value)
                       && CENTS_LOST.test(text.slice(all[i].index + all[i].match.length)),
                     // ...and one read with its point and cents in the
                     // figure itself. See `pointed` above.
                     point: !all[i].halves && CENTS.test(all[i].value),
                     anchored: !!all[i].split || (!all[i].halves
                       && HEADLINE_AFTER.test(text.slice(all[i].index + all[i].match.length))) });
        if (best === null || v > best) best = v;
      }
    }
    // The largest figure is one whose cents were lost, and nothing of the same
    // value read whole: no payout at all, not the next figure down.
    // The card printed its headline label: the payout is the figure directly
    // before it, and a figure after the label with no label of its own is a
    // part of the pay, never the pay. See HEADLINE_WORD.
    // ...and gone from every list below, not only from the choice: no
    // headline, so never the start of a second card (oneCard) nor the
    // `printed` answer. See the Python twin.
    if (labels.length && found.length) {
      best = null;
      found = found.filter(function (f) {
        if (f.anchored) return true;
        for (var l = labels.length - 1; l >= 0; l--) {
          if (labels[l].lo <= f.at) return f.at >= labels[l].hi;
        }
        return true;
      });
      for (i = 0; i < found.length; i++) {
        if (best === null || found[i].value > best) best = found[i].value;
      }
    }
    if (best !== null && found.every(function (f) { return f.value !== best || f.lost; })) {
      best = null;
    }
    // Whether the payout chosen stands directly before the card's label or
    // the rider's star: `payLabelled`. See the Python twin.
    if (labelled && best !== null) {
      labelled.push(found.some(function (f) { return f.value === best && f.anchored; }));
    }
    if (pointed && best !== null) {
      pointed.push(found.some(function (f) { return f.value === best && f.point; }));
    }
    if (printed && best !== null) {
      // The FIRST figure of the chosen value by position, ties to the one
      // gathered first, as the Python twin's min(..., key=position) over the
      // same order (the plain figures, then the joins).
      var first = null;
      for (i = 0; i < found.length; i++) {
        if (found[i].value === best && (first === null || found[i].at < first.at)) {
          first = found[i];
        }
      }
      printed.push(!!(first && first.headline));
    }
    if (where) {
      // The chosen payout is kept whatever it printed: the FIRST of its value
      // by position, found by index because the `$1` fragment and the join
      // built from it start at the same `$`.
      found.sort(function (a, b) { return a.at - b.at; });
      var chosen = null;
      for (i = 0; i < found.length; i++) {
        if (found[i].value === best) { chosen = i; break; }
      }
      for (i = 0; i < found.length; i++) {
        if (found[i].headline || i === chosen) {
          where.push({ value: found[i].value, at: found[i].at });
        }
      }
    }
    return best;
  }

  /* Is the payout in this text printed the way an offer card prints one? To
     the cent, or a whole dollar followed at once by the card's own label or
     the rider's star: "$7 Guaranteed", "$10 Includes expected tip", "$18 *
     5.00", "$14 incl. tips".

     The Python twin, pay_is_printed, is what the Pi asks before it prices a
     reading no second frame has agreed with (scan_pi.unsure_payout) and of
     every crop it found rather than was drawn (pipeline.rescue_refused).
     Here the phone's scanner asks it of every read (scan.js payHeld): it
     reads one frame at a time, and painted the glare frame's `$ 5` at $5.00.
     Held to the same corpus section, `printed`, as its twin. */
  function payIsPrinted(text) {
    var flag = [];
    return findPay(normalize(text || ''), null, flag) !== null && flag.length > 0 && flag[0];
  }

  /* Whether a card printed ABOVE the only payout in shot is in the frame too.
   *
   * Uber Eats' list crops the upper card's payout off the top and leaves its
   * leg, merchant and destination above the next card's payout, so a frame
   * with one payout in shot can hold two cards. Row 908: `15 min (5.4 mi)
   * total … Little Caesars … $11.06 … 25 min (8.1 mi) total … American Deli`
   * summed both totals and named the neighbour's merchant — 40 min, $10.52/hr,
   * Little Caesars, whole — for a 25 min, $20.71/hr card from American Deli.
   * Row 450's only TOTAL was the cropped card's, so the $16 card was priced on
   * the neighbour's leg alone, $37.30/hr, whole — and its own leg is only the
   * drive to the rider, so it is withheld instead: see halfARide.
   *
   * A `total` above the payout and a leg of the card's own below it. It has to
   * be a total: an unlabelled leg above a lone payout is the corpus's route
   * planner and two of the week's map ETAs, and cutting there turned the route
   * planner into a doubt at $1,431.72/hr. Fires on 4 of the week's 5,491
   * frames, rows 450 and 908. The Python twin, a_card_above, says the rest. */
  function aCardAbove(legs, top) {
    var above = false, below = false;
    (legs || []).forEach(function (l) {
      if (l.start < top && l.isTotal) above = true;
      if (l.start > top) below = true;
    });
    return above && below;
  }

  /* The legs belonging to the headline payout, and nothing below it.
   *
   * Trip Radar is a LIST of offers: the top of the next card shows under the
   * first, and its legs read exactly like more legs of this one. Nothing in
   * the grammar of a leg says which card it came off, so they were summed.
   *
   * Measured on row 227 of this driver's own export, real frames, no damage:
   * a $22.03 card stating 35 min / 19.7 mi was read as 54 min / 32.5 mi by
   * taking a leg off the $16.08 card below it — published as PASS $13.64/hr
   * and spoken aloud, on a job worth about $27.63/hr net. They declined a job
   * that cleared their target, and nothing said why.
   *
   * A card's own legs sit after its payout and before the next card's. A BATCH
   * — one payout over two pickups — has a single headline and is untouched,
   * which is the case this must not break. */
  function oneCard(legs, where) {
    if (!where || !where.length) return legs;
    if (where.length < 2) {
      // One payout in shot is one card, unless a card above it left its total
      // in the frame. See aCardAbove.
      if (!aCardAbove(legs, where[0].at)) return legs;
      return legs.filter(function (l) { return l.start > where[0].at; });
    }
    var top = where[0], i;
    for (i = 1; i < where.length; i++) {
      if (where[i].value > top.value) top = where[i];
    }
    var edge = null;
    for (i = 0; i < where.length; i++) {
      if (where[i].at > top.at && (edge === null || where[i].at < edge)) {
        edge = where[i].at;
      }
    }
    return legs.filter(function (l) {
      return l.start > top.at && (edge === null || l.start < edge);
    });
  }

  /* Where the chosen card's own words are, or null if there is only one card.
   * One payout in shot is one card, except where aCardAbove sees the crop of
   * the card above it; then the card starts at its payout.
   *
   * THE LEGS WERE BOUNDED AND NOTHING ELSE WAS. oneCard above trims the legs to
   * the chosen headline's card, and every other field went on reading the whole
   * frame: the deadline, the lone distance, the item count, and the Pickup
   * anchor that names the merchant. Measured on two real card shapes printed on
   * one frame — identical in both ports:
   *
   *     top card alone      $8.00   0.6 mi   4 items   ->  $50.85/hr  go
   *     bottom card alone   $14.00  9.4 mi   12 items  ->   $9.81/hr  no
   *     both on one frame   $14.00  0.6 mi   4 items   ->  $90.85/hr  go
   *
   * The pay came off the card that was chosen and the distance off the card
   * that was not. A $9.81/hr pass published as a green $90.85/hr accept.
   *
   * BETWEEN THE PAYOUTS EITHER SIDE. The corpus holds both layouts and they
   * print their figures on opposite sides of the money — "…4 items 0.6 mi
   * $8.00" against "$41.11 Guaranteed (incl. tips) 9.8 mi Deliver by…" — so a
   * span anchored on the chosen payout is right for one and points at the
   * neighbour for the other. The gap between the two NEIGHBOURING payouts holds
   * exactly one payout and whichever side its own fields sit on.
   *
   * The legs keep oneCard's narrower rule: they exist only on the Uber layout,
   * which prints them after the money, and two corpus cases pin it.
   *
   * ...and the gap was NOT right for both. On the money-first layout, with the
   * LOWER card chosen, it ran from the upper card's payout, so the upper card's
   * fields after its money were this card's: `$6.53 … 36 min (7.9 mi) total …
   * $24.05 * 4.91 Verified 14 min` (frame ends) took the Eats card's 7.9 mi for
   * the ride, whole and green at $92.91/hr, and its `6 items` leaked into a
   * fully read ride the same way. Where oneCard keeps legs after the chosen
   * payout, the card starts just after the other card's last leg above it (not
   * AT the payout, which blanked this card's own `+ ` and Boost chip); the gap
   * stays for a card with no legs after it. See card_span's twin. */
  function cardSpan(where, legs) {
    if (!where || !where.length) return null;
    if (where.length < 2) {
      // ...and the one-payout crop: the card above has no payout in shot to
      // bound it, and its words sit before this payout, so this card starts AT
      // the payout — legs exist only on the Uber layout, which prints the money
      // first. The merchant is already safe, being read off a leg oneCard cut;
      // the cropped card's `6 items` above the payout is not, and was charged
      // to this card as nine minutes of shopping. See card_span's twin.
      return aCardAbove(legs, where[0].at) ? { lo: where[0].at, hi: null } : null;
    }
    var top = where[0], i;
    for (i = 1; i < where.length; i++) {
      if (where[i].value > top.value) top = where[i];
    }
    var lo = 0, hi = null;
    for (i = 0; i < where.length; i++) {
      if (where[i].at < top.at && where[i].at > lo) lo = where[i].at;
      if (where[i].at > top.at && (hi === null || where[i].at < hi)) hi = where[i].at;
    }
    // The legs oneCard keeps, asked the same way: any at all and this is the
    // money-first layout, and the card starts just after the last leg ending
    // before its payout (the other card's journey). Not at the payout: that
    // blanked this card's own `+ ` and `Boost +$3.00` printed over its
    // headline, upper card chosen or lower. The leg has to be another card's
    // as aCardAbove asks it: after the previous payout, or a total. A bare
    // `12 min` over an upper payout is the payout-last card's own, and
    // starting after it read the lower card's 9.4 mi. See card_span's twin.
    var prev = null;
    for (i = 0; i < where.length; i++) {
      if (where[i].at < top.at && (prev === null || where[i].at > prev)) prev = where[i].at;
    }
    var kept = (legs || []).some(function (l) {
      return l.start > top.at && (hi === null || l.start < hi);
    });
    if (kept) {
      for (i = 0; i < legs.length; i++) {
        var other = (prev !== null && legs[i].start > prev) || legs[i].isTotal;
        if (other && legs[i].end <= top.at && legs[i].end > lo) lo = legs[i].end;
      }
    }
    return { lo: lo, hi: hi };
  }

  /* True when this card shares the frame with another and its journey is one
   * bare leg: the first leg of a ride, whose second is off the bottom edge.
   *
   * A list is photographed through a window, and a window cuts cards at both
   * edges; aCardAbove is the top one and this is the bottom. Rows 410 and 450
   * of the owner's week put a ride card under an Uber Eats card, and each
   * frame ends after the ride's first leg, the drive to the rider: $98.31/hr
   * and $57.28/hr over the approach alone. They were withheld only because
   * the Eats card's `total` bracket read as a leg of THIS card that lost its
   * minutes. Answered as shortATime with no untimedMiles, the refusal a
   * missing piece of unknown size already gets. Not asked of a total, of a
   * distance printed before its time (DoorDash's `8.3 mi + 36 min`), or of a
   * frame holding one card. Fires on 4 frames of the week, rows 410 and 450.
   *
   * ...and the same ride cut one token sooner, `14 min` or `22 min (`, which
   * has no milesAfter: a bare leg (not a total, not labelled) with no distance
   * anywhere on the card (`miles`, the reading's, null) on a listed frame is
   * the same half a ride. A distance printed elsewhere on the card (DoorDash's
   * lone `2.4 mi` beside a `20 min`) leaves it alone. See half_a_ride's twin. */
  function halfARide(used, where, legs, miles) {
    var listed = where.length >= 2
      || (where.length === 1 && aCardAbove(legs, where[0].at));
    if (!(listed && used.length === 1 && !used[0].isTotal)) return false;
    if (used[0].milesAfter) return true;
    return (miles === null || miles === undefined) && used[0].miles === null
      && !used[0].labelled;
  }

  /* `text` with everything outside the chosen card blanked out.
   *
   * Blanked rather than sliced, so every index into this string is still an
   * index into the original — several rules downstream compare positions, and a
   * slice would silently move all of them.
   *
   * Blanked to spaces and nothing else. This used to keep newlines, on the
   * stated grounds that the item count and the Pickup anchor are read off line
   * starts. Both halves were false — parse() is the only caller and hands in
   * normalize(raw_text), which has already collapsed every newline to a space,
   * and neither ITEMS nor PICKUP is line-anchored. See the Python port. */
  /* Two decimal places, rounded the way Math.round rounds.

     Written down rather than left inline because the Python port has a
     round2() whose whole docstring is "rounded the way the JavaScript
     rounds" - Python's own round() takes a half to the nearest EVEN digit,
     2.675 to 2.67, where this gives 2.68 - and the shared corpus has nine
     cases pinning the agreement.

     Those nine were checking an expression written in the test file. The
     Python side called P.round2, a real call into the module under test; the
     JavaScript side did the hundredths arithmetic itself inside
     tests/corpus.test.js, which was a THIRD copy of a rule this file had two
     of. Either of those two could have been changed with all nine still
     passing. Same reason `setting` is exported: a rule nothing can reach from
     a test is a rule that drifts unseen.

     rpi/test_lint.py counts the copies, because an inlined one behaves
     identically until the day it does not - which is a thing no mutation can
     show. */
  function round2(v) {
    return Math.round(v * 100) / 100;
  }

  function onlyCard(text, span) {
    if (!span) return text;
    var hi = span.hi === null ? text.length : span.hi;
    var blank = function (part) {
      return new Array(part.length + 1).join(' ');
    };
    // The blanks BEFORE the card stay — they hold every index in place. The
    // ones after are dropped: several anchors need a real end to match
    // against, and a tail of spaces is not one, so a card whose merchant was
    // the last thing on it lost the merchant.
    return blank(text.slice(0, span.lo)) + text.slice(span.lo, hi).replace(/\s+$/, '');
  }

  // Spans of a pattern that captures nothing of its own.
  function collectSpans(text, re) {
    var out = [], m;
    re.lastIndex = 0;
    while ((m = re.exec(text)) !== null) {
      out.push({ index: m.index, match: m[0] });
      if (m.index === re.lastIndex) re.lastIndex++;
    }
    return out;
  }

  function collect(text, re) {
    var out = [], m;
    re.lastIndex = 0;
    while ((m = re.exec(text)) !== null) {
      out.push({ value: m[1].trim(), index: m.index, match: m[0] });
      if (m.index === re.lastIndex) re.lastIndex++;
    }
    return out;
  }

  // Like collect, but for a pattern whose number arrives in two pieces: the
  // halves are joined as text, before any parsing, so "1" + "8.75" is read as
  // the one number 18.75 rather than arithmetic on two.
  function collectPair(text, re) {
    var out = [], m;
    re.lastIndex = 0;
    while ((m = re.exec(text)) !== null) {
      // Both halves kept beside the joined value: the real-digit rule has to
      // see them separately, or "$1 O.SO" passes on the strength of the 1 and
      // joins a confirmed digit to a guessed one.
      // `first` is where the first half starts: m[0] opens with the `$` and
      // spaces, and the half starts with a digit or its stand-in.
      out.push({ value: m[1].trim() + m[2].trim(), index: m.index, match: m[0],
                 halves: [m[1].trim(), m[2].trim()], split: true,
                 first: m.index + m[0].indexOf(m[1]) });
      if (m.index === re.lastIndex) re.lastIndex++;
    }
    return out;
  }

  /* ---------- time and distance ---------- */

  // "34 min (3.6 mi) total", "1 hr 4 min (26.1 mi)", "23 min (8.4mi) trip".
  // The distance group is optional so a time with no miles still registers.
  // The minute unit has to be spelled out. It was once allowed to be a bare
  // "m", and on a map full of street names that turns any two letters into a
  // journey: "ZIM" out of the road texture became a 21-minute leg, which is
  // enough to make a screen with no offer on it look like an offer. The "i" may
  // still be a lookalike, because that is one guess inside a confirmed word.
  /* A leg's two numbers sit side by side, and the card decides which comes
   * first. This used to read time-then-distance only, because that is what the
   * older card printed. The card this driver is mostly shown now prints the
   * other way round - "8.0 mi + 25 min" - and against that LEG matched the
   * minutes alone: 142 of 604 cards on file came out with a time and no
   * distance, and the whole per-leg machinery went past them.
   *
   * It is not only the parse that suffers. accumulate.py matches a leg to a
   * slot on EITHER its time or its distance agreeing, and a leg with no
   * distance has only the one signal. One frame misreading the minutes lines up
   * with nothing, the window resets, and the same card is filed again.
   *
   * So the rule is adjacency in EITHER order, and the glue is the card's own
   * bullet: at least one non-space non-word glyph, at most three. Measured over
   * the 604, every distance-then-time pair on file is joined by punctuation,
   * never by a bare space - a bare space is two things next to each other
   * rather than one printed line. Brackets are excluded because a distance the
   * card closed a bracket on belonged to what came before it. */
  /* A distance followed by the map's charger badge is the badge's, not the
     job's: "4 mi from fast charger". Written once, for LEG and LONE_MILES both.
     It was `(?!\s*from)` in each, which refuses ANY word beginning "from" - and
     an Uber Eats card prints the merchant on the line under its distance, so
     an Est. delivery card from `From The Earth Brewing` lost its distance. The
     badge is the only thing that follows a distance and "from" in the owner's
     6,657 frames and stored texts or the corpus: 476 readings, every one
     `from f...`, never a capital F. See NOT_THE_CHARGER in offer_parser.py. */
  var NOT_THE_CHARGER = '(?!\\s*from\\s+f)';
  /* A whole hour, printed with no minutes: Uber's `1 hr (21.1 mi) total`. LEG
     wanted minutes after every hour unit, so a card taking exactly an hour had
     no leg at all, on every frame, and never reached the journal: five such
     cards among the rig's 400 kept unread pictures (20 Oct-12 Nov). Only the
     unit `hr`/`hrs` with the bracket straight after it, and findLegs keeps
     the leg only with a real-digit hour that is a number and the distance in
     the bracket. See HOUR_ONLY in offer_parser.py. */
  var HOUR_ONLY = '(?:(?<=hr)|(?<=hrs))(?=\\s*\\()';
  var LEG = new RegExp(
    '(?:(' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?)\\s*m(?:i|ile|iles)\\b' +
    '\\s*[^\\s\\w()]{1,3}\\s*)?' +                 // distance, then the card's bullet
    '(?:(' + DC + '{1,2})\\s*h(?:r|rs|our|ours)?\\s*)?' +   // optional hours, lookalikes too
    '(?:(' + DC + '{1,3})\\s*m[il1|]n(?:s|ute|utes)?\\b|' + HOUR_ONLY + ')' +   // ...or a whole hour
    // ...and the trailing distance is not a badge's. "20 min trip 4 mi from
    // fast charger": with the trip's own bracket lost to glare, the charger
    // badge's 4 miles sat six characters past "min" and was charged as the
    // trip. LONE_MILES has refused the badge since it was written; this
    // window did not. See NOT_THE_CHARGER.
    // ...and an Uber add-on's plus inside the bracket, "+14 min (+ 4.1 mi)":
    // without it every add-on card lost its store and destination. See LEG
    // in offer_parser.py.
    '(?:[^(\\d]{0,6}\\(?\\s*\\+?\\s*(' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?)\\s*m(?:i|ile|iles)\\b'
    + NOT_THE_CHARGER + '\\s*\\)?)?',
    'gi'
  );

  /* DoorDash's newer card: "3 stops (7.8 mi) · 30 min". LEG refuses a bracket
     as glue, so it matched "30 min" alone and the bracketed distance was an
     orphan - `shortATime`, never whole, on all 21 DoorDash offers of the
     12 Oct shift. The bracket is allowed only where it closes on the card's
     own word for the stops. Asked of the text just before a minutes token LEG
     found, hence the `$`. The Python twin, STOPS_LEAD, has the measurements. */
  var STOPS_LEAD = new RegExp(
    '[A-Za-z_]{0,3}ps\\s*\\(\\s*(' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?)'
    + '\\s*m(?:i|ile|iles)\\b\\s*\\)\\s*[^\\s\\w()]{1,3}\\s*$', 'i');
  // ...and how many stops the card says, as printed. Shown, never priced.
  var STOPS_COUNT = /(?:^|[^\d])(\d{1,2})\s*stops?\s*\(/i;

  /* An hour unit sitting immediately in front of a leg whose hours group
     matched NOTHING: `Thr 21min`. See findLegs, which refuses such a leg.

     JavaScript's `$` without the `m` flag is the end of the string and nothing
     else. The Python port has to spell this `\Z`, because THERE `$` also
     matches just before a trailing newline - written `$` on both sides, the
     ports disagree on any text handed straight to findLegs with a newline
     between the hour word and the minutes. parse() never reaches that case,
     having normalized the newlines to spaces first.

     `the` is in the list because the OCR puts it there - row 961's card reads
     `11.5 mi + 1hr 11 min` and two of its seven frames render the hour word
     that way, which kept an 11-minute reading and filed a 71-minute job at
     $49.36/hr. Measured before it was added: `the` sits in front of a minutes
     token twice in 5,491 frames, both on that row. See the Python port.

     Measured on the normalized text findLegs is actually handed: 23 legs
     refused across the owner's 5,491 frames and 0 of the corpus's 314. */
  var HOUR_UNREAD = /(?:h(?:r|rs|our|ours)[a-z]{0,2}|the)\.?[ \t]*$/i;

  /* A minutes token with no real digit, behind an hour whose number has one:
     `1hrO min`, DoorDash's "1 hr 0 min" with the zero an O (16 Oct; the one
     real offer of 100 unread pictures no other frame read). The hour already
     says the line is a duration, so what is left is DC's one lookalike inside
     a confirmed number - nothing the card did not print. The hour's own real
     digit, and its being a number, are findLegs' guards on every leg, asked
     straight after. The minutes slot of an hours-and-minutes duration is 0-59,
     so nothing past 59. Moves none of the journal's 12,735 texts (16 Aug-17
     Oct). See hour_vouches_for_minutes. */
  function hourVouchesForMinutes(hoursToken, minutes) {
    return hoursToken !== undefined && hoursToken !== null
      && minutes >= 0 && minutes < 60;
  }

  var ITEMS = new RegExp('(' + DC + '{1,3})\\s*items?\\b', 'i');

  /* What a card calls a leg of the journey. Uber labels every one — "away",
     "trip", "total" — and prints its distance beside its time.

     So a minutes-only token that also carries one of these words is a leg whose
     distance did not read, which is the damage legsShortADistance exists for.
     One WITHOUT a label is not a leg at all, and the card is full of them:
     "Avg. wait time at pickup 4 min" under the address, a promo chip's "15 min
     left", an ETA badge's "arrives in 9 min". Each became a third leg on a
     two-leg card and tripped the guard, which marked the whole distance
     untrusted and made rate() charge no mileage. On one real shift that was 67
     of the 70 three-leg cards and a third of every offer read.

     Deciding it on the card's own grammar rather than on a list of phrases that
     are not legs is what makes it hold for the next one. It also fails safe: a
     real leg that loses BOTH its label and its distance is read as not-a-leg,
     so the other legs' distance is charged instead of none at all — a cost too
     low rather than absent, the less optimistic of the two errors. */
  var LEG_TAIL = /\b(?:away|tr[il1|]p|tota?l|dropoff|drop\s*off)\b/i;

  /* The leg that is the drive to the pickup, which an Uber card labels "away".

     It is inside the total the rate is computed over and it should be: the
     driver spends those minutes and those miles whether or not the job is
     worth taking. It is kept apart because it is the only part of the journey
     that is not the JOB - the gap between where the car happens to be and
     where the work starts - and nothing downstream can separate it again once
     the legs have been summed.

     Deliberately exact, with none of the damage tolerance LEG_TAIL carries for
     "trip". A missed label records no split at all, which is a silence; a
     loose one would label the wrong leg and hand out a confident wrong
     distance between two jobs. See toPickup(), which is the rule this feeds. */
  var APPROACH_TAIL = /\baway\b/;

  /* The other way a leg says it is part of the journey: it printed a distance
     and the reader did not get it. Matched against the same tail LEG_TAIL sees,
     on a leg that came out with no distance.

     LEG_TAIL is a word list, and this driver's ride cards do not use those
     words. They label a leg with an ADDRESS — "12 min (8.1 mi) Oak Ln,
     Harrowen" — so both legs of a two-leg card count as travel only because
     they carry distances. The moment one loses its distance it drops out of the
     set legsShortADistance counts, the count falls to one, and the rule that
     exists for exactly this damage returns false. Measured: it fires on ONE of
     the driver's 604 cards, and on none of 1080 readings with a leg's distance
     broken.

     A bracket holding a digit is the distance still sitting on the card. It has
     to be the FIRST thing after the minutes, which is the whole difference
     between

         20 min (7.3 m1) trip                    <- the bracket is this leg's
         Avg. wait time at pickup: 1 min 9 mins (2.6 mi) Wedgemarsh Rd

     where a bracket appears in the wait line's tail too, but another leg's
     minutes come first. Searching the tail loosely instead fires on 43% of
     clean cards; anchored it fires on 3%, and every one of those is an "Add a
     delivery" card whose distance really is printed and really did not read.

     This is what a wait line, a promo chip and an ETA badge do not have, which
     is the objection the `travel` set was built to answer: they are followed by
     the next leg, and a leg begins with a word.

     Nothing is asked about what is INSIDE the bracket. Requiring a digit there
     sounds like a second belt and is a hole: the number is exactly what the
     damage removes, so "9 min (~ mi)" — the distance gone altogether — carries
     no digit to find. Measured over 3466 readings damaged four different ways,
     the digit clause halved what the rule caught, 2096 down to 1052, and bought
     nothing: both versions fire on zero of the 604 clean cards. */
  var LEG_LOST_MILES = /^[^\w(]{0,3}\(/;

  /* --- the shape a delivery card uses instead of a duration ---
   *
   * Uber states a journey as legs: "19 min (8.5 mi)". DoorDash does not state a
   * duration at all. It gives a deadline — "Deliver by 7:15 PM" — a distance on
   * its own, and the merchant. Three real cards off a driver's phone parsed to
   * nothing: no minutes, so no legs; no legs, so no miles; and with no minutes
   * the offer is incomplete, gets no verdict, and never reaches the journal.
   * Every DoorDash offer that driver was shown was invisible to the rig.
   *
   * The deadline is the honest denominator for one of these. It is not the
   * drive time — it is how long the job occupies the driver, waiting at the
   * counter included, which is what an hourly rate is supposed to divide by.
   *
   * Uber prints one too now: an Uber Eats "Early look" card reading "Est.
   * delivery 4:15 PM • 8.6 mi" where every Early look card in the owner's week
   * prints a duration, "27 min (7.3 mi) total". It parsed to a payout and a
   * distance with no deadline and no places, so it got no verdict and never
   * reached the journal; reworded to "Deliver by" the same card read 975 and,
   * at 945 against a $25 line and 30c a mile, $23.80/hr CLOSE CALL. So this
   * rule is widened rather than joined by a second one. The variants are the
   * ones this reader already makes of the same glyphs — the full stop after
   * "Est" lost or read as a comma, the space before PM lost, the colon read as
   * a dot. Not the "Delivery" badge, which prints no time; not a word that
   * only ends in "est" ("Fastest delivery"), which is the \b; and not any
   * other clock time: the only ones in the owner's week are the zone prompt's
   * "until 8:20 PM". See DELIVER_BY in offer_parser.py for the whole card.
   *
   * The fourth group is the distance Uber glues onto that line with its own
   * bullet, "4:15 PM • 8.6 mi" - not read as the distance (that is
   * LONE_MILES's question, and on this card it finds the same figure), only as
   * where the line ends, because both ends of the job are printed after it.
   * The decimal is optional because the reader drops it (row 92: `(7.7 mi)`
   * on one frame, `(77 mi)` on another). The glue is LEG's, one to three
   * glyphs, and measured on this card's own bullet in "Early look • Order in
   * progress": a glyph on 104 of the week's 110 readings, a bare space on 6 -
   * and a bare space is not glue, so that frame names no place and the
   * window's other frames name them. DoorDash never prints a distance there,
   * so the group is absent on every DoorDash card. No charger-badge lookahead:
   * the badge never follows a deadline, and what does is the merchant's name -
   * `From The Earth Brewing` cost the card both ends.
   *
   * The clock time itself is CLOCK_TIME, named so the Trip Planner's "Expected
   * by 4:18 PM" (PLANNER_EXPECTED) is read by the same glyph rule and not a
   * copy of it. See CLOCK_TIME in offer_parser.py.
   *
   * ...and "Est" with its E lost and a space read into the rest, `s t.
   * delivery 4:04 PM + 4.4 mi` (12 Oct, the E eaten by the clock icon): the E
   * optional, one space allowed inside `st`, still a whole word in front of a
   * clock time. Moves none of the journal's 12,735 texts (16 Aug-17 Oct). */
  var CLOCK_TIME = '(\\d{1,2})\\s*[:.]\\s*(\\d{2})\\s*([ap])\\.?\\s*m\\.?';
  var DELIVER_BY = new RegExp(
    '(?:deliver(?:ed|y)?\\s*by|\\b(?:e\\s?)?s\\s?t\\s*[.,]?\\s*delivery)'
    + '\\s*' + CLOCK_TIME
    + '(?:\\s*[^\\s\\w()]{1,3}\\s*(' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?)'
    + '\\s*mi(?:les?)?\\b)?', 'i');

  // A decimal point inside a distance token, either way OCR renders it. Kept
  // because the fact is lost the moment the string becomes a number: "10.0 mi"
  // and "10 mi" arrive at checkDistance identical, and only one of them may
  // have its decimal "recovered".
  var LONE_DECIMAL = /[.,]/;

  /* A distance with no leg around it. Only consulted when no leg was found, so
     it cannot double-count a ride card — and never the "4 mi from fast charger"
     badge, which is a fact about the map rather than about the job. */
  var LONE_MILES = new RegExp(
    '(?:^|[^\\d.])(' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?)\\s*mi(?:les?)?\\b'
    + NOT_THE_CHARGER, 'i');

  /* What kind of job the card is offering, from the words it prints rather
     than inferred from its numbers. The offers page split "Rides" from "Shop"
     on whether an item count had been read, which is a fact about the OCR and
     not about the job: 22 offers in one real recording ran at shopping speeds
     with no item count, and all 22 were filed as rides. */
  var SHOP_CARD = /\bshop\b[\s&+]*(?:and\s*)?\bdeliver/i;

  var PICKUP = /\bpick\s?up\b[\s:.-]*([\s\S]{2,60}?)(?=\s*\(\s*\d+\s*orders?\s*\)|\s+customer\b|\s+dropoff\b|\s+accept\b|\s+add\s+to\b|\s+decline\b|$)/i;

  /* ...except where the word is not a label at all. A ride card prints "Avg.
     wait time at pickup" under the pickup address, and that "pickup" was read
     as the delivery card's own anchor: what followed it — the rest of the card
     — went into the journal as where the job went. One real shift stored the
     phrase itself as a place twice, and stored `1 min 23 min (8.4 mi) trip
     Jamboreeton Blvd, Ivyhame` as another.

     Checked against the text before the match rather than with a lookbehind,
     which Safari did not have until 16.4. */
  var PICKUP_ALL = new RegExp(PICKUP.source, 'gi');
  var PICKUP_NOT_A_LABEL = /\b(?:at|time)\s*$/i;

  /* An address as these cards write one: a junction, or a street with a town
     after it. Deliberately narrow — a line that is not clearly a place is not
     stored, because a journal full of half-read map furniture is worse than one
     that cannot be searched by where an offer went.

     "A comma with a letter after it" was too narrow a definition of narrow.
     Over a real shift of 121 offers it admitted `a we, a oo 1 we, a in i ie. a
     ; . a ae eS My on - J ee ae` — sludge off the map behind the card, stored
     and then shown on the offers page as where the job went. A comma is not
     evidence. A street word is, a junction between two named things is, and so
     is a town: a capitalised word of three letters or more after the comma.

     Three patterns rather than one alternation, because the town test is the
     only one that cares about case and a single regex would need the `i` flag
     for the street words — which is how the capital that makes ", Tellmoor"
     evidence and ", a oo" not would have been thrown away. */
  var STREET_WORD = 'st|street|rd|road|ave|avenue|blvd|bivd|pkwy|parkway|dr|drive|'
    + 'ln|lane|way|ct|court|hwy|highway|pl|place|ter|terrace|cir|circle|trce|'
    + 'trail|trl|spgs|springs|county';
  var PLACE_STREET = new RegExp('\\b(?:' + STREET_WORD + ')\\b', 'i');
  var PLACE_JUNCTION = /[A-Za-z]{3}.*\s&\s.*[A-Za-z]{3}/;
  var PLACE_TOWN = /,\s*[A-Z][A-Za-z]{2,}/;
  var PLACE_WORD = /[A-Za-z]{3}/;
  // The last line of an address the card wrapped: its last word and its town.
  // See theRouteLine.
  var PLACE_LAST_LINE = new RegExp('^[A-Za-z]{1,4}\\s*' + PLACE_TOWN.source);

  /* Words a card puts near a place that are not part of its name.

     `total` is among them because a shop card prints "34 min (3.6 mi) total"
     and the merchant's name straight after it, so the leg tail begins with the
     word: 5 of one shift's addresses were stored as "total Five Guys (3450 Vosk
     Pkwy. NW)". */
  var PLACE_JUNK = /^(?:pickup|dropoff|customer|accept|decline|add\s+to\s+route|deliver(?:ed|y)?\s*by.*|verified|exclusive|guaranteed|tota?l|away|trip)\b[\s:.-]*/i;

  /* ...and where a place *ends*. PLACE_JUNK only ever trimmed a prefix, so
     every word the card printed after an address rode along with it into the
     journal. The commonest by far is Uber's own "Avg. wait time at pickup",
     which sits directly under the pickup address: it was on 25 of one shift's
     60 stored places, and what the offers page showed was `Vosk Pkwy NW,
     Ivyhame Avg. wait time at pickup; Belvan Rd, Harrowen`.

     A pipe ends one too. It is never in a street name and it is what the card's
     own dividers and its bottom icon row come back as.

     The charger badge is spelled out separately because it is the one entry
     here that is a word STEM. Inside the \b(?:...)\b group, "fast\s*charg"
     can never match "fast charger": the closing boundary would have to fall
     between "charg" and "e", and there is no boundary there. So the one badge
     this stopper was written for walked straight past it, and the address kept
     a charger advert stapled to its end. Three of one shift's 210 cards.

     `matching` is Uber Eats' "Matching may take longer" chip under the
     destination. Where the town did not read nothing stopped it, and row 6 of
     the owner's week was journalled with its dropoff as `Hwy NW &N @ Matching
     may take longer`; riding along, it made destinations on six rows too long
     to keep. `match` is the same card's accept button, which `accept` is on
     every other card. `includes` and `early look` are the rest of that card's
     furniture - "Includes expected tip", which `included` never matched, and
     the badge - which a reader that scrambles the line order would have
     stored as the town's second name. See PLACE_TAIL in offer_parser.py for
     what the chip had been doing to the seam below. */
  var PLACE_TAIL = /(?:\||\bfast\s*charg|\b(?:avg|wait\s*time|add\s+to\s+route|accept|decline|verified|exclusive|guaranteed|includ(?:ed|es)|customer|dropoff|orders?|match(?:ing)?|early\s*look)\b)/i;

  /* The commonest delivery card puts BOTH ends of the job after one total leg:
   *
   *   27 min (7.3 mi) total  Rick's Hotwings (Tellmoor)  Holby Place Dr NW &
   *   Marlestock Pl NW, Ivyhame
   *
   * There is no "Pickup" label to anchor on and only one leg, so the leg-tail
   * rule picked the whole thing up as ONE place — 71 characters of merchant and
   * address together, which the 60-character cap then threw away entire. Both
   * ends of the job, lost to a length check, on 53 of one shift's 210 cards.
   *
   * The card's own grammar separates them: Uber prints the merchant with its
   * branch in brackets and where the job goes after that, so the closing
   * bracket is the seam.
   *
   * 40 inside the brackets rather than 34, measured. `Wendy's (3442 Osbert W.
   * Tallett Parkway N.W.)` is 35 and `Olive Garden (Osbert W Tallett Pkwy NW &
   * Wilbert Ct)` is 37, and on the driver's own 272-card export those two were
   * the only cards the limit touched: both stored NOTHING, because the seam was
   * one character out of reach and the whole piece then failed the length check
   * below. */
  var PLACE_MERCHANT = /^(.{2,44}?\([^)]{2,40}\))\s*(.{4,})$/;

  /* The other seam, for the cards that write no brackets.
   *
   * Uber's second layout puts the merchant and the destination on one line with
   * nothing but a map-pin icon between them, and the camera turns that icon into
   * whatever it likes — `7`, `9`, `©`, or nothing at all. There is no character
   * to split on. What there IS, on 13 of the 15 cards this went wrong on, is a
   * JUNCTION: the destination is `<street> & <street>` and the merchant is not.
   *
   * Exactly one junction, or nothing: see where this is used. A piece with two
   * of them is one the parser cannot read, not one to guess at.
   *
   * Capitalised words only, and at most four each side, so this anchors on a
   * street name rather than on the first ampersand in a line of icon sludge. */
  // Not from a capital with a capital before it: the same seam, found from the
  // capital before. See PLACE_JUNCTION_AT in offer_parser.py.
  var PLACE_JUNCTION_AT = /(?<![A-Z])(?:[A-Z][A-Za-z'.]*\s+){0,3}[A-Z][A-Za-z'.]*\s*&\s*(?:[A-Z][A-Za-z'.]*\s+){0,3}[A-Z][A-Za-z'.]*/g;

  /* The longest thing that may be stored as one place. Named because two rules
   * consult it: `keep` refuses anything over it, and the junction seam only
   * looks for a seam in a piece that is over it. */
  var MAX_PLACE = 60;

  /* ...and how many of them one card may hold.
   *
   * Named here because it is named in the Python port, where its own comment
   * says why: "the accumulator and the journal both cap their own collections
   * at the same number and three copies of it is three chances to disagree
   * about what a card can hold". This side had the fourth copy, as a bare `4`
   * at the end of findPlaces, where nothing could see it disagree.
   *
   * It is not only a display cap. `journal.py:content_of` folds the places
   * tuple into the fingerprint that decides whether a new reading SUPERSEDES
   * an older one, so a rig keeping five places and a phone keeping four make
   * two different fingerprints for the same physical card — and the card stops
   * being recognised as the same card. */
  var MAX_PLACES = 4;

  /* ...and an address ends at its town. Nothing on the card marks the end of
   * one, which is what left "Lakeview Ter & Windmill Dr, Dorvan ill" in the
   * journal — the "ill" is the bottom icon row. A comma, a capitalised name or
   * two, and that is the whole address.
   *
   * The possessive is allowed because a card does not always end on a town:
   * "1min (0.2 mi) Ruswold Road, Johnny's Hideaway" ends on the venue, and a
   * rule stopping at the first capitalised word cut it to "Ruswold Road,
   * Johnny". Lower case still ends it, which keeps the icon row out.
   *
   * ...and "a capitalised name or two" took its second name from the NEXT
   * LINE, because normalize() joins the reader's lines with a space. One frame
   * of the rig's Jimmy John's snap on 8 October caught the Accept button under
   * the card as `Pverel 8) 4 P`, and the dropoff went to the journal as
   * `Gloamwood Pkwy SE, Solvane Pverel`. So the second name is its own group,
   * and findPlaces asks where the reader put it: an address that has reached
   * its town does not take a name that begins the next line unless that line
   * is address-shaped by looksLikeAPlace. A town that wraps survives it
   * because its second line is a place word: `Sequoia Cir SE, Garlow` /
   * `County`, and "Springs" on 56 of the 137 readings that print `, Gorrel
   * Springs`.
   *
   * ...and where the town did not follow its comma - icon-row scraps between,
   * `..., 28 kt Tellmoor` - the scraps come out first (townPastScraps), so two
   * readings of one address are one place and not a two-stop route on the
   * offers page. See PLACE_ENDS_AT_TOWN in offer_parser.py for the week's
   * measurement. */
  var PLACE_TOWN_NAME = "[A-Z][A-Za-z]+(?:'s)?";
  var PLACE_ENDS_AT_TOWN = new RegExp(
    '^(.*?,\\s*' + PLACE_TOWN_NAME + ')(\\s+(' + PLACE_TOWN_NAME + '))?\\b');

  /* The card's bottom bar — a row of icons — comes back as one and two
     character scraps: `Tellmoor 4`, `Harrowen %`, `Ivyhame ¥`, `Tellmoor 2c 4`.
     Two lists, not one: `S Main St NW` starts with a real single letter and
     `Chick-fil-A (2555 Dorvan Highway) s` ends with a false one. Length is the
     test rather than shape — "Papa John's Store 3317" ends in a number that
     belongs to it, and four characters is not a scrap. */
  var PLACE_TRAIL_KEEP = ['nw', 'ne', 'sw', 'se', 'st', 'rd', 'dr', 'ct', 'ln', 'pl', 'ga'];
  var PLACE_LEAD_KEEP = PLACE_TRAIL_KEEP.concat(['n', 's', 'e', 'w']);
  // ...a compass point only as a capital: a lowercase n, s, e or w alone in
  // front is the route line's dot (the 12 Nov card's "s <Name> Blvd SW & ...").
  // See PLACE_LEAD_COMPASS_SLIP in offer_parser.py.
  var PLACE_LEAD_COMPASS_SLIP = ['n', 's', 'e', 'w'];
  function leadScrap(token) {
    return scrap(token, PLACE_LEAD_KEEP) || PLACE_LEAD_COMPASS_SLIP.indexOf(token) >= 0;
  }
  var PLACE_EDGE = /^[^0-9A-Za-z]+|[^0-9A-Za-z]+$/g;
  var PLACE_STOP = /\b(?:accept|decline|verified|exclusive|guaranteed|add\s+to\s+route|\d+\s*mi\b)/i;
  var AFTER_DEADLINE_STOP = /\d|\b(?:accept|decline|pickup|customer|dropoff)\b/i;

  /* "Deliver by 7:15 PM" as minutes since midnight, or null. */
  function findDeadline(text) {
    var m = text.match(DELIVER_BY);
    if (!m) return null;
    return timeOfDay(m[1], m[2], m[3]);
  }

  /* CLOCK_TIME's three groups as minutes since midnight, or null. The one place
     a 12-hour clock becomes a number: the delivery deadline and the Trip
     Planner's "Expected by" both come through here. See time_of_day. */
  function timeOfDay(hour, minute, half) {
    hour = parseInt(hour, 10);
    minute = parseInt(minute, 10);
    if (!(hour >= 1 && hour <= 12) || minute > 59) return null;
    hour = hour % 12;
    if (half.toLowerCase() === 'p') hour += 12;
    return hour * 60 + minute;
  }

  /* How long is left, wrapping across midnight. A deadline already past is not
     a short job, it is a stale card. */
  function minutesUntil(deadline, nowMinutes) {
    if (deadline === null || deadline === undefined) return null;
    if (typeof nowMinutes !== 'number' || !isFinite(nowMinutes)) return null;
    var left = deadline - nowMinutes;
    if (left < 0) left += 24 * 60;
    return left;
  }

  /* Where the job goes, as the card writes it. Never invented — three anchors,
     each something the card actually prints. */
  /* Is this an address, or is it the map it was printed on? */
  function looksLikeAPlace(value) {
    value = String(value || '');
    if (!PLACE_WORD.test(value)) return false;
    return PLACE_STREET.test(value) || PLACE_JUNCTION.test(value)
      || PLACE_TOWN.test(value);
  }

  /* One address, with the card's furniture taken off both ends.

     An anchor says where a place *starts*; nothing on the card says where it
     stops, so what got stored was the address plus whatever the layout printed
     next to it. See PLACE_TAIL.

     Parentheses survive on purpose, and the Pi's port never trimmed them
     either: a branch address is printed inside them — "Dollar General (925
     Merlah Rd Nw)" — so taking the closing one off leaves a dangling open
     bracket and a name that reads as truncated, and the two ports would store
     the same merchant under two different strings. */
  /* Is `at` inside a bracket the card opened and closes again?
   *
   * A merchant's branch address is bracketed and wraps across two lines; the
   * crop takes the card's own border with it and the border comes back as a
   * pipe at the head of the continuation line. So a pipe between a `(` and its
   * `)` is the frame's edge, not a divider between two places. The bracket has
   * to CLOSE: an unclosed one is as often a `(` the camera made out of sludge,
   * and that must not switch the stopper off for the rest of the string.
   * Measured on a real frame of this driver's — `22min(@smi total a / Asian
   * Garden a / . | I Elderberry Dr NW & ...` — the loose version stores
   * `'(@smi total a Asian Garden'` as a place. The Python twin is
   * rpi/offer_parser.py's `_inside_a_bracket`. */
  function insideABracket(value, at) {
    var open = 0, close = 0, i;
    for (i = 0; i < at; i++) {
      if (value.charAt(i) === '(') open++;
      else if (value.charAt(i) === ')') close++;
    }
    return open > close && value.indexOf(')', at) >= 0;
  }

  /* Is the pipe at `at` the card's route line, at the head of a line that
   * finishes the place above it? An Uber Eats card draws a line down its left
   * edge from the pickup's dot to the destination's, and the reader returns
   * it as a pipe at the head of whichever lines it crosses. Where that line
   * starts a place it is a divider, as it always was; where it finishes one it
   * is the drawing - the merchant's bracketed branch (`Los Portales Mexican
   * Restaurant` / `| (Dorvan)`, which split there read the branch fused to the
   * destination as the PICKUP), or the address's last word and
   * its town wrapped onto the line below (`| NE, Ashenhaven`, which split there
   * was published as the DROPOFF on rows 61, 277 and 309). See
   * _the_route_line in offer_parser.py. */
  function theRouteLine(value, at) {
    var rest = value.slice(at + 1).replace(/^\s+/, '');
    if (rest.charAt(0) === '(') return rest.indexOf(')') > 0;
    return PLACE_LAST_LINE.test(rest);
  }

  /* Is the pipe at `at` part of the card's drawing rather than a divider? One
     question, asked by both the stopper and the split, so the two cannot
     disagree about which pipes end a place. */
  function aBorder(value, at) {
    return insideABracket(value, at) || theRouteLine(value, at);
  }

  /* Cut a place at the first stopper, with the card's border marks removed.
   *
   * `split(PLACE_TAIL)[0]` was what this replaced, and it cannot tell a
   * border from a divider, because split does not say where the match was.
   *
   * The flags come off PLACE_TAIL rather than being written out again: it is
   * one regex, and a second statement of its flag set is a second place to
   * get it wrong. (The corpus does catch the drift — dropping the `i` fails
   * three `places` cases — so this is hygiene, not a hole.) The `g` already
   * there is taken off first: `new RegExp(source, 'gg')` throws, and this
   * runs at parse time on every page, so PLACE_TAIL gaining a `g` one day
   * would be a blank screen rather than a wrong place. */
  function cutAtTail(value) {
    var flags = PLACE_TAIL.flags.replace(/g/g, '') + 'g';
    var re = new RegExp(PLACE_TAIL.source, flags), out = '', at = 0, m;
    while ((m = re.exec(value)) !== null) {
      if (m[0] === '|' && aBorder(value, m.index)) {
        out += value.slice(at, m.index);
        at = m.index + m[0].length;
        re.lastIndex = at;
        continue;
      }
      return out + value.slice(at, m.index);
    }
    return out + value.slice(at);
  }

  /* The first pipe that divides two places, or -1.
   *
   * The pipe split this feeds stays exactly as it was for every card with a
   * real divider — it was added for a disagreement between the phone and the
   * rig on 21 of 309 cards, and this must not undo it. */
  function dividerBar(value) {
    var at = value.indexOf('|');
    while (at >= 0) {
      if (!aBorder(value, at)) return at;
      at = value.indexOf('|', at + 1);
    }
    return -1;
  }

  /* A `)` with nothing opening it: half of one field welded onto another.
   *
   * Nothing here can say where the seam was, so the place is refused rather
   * than repaired. Repairing it — cutting everything up to the stray `)` —
   * was tried and measured on this driver's week: the stray sits past
   * position 20 on 7 of them, where it is icon-row sludge rather than a seam,
   * and `'McTavish Cir & Merrick Dr, . . Harloweville s ED) 5-10 bags'`
   * becomes `'5-10 bags'`.
   *
   * ONE DIRECTION ONLY, and this is the line a reader will want to
   * symmetrise. An unmatched `(` is the ordinary end of the 130-character leg
   * window landing inside a merchant's bracket, and refusing those costs 29
   * of the 500 dropoffs and 8 of the 1,080 pickups this parser reads off the
   * owner's 1,166-offer week — clean addresses, every one: 'Pondfield Ct &
   * Pondfield Walk, Harrowen', 'Lonely Mountain Dr SE, Ivyhame'. Measured, by
   * making it symmetrical and counting. Do not.
   *
   * It took a `mark` argument so it could be asked about `(` too, and no
   * caller in either port ever passed one: the whole reversed-string half was
   * a branch no input could reach, standing there as an invitation to do the
   * thing the paragraph above says not to. The Python twin is
   * rpi/offer_parser.py's `_closes_what_it_never_opened`. */
  function closesWhatItNeverOpened(value) {
    var depth = 0, i, ch;
    for (i = 0; i < value.length; i++) {
      ch = value.charAt(i);
      if (ch === '(') depth++;
      else if (ch === ')') {
        if (depth === 0) return true;
        depth--;
      }
    }
    return false;
  }

  /* One token of the icon row or the map's edge: nothing but marks, or one or
     two characters that are not in `keep`. */
  function scrap(token, keep) {
    var core = String(token).replace(PLACE_EDGE, '');
    return !core || (core.length <= 2 && keep.indexOf(core.toLowerCase()) < 0);
  }

  /* `value` with the scraps between its last comma and what follows taken
     out, where what comes before that comma is an address - a merchant's
     line has commas in it too: row 397's `Come-N-Get It 1 ' , ' Fold Ridge Dr
     NE & ...` lost its street to a "town" called Fold Ridge. Asked by
     endsAtTown only when the town did not follow the comma. See
     _town_past_scraps in offer_parser.py. */
  function townPastScraps(value) {
    var comma = value.lastIndexOf(',');
    if (comma < 0 || !looksLikeAPlace(value.slice(0, comma))) return value;
    var words = value.slice(comma + 1).split(/\s+/).filter(Boolean);
    while (words.length && scrap(words[0], PLACE_TRAIL_KEEP)) words.shift();
    return value.slice(0, comma) + ', ' + words.join(' ');
  }

  function trimPlace(value) {
    // The front first, and the tail after. Order matters: a pipe ends a place,
    // but `oN | Vosk Pkwy NW, Tellmoor 'a` is a pipe with the sludge on the
    // *near* side of it, and cutting there first threw the address away and
    // kept the "oN".
    var parts = String(value || '').split(/\s+/).filter(Boolean);
    for (;;) {
      while (parts.length && leadScrap(parts[0])) parts.shift();
      // Two prefixes happen — "total Pickup Papa John's" — and the second is
      // only at the front once the first has gone.
      var shorter = parts.join(' ').trim().replace(PLACE_JUNK, '')
        .replace(/^[\s.,\-;:|]+|[\s.,\-;:|]+$/g, '').split(/\s+/).filter(Boolean);
      if (shorter.join(' ') === parts.join(' ')) break;
      parts = shorter;
    }
    parts = cutAtTail(parts.join(' ')).split(/\s+/).filter(Boolean);
    while (parts.length && scrap(parts[parts.length - 1], PLACE_TRAIL_KEEP)) parts.pop();
    return parts.join(' ').replace(/^[\s.,\-;:|]+|[\s.,\-;:|]+$/g, '');
  }

  /* A run of two or more symbols in a place's name is a script the reader
     has no letters for: a store's Chinese characters read "#@%&" on the
     owner's 17 Nov evening. Taken out; a lone "&", an apostrophe, a bracket,
     a hyphen, a point, a slash, a comma and "#12" stay. Display only. The
     Python twin, symbol_runs_out, has the measurement. */
  var SYMBOL_RUN = /\s*[!"#$%&*+:;<=>?@\[\]\\^_`{|}~©®°¢£¥§¤«»¬±¶•]{2,}\s*/g;
  function symbolRunsOut(value) {
    return value ? value.replace(SYMBOL_RUN, ' ').trim() : value;
  }

  /* A name the card put a bracket after - "Kroger (Merlah Square)", "GoPuff
   * (Drive)". That is how these cards write a shop, and it is the one thing
   * that distinguishes the place a job STARTS from the place it ENDS. */
  var PLACE_IS_A_SHOP = /\([^)]{2,40}\)\s*$/;

  /* A cross-street corner with its town, "<street> & <street>, <town>", and
     no bracket before the town: Uber's way of printing where a delivery ENDS
     (the store is a name, often "Store (n street)", whose bracket may hold an
     "&" of its own). The Python twin is CORNER_PLACE; see cornerEnds. */
  var CORNER_PLACE = /^[^()&,]*[A-Za-z][^()&,]*&[^()&,]*[A-Za-z][^()&,]*,[ \t]*[A-Za-z]/;

  /* `ends` with every corner (CORNER_PLACE) marked the trip's end, 1, on an
     Uber DELIVERY card: one whose leg is a "total" ("24 min (3.6 mi)
     total"), which a ride card never prints. The owner, 20 Oct 20:44: the
     card's store line lost by the reader, its only place "<Del Lago> Cir NW &
     <Ellison> Lakes Dr NW, Tellmoor" was taken as the pickup — on an Uber
     delivery card a corner is always the dropoff. So it is never the pickup
     there, and with no store read the pickup is null. A RIDE card's pickup IS
     a corner (the rider's), and it prints no total; DoorDash's stops card
     names its stores itself (findStores) and is not asked. The Python twin is
     corner_ends, and the measurement is there.

     Every other place's end is null there: a card that printed a "total" is
     never the two-leg layout (twoLegLayout refuses a total leg), and
     placeEndsOf says nothing off any other. So `ends` is only passed back
     when there is no total. */
  function cornerEnds(places, ends, totals) {
    if (!totals) return ends;
    return (places || []).map(function (p) { return CORNER_PLACE.test(p) ? 1 : null; });
  }

  /* Where the job ENDS, or null when the card did not say.
   *
   * The driver's own description: "the drop off locations will always pretty
   * much be someone's home address and not the restaurant". So the dropoff is
   * the last place the card named, unless that place is a shop, and unless the
   * card printed it at the START end - a shop being a name the card bracketed,
   * which is the card's own grammar rather than a list of chains. The bracket
   * is not the only thing that tells a start from an end any more: row 113 of
   * the owner's week is the bracket getting it wrong while the layout gets it
   * right. See placeEndsOf. Over 562 cards naming any place the last is a bracketed
   * shop on 9, every one a card where only the merchant read at all. */
  /* The card's own word for where a job starts. A place printed right after it
   * is a pickup however it is named - "@ Pickup Crumbl" - and brackets have
   * nothing to do with it. */
  // Between the label and the shop there is nothing but marks - "@ Pickup |",
  // "@ Pickup 3)". Between the label and a LATER leg's address there is always
  // a leg, and a leg is spelled with letters: "at pickup: 1 min 10 mins
  // (4.6 mi) N Vosk Pkwy NW". So "no letters in between" is the discriminator.
  var PICKUP_LABEL = /\bpick\s?up\b[^A-Za-z]*$/i;

  /* --- the address the card will not show you until you have taken the job ---
   *
   * 106 of the driver's 604 offer cards print "Customer dropoff" and no address
   * at all: Uber does not say where a delivery ends until it has been accepted.
   * That is 18% of every card the rig sees and it drives 39% of the pairs where
   * the stacking advice can say nothing. No parser reaches an address that is
   * not on the screen, so this reads the screen that comes AFTER the accept.
   *
   * The anchor is a two-letter state code followed by five digits. It is the
   * one part of a US address that is short, positional and CHECKABLE - "GA
   * 90727" is a state and a ZIP or it is not, where a street name misread by
   * one letter is still a perfectly plausible street name and nothing
   * downstream can tell. That checkability is the whole reason this is worth
   * doing: the alternative was sending the address to a geocoder, and a
   * geocoder returns a confident coordinate for "Daffodll Ln" as readily as for
   * the real one - a wrong distance wearing decimal precision. */
  var ZIP_RX = '[\\dOoQlIiSsBbZz]{5}';

  /* The fifty states, DC and the inhabited territories. A list, deliberately:
     the rule against phrase-lists is about lists that do not generalise to the
     next card. This alphabet is closed, national and older than the app, and it
     is doing the opposite job - it is here to REFUSE, so a misread lands on "no
     address" rather than on a confident wrong one. */
  var STATES = {};
  ('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS ' +
   'MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV ' +
   'WI WY DC AS GU MP PR VI').split(' ').forEach(function (s) { STATES[s] = true; });

  /* TOWN is the town's own words, named so the Trip Planner's "Harrowen, GA"
     line (PLANNER_TOWN) is held to the same idea of a town as this. */
  var TOWN = '[A-Za-z][A-Za-z.\'’-]*(?:\\s+[A-Za-z][A-Za-z.\'’-]*){0,3}';
  // ...and only where a word begins: every letter of a run was a start, each
  // re-reading the run to its end, n²/2. See ADDRESS in offer_parser.py for the
  // measurement and the one shape it could move a match on, which nothing on
  // file has.
  var ADDRESS = new RegExp(
    '(?<![A-Za-z])(' + TOWN + ')' +
    '\\s*,\\s*([A-Za-z]{2})\\s+(' + ZIP_RX + ')' +
    '(?:\\s*-\\s*[\\dOoQlIiSsBbZz]{4})?(?!\\d)', 'g');

  /* A house number and a street, shown and never decided on - but WORDS, not
     "anything but a comma". A card printing "28 min (11.2 mi) total 100
     Tullmont Ct" satisfies the loose version from the "28", and the driver is
     shown the offer's own arithmetic dressed up as a street name. And a
     house number starts a word: a name in front of the door, "Sal Os A 12 Elm
     Dr", is not "os A 12 Elm Dr" (see STREET in offer_parser.py). */
  var STREET = /(?<![A-Za-z0-9])([\dOoQlIiSsBbZz]{1,6}\s+[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z0-9.'-]+){0,4})\s*$/;

  /* Where a street stops and a town starts when the address did not say with a
     comma - the case to EXPECT, not the exception: a screen puts the street and
     the town on two lines and normalize joins them with a space. The USPS
     suffix abbreviations, a list for the same reason STATES is one. The
     optional trailing quadrant belongs to the street: "Morvaine Rd NW
     Tellmoor". */
  var STREET_SUFFIX = 'st|street|rd|road|dr|drive|ln|lane|ave|avenue|blvd|boulevard|ct'
    + '|court|way|pkwy|parkway|cir|circle|trl|trail|hwy|highway|ter|terrace'
    + '|pl|place|xing|crossing|sq|square|loop|run|walk|path|row|bnd|bend';
  var STREET_ENDS = new RegExp('\\b(?:' + STREET_SUFFIX + ')\\b'
    + '\\.?(?:\\s+(?:NW|NE|SW|SE|N|S|E|W))?\\s+', 'gi');

  /* Five characters as a ZIP that is in use, or null: fixDigits first, since
     "9O727" is this OCR's commonest confusion, and 00501 to 99950 is the range
     in use. One rule for findAddress and the Trip Planner's town line. See
     a_zip in offer_parser.py. */
  function aZip(token) {
    var digits = fixDigits(token);
    if (!/^\d{5}$/.test(digits)) return null;
    var code = parseInt(digits, 10);
    return (code >= 501 && code <= 99950) ? digits : null;
  }

  /* A single letter alone in front of a town is the icon row, not a word: "l
     Solvane", "j Gorrel Springs". PLACE_TOWN in advice.js tolerates exactly
     this, and the two have to agree about what a town is called or the same
     place read twice compares unequal to itself. */
  var CITY_JUNK = /^(?:[A-Za-z]\s+)+/;

  function findAddress(text) {
    if (!text) return null;
    text = normalize(text);
    var best = null, after = 0, m;
    ADDRESS.lastIndex = 0;
    while ((m = ADDRESS.exec(text)) !== null) {
      if (m.index === ADDRESS.lastIndex) ADDRESS.lastIndex++;
      var state = m[2].toUpperCase();
      // The ZIP gets fixDigits (see aZip). The state gets no such help - two
      // letters have no digits in them, and "6A" corrected to "GA" would be
      // inventing the one token that is here to refuse.
      var digits = aZip(m[3]);
      if (!STATES[state] || digits === null) continue;
      var city = m[1].replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, '')
                     .replace(CITY_JUNK, '');
      if (city.length < 3) continue;
      var cityAt = m.index;
      var before = text.slice(after, cityAt).replace(/\s+$/, '');
      if (before && before.charAt(before.length - 1) !== ',') {
        // ...unless the street named its own end. The LAST suffix in the group:
        // a town that contains one - "Gorrel Springs Rd Harrowen" - puts the
        // real break at the later of the two.
        var split = null, sm;
        STREET_ENDS.lastIndex = 0;
        while ((sm = STREET_ENDS.exec(m[1])) !== null) {
          split = sm.index + sm[0].length;
          if (sm.index === STREET_ENDS.lastIndex) STREET_ENDS.lastIndex++;
        }
        if (split !== null && m[1].length - split >= 3) {
          cityAt = m.index + split;
          /* CITY_JUNK here as well as on the comma path above. The icon row
             lands between the street and the town whichever way the address was
             punctuated, and this is the path the code itself calls "the case to
             expect". Stripped only there, "800 Garrest St NW l Solvane, GA
             90818" gave the town as "l Solvane", which PLACE_TOWN in advice.js
             cannot read at all - its junk allowance covers a single UPPERCASE
             letter, not a lowercase one - so area() returns no town and the
             geography goes silent on exactly the orders the scan rescues. */
          city = text.slice(cityAt, m.index + m[1].length)
                     .replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, '')
                     .replace(CITY_JUNK, '');
        } else {
          city = null;
        }
      }
      // From the end of the PREVIOUS address, never before it: a screen listing
      // two stops puts a ZIP between them, and a street search over the whole
      // head reaches back across it. Up to where the city starts, not where the
      // match does, so the half of the group that turned out to be the street is
      // still shown as one.
      var head = text.slice(after, cityAt).replace(/[\s,]+$/, '');
      var sme = STREET.exec(head);
      var street = sme ? sme[1].replace(/\s+/g, ' ')
                            .replace(/^[\s.,]+|[\s.,]+$/g, '') : null;
      // (Its quadrant read with a slip of the W mended: quadrantSlip.)
      street = quadrantSlip(street);
      var parts = [];
      if (street) parts.push(street);
      if (city) parts.push(city);
      // What to SHOW, as opposed to what to decide on. When the city could not
      // be trusted the driver still gets everything that was read - they are
      // looking at this to judge whether the scan worked, and "GA 90727" does
      // not tell them that. `city` stays null either way, so nothing downstream
      // treats the unsplit text as a town.
      var line = parts.length
        ? parts.concat([state + ' ' + digits]).join(', ')
        : m[0].replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, '');
      // The LAST one on the screen: a navigation screen shows where you are
      // going, and a pickup already made comes above it. Same reasoning as
      // findDropoff.
      best = { line: line, street: street, city: city, state: state, zip: digits };
      after = m.index + m[0].length;
    }
    return best;
  }

  /* --- the stops on Uber's Trip Planner ------------------------------------
   *
   * After an accept the driver can open Uber's Trip Planner: every stop of the
   * trip in order, each a block headed "Pickup • N order(s)" or "Dropoff • N
   * order(s)", then a name, "Expected by 4:18 PM", and - while the block is
   * open - "Address", a street line and a "Town, ST" line. No ZIP, so
   * findAddress refuses it, and should: the ZIP is what makes its answer
   * refusable in free text. An address is taken here only where the app
   * labels one, inside a block the app headed as a stop, so free text off a
   * map is no closer to the panel than it was.
   *
   * The header is the recogniser: over the owner's week, 6,657 frames and
   * stored texts, none carries one; the 367 that carry an order count all have
   * it in brackets, DoorDash's "Wasabi (2 orders)". The glue is the app's
   * bullet, read as a glyph ("Dropoff-1 order" on the rig's own reading) or
   * lost, and never a bracket - or read as one lone letter, the misreading
   * this reader is on record making of a mark that size. See the
   * same section of offer_parser.py for the measurements behind each rule. */
  /* ...and the phone's edge in front ("x Pickup +1 order x"), or Dropoff's
     first letter lost ("ropoff - 1 order"): the owner's reads of 22 Oct. The
     kind is told by the first letter, so only Dropoff's may go. See
     PLANNER_STOP in offer_parser.py. */
  var PLANNER_EDGE_WORD = '(?:[A-Za-z]{1,2}[^A-Za-z0-9\\s]{0,2} )?';
  // With the edge word in front, the one-word form only: "Wa Pick up 1 order"
  // is Uber's pickup screen's button.
  var PLANNER_STOP = new RegExp('^[^A-Za-z0-9]{0,3}(?:[A-Za-z]{1,2}[^A-Za-z0-9\\s]{0,2} (?=pickup|d?ropoff))?'
    + '(pick ?-?up|d?rop ?-?off) ?'
    + '(?:[^\\w\\s()]{0,3}|[A-Za-z]) ?'
    + '(' + DC + '{1,2}) ?orders?\\b', 'i');
  var PLANNER_EXPECTED = new RegExp('\\bexpected\\s*by\\s*' + CLOCK_TIME, 'i');
  /* The phone's edge in front of a label: "us Address" and "MU View details"
     on a whole-screen read of 22 Oct, the cloth and the bezel beside them. One
     or two letters, a mark or two, then a space may stand in front of the
     label word. See PLANNER_EDGE_WORD in offer_parser.py. */
  var PLANNER_ADDRESS = new RegExp('^[^A-Za-z0-9]{0,3}' + PLANNER_EDGE_WORD + 'address\\b', 'i');
  /* The label misread, on the driver's planner on shift: the dropoff's came
     back "Addres", the block had no label, and the stop lost its street - the
     held order kept the card's corner as its end and GPS arrival never armed.
     So the label is also the word one edit from "Address" ("Addres", "Adress",
     "Addreess", "Addross"), but only alone on its line with the screen's
     furniture at its ends; PLANNER_ADDRESS keeps the exact word's reach. See
     _planner_label in offer_parser.py. */
  function oneEdit(a, b) {
    if (a === b || Math.abs(a.length - b.length) > 1) return false;
    if (a.length > b.length) { var x = a; a = b; b = x; }
    var i = 0;
    while (i < a.length && a[i] === b[i]) i++;
    return a.slice(i + (a.length === b.length ? 1 : 0)) === b.slice(i + 1);
  }
  function plannerLabel(line) {
    if (PLANNER_ADDRESS.test(line)) return true;
    return oneEdit(line.replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9]+$/g, '').toLowerCase(), 'address');
  }
  /* The country after the ZIP: ", US", " USA", ", United States", at the END
     of a line after a ZIP and nowhere else. The owner's snap of 24 Oct printed
     a pickup's door as "800 <Name> Street Northwest, Solvane," over "GA 90818,
     US", and the ", US" left no line under the label a town line: the stop
     lost its street, town and ZIP and the pickup was never pinned ("no house
     number"). The app's furniture, not the place's, so it goes. Capitals as
     printed. See PLANNER_COUNTRY in offer_parser.py. */
  var PLANNER_COUNTRY = '(?:\\s*,?\\s*(?:USA|US|United States))';
  // A bare ZIP on a line of its own, the end of a town line the screen wrapped,
  // and the country after it or none.
  var PLANNER_ZIP_LINE = new RegExp('^(' + ZIP_RX + ')(?: ?- ?' + DC + '{4})?' + PLANNER_COUNTRY + '?$');
  // The country alone after a town line's ZIP: not the scroll bar's mark. See
  // plannerAddress.
  var PLANNER_COUNTRY_TAIL = new RegExp('^' + PLANNER_COUNTRY + '$');
  var PLANNER_TOWN = new RegExp('^[^A-Za-z]{0,3}(' + TOWN + ') ?, ?([A-Za-z]{2})\\b ?(.*)$');
  /* ...and the comma read as a full stop ("<Town>. GA", the same planner) or
     lost ("Harrowen GA"): taken only with every word of the town capitalised,
     the state two capitals and not "NE" (a street's quadrant far more often
     here), and the line opening on a letter, never a short house number. See
     PLANNER_TOWN_LOOSE in offer_parser.py. */
  var PLANNER_TOWN_LOOSE = new RegExp('^[^A-Za-z0-9]{0,3}([A-Z][A-Za-z\'’-]*(?:\\.?\\s+[A-Z][A-Za-z\'’-]*){0,3})'
    + '(?: ?\\. ?| )([A-Z]{2})\\b ?(.*)$');
  var PLANNER_ZIP = new RegExp('^(' + ZIP_RX + ')(?: ?- ?' + DC + '{4})?(?![0-9A-Za-z])');
  // A line's furniture off both ends; a full stop is kept, "Pat Q." being how
  // the app writes a name.
  var PLANNER_EDGE = /^[^A-Za-z0-9]+|[^A-Za-z0-9.]+$/g;
  // One letter after the street's suffix: where a quadrant goes, and where the
  // screen's edge leaves a mark. See plannerAddress.
  var PLANNER_LONE_LETTER = new RegExp('\\b(?:' + STREET_SUFFIX + ')\\.? ([A-Za-z])$', 'i');
  // ...and one letter after the street's two-letter quadrant, where nothing of
  // a street's stands: "<n> S <Name> Dr Sw a" on the 17 Oct planner. See
  // PLANNER_QUADRANT_LETTER in offer_parser.py.
  var PLANNER_QUADRANT_LETTER = /\S (?:NW|NE|SW|SE) ([A-Za-z])$/i;
  // Whether the stop's "Address" label carries the scroll bar's mark after the
  // word ("Address E"). See _planner_label_tail.
  function plannerLabelTail(labelLine) {
    var m = PLANNER_ADDRESS.exec(labelLine || '');
    return !!(m && labelLine.slice(m[0].length).trim());
  }
  // "Pl" read as "P" or "PI" at the end of the street. See PLANNER_PL_SLIP
  // in offer_parser.py.
  var PLANNER_PL_SLIP = / (?:P|PI|P1|P\|)$/;
  var STREET_TYPE_WORD = new RegExp('^(?:' + STREET_SUFFIX + ')$', 'i');
  // A unit after the street, ", STE 120", ", Suite 120", ", Ste. 120",
  // ", Unit 4", ", Apt 2B" or "#120": it goes and the street stands (the
  // owner's planner of 21 Oct, 13:57). See PLANNER_UNIT in offer_parser.py.
  // ...and "Hwy Suite 110" (no comma) and "Pkwy, 140" (a bare number), the
  // owner's batch of 23 Oct. See PLANNER_UNIT in offer_parser.py.
  var PLANNER_UNIT = new RegExp('(?:\\s*,\\s*(?:ste|suite|unit|apt)\\b\\.?\\s*#?|\\s+(?:ste|suite)\\b\\.?\\s*#?'
    + '|\\s*,?\\s*#|\\s*,\\s*(?=\\d{1,5}$))\\s*'
    + '(?:[A-Za-z]?\\d{1,5}[A-Za-z]?|[A-Za-z])$', 'i');

  /* The phone's edge after a street: "\ <n> <Name> Dr NW > i" on the same
     read. A mark no street prints, after a space, with nothing after it that
     holds three letters in a row, ends the line. See PLANNER_EDGE_MARK in
     offer_parser.py. */
  var PLANNER_EDGE_MARK = /\s+[^A-Za-z0-9\s.,'#&\/()\-]/g;
  /* "Dr" read as "Or" in the street's type ("<n> <Name> Or NW" on the 22 Oct
     card-box read, "Dr" on the whole read of the same screen): no street type
     is "Or". Last word, or last before a quadrant, after a name that is not a
     type; case kept. See PLANNER_OR_SLIP in offer_parser.py. */
  var PLANNER_OR_SLIP = / Or(?=(?: (?:NW|NE|SW|SE|N|S|E|W))?$)/;
  function plannerOrSlip(street) {
    var m = PLANNER_OR_SLIP.exec(street);
    if (!m) return street;
    var before = street.slice(0, m.index).split(' ');
    var last = before[before.length - 1];
    if (before.length < 2 || !/^[A-Za-z]{2,}$/.test(last) || STREET_TYPE_WORD.test(last)) return street;
    return street.slice(0, m.index) + ' Dr' + street.slice(m.index + m[0].length);
  }

  /* The quadrant's "W" read as its look-alikes: "<n> <Name> Brook Way NUP" off
     the owner's planner of 30 Oct, 20:21, the server's search refusing it. A
     closed list ("NUP" "NVV" "NIW" "N W" "NW.", the same for S), only as a
     street's LAST word (its end, or before a corner's "&" or the town's
     comma), after a word; "N W"/"S W" also after a street type only. See
     QUADRANT_SLIP in offer_parser.py. */
  var QUADRANT_SLIP = /([A-Za-z.] )(?:([NS])(?:UP|VV|IW)|([NS]) W|([NS])W\.)(?=\s*(?:$|[,&\n]))(?!\s*,\s*(?:[Ss]uite|[Ss]te|[Uu]nit|[Aa]pt)\b)/g;
  function quadrantSlip(text) {
    if (typeof text !== 'string' || !text) return text;
    return text.replace(QUADRANT_SLIP, function (all, lead, a, b, c, at) {
      if (b) {
        var before = text.slice(0, at + 1).split(/\s+/).filter(Boolean);
        // (One dot off the type, never more: "Dr.. S W" stays as read. The
        // Python port took every dot until 6 Nov; cases.json holds the two.)
        var last = (before[before.length - 1] || '').replace(/\.$/, '');
        if (!STREET_TYPE_WORD.test(last)) return all;
      }
      return lead + (a || b || c) + 'W';
    });
  }

  /* The phone's edge in front of the house number: "Te <n> <Name> Rd NW" and
     "ie <n> <Name> Ln" on the owner's planner read of 28 Oct, 17:48. The
     labels' edge word (PLANNER_EDGE_WORD) followed by a house number, only on
     a line the planner grammar took for the street line. See
     PLANNER_EDGE_HOUSE in offer_parser.py. */
  var PLANNER_EDGE_HOUSE = /^([^A-Za-z0-9]{0,3})[A-Za-z]{1,2}[^A-Za-z0-9\s]{0,2} (?=\d{1,6} [A-Za-z])/;
  function plannerEdgeHouse(line) {
    return String(line || '').replace(PLANNER_EDGE_HOUSE, '$1');
  }

  function plannerEdgeCut(line) {
    PLANNER_EDGE_MARK.lastIndex = 0;
    var m;
    while ((m = PLANNER_EDGE_MARK.exec(line)) !== null) {
      if (m.index && !/[A-Za-z]{3}/.test(line.slice(m.index))) return line.slice(0, m.index);
    }
    return line;
  }

  function plannerPlSlip(street) {
    var m = PLANNER_PL_SLIP.exec(street);
    if (!m) return street;
    var before = street.slice(0, m.index).split(' ');
    var last = before[before.length - 1];
    if (before.length < 2 || !/^[A-Za-z]{2,}$/.test(last) || STREET_TYPE_WORD.test(last)) return street;
    return street.slice(0, m.index) + ' Pl';
  }

  /* The street and the town under a stop's "Address" label, field by field.
     A lone letter after the street's suffix is dropped only when the town line
     beside it carries something after its state that is not a ZIP - the
     screen's scroll bar is a column, and it marks every line it passes. With a
     clean town line the letter is kept as the quadrant it may be: 7 of the
     week's 1,802 places carry a real one, Vosk Pkwy N and S among them. The
     line carries the state only beside a ZIP, which is
     findAddress's line exactly; without one Advice.area could not take the
     town off its end. A lone letter after a two-letter QUADRANT is dropped on
     weaker evidence, the mark on the town line or on the label (`labelLine`,
     plannerLabelTail): after a quadrant it is no quadrant of the street's. See
     _planner_address in offer_parser.py. */
  function plannerAddress(streetLine, townLine, labelLine) {
    var city = null, state = null, zip = null, tail = false;
    var t = plannerTown(townLine);
    if (t) {
      var town = t[1].replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, '')
                     .replace(CITY_JUNK, '');
      if (town.length >= 3) {
        city = town;
        state = t[2].toUpperCase();
        var rest = t[3].trim();
        var z = PLANNER_ZIP.exec(rest);
        zip = z ? aZip(z[1]) : null;
        var after = (zip ? rest.slice(z[0].length) : rest).trim();
        // The country after a ZIP ("GA 90818, US", the owner's snap of 24 Oct)
        // is the app's, not the scroll bar's: read as a mark it would take a
        // real quadrant off the street beside it. See PLANNER_COUNTRY_TAIL.
        if (zip && PLANNER_COUNTRY_TAIL.test(after)) after = '';
        tail = !!after;
      }
    }
    var street = plannerEdgeCut(plannerEdgeHouse(streetLine)).replace(PLANNER_EDGE, '').replace(PLANNER_UNIT, '');
    var lone = PLANNER_LONE_LETTER.exec(street);
    if (lone && tail) street = street.slice(0, lone.index + lone[0].length - 1).replace(/\s+$/, '');
    var quad = PLANNER_QUADRANT_LETTER.exec(street);
    if (quad && (tail || plannerLabelTail(labelLine))) {
      street = street.slice(0, quad.index + quad[0].length - 1).replace(/\s+$/, '');
    }
    var s = STREET.exec(street);
    street = (s && s.index === 0)
      ? s[1].replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, '') : null;
    if (street) street = quadrantSlip(plannerOrSlip(plannerPlSlip(street)));
    var parts = [];
    if (street) parts.push(street);
    if (city) parts.push(city);
    if (zip) parts.push(state + ' ' + zip);
    return { street: street || null, city: city, state: state, zip: zip,
             line: parts.length ? parts.join(', ') : null };
  }

  /* The stops on the Trip Planner in screen order: {kind, orders, name,
     expectedBy, street, city, state, zip, line, place}, or null with no stop header
     (unless the page is headless: see plannerHeadless).
     Every field that does not read is null and never guessed. Line by line,
     each normalized on its own, as lineStarts does. See find_planner. */
  /* The text's lines, each normalized on its own and the empty ones gone, and
     where the stop headers among them are: one split for findPlanner and
     plannerBounded, so the two never disagree about which line is a stop. */
  function plannerTown(line) {
    var t = PLANNER_TOWN.exec(line || '');
    if (t && STATES[t[2].toUpperCase()]) return t;
    t = PLANNER_TOWN_LOOSE.exec(line || '');
    return t && STATES[t[2]] && t[2] !== 'NE' ? t : null;
  }

  /* The street line and the town line under the label at block[label]: the
     town in the two lines under it, or split off a line that is a street and
     a town at the last comma whose remainder is a town line, taking a bare ZIP
     the screen wrapped onto the line under - the third under the label, and
     no further. See _planner_address_lines. */
  /* "Northwest, Harrowen, GA 90660" under "4410 Fable W Lantern Parkway": the
     street's quadrant, wrapped off its end onto the town line, where TOWN
     cannot take "Northwest, Harrowen" for a town and the stop lost its town
     and ZIP on the driver's planner. The quadrant goes back on the street and
     the rest is read as the town line. See PLANNER_QUADRANT_LEAD in
     offer_parser.py. */
  var PLANNER_QUADRANT_LEAD = new RegExp('^[^A-Za-z0-9]{0,3}((?:north|south) ?(?:east|west)'
    + '|north|south|east|west|[NS][EW]) ?, ?(.+)$', 'i');

  /* The state and the ZIP alone on a line, the country after them or none;
     and a street line that ends in its town, after the last comma or a full
     stop with a space in front of it. See PLANNER_STATE_ZIP_LINE and
     PLANNER_STREET_TOWN in offer_parser.py. */
  var PLANNER_STATE_ZIP_LINE = new RegExp('^[A-Z]{2}\\s+' + ZIP_RX + '(?:\\s*-\\s*\\d{4})?'
    + PLANNER_COUNTRY + '?$');
  var PLANNER_STREET_TOWN = new RegExp('^(\\W{0,3}' + DC + '{1,6} .*\\S)(?:\\s*,\\s*|\\s+\\.\\s*)('
    + TOWN + ')$');

  /* The last comma in `line` whose remainder is a town line, or -1. */
  function plannerCut(line) {
    var cut = -1;
    for (var c = line.indexOf(','); c !== -1; c = line.indexOf(',', c + 1)) {
      if (plannerTown(line.slice(c + 1).trim())) cut = c;
    }
    return cut;
  }

  /* What a place looks like, now that a place is searched: a word of three
     letters or more, and letters for at least half of what is on the line
     that is not a space. "7 cy ee", the 17 Oct planner's scroll bar and icon
     over the street, is none. Both readers' places, the planner's and the
     sheet's. See PLACE_NAME_WORD in offer_parser.py. */
  var PLACE_NAME_WORD = /[A-Za-z]{3}/;
  function looksLikeAName(name) {
    if (!name || !PLACE_NAME_WORD.test(name)) return false;
    return (name.match(/[A-Za-z]/g) || []).length * 2 >= name.replace(/\s/g, '').length;
  }

  /* The place's name among `lines`, the ones over a stop's street: the first
     shaped like a name (looksLikeAName) that is not the town said again on
     its own. */
  function plannerPlace(lines, townLine) {
    var town = plannerTown(townLine)[1].trim().toLowerCase();
    for (var i = 0; i < lines.length; i++) {
      var name = lines[i].replace(PLANNER_EDGE, '');
      if (looksLikeAName(name) && name.toLowerCase() !== town) return name;
    }
    return null;
  }

  /* The fourth layout, a dropoff at a hotel on the driver's planner: the
     place's name, the town bare, then "<n> <street>, Town, ST" with no ZIP.
     The street is the line opening with a house number, down to "View
     details", with its town on it or under it; what is above it is the
     place, unless it is the town again. Only when the two lines under the
     label held no town line. See PLANNER_HOUSE in offer_parser.py. */
  var PLANNER_HOUSE = new RegExp('^\\W{0,3}' + DC + '{1,6} [A-Za-z]');
  var PLANNER_DETAILS = new RegExp('^[^A-Za-z0-9]{0,3}' + PLANNER_EDGE_WORD + 'view ?details\\b', 'i');

  function plannerUnderAPlace(block, label) {
    var under = [];
    var rest = block.slice(label + 1, label + 6);
    for (var i = 0; i < rest.length && !PLANNER_DETAILS.test(rest[i]); i++) under.push(rest[i]);
    for (var j = 0; j < under.length; j++) {
      var l = under[j];
      if (!PLANNER_HOUSE.test(l)) continue;
      var cut = plannerCut(l), found;
      if (cut !== -1) {
        found = { at: j, street: l.slice(0, cut), town: l.slice(cut + 1).trim() };
      } else if (j + 1 < under.length && plannerTown(under[j + 1])) {
        found = { at: j + 1, street: l, town: under[j + 1] };
      } else {
        continue;
      }
      found.place = plannerPlace(under.slice(0, j), found.town);
      return found;
    }
    return null;
  }

  function plannerAddressLines(block, label) {
    var under = block.slice(label + 1, label + 4);
    // A town line broken after its comma ("..., Belvan," over "GA 90714-6559"):
    // one line. ...with the country after the ZIP ("..., Solvane," over "GA
    // 90818, US", the owner's snap of 24 Oct); and with the street line's
    // separators misread ("<n> <Name> Pkwy . Tellmoor" over "GA 90744", the
    // 22 Oct shift), written back as "<street>, <Town>, ST ZIP". See
    // _planner_address_lines in offer_parser.py.
    if (under.length >= 2 && PLANNER_STATE_ZIP_LINE.test(under[1].trim())) {
      var st = PLANNER_STREET_TOWN.exec(under[0].trim().replace(/[\s,]+$/, ''));
      if (st) {
        under = [st[1] + ', ' + st[2] + ', ' + under[1].trim()].concat(under.slice(2));
      } else if (/,\s*$/.test(under[0])) {
        under = [under[0].replace(/\s+$/, '') + ' ' + under[1].trim()].concat(under.slice(2));
      }
    }
    var streetLine = null, townLine = null, townAt = -1, place = null;
    for (var k = 0; k < Math.min(under.length, 2); k++) {
      var l = under[k];
      // The street's quadrant wrapped onto the town line. See
      // PLANNER_QUADRANT_LEAD.
      var q = k ? PLANNER_QUADRANT_LEAD.exec(l) : null;
      if (q && plannerTown(q[2])) {
        townAt = k; townLine = q[2];
        streetLine = under[0].replace(/[\s,]+$/, '') + ' ' + q[1];
        break;
      }
      if (plannerTown(l)) {
        townAt = k; townLine = l; streetLine = k ? under[0] : null;
        break;
      }
      var cut = plannerCut(l);
      if (cut !== -1 && /^\W{0,3}\d/.test(plannerEdgeHouse(l))) {
        townAt = k; streetLine = l.slice(0, cut); townLine = l.slice(cut + 1).trim();
        // A line over a street that carries its own town is the place's name.
        place = plannerPlace(under.slice(0, k), townLine);
        break;
      }
    }
    // ...or a line of marks between the street and the town (the owner's
    // whole read of 22 Oct: "<n> <Name> Dr NW" / "e" / "Tellmoor, GA"): the
    // town on the third line, only with no word on the second and a house
    // number opening the first. See _planner_address_lines.
    if (townAt === -1 && under.length >= 3 && /^\W{0,3}\d/.test(plannerEdgeHouse(under[0]))
        && !/[A-Za-z]{2}/.test(under[1]) && plannerTown(under[2])) {
      townAt = 2; streetLine = under[0]; townLine = under[2];
    }
    if (townAt === -1) {
      var found = plannerUnderAPlace(block, label);
      if (!found) return { street: under.length ? under[0] : null, town: null, place: null };
      townAt = found.at; streetLine = found.street; townLine = found.town; place = found.place;
      under = block.slice(label + 1);
    }
    var t = plannerTown(townLine);
    if (!t[3].trim() && townAt + 1 < under.length
        && PLANNER_ZIP_LINE.test(under[townAt + 1])) {
      townLine = townLine + ' ' + under[townAt + 1];
    }
    return { street: streetLine, town: townLine, place: place };
  }

  // The app's bar under the list, where the list ends. See PLANNER_BAR.
  var PLANNER_BAR = /^[^A-Za-z0-9]{0,3}stop new requests\b/i;

  function plannerLines(text) {
    var lines = String(text || '').split(/[\r\n]+/).map(normalize)
      .filter(function (l) { return l; });
    for (var b = 0; b < lines.length; b++) {
      if (PLANNER_BAR.test(lines[b])) { lines = lines.slice(0, b); break; }
    }
    var heads = [];
    lines.forEach(function (l, i) { if (PLANNER_STOP.test(l)) heads.push(i); });
    return { lines: lines, heads: heads };
  }

  /* The stop a page begins in the middle of, or null: an "Address" label
     above the first header, with no "Trip Planner" title over it. Kind,
     count and name null, its time only if an "Expected by" survived above
     the label, and `partial: 'top'`. See _planner_orphan in offer_parser.py. */
  function plannerOrphan(lines, first) {
    var above = lines.slice(0, first);
    if (above.some(function (l) { return PLANNER_TITLE.test(l); })) return null;
    var label = -1;
    for (var j = 0; j < above.length; j++) {
      if (plannerLabel(above[j])) { label = j; break; }
    }
    if (label === -1) return null;
    var due = null;
    for (var i = 0; i < label; i++) {
      var m = PLANNER_EXPECTED.exec(above[i]);
      if (m) due = timeOfDay(m[1], m[2], m[3]);
    }
    var found = plannerAddressLines(above, label);
    var stop = { kind: null, orders: null, name: null, expectedBy: due };
    var where = plannerAddress(found.street, found.town, above[label]);
    Object.keys(where).forEach(function (key) { stop[key] = where[key]; });
    stop.place = found.place;
    stop.partial = 'top';
    return stop;
  }

  /* The one stop on a page with no stop header, or null: an "Address" label
     with "Waybill" under it, read as plannerOrphan reads the block above a
     first header, the address read (a street or a town). Kind null,
     `partial: 'top'`. See _planner_headless in offer_parser.py. */
  function plannerHeadless(lines) {
    var end = -1;
    for (var i = 0; i < lines.length; i++) {
      if (PLANNER_END.test(lines[i])) { end = i; break; }
    }
    if (end === -1) return null;
    // ...nor a pickup's block whose header OCR cut to the word itself
    // (PLANNER_PICKUP_WORD, at plannerFoot).
    if (lines.some(function (l) { return PLANNER_PICKUP_WORD.test(l); })) return null;
    var stop = plannerOrphan(lines, end);
    if (!stop || !(stop.street || stop.city)) return null;
    return stop;
  }

  /* Uber's customer sheet is not the Trip Planner, though its "Drop off 1
     order" reads as a stop header: a page with the sheet's own labels
     ("Dropoff type", "Business / Building name") and none of the planner's
     (title, "Address", "View details", "Waybill", the bar, a Pickup header)
     is no planner. The 17 Oct press it cost, and the measurement, are at
     _customer_sheet in offer_parser.py. */
  function customerSheet(text) {
    var lines = String(text || '').split(/[\r\n]+/).map(normalize)
      .filter(function (l) { return l; });
    if (!lines.some(function (l) { return SHEET_TYPE.test(l) || SHEET_BUSINESS.test(l); })) {
      return false;
    }
    return !lines.some(function (l) {
      if (PLANNER_TITLE.test(l) || plannerLabel(l) || PLANNER_DETAILS.test(l)
          || PLANNER_END.test(l) || PLANNER_BAR.test(l)) return true;
      var head = PLANNER_STOP.exec(l);
      return !!head && /^p/i.test(head[1]);
    });
  }

  /* ...and the page's two edges, said as `partial` on the one stop each cut
     and on no other: 'top' for the stop above, 'bottom' for the last header
     with no address under it and no "Waybill" after it. See find_planner. */
  function findPlanner(text) {
    if (customerSheet(text)) return null;
    var split = plannerLines(text);
    var lines = split.lines, heads = split.heads;
    if (!heads.length) {
      var headless = plannerHeadless(lines);
      // ...or, the foot the bar alone, the trip's last block in the shape
      // plannerFoot names (the owner's read of 21 Oct, 15:00).
      if (!headless && plannerFoot(text)) headless = plannerOrphan(lines, lines.length);
      return headless ? [headless] : null;
    }
    var top = plannerOrphan(lines, heads[0]);
    var stops = headedStops(lines, heads);
    var lost = top ? null : plannerLostDropoff(lines, heads);
    if (lost) stops.push(lost);
    var last = stops[stops.length - 1];
    if (!(last.street || last.city)
        && !lines.slice(heads[heads.length - 1] + 1).some(function (l) { return PLANNER_END.test(l); })) {
      last.partial = 'bottom';
    }
    return top ? [top].concat(stops) : stops;
  }

  /* The stop's icon read as letters in front of its name ("oO Outback
     Steakhouse", "o <Customer> J" on the owner's read of 20 Oct): a first word
     of one or two o's goes, with two letters in a row left after it. See
     PLANNER_ICON in offer_parser.py. */
  var PLANNER_ICON = /^[oO]{1,2}\s+(?=.*[A-Za-z]{2})/;

  // A stop's name off its line, edge furniture and icon off; null with no two
  // letters in a row. See _planner_name in offer_parser.py.
  function plannerName(line) {
    var name = String(line || '').replace(PLANNER_EDGE, '').replace(PLANNER_ICON, '')
      .replace(PLANNER_EDGE, '');
    return /[A-Za-z]{2}/.test(name) ? name : null;
  }

  /* The dropoff a single trip's planner lost the header of, `partial:
     'header'`, or null: the page's one header a Pickup of "1 order" with no
     stop above it, its block holding exactly two "Expected by", the pickup's
     own "Address" and then "View details" straight over the lost stop's name,
     and under its time an "Address" label with a street opening with a house
     number and a town read. Its count null. See _planner_lost_dropoff in
     offer_parser.py, which says why each part is asked. */
  function plannerLostDropoff(lines, heads) {
    if (heads.length !== 1) return null;
    var head = PLANNER_STOP.exec(lines[heads[0]]);
    if (!/^p/i.test(head[1]) || toNumber(head[2]) !== 1) return null;
    var block = lines.slice(heads[0] + 1);
    var times = [];
    block.forEach(function (l, i) { if (PLANNER_EXPECTED.test(l)) times.push(i); });
    // (Python also refuses a second time on the block's first two lines: its
    // block[t - 2] would wrap to the end. Here it is undefined, which
    // PLANNER_DETAILS below refuses.)
    if (times.length !== 2) return null;
    var t = times[1];
    if (!PLANNER_DETAILS.test(block[t - 2])
        || !block.slice(0, t - 2).some(plannerLabel)) return null;
    if (plannerLabel(block[t - 1]) || PLANNER_DETAILS.test(block[t - 1])) return null;
    var name = plannerName(block[t - 1]);
    var rest = block.slice(t);
    var label = -1;
    for (var j = 0; j < rest.length; j++) {
      if (plannerLabel(rest[j])) { label = j; break; }
    }
    if (!name || label === -1) return null;
    var found = plannerAddressLines(rest, label);
    var m = PLANNER_EXPECTED.exec(block[t]);
    var stop = { kind: 'dropoff', orders: null, name: name,
                 expectedBy: timeOfDay(m[1], m[2], m[3]) };
    var where = plannerAddress(found.street, found.town, rest[label]);
    Object.keys(where).forEach(function (key) { stop[key] = where[key]; });
    if (!(stop.street && stop.city && /^\d/.test(stop.street))) return null;
    stop.place = found.place;
    stop.partial = 'header';
    return stop;
  }

  function headedStops(lines, heads) {
    return heads.map(function (at, k) {
      var head = PLANNER_STOP.exec(lines[at]);
      var block = lines.slice(at + 1, k + 1 < heads.length ? heads[k + 1] : lines.length);
      var count = toNumber(head[2]);
      // The line under the header, unless it is the time or the label: a lost
      // name must not promote whatever came next into it.
      var name = null;
      if (block.length && !PLANNER_EXPECTED.test(block[0])
          && !plannerLabel(block[0])) {
        name = plannerName(block[0]);
      }
      var due = null;
      for (var i = 0; i < block.length; i++) {
        var m = PLANNER_EXPECTED.exec(block[i]);
        if (m) { due = timeOfDay(m[1], m[2], m[3]); break; }
      }
      // The street and then the town, looked for in the two lines after the
      // label, so a lost street does not push the town out of reach - and
      // only THIS stop's label: a header the reader lost puts the next stop's
      // lines in this block, and its "Expected by" is where that stop began.
      // A dropoff whose address is off the screen is recorded with none, never
      // with the pickup's. See find_planner.
      var streetLine = null, townLine = null, place = null, label = -1;
      var times = [];
      block.forEach(function (l, i) { if (PLANNER_EXPECTED.test(l)) times.push(i); });
      var own = times.length > 1 ? block.slice(0, times[1]) : block;
      for (var j = 0; j < own.length; j++) {
        if (plannerLabel(own[j])) { label = j; break; }
      }
      if (label !== -1) {
        var found = plannerAddressLines(own, label);
        streetLine = found.street; townLine = found.town; place = found.place;
      }
      var stop = { kind: /^p/i.test(head[1]) ? 'pickup' : 'dropoff',
                   orders: (count !== null && count >= 1 && count === Math.floor(count))
                     ? count : null,
                   name: name, expectedBy: due };
      var where = plannerAddress(streetLine, townLine, label !== -1 ? own[label] : null);
      Object.keys(where).forEach(function (key) { stop[key] = where[key]; });
      // The hotel or business the address is at, when the block names one:
      // never the street, and searched only for a held order's end whose door
      // the NucBox lacks (server.js searchHeldPlace; the owner, 17 Oct). See
      // PLANNER_HOUSE.
      stop.place = place;
      return stop;
    });
  }

  /* Whether both ends of the planner's list are on the screen: the "Trip
     Planner" title with the first stop's header straight under it (a list
     scrolled down puts the tail of the stop above between the two), and
     "Waybill" after the last header (printed under the stops, outside their
     card; lost on the rig's whole live view, read on all five crops of it to
     the phone's glass, once as "Waypbill"). What counting the dropoffs on the
     SCREEN does not give: two open stops fill the list, and the one dropoff
     left on the glass of a longer trip may be another customer's. False for a
     text that is no planner. See planner_bounded in offer_parser.py. */
  var PLANNER_TITLE = /^[^A-Za-z0-9]{0,3}trip ?planner\b/i;
  var PLANNER_END = /^[^A-Za-z0-9]{0,3}way ?[A-Za-z]? ?bill\b/i;

  /* Whether a line of `text` is the "Trip Planner" title, above the app's
     bar: what a sighting says as `titled`, and what the assembler asks of a
     page nobody pressed for. See planner_titled in offer_parser.py. */
  function plannerTitled(text) {
    return plannerLines(text).lines.some(function (l) { return PLANNER_TITLE.test(l); });
  }

  /* The Trip Planner's layout in place of a title misread ("ny. mS" on the
     16 Oct shift): a Pickup and a Dropoff header, every header with its own
     "Expected by", "View details", and the "Stop New Requests" bar. The
     owner's decision; see planner_laid_out in offer_parser.py. */
  function plannerLaidOut(text) {
    var raw = String(text || '').split(/[\r\n]+/).map(normalize);
    if (!raw.some(function (l) { return l && PLANNER_BAR.test(l); })) return false;
    var pl = plannerLines(text), lines = pl.lines, heads = pl.heads, kinds = {};
    for (var k = 0; k < heads.length; k++) {
      var block = lines.slice(heads[k] + 1, k + 1 < heads.length ? heads[k + 1] : lines.length);
      if (!block.some(function (l) { return PLANNER_EXPECTED.test(l); })) return false;
      kinds[/^p/i.test(PLANNER_STOP.exec(lines[heads[k]])[1]) ? 'pickup' : 'dropoff'] = true;
    }
    return !!(kinds.pickup && kinds.dropoff)
      && lines.some(function (l) { return PLANNER_DETAILS.test(l); });
  }

  /* The list framed with the title scrolled off (the owner's planner of 21
     Oct, 13:57): the first stop header of the read is a Pickup, every line
     above it is the title or furniture (no two letters in a row), and the
     foot is on the screen, the "Stop New Requests" bar or "Waybill" after
     the last header. Bounds nothing; the assembler asks it of a single
     trip's page (`framed`). See planner_framed in offer_parser.py. With the
     title on the read (the owner's planner of 22 Oct, the status bar and the
     cloth over it read as words) only the lines between the title and the
     first header are asked, planner_ends' own test for the top. */
  function plannerFramed(text) {
    var raw = String(text || '').split(/[\r\n]+/).map(normalize);
    var pl = plannerLines(text), lines = pl.lines, heads = pl.heads;
    if (!heads.length || !/^p/i.test(PLANNER_STOP.exec(lines[heads[0]])[1])) return false;
    var title = -1;
    for (var i = 0; i < heads[0]; i++) if (PLANNER_TITLE.test(lines[i])) title = i;
    if (lines.slice(title + 1, heads[0]).some(function (l) {
      return /[A-Za-z]{2}/.test(l) && !PLANNER_TITLE.test(l);
    })) return false;
    return raw.some(function (l) { return l && PLANNER_BAR.test(l); })
      || lines.slice(heads[heads.length - 1] + 1).some(function (l) { return PLANNER_END.test(l); });
  }

  /* The trip's last stop block with its header cropped off (the owner's
     card-box read of 21 Oct, 15:00): no stop header on the read, and its last
     "View details" straight under "Address", a street opening with a house
     number and a town line "<Town>, ST", with the list's foot straight under
     it, "Waybill" or the "Stop New Requests" bar. On Uber's Trip Planner the
     trip ends on a dropoff. Carried on the sighting as `footed`; the
     assembler files it (Assemble.footDropoff). See planner_foot in
     offer_parser.py. */
  // ...never a pickup's block whose header OCR cut to its first word: a line
  // that is the word Pickup ("Pick up", "Picking up") says whose block it is.
  // See PLANNER_PICKUP_WORD in offer_parser.py.
  var PLANNER_PICKUP_WORD = /^[^A-Za-z0-9]{0,3}pick(?:ing)? ?-? ?up\b/i;
  // ...and the same block WITH its "Dropoff" header (the owner's card-box
  // read of 22 Oct): the last header on the read a Dropoff, one stop under it
  // and no Pickup word, and the bar's icons between "View details" and the
  // bar's words, up to PLANNER_FOOT_ICONS lines of four characters at most
  // and no three letters in a row. "Waybill" is still wanted straight under.
  // See planner_foot in offer_parser.py.
  var PLANNER_FOOT_ICONS = 8;

  function plannerFoot(text) {
    var raw = String(text || '').split(/[\r\n]+/).map(normalize)
      .filter(function (l) { return l; });
    var last = -1;
    raw.forEach(function (l, i) { if (PLANNER_STOP.test(l)) last = i; });
    if (last !== -1 && /^p/i.test(PLANNER_STOP.exec(raw[last])[1])) return false;
    var block = raw.slice(last + 1);
    if (block.some(function (l) { return PLANNER_PICKUP_WORD.test(l); })) return false;
    // A header lost ANYWHERE on the read (two "Expected by" under one header)
    // is two stops run together, maybe two customers': not this rule's.
    var heads = [];
    raw.forEach(function (l, i) { if (PLANNER_STOP.test(l)) heads.push(i); });
    if (!heads.length) heads = [-1];
    for (var h = 0; h < heads.length; h++) {
      var under = raw.slice(heads[h] + 1, h + 1 < heads.length ? heads[h + 1] : raw.length);
      if (under.filter(function (l) { return PLANNER_EXPECTED.test(l); }).length > 1) return false;
    }
    var d = -1;
    block.forEach(function (l, i) { if (PLANNER_DETAILS.test(l)) d = i; });
    if (d < 3 || d + 1 >= block.length) return false;
    if (!PLANNER_END.test(block[d + 1])) {
      var k = d + 1;
      while (k < block.length && !PLANNER_BAR.test(block[k]) && !plannerBarIcons(block, k)) {
        if (k - d > PLANNER_FOOT_ICONS || block[k].replace(/\s/g, '').length > 4
            || /[A-Za-z]{3}/.test(block[k])) return false;
        k++;
      }
      // ...and the icons, when they stood for the bar, inside the same reach.
      if (k >= block.length || (!PLANNER_BAR.test(block[k]) && k + 1 - d > PLANNER_FOOT_ICONS)) return false;
    }
    if (plannerLabel(block[d - 3]) && PLANNER_HOUSE.test(block[d - 2])
        && plannerTown(block[d - 1])) return true;
    // ...or a line of marks between the street and the town.
    if (d >= 4 && plannerLabel(block[d - 4]) && PLANNER_HOUSE.test(block[d - 3])
        && !/[A-Za-z]{2}/.test(block[d - 2]) && plannerTown(block[d - 1])) return true;
    return last !== -1 && plannerFootAddress(block, d);
  }

  /* ...and, under its Dropoff header, the address in any layout the planner
     grammar reads (the owner's card-box read of 26 Oct, 20:38: a place line
     over "<n> <Name> Ave NE, Solvane, GA", street and town on one line): an
     "Address" label over one to three lines that plannerAddressLines reads
     as a street with a house number and a town. The headless block keeps the
     strict shape. See _planner_foot_address in offer_parser.py. */
  function plannerFootAddress(block, d) {
    for (var label = d - 2; label > Math.max(d - 5, -1); label--) {
      if (plannerLabel(block[label])) {
        var a = plannerAddressLines(block.slice(0, d), label);
        return !!(a.street && a.town && PLANNER_HOUSE.test(a.street));
      }
    }
    return false;
  }

  /* The bar by its icons, its words unread (the owner's card-box read of 22
     Oct, 18:12: "o= Q" over "—o"): a line ending in a lone Q straight over a
     line of one to three marks and an o. On 7 of 30,771 texts, every one a
     Trip Planner. See PLANNER_ICON_Q in offer_parser.py. */
  var PLANNER_ICON_Q = /^\W{0,2}[A-Za-z0-9]{0,2}\W{0,2}\s?Q\.?$/;
  var PLANNER_ICON_O = /^[^A-Za-z0-9]{1,3}[oO]$/;
  function plannerBarIcons(lines, k) {
    return k + 1 < lines.length && PLANNER_ICON_Q.test(lines[k]) && PLANNER_ICON_O.test(lines[k + 1]);
  }

  function plannerBounded(text) {
    var ends = plannerEnds(text);
    return ends.top && ends.bottom;
  }

  /* {top, bottom}: plannerBounded's two tests one at a time, for a
     sighting's `page`. See planner_ends in offer_parser.py. */
  function plannerEnds(text) {
    var split = plannerLines(text);
    var lines = split.lines, heads = split.heads;
    // A headless page shows the list's foot and not its head.
    if (!heads.length) return { top: false, bottom: !!plannerHeadless(lines) };
    // ...and a header the reader lost is neither end: a block holding two
    // "Expected by" lines is two stops under one header, and the list between
    // the ends was not read whole. See planner_ends in offer_parser.py.
    for (var k = 0; k < heads.length; k++) {
      var block = lines.slice(heads[k] + 1, k + 1 < heads.length ? heads[k + 1] : lines.length);
      if (block.filter(function (l) { return PLANNER_EXPECTED.test(l); }).length > 1) {
        return { top: false, bottom: false };
      }
    }
    var title = -1;
    for (var i = 0; i < heads[0]; i++) if (PLANNER_TITLE.test(lines[i])) title = i;
    var top = title !== -1 && !lines.slice(title + 1, heads[0])
      .some(function (l) { return /[A-Za-z]{2}/.test(l); });
    return { top: top,
             bottom: lines.slice(heads[heads.length - 1] + 1)
               .some(function (l) { return PLANNER_END.test(l); }) };
  }

  /* Uber's navigation sheet, opened: the customer's name, the street with its
     house number, the town with no ZIP, and "Dropoff type" under them — which
     the owner decided (14 Oct 2026) is the dropoff's label, read upwards.
     {line, street, city, state, zip, place} or null. The customer sheet of
     17 Oct reads the same way: "Business / Building name" and its value
     between the town and "Dropoff type" (SHEET_BUSINESS, the reach counted
     from it, and the label alone where "Dropoff type" did not read), a street
     wrapped at its comma with the icons after it, the place between the name
     and the street (SHEET_NAME_REACH), and `place`, shown, and searched
     only for a held order's end whose door the NucBox lacks (server.js
     searchHeldPlace; the owner, 17 Oct).
     Every rule, and the 12 Oct measurement behind SHEET_REACH, is at
     sheet_dropoff in offer_parser.py; tests/fixtures/cases.json `sheets`
     holds the two ports to one answer. */
  var SHEET_TYPE = /\bdrop ?-?off ?type\b/i;
  var SHEET_BUSINESS = /^[^A-Za-z0-9]{0,3}[A-Za-z]{4,12} ?\/ ?[A-Za-z]{4,12} ?name[^A-Za-z0-9]{0,3}$/i;
  var SHEET_ICON_TAIL = /(?:\s+\S{1,2})+$/;
  var SHEET_NAME_REACH = 3;
  var SHEET_HOUSE = /^\W{0,3}(\d{1,6} [A-Za-z].*)$/;
  var SHEET_NUMBER = /^[1-9]\d{0,5} /;
  var SHEET_STREET_END = new RegExp('\\b(?:' + STREET_SUFFIX + ')\\b\\.?'
    + '(?:\\s+(?:NW|NE|SW|SE|N|S|E|W)\\b)?', 'i');
  var SHEET_NAME = /^\W{0,3}[A-Z][A-Za-z'’-]+ [A-Z]\.?(?:\s|$)/;
  var SHEET_CAPS_JUNK = /^(?:[A-Z]{1,2}\s+)+(?=[A-Z][a-z])/;
  var SHEET_TOWN_WORDS = /^[A-Z][a-z'’.-]+(?: [A-Z][a-z'’.-]+){0,3}$/;
  var SHEET_REACH = 8;

  function sheetTown(line) {
    var t = plannerTown(line);
    if (!t) return null;
    var town = t[1].replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, '')
      .replace(CITY_JUNK, '').replace(SHEET_CAPS_JUNK, '');
    if (!SHEET_TOWN_WORDS.test(town)) return null;
    var z = PLANNER_ZIP.exec(t[3].trim());
    return [town, t[2].toUpperCase(), z ? aZip(z[1]) : null];
  }

  function sheetStreet(line) {
    var h = SHEET_HOUSE.exec(line);
    if (!h || !SHEET_NUMBER.test(h[1])) return null;
    var end = SHEET_STREET_END.exec(h[1]);
    if (!end) return null;
    var cut = end.index + end[0].length;
    return [h[1].slice(0, cut).replace(/\s+/g, ' ').replace(/^[\s.,]+|[\s.,]+$/g, ''),
            h[1].slice(cut)];
  }

  function sheetPlace(line) {
    var name = String(line || '').replace(SHEET_ICON_TAIL, '').replace(PLANNER_EDGE, '');
    return looksLikeAName(name) ? name : null;
  }

  function sheetDropoff(text) {
    var lines = String(text || '').split(/[\r\n]+/).map(normalize)
      .filter(function (l) { return l; });
    var d = -1, pair = -1;
    lines.forEach(function (l, i) {
      if (SHEET_TYPE.test(l)) d = i;
      if (SHEET_BUSINESS.test(l)) pair = i;
    });
    // The last "Dropoff type", or where none read the last business label.
    if (d === -1) d = pair;
    if (d === -1) return null;
    // The business pair above it, which the reach is counted from.
    var b = -1;
    for (var j = d; j >= 0 && j >= d - SHEET_REACH; j--) {
      if (SHEET_BUSINESS.test(lines[j])) { b = j; break; }
    }
    var top = b === -1 ? d : b;
    var s = -1;
    for (var i = top - 1; i >= 0 && i >= top - SHEET_REACH; i--) {
      if (SHEET_HOUSE.test(lines[i])) { s = i; break; }
    }
    if (s === -1) return null;
    var st = sheetStreet(lines[s]);
    if (!st) return null;
    var town = null, townAt = -1;
    var tail = /^\s*,\s*(.+)$/.exec(st[1]);
    // A tail after the comma with no three letters in a row is the icons.
    if (tail && !/[A-Za-z]{3}/.test(tail[1])) tail = null;
    if (tail) {
      town = sheetTown(tail[1]);
      if (!town) {
        var bare = tail[1].replace(PLANNER_EDGE, '');
        town = SHEET_TOWN_WORDS.test(bare) ? [bare, null, null] : null;
      }
      townAt = s;
    } else if (s + 1 < top) {
      town = sheetTown(lines[s + 1]);
      townAt = s + 1;
    }
    if (!town) return null;
    if (lines.slice(townAt + 1, d).some(function (l) { return plannerTown(l); })) return null;
    var n = -1;
    for (var k = s - 1; k >= 0 && k >= s - SHEET_NAME_REACH; k--) {
      if (SHEET_NAME.test(lines[k])) { n = k; break; }
    }
    if (n === -1 || lines.slice(n + 1, s).some(function (l) {
      return SHEET_HOUSE.test(l) || plannerTown(l);
    })) return null;
    // The place: the pair's value, else the line between the name and street.
    var place = null;
    if (b !== -1 && b + 1 < lines.length && b + 1 !== d && !SHEET_TYPE.test(lines[b + 1])
        && !PLANNER_STOP.test(lines[b + 1])) {
      place = sheetPlace(lines[b + 1]);
    }
    if (place === null && n + 1 < s) place = sheetPlace(lines[n + 1]);
    var parts = [st[0], town[0]];
    if (town[2]) parts.push(town[1] + ' ' + town[2]);
    return { line: parts.join(', '), street: st[0], city: town[0], state: town[1],
             zip: town[2], place: place };
  }

  /* Uber's navigation banner, read on its own (pipeline.read_nav_banner):
     the customer's door, {line, street, city, state, zip: null, place: null},
     or null. A dropoff only in the customer's shape — one house-number
     street, "Town, ST" with no ZIP, no bracket and no "pick up" on the band
     or the screen (`text`), the turn's "250 ft <Road>" not counted. Every
     rule and the 12 Nov snaps behind them are at nav_banner in
     offer_parser.py; tests/fixtures/cases.json `navBanners` holds the two
     ports to one answer. */
  var NAV_BANNER_ICON = /^\W{0,3}[9oO@Q]\s+(?=[1-9]\d{0,5} [A-Za-z])/;
  var NAV_BANNER_PICKUP = /\bpick ?up\b/i;
  var NAV_BANNER_TURN = /^\W{0,3}\d[\d.,]* ?(?:ft|mi|m|yd|km)\b/i;

  function navBanner(banner, text) {
    banner = String(banner || '');
    if (!banner.trim() || /[()]/.test(banner) || NAV_BANNER_PICKUP.test(banner)
        || NAV_BANNER_PICKUP.test(String(text || ''))) return null;
    var lines = banner.split(/[\r\n]+/).map(normalize)
      .filter(function (l) { return l; })
      .map(function (l) { return l.replace(NAV_BANNER_ICON, ''); });
    var streets = [];
    lines.forEach(function (l, i) {
      if (!NAV_BANNER_TURN.test(l) && sheetStreet(l) !== null) streets.push(i);
    });
    if (streets.length !== 1) return null;
    var s = streets[0];
    var st = sheetStreet(lines[s]);
    var tail = /^\s*,\s*(.+)$/.exec(st[1]);
    var town = tail && /[A-Za-z]{3}/.test(tail[1]) ? sheetTown(tail[1])
      : (s + 1 < lines.length ? sheetTown(lines[s + 1]) : null);
    if (!town || town[2] !== null) return null;
    return { line: st[0] + ', ' + town[0], street: st[0], city: town[0], state: town[1],
             zip: null, place: null };
  }

  /* DoorDash's place popup, opened from a stop on an offer card before the
     driver decides: the role label ("Pickup from"), the store's name, the
     street with a house number, the town, and "Directions" under them.
     {role: 'pickup'|'dropoff', name, line, street, city, state, zip} or null;
     `name` is the store's for a pickup, else null. Every rule, which of the two
     layouts on file it reads and why the other (a bare street in a pill over
     the map) is refused, and the measurement behind POPUP_REACH and POPUP_TAIL,
     are at place_popup in offer_parser.py; tests/fixtures/cases.json `popups`
     holds the two ports to one answer. */
  var POPUP_END = /^[^A-Za-z]{0,3}directions\b/i;
  var POPUP_ICON = '(?:[A-Za-z]{1,2}[^A-Za-z0-9\\s]?\\s+)?';
  var POPUP_HOUSE = new RegExp('^[^A-Za-z0-9]{0,3}' + POPUP_ICON + '(\\d{1,6} [A-Za-z].*)$');
  var POPUP_PICKUP = new RegExp('^[^A-Za-z]{0,3}' + POPUP_ICON + 'pick ?-?up from\\b', 'i');
  var POPUP_DROPOFF = new RegExp('^[^A-Za-z]{0,3}' + POPUP_ICON
    + '(?:custom[ea]r(?: ?drop ?-?off)?|drop ?-?off|deliver(?:ing)? to)\\b', 'i');
  // `\s*(?:,\s*)?` is `\s*,?\s*` without two runs sharing one stretch of space.
  var POPUP_STATE_ZIP = /^\s*(?:,\s*)?([A-Za-z]{2})\s+(\S{5})(?![0-9A-Za-z])/;
  var POPUP_NAME_JUNK = /(?:\s+(?:[a-z]{1,2}|[^A-Za-z0-9\s]+))+$/;
  var POPUP_REACH = 4;
  var POPUP_TAIL = 4;
  // ...and DoorDash's pickup screen for an order TAKEN, in the popup's dress:
  // "Pickup from / <Store> / Order includes / <items> / <door> / <town> /
  // Directions" (the owner's snap of 31 Oct, 19:14, read after an accept).
  // Not a place popup: placePopup refuses it, and screenOf types it dd.pickup
  // (ddPickupFrom). Why, and the one read it rests on: POPUP_ORDER in
  // offer_parser.py.
  var POPUP_ORDER = /^[^A-Za-z]{0,3}order ?includes\b/i;

  function placePopup(text) {
    var lines = String(text || '').split(/[\r\n]+/).map(normalize)
      .filter(function (l) { return l; });
    var e = -1;
    lines.forEach(function (l, i) { if (POPUP_END.test(l)) e = i; });
    if (e === -1) return null;
    var s = -1, i;
    for (i = e - 1; i >= 0 && i > e - 1 - POPUP_TAIL; i--) {
      if (POPUP_HOUSE.test(lines[i])) { s = i; break; }
    }
    if (s === -1) return null;
    var st = sheetStreet(POPUP_HOUSE.exec(lines[s])[1]);
    if (!st) return null;
    var town = null;
    var tail = /^\s*,\s*(.+)$/.exec(st[1]);
    var bare = POPUP_STATE_ZIP.exec(st[1]);
    if (tail && sheetTown(tail[1])) {
      town = sheetTown(tail[1]);
    } else if (bare && STATES[bare[1].toUpperCase()] && aZip(bare[2])) {
      town = [null, bare[1].toUpperCase(), aZip(bare[2])];
    } else if (s + 1 < e) {
      town = sheetTown(lines[s + 1]);
    }
    if (!town) return null;
    var r = -1;
    for (i = s - 1; i >= 0 && i > s - 1 - POPUP_REACH; i--) {
      if (POPUP_PICKUP.test(lines[i]) || POPUP_DROPOFF.test(lines[i])) { r = i; break; }
    }
    if (r === -1) return null;
    var role = POPUP_PICKUP.test(lines[r]) ? 'pickup' : 'dropoff';
    var other = role === 'pickup' ? POPUP_DROPOFF : POPUP_PICKUP;
    for (i = Math.max(0, s - POPUP_REACH); i <= e; i++) {
      if (other.test(lines[i])) return null;
      if (i > r && i < e && i !== s && POPUP_HOUSE.test(lines[i])) return null;
      // (...and never the taken order's pickup screen, POPUP_ORDER.)
      if (i > r && i < e && POPUP_ORDER.test(lines[i])) return null;
    }
    var name = null;
    if (role === 'pickup') {
      name = lines.slice(r + 1, s).map(function (l) {
        return l.replace(PLANNER_EDGE, '').replace(POPUP_NAME_JUNK, '');
      }).filter(function (w) { return /[A-Za-z]{2}/.test(w); }).join(' ') || null;
    }
    var parts = [st[0]];
    if (town[0]) parts.push(town[0]);
    if (town[2]) parts.push(town[1] + ' ' + town[2]);
    return { role: role, name: name, line: parts.join(', '), street: st[0],
             city: town[0], state: town[1], zip: town[2] };
  }

  /* What screen a reading is, for a sighting: {app, screen}, `screen` one of
     SCREENS and `app` 'uber', 'doordash', or null for 'unknown' alone.
     Collection only, and kept apart from NOT_AN_OFFER, which decides. Each
     recogniser, the order they are asked in and why, and what the 12 Oct
     shift measured: see screen_type in offer_parser.py. rpi/test_lint.py
     holds the two SCREENS lists equal. */
  var SCREENS = ['uber.offer', 'uber.addon', 'uber.planner', 'uber.pickupNav',
                 'uber.nav', 'uber.finding', 'uber.delivered', 'tripRadar', 'dd.offer',
                 'dd.finding', 'dd.switch', 'dd.placePopup', 'dd.delivered', 'dd.pickup',
                 'dd.deliver', 'unknown'];
  var SCREEN_DD_SWITCH = /switch to dash|busier zone|don.?t switch/i;
  var SCREEN_PLANNER = /^[^A-Za-z0-9]{0,3}(?:trip ?planner|address|stop new requests|way ?[A-Za-z]? ?bill)\b/i;
  var SCREEN_RADAR = /\btrip ?radar\b/i;
  var SCREEN_DD_OFFER = new RegExp(
    '\\bincl[.,]? ?tips\\b|\\d ?stops? ?\\(|custom[ea]r[ \\t\\r\\n]*drop'
    + '|multiple[ \\t\\r\\n]*drop[ \\t\\r\\n]*-?[ \\t\\r\\n]*offs'
    + '|all orders are picked up|deliver by|\\d ?mi ?[-+·•«] ?\\d{1,3} ?min', 'i');
  var SCREEN_ADDON = /\+ ?\d{1,3} ?min\w* ?\( ?\+/i;
  // ...and the add-on's other half, its pay printed "+ $9.50", asked only of
  // the figure findPay chose: "+$2.00 promo", "+$0.50 included" and
  // "+$1.00/order" are refused as the payout already. See isAddon.
  var ADDON_PAY = /\+ ?$/;

  /* Whether `text`, one card's words (parse's `mine`), is Uber's offer to ADD
     a job to the trip in progress: its leg in plus signs (SCREEN_ADDON) or its
     headline printed "+ $9.50" — either half, as the reader drops a sign as
     readily as a digit — and never a DoorDash card (SCREEN_DD_OFFER). `where`
     is findPay's [{value, at}]; the payout is the first of its value. The
     Python port's is_addon says what it was measured on. */
  function isAddon(text, pay, where) {
    if (pay === null || SCREEN_DD_OFFER.test(text)) return false;
    if (SCREEN_ADDON.test(text)) return true;
    var at = null;
    for (var i = 0; i < where.length; i++) {
      if (where[i].value === pay) { at = where[i].at; break; }
    }
    return at !== null && ADDON_PAY.test(text.slice(Math.max(0, at - 3), at));
  }
  /* Uber's "Exclusive" tag, as a LABEL (the owner, 15 Nov 2026: Uber Pro's
     acceptance rate counts exclusive requests only). true where the tag is
     read, "Exclusive x" or clipped to "xclusive"; 'early' where "Early look"
     is (Uber does not say whether those count, so they are kept apart);
     null otherwise — unknown, never "not exclusive": in re-reads of one
     evening's Uber cards 29 of 43 carried the tag, and of the 14 without
     it most were ordinary cards whose tag sat above the crop. Never on a
     DoorDash card. Feeds no pay, minutes, miles, verdict or rate: tools/
     strategy.js counts requests with it. The Python twin is exclusive_tag. */
  var EXCLUSIVE_TAG = /\be?xclusive\b/i;
  var EARLY_LOOK = /\bearly [lt]ook\b/i;
  function exclusiveTag(text) {
    if (SCREEN_DD_OFFER.test(text)) return null;
    if (EARLY_LOOK.test(text)) return 'early';
    return EXCLUSIVE_TAG.test(text) ? true : null;
  }
  /* Uber's ride product as the ride card prints it over its payout, "UberX
     Exclusive $16.05" or "Comfort $12.40", in one short name (the earnings
     screen's names, earnings.js RIDE): a label, feeding no pay, verdict or
     rate. null where the card printed none, never "UberX" by default. Read
     only directly before the chosen payout or opening the text with the
     Exclusive tag after it, so "Comfort Inn", "Green St" and a lone "XL" on
     the map are no product. Why each guard: see PRODUCT_NAME in
     rpi/offer_parser.py. The Python twin is ride_product. */
  var PRODUCT_NAME = '(?<![A-Za-z])(uber ?x ?x ?l|uber ?x ?l|uber ?x ?share|uber ?x|uber ?pool'
    + '|(?:uber ?)?(?:black ?suv|black|comfort ?electric|comfort|share|pet'
    + '|green|wav|connect|assist|premier|select|reserve|priority|electric))';
  var PRODUCT_TAG = '(?:(?:e?xclusive|early [lt]ook)\\b ?[x×]? ?)?';
  var PRODUCT_BEFORE_PAY = new RegExp(PRODUCT_NAME + ' ?' + PRODUCT_TAG + '\\+? ?$', 'i');
  var PRODUCT_TOP = new RegExp('^[^A-Za-z0-9]{0,3}' + PRODUCT_NAME
    + ' (?:e?xclusive|early [lt]ook)\\b', 'i');
  var PRODUCTS = {
    uberxxl: 'UberXXL', uberxl: 'UberXL', uberxshare: 'UberX Share',
    uberx: 'UberX', uberpool: 'UberX Share', share: 'UberX Share',
    blacksuv: 'Black SUV', black: 'Black', comfortelectric: 'Comfort Electric',
    comfort: 'Comfort', pet: 'Pet', green: 'Green', wav: 'WAV',
    connect: 'Connect', assist: 'Assist', premier: 'Premier',
    select: 'Select', reserve: 'Reserve', priority: 'Priority',
    electric: 'Electric'
  };
  function productName(said) {
    var key = said.toLowerCase().replace(/[^a-z]/g, '');
    if (!PRODUCTS.hasOwnProperty(key) && key.indexOf('uber') === 0) key = key.slice(4);
    return PRODUCTS.hasOwnProperty(key) ? PRODUCTS[key] : null;
  }
  function rideProduct(text, pay, where) {
    if (SCREEN_DD_OFFER.test(text)) return null;
    var at = null, m = null;
    if (pay !== null) {
      for (var i = 0; i < where.length; i++) {
        if (where[i].value === pay) { at = where[i].at; break; }
      }
    }
    if (at !== null) m = PRODUCT_BEFORE_PAY.exec(text.slice(Math.max(0, at - 48), at));
    m = m || PRODUCT_TOP.exec(text);
    return m ? productName(m[1]) : null;
  }
  /* The Boost+ or Peak Pay part of the payout, for the panel's "incl. $2.93
     Boost": a label, feeding no pay, verdict or rate. Its three shapes, the
     cents required, and why: see BOOST_SAID in rpi/offer_parser.py. The
     Python twin is boost_of. */
  var BOOST_AMOUNT = '[$S§]\\s?(\\d{1,2}[.,]\\d{2})';
  var BOOST_SAID = new RegExp(
    '(?:^|[^\\w.])' + BOOST_AMOUNT + '\\s*boost\\s*\\+?\\s*incl(?:uded|\\.)?\\b'
    + '|\\+\\s*' + BOOST_AMOUNT + '\\s*(?:boost|peak\\s*pay)\\b'
    + '|\\bboost\\s*\\+\\s*' + BOOST_AMOUNT, 'gi');
  function boostOf(text, pay) {
    var seen = {}, n = 0, boost = null, m;
    BOOST_SAID.lastIndex = 0;
    while ((m = BOOST_SAID.exec(text || '')) !== null) {
      var amount = m[1] !== undefined ? m[1] : m[2] !== undefined ? m[2] : m[3];
      var v = round2(parseFloat(amount.replace(',', '.')));
      if (!seen[v]) { seen[v] = true; n++; boost = v; }
    }
    if (n !== 1) return null;
    if (!(boost > 0) || (typeof pay === 'number' && !(boost < pay))) return null;
    return boost;
  }
  var SCREEN_UBER_OFFER = new RegExp(
    '\\d ?min\\w* ?\\( ?\\d|\\bmi\\)? ?total\\b|includes expected tip|\\bincl[.,]? ?tip\\b'
    + '|\\bexclusive\\b|est[.,]? ?delivery|\\bverified\\b|avg[.,]? ?wait time'
    + '|early [lt]ook|fast charger|matching may take', 'i');
  var SCREEN_DD_ELSEWHERE = new RegExp(
    'pick ?up from\\b|current task|pause orders|decline this offer|this dash so far'
    + '|dash summary|continue dashing', 'i');
  // DoorDash's screens of an order taken: dd.deliver and dd.pickup. What each
  // rests on (the owner's snaps of 31 Oct): see offer_parser.py.
  var SCREEN_DD_DELIVER = /\bdeliver(?:ing)? to\b|(?:^|\n)[^A-Za-z0-9\n]{0,3}dropoff[^A-Za-z0-9\n]{0,3}(?:\n|$)/i;
  var SCREEN_DD_OWN = /current task|pause orders|\d ?min to complete|this offer\b|this dash\b|\d ?min start\b/i;
  var SCREEN_DD_PICKUP = /^[^A-Za-z0-9]{0,4}pick ?up for\b/i;
  var DD_TOWN_ZIP = /^[A-Za-z][A-Za-z .'-]{1,30},? ?[A-Z]{2} ?\d{5}(?:-\d{4})?$/;
  var DD_NAV_BAR = /(?:\d|\b[lLIO])[\dlI]? ?min ?[©Oo0@] ?[\dO]{0,3}(?:[.,]\d)? ?mi\b/i;
  function ddTownAfterDeliver(text) {
    if (DD_NAV_BAR.test(text)) return false;
    var lines = text.split(/[\r\n]+/).map(normalize).filter(Boolean);
    for (var i = 0; i < lines.length; i++) {
      var m = /\bdeliver(?:ing)? to\b(.*)$/i.exec(lines[i]);
      if (m) return /[A-Za-z]{2}/.test(m[1]) && i + 1 < lines.length && DD_TOWN_ZIP.test(lines[i + 1]);
    }
    return false;
  }
  // "Pickup from" with "Order includes" under it, within DD_FROM_REACH lines,
  // and no offer's furniture on the frame: the taken order's store screen
  // (dd.pickup). See dd_pickup_from in offer_parser.py.
  var DD_FROM_REACH = 8;
  function ddPickupFrom(text) {
    text = String(text || '');
    if (SCREEN_DD_OFFER.test(text)) return false;
    var lines = text.split(/[\r\n]+/).map(normalize).filter(Boolean);
    for (var i = 0; i < lines.length; i++) {
      if (POPUP_PICKUP.test(lines[i])) {
        return lines.slice(i + 1, i + 1 + DD_FROM_REACH).some(function (x) {
          return POPUP_ORDER.test(x);
        });
      }
    }
    return false;
  }
  var SCREEN_PICKUP_NAV = /note from business|pick ?up in store|pick ?up order/i;
  var SCREEN_NAV = new RegExp(
    '\\bdeliver(?:ing)? to\\b|dropoff type|meet at (?:the )?door|complete delivery'
    + '|arriving soon|expected by \\d'
    + '|(?:\\d|\\b[lLIO])[\\dlI]? ?min ?[©Oo0@] ?[\\dO]{0,3}(?:[.,]\\d)? ?mi\\b', 'i');
  var SCREEN_LIMIT = /\blimit\b/i;
  var SCREEN_MATCHING = /matching in progress/i;
  var SCREEN_DD_FINDING = /finding offers|wait for offers|zone offer wait|likely to get offers/i;
  var SCREEN_UBER_FINDING = /finding trips|\by?ou.?re online/i;

  /* The delivery app's own word that a delivery is DONE, read off the screen
     it shows after one: {app, screen, pay, name}, or null. What each shape
     rests on (one DoorDash screen on record; no Uber one), and every screen
     refused because it comes before the drop: see delivered_screen in
     offer_parser.py. */
  var DELIVERED_DD = /this[ \t]*dash[ \t]*so[ \t]*far/i;
  var DELIVERED_DD_PAY = /this[ \t]*offer\b[^\n$\d]{0,6}\$[ \t]?(\d{1,3}[.,]\d{2})\b/i;
  var DELIVERED_UBER = /\b(?:delivery|trip)[ \t]+completed?\b/i;
  var DELIVERED_NOT = new RegExp(
    'complete[ \\t]*delivery|delivery[ \\t]*pin|confirm[ \\t]*order|current[ \\t]*task'
    + '|to[ \\t]+complete\\b|pause[ \\t]*orders|\\bdeliver(?:ing)?[ \\t]+to\\b|dash[ \\t]*summary'
    + '|\\bswipe\\b|\\bslide[ \\t]+to\\b', 'i');
  var DELIVERED_NOT_UBER = /\bdash(?:er|ing)?\b|door[ \t]*dash/i;
  var DELIVERED_TO = /\b[Dd]elivered[ \t]+[Tt]o[ \t]+([A-Z][A-Za-z'-]{1,20}(?:[ \t]+[A-Z][A-Za-z]{0,20}\.?)?)/;
  var DELIVERED_AMOUNT = /\$[ \t]?(\d{1,3}[.,]\d{2})\b/g;

  function deliveredScreen(text) {
    text = String(text || '');
    if (DELIVERED_NOT.test(text)) return null;
    var named = DELIVERED_TO.exec(text);
    var name = named ? named[1].trim() : null;
    if (DELIVERED_DD.test(text)) {
      var pay = DELIVERED_DD_PAY.exec(text);
      if (pay === null) return null;
      return { app: 'doordash', screen: 'dd.delivered',
               pay: parseFloat(pay[1].replace(',', '.')), name: name };
    }
    if (DELIVERED_UBER.test(text) && !DELIVERED_NOT_UBER.test(text)) {
      var amounts = [];
      (text.match(DELIVERED_AMOUNT) || []).forEach(function (a) {
        var v = parseFloat(a.replace(/^\$[ \t]?/, '').replace(',', '.'));
        if (amounts.indexOf(v) === -1) amounts.push(v);
      });
      return { app: 'uber', screen: 'uber.delivered',
               pay: amounts.length === 1 ? amounts[0] : null, name: name };
    }
    return null;
  }

  function screenType(text) {
    var screen = screenOf(String(text || ''));
    return { app: /^dd\./.test(screen) ? 'doordash' : screen === 'unknown' ? null : 'uber',
             screen: screen };
  }

  function screenOf(text) {
    if (SCREEN_DD_SWITCH.test(text)) return 'dd.switch';
    if (SCREEN_MATCHING.test(text)) return 'unknown';
    if (SCREEN_RADAR.test(text) && SCREEN_UBER_OFFER.test(text)) return 'tripRadar';
    if (placePopup(text) !== null) return 'dd.placePopup';
    if (SCREEN_DD_OFFER.test(text)) return 'dd.offer';
    if (SCREEN_ADDON.test(text)) return 'uber.addon';
    if (SCREEN_UBER_OFFER.test(text)) return 'uber.offer';
    // Every line, the bar's included: plannerLines stops above the bar.
    var lines = text.split(/[\r\n]+/).map(normalize);
    if (findPlanner(text) !== null
        || lines.some(function (l) { return SCREEN_PLANNER.test(l); })) return 'uber.planner';
    // After the offers, as an offer card lands on top of it; before DoorDash's
    // other screens, whose words ("this dash so far") it carries.
    var done = deliveredScreen(text);
    if (done !== null && done.app === 'doordash') return 'dd.delivered';
    if (done !== null) return 'uber.delivered';
    if (SCREEN_DD_DELIVER.test(text) && (SCREEN_DD_OWN.test(text) || ddTownAfterDeliver(text))) {
      return 'dd.deliver';
    }
    if (text.split(/[\r\n]+/).some(function (l) { return SCREEN_DD_PICKUP.test(normalize(l)); })
        || ddPickupFrom(text)) {
      return 'dd.pickup';
    }
    if (SCREEN_DD_ELSEWHERE.test(text)) return 'unknown';
    if (SCREEN_PICKUP_NAV.test(text)) return 'uber.pickupNav';
    if (SCREEN_NAV.test(text)) return 'uber.nav';
    if (SCREEN_DD_FINDING.test(text)) return 'dd.finding';
    if (SCREEN_UBER_FINDING.test(text) || SCREEN_RADAR.test(text)) return 'uber.finding';
    if (SCREEN_LIMIT.test(text)) return 'uber.nav';
    return 'unknown';
  }

  function labelledPickup(text, place) {
    var at = text ? text.indexOf(place) : -1;
    if (at <= 0) return false;
    // Everything before the place, not a window of it: a window was an
    // arbitrary number doing a job the letter rule already does, and on all 604
    // cards the two agree exactly.
    return PICKUP_LABEL.test(text.slice(0, at));
  }

  /* The card saying, in its own words, that it will not tell you where the job
     ends. Uber prints this instead of an address on a delivery offer: furniture,
     in a fixed place, meaning exactly one thing.

     Measured on 103 offers off this driver's own rig: 48 print it, and on every
     one the card names the merchant and nothing else. Not one of the 103 prints
     this sentence AND a second real place.

     On that export it refuses nothing the rule below would not also have
     refused. It is kept because it is the card stating the fact directly, where
     the other rule depends on the invention happening to contain the merchant's
     name — an accident of how this reader fails rather than something to lean
     on. */
  /* Screens that are the app talking about ITSELF, not offering a job.
   *
   * parse() has no offer-card token it can require. 79 of the owner's own 272
   * recorded cards carry none of "Accept", "Decline", "Guaranteed" or "Pickup"
   * — they are ride offers that read as a payout, a rating and two legs — so
   * demanding a positive anchor would refuse a third of the real traffic. The
   * only thing that can be required is the ABSENCE of the app's own furniture.
   *
   * Two screens in those 272 produced a verdict, and both were confident:
   * Uber's route planner ("Drive ... 50 min $120 ... Add stops < Share") read
   * as $120 over 105 minutes, $68.18/hr, a green ACCEPT; and DoorDash's idle
   * screen ("This dash / Finding offers. / You're in a good place to wait for
   * offers") read as $12.55 over 2 minutes, $376.50/hr. Neither is catchable
   * by the numbers — $68/hr is an ordinary rate, and $12.55 is under the flat
   * pay cap doubt() applies below ten minutes.
   *
   * TWO phrases, and both earn their place. Four were written first; mutation
   * testing showed the other two were already covered by "finding offers", and
   * a pattern nothing can show is dead weight. Each of these is the ONLY
   * evidence against its own phantom — including the second frame of the idle
   * screen, where most of the text did not survive the read.
   *
   * And Uber's own idle screen, which had none: the online map, its sheet
   * saying "You're online" or "Finding trips" (124 and 54 screen rows on the
   * journal on file, no offer row, never both on one), "You are online" in the
   * corpus's map-noise frame. NOT "Trip Radar": the pill bleeds into offer
   * cards read over the map, 308 offer rows of it. See NOT_AN_OFFER in
   * rpi/offer_parser.py, which the shared corpus holds this to. */
  var NOT_AN_OFFER = /add\s*stops|finding\s*offers|you(?:\W{0,3}re|\s*are)\s*online|finding\s*trips|this\s*dash\s*so\s*far/i;

  var DROPOFF_NOT_STATED = /custom[ea]r\s*drop\s*-?\s*off/i;

  /* The dropoff's shape on DoorDash's stops card (the owner's snaps of 31
     Oct): "Customer dropoff" over "Drop off 2 orders" is one customer with
     two orders; "Multiple dropoffs (2 stops)" is two customers. [dropoffs,
     orders], or [null, null] off any card that is not a stops card (Uber
     prints "Customer dropoff" too, meaning something else). Real digits; many
     beats one. See dropoff_shape / DROPOFFS_MANY in offer_parser.py. */
  var DROPOFFS_MANY = /multiple\s*drop\s*-?\s*offs?\s*(?:\(\s*(\d{1,2})\s*stops?)?/i;
  var DROPOFF_ORDERS = /drop\s*-?\s*off\s*(\d{1,2})\s*orders?\b/i;
  function dropoffShape(text) {
    text = String(text || '');
    if (!STORES_LINE.test(text)) return [null, null];
    var m = DROPOFFS_MANY.exec(text);
    if (m) {
      var n = m[1] ? parseInt(m[1], 10) : null;
      return [n !== null && n >= 2 ? n : null, null];
    }
    if (!DROPOFF_NOT_STATED.test(text)) return [null, null];
    m = DROPOFF_ORDERS.exec(text);
    var k = m ? parseInt(m[1], 10) : null;
    return [1, k !== null && k >= 1 ? k : null];
  }

  function placeKey(value) {
    return (value || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  }

  /* One end of the job wearing two readings of the same words. Containment
     rather than equality, because the ends come from different frames as often
     as not and one carries a tail of map furniture the other does not —
     "Chuy's nae" beside "Chuy''s heey". A real dropoff does not contain the
     whole merchant name, so this does not join two different places.

     The Pi has a fuzzier rule for merging readings across frames. This one runs
     in both ports and the shared corpus holds them to the same answers, so it
     has to be something the JavaScript can do identically. */
  function samePlace(a, b) {
    var x = placeKey(a), y = placeKey(b);
    if (!x || !y) return false;
    return x.indexOf(y) !== -1 || y.indexOf(x) !== -1;
  }

  /* The place the card's layout put at `want`, or null.

     Each end keeps the rule that already chose it, applied to the shorter
     list: findPickup scans FORWARD and takes the first, findDropoff scans
     BACKWARD and takes the last. So this narrows the candidates to the ones
     the card put at that end and changes nothing else - where the list order
     and the layout already agree, the answer is the one that was there before.

     Taking the last at BOTH ends was written first and the owner's week
     refused it: it swapped six pickups for a worse reading of the same street,
     and skipping the guards along with the scan cost another row its
     destination. See the Python twin, which carries both measurements. */
  function theOtherEnd(ends, i, mine) {
    var at = (ends && i < ends.length) ? ends[i] : null;
    /* null means the card did not say, which is not the card saying "the other
       one" and must not be read as it. Most entries are null: only the two-leg
       layout speaks at all. */
    return at !== null && at !== undefined && at !== mine;
  }

  function findDropoff(places, text, ends) {
    // The card said so itself. Nothing below can improve on that.
    if (text && DROPOFF_NOT_STATED.test(text)) return null;
    var startedAt = findPickup(places, ends);
    for (var i = (places || []).length - 1; i >= 0; i--) {
      /* The card printed this name against the FIRST leg, which is where the
         job starts. Every rule below is an inference off the STRING; this is
         where Uber put the words, and it outranks them. See placeEndsOf.

         It is what rows 213, 811 and 812 of the owner's week needed: two
         readings of the pickup's own street that samePlace cannot join are two
         entries, the last entry wins this scan, and the destination - in the
         middle of the list, read cleanly on every frame - was dropped. */
      if (theOtherEnd(ends, i, 1)) continue;
      if (PLACE_IS_A_SHOP.test(places[i])) continue;
      // ...and a place the card LABELLED as the pickup is a pickup, bracket or
      // no bracket. 112 of the 135 dropoffs the rig could not place on a map
      // were exactly this: an unbracketed shop name standing in for somebody's
      // front door. The word has to end right where the place begins.
      if (text && labelledPickup(text, places[i])) continue;
      // ...and where a job starts is not where it ends, whatever else is true.
      // The rule above can only refuse a place it can find in this frame's
      // text, and `places` is a union across frames while `text` is one frame.
      // On 103 real offers the old code recorded 57 dropoffs and 35 were this:
      // the restaurant being collected from, recorded as where the customer
      // lives. It is why a map of those rows could not be drawn.
      if (startedAt && samePlace(startedAt, places[i])) continue;
      return places[i];
    }
    return null;
  }

  /* Where it STARTS - for showing rather than judging, because the driver does
   * not take a second order whose pickup is far away in the first place. */
  /* The stores on DoorDash's stops card, one block each under the stops line:
     an icon and the store, then its street cut off by the card ("..."), and
     "Customer dropoff" or "Multiple dropoffs (2 stops)" after the last. A line
     is a street when it starts with a house number, ends where the card cut
     it, or carries a street word beside a comma. A name is only kept once the
     street under it has been seen. The Python twin, find_stores, has the
     shift this was read off. */
  // Two arms anchored for time, not meaning — see STORE_STREET in
  // offer_parser.py. The comma arm starts at the first comma of a stretch `.`
  // can cross, which here also stops at \r, U+2028 and U+2029, where
  // Python's stops only at \n.
  var STORE_STREET = new RegExp(
    '^\\W{0,4}\\d{1,6}\\s+[A-Za-z].*(?:' + PLACE_STREET.source + '|,|\\.\\.)'
    + '|(?:(?<!\\.)\\.{2,}|…)\\s*$|(?:^|[\\r\\u2028\\u2029])[^,\\r\\u2028\\u2029]*,.*'
    + PLACE_STREET.source + '|'
    + PLACE_STREET.source + '.*,', 'i');
  var STORE_END = /custom[ea]r\s*drop|multiple\s*drop|\baccept\b|\bdecline\b/i;
  var STORE_CHIP = /\b(?:pick\s*up|drop\s*off)\s*\d|\bid\s*check\b|\bage\s*21/i;
  var STORES_LINE = new RegExp(
    'ps\\s*\\(\\s*' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?\\s*m(?:i|iles?)\\b\\s*\\)', 'i');
  // Asked of the line with each whitespace character of either language one
  // space, one for one, and the name taken from the raw line: Python's \s in
  // these four is ASCII, and off one card the ports read "(2.6<U+FEFF>mi)"
  // and "Pick<U+00A0>up 2 orders" two ways. This port's answers were the
  // card's; Python's now match. With the line spaced, the \r, U+2028 and
  // U+2029 STORE_STREET's comma arm allows for never reach it. See _spaced in
  // offer_parser.py.
  var ONE_SPACE = /[\s\u001c-\u001f\u0085]/g;
  function spaced(line) { return String(line || '').replace(ONE_SPACE, ' '); }

  // The union of what the two languages call a space, as normalize() has it:
  // split and trimmed on this rather than on \s and trim(), which leave
  // U+001C-U+001F and U+0085 in a store's name where Python's split takes
  // them out. See _store_name in offer_parser.py.
  var STORE_SPACE = /[\s\u001c-\u001f\u0085]+/;
  var STORE_EDGES = /^[\s\u001c-\u001f\u0085]+|[\s\u001c-\u001f\u0085]+$/g;

  function storeName(line) {
    var words = line.split(STORE_SPACE).filter(function (w) { return w.length; });
    var cut = null, i;
    for (i = 0; i < Math.min(4, words.length); i++) {
      if (/^[A-Z]\S*[A-Za-z]/.test(words[i])) { cut = i; break; }
    }
    if (cut === null) {
      cut = 0;
      for (i = 0; i < Math.min(3, words.length); i++) {
        var w = words[i];
        if (!/[A-Za-z]/.test(w) || w.length === 1
            || (w.length <= 3 && /[^\w'’]/.test(w))) cut = i + 1;
      }
    }
    words = words.slice(cut);
    while (words.length && !/[A-Za-z0-9]/.test(words[words.length - 1])) words.pop();
    var name = words.join(' ');
    return /[A-Za-z]{2}/.test(name) ? name : '';
  }

  /* The store's door off the line under its name (the owner's 17 Oct
     afternoon shift): "113 <Name> St NE, Harrowen, 90660 GA", ZIP before the
     state, or "…, Harrowen, 30." with the ZIP cut by the card's edge. A house
     number (up to four icon marks in front), a street with two letters in a
     row, a comma, a town of capitalised words with three letters and no cut
     mark, then only the ZIP and the state, in either order, each once; a ZIP
     under five digits is the edge, dropped, and only as the last word.
     Anything else after the town refuses the line. Written out as
     "<n> <street>, <town>[, <ST> <ZIP>]". The Python twin, store_door /
     STORE_DOOR, says why each part is asked. */
  var STORE_DOOR = new RegExp(
    '^\\W{0,4}(\\d{1,6}[A-Za-z]?\\s+[^,]*?)\\s*,\\s*'
    + "([A-Z][A-Za-z'-]*(?:\\s+[A-Z][A-Za-z'-]*){0,3})\\s*(?:,\\s*([^,]*?))?\\s*$");
  var DOOR_ZIP = /^\d{5}\.?$/;
  var DOOR_STATE = /^[A-Z]{2}$/;
  var DOOR_CUT_ZIP = /^\d{0,4}(?:\.+|…)?$/;
  // The union of what the two languages call a space, as STORE_SPACE.
  var DOOR_SPACE = /[\s\u001c-\u001f\u0085]+/g;

  /* ...and the door the card cut before its town (the owner's DoorDash offer
     of 22 Oct: "830 <Name> Parkway North..." under the store, no comma): a
     house number, a name, a street type, and after the type at most one word,
     dropped unless it is a whole two-letter quadrant. Written out as the street
     alone. See STORE_DOOR_CUT in offer_parser.py. */
  var DOOR_HOUSE = /^\W{0,4}\d{1,6}[A-Za-z]?$/;
  var DOOR_WORD = /^[A-Za-z0-9][A-Za-z0-9'.-]*$/;
  var DOOR_TYPE = new RegExp('^(?:' + STREET_SUFFIX + ')\\.?$', 'i');
  function storeDoorCut(line) {
    var flat = String(line || '').replace(DOOR_SPACE, ' ').trim();
    if (flat.indexOf(',') >= 0) return null;
    var words = flat.replace(/\s*(?:\.+|\u2026)\s*$/, '').split(' ');
    if (words.length && /^\W{1,4}$/.test(words[0])) words = words.slice(1);
    // ...or as one character before the house number ("1 851 <Name> Blvd").
    if (words.length > 1 && words[0].length === 1 && DOOR_HOUSE.test(words[1])) words = words.slice(1);
    if (words.length < 3 || !DOOR_HOUSE.test(words[0])) return null;
    var k = -1;
    for (var i = 2; i < words.length; i++) if (DOOR_TYPE.test(words[i])) k = i;
    if (k < 0 || words.length - 1 - k > 1) return null;
    var mid = words.slice(1, k + 1);
    if (!mid.every(function (w) { return DOOR_WORD.test(w); })
        || !words.slice(1, k).some(function (w) { return /[A-Za-z]{2}/.test(w); })) return null;
    var keep = words.slice(0, k + 1);
    if (k + 1 < words.length && ['NW', 'NE', 'SW', 'SE'].indexOf(words[k + 1]) >= 0) {
      keep.push(words[k + 1]);
    }
    return keep.join(' ').replace(/^\W+/, '').replace(/\.+$/, '');
  }

  /* ...and the door cut just after its comma (the owner's DoorDash snaps of
     31 Oct: "4410 <Name> Road Northwest, ..." under the store, the town all
     cut away, or "..., Sm..."): the street before the comma is whole, so a
     compass word after its type is kept; after the comma only the edge's
     mark, or one capitalised word it took. Written out as the street alone.
     See _DOOR_TOWN_CUT in offer_parser.py. */
  var DOOR_TOWN_CUT = /^(.*?)\s*,\s*(?:[A-Z][A-Za-z]{0,15}\s*)?(?:\.\s*){2,}$|^(.*?)\s*,\s*(?:[A-Z][A-Za-z]{0,15}\s*)?\u2026\s*$/;
  var DOOR_COMPASS = /^(?:N|S|E|W|NE|NW|SE|SW|North|South|East|West|Northeast|Northwest|Southeast|Southwest)\.?$/;
  function storeDoorTownCut(line) {
    var flat = String(line || '').replace(DOOR_SPACE, ' ').trim();
    var m = DOOR_TOWN_CUT.exec(flat);
    if (!m) return null;
    var street = m[1] !== undefined ? m[1] : m[2];
    if (street.indexOf(',') >= 0) return null;
    var words = street.split(' ');
    if (words.length && /^\W{1,4}$/.test(words[0])) words = words.slice(1);
    if (words.length > 1 && words[0].length === 1 && DOOR_HOUSE.test(words[1])) words = words.slice(1);
    if (words.length < 3 || !DOOR_HOUSE.test(words[0])) return null;
    var k = -1;
    for (var i = 2; i < words.length; i++) if (DOOR_TYPE.test(words[i])) k = i;
    if (k < 0) return null;
    var after = words.slice(k + 1);
    if (after.length > 1 || (after.length && !DOOR_COMPASS.test(after[0]))) return null;
    if (!words.slice(1).every(function (w) { return DOOR_WORD.test(w); })
        || !words.slice(1, k).some(function (w) { return /[A-Za-z]{2}/.test(w); })) return null;
    return words.join(' ').replace(/^\W+/, '').replace(/\.+$/, '');
  }

  function storeDoor(line) {
    var flat = String(line || '').replace(DOOR_SPACE, ' ').trim();
    var cut = storeDoorTownCut(flat);
    if (cut !== null) return cut;
    var m = STORE_DOOR.exec(flat);
    if (!m) return storeDoorCut(line);
    var street = m[1], town = m[2], tail = m[3] || '';
    // Asked here, not in the pattern, which would backtrack n². See store_door.
    if (!/[A-Za-z]{2}/.test(street) || (town.match(/[A-Za-z]/g) || []).length < 3) return null;
    var state = null, zip = null;
    var words = tail.split(' ').filter(function (w) { return w.length; });
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (DOOR_ZIP.test(w) && zip === null) zip = w.replace(/\.$/, '');
      else if (DOOR_STATE.test(w) && state === null) state = w;
      else if (i === words.length - 1 && DOOR_CUT_ZIP.test(w) && zip === null) continue;
      else return null;
    }
    var rest = [state, zip].filter(Boolean).join(' ');
    return street + ', ' + town + (rest ? ', ' + rest : '');
  }

  /* DoorDash's map label: the customer's street, white on black above an
     offer card whose dropoff reads only "Customer dropoff" (the owner, 27
     Oct). "<house number> <street words>[ <type>][ <quadrant>]", one line, no
     town, or null; with `clipped` (the label ran into the screen's left edge)
     the number is dropped and the street stands alone. Refuses a time or
     money mark, the app's own words ("Uber", "Decline", "2 stops", "41 min"),
     a bare one-word street, and the store itself (`store`: the card's
     pickup name and door). A GUESS FOR DRAWING ONLY: the offer's
     `dropoffGuess`, never its `dropoff`. See MAP_LABEL_JUNK and map_label in
     offer_parser.py, which say why each part is asked. */
  var MAP_LABEL_JUNK = new RegExp(
    '^(?:uber|doordash|dasher|decline|accept|customer|dropoff|drop|pickup|pick|stops?|'
    + 'min|mins|minutes|mi|miles|incl|tips?|guaranteed|orders?|deliver|total|toot)$', 'i');
  var MAP_LABEL_MARKS = /[:$()+·•|@#%&*=<>\[\]{}]/;
  var LABEL_NUMBER = new RegExp('^' + DC + '{1,6}$');
  var LABEL_WORD = /^(?:[A-Za-z][A-Za-z'.-]*|\d{1,3}(?:st|nd|rd|th))$/i;
  var LABEL_DIR = new RegExp('^(?:N|S|E|W|NE|NW|SE|SW|North|South|East|West|'
    + 'Northeast|Northwest|Southeast|Southwest)\\.?$', 'i');
  var LABEL_TYPE = new RegExp('^(?:' + STREET_SUFFIX + ')\\.?$', 'i');
  var MAP_LABEL_LONGEST = 48;
  /* ...and DoorDash's ellipsis as the reader reads it, "..." or ".." or
     ". . ." far more often than "…" (the owner's snap of 2 Nov 16:31: the
     label "<n> <Name> Pkwy N..." refused, its "…" form taken): a trailing
     run of two dots or more, or a "…", taken off as "…" always was. One dot
     stays, an abbreviation's. See MAP_LABEL_CUT in offer_parser.py. */
  var MAP_LABEL_CUT = /\s*(?:…|\.\s*\.)[\s.…]*$/;

  /* ...and never the store's printed door, however the map spells it (the
     owner's snap of 7 Nov 21:34: the store printed "<n> <Name> Road
     Northwest, Solv…", the customer's label "<n> <Name> Dr NW"): a label
     whose house number and first street word are a store door's first two
     words is that store's (labelSameDoor), and one running on past its
     type and quadrant ("<n> <Name> Road Northwest <Town>") is a whole door
     with its town, which the customer's label never is. See MAP_LABEL_CUT's
     note in offer_parser.py. */
  function labelKey(text) {
    return (String(text || '').toLowerCase().match(/[a-z0-9]+/g) || []).join(' ');
  }

  function labelSameDoor(number, first, storeKey) {
    var words = storeKey.split(' ');
    return !!number && words.length > 1 && words[0] === number
      && words[1] === String(first || '').toLowerCase();
  }

  function mapLabel(text, clipped, store) {
    var flat = normalize(text).replace(MAP_LABEL_CUT, '')
      .replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9.]+$/g, '');
    if (!flat || flat.length > MAP_LABEL_LONGEST || MAP_LABEL_MARKS.test(flat)) return null;
    var words = flat.split(' ');
    if (words.length > 1 && words[0].length === 1 && !/^\d$/.test(words[0])
        && /\d/.test(words[1])) words = words.slice(1);
    var number = null;
    if (LABEL_NUMBER.test(words[0]) && /\d/.test(words[0])) {
      number = fixDigits(words[0]);
      words = words.slice(1);
    }
    if (!clipped && (number === null || !/^\d+$/.test(number) || number[0] === '0')) return null;
    if (!words.length || words.length > 6) return null;
    if (!words.every(function (w) { return LABEL_WORD.test(w); })
        || words.some(function (w) { return MAP_LABEL_JUNK.test(w.replace(/\.+$/, '')); })) {
      return null;
    }
    // A type, then a quadrant, then more words: a town after the street.
    for (var t = 0; t < words.length - 2; t++) {
      if (LABEL_TYPE.test(words[t]) && LABEL_DIR.test(words[t + 1])) return null;
    }
    var quadrant = null;
    if (words.length > 1 && LABEL_DIR.test(words[words.length - 1])) {
      quadrant = words[words.length - 1].replace(/\.+$/, '');
      if (quadrant.length <= 2) quadrant = quadrant.toUpperCase();
      words = words.slice(0, -1);
    }
    var street = plannerOrSlip(plannerPlSlip('1 ' + words.join(' '))).slice(2);
    words = street.split(' ');
    var typed = words.length > 1 && LABEL_TYPE.test(words[words.length - 1]);
    var names = typed ? words.slice(0, -1) : words;
    if (typed) {
      if (!names.some(function (w) { return /[A-Za-z]{2}/.test(w); })) return null;
    } else if (names.length < 2 || !names.every(function (w) { return /[A-Za-z]{3}/.test(w); })) {
      return null;
    }
    street = words.concat(quadrant ? [quadrant] : []).join(' ');
    var line = clipped ? street : number + ' ' + street;
    var key = labelKey(line);
    var stores = typeof store === 'string' ? [store] : Array.isArray(store) ? store : [];
    for (var i = 0; i < stores.length; i++) {
      var k = labelKey(stores[i]);
      if (k && (k === key || k.indexOf(key + ' ') === 0
                || (!clipped && labelSameDoor(number, words[0], k)))) return null;
    }
    return line;
  }

  /* `doors`, when an array is passed, is filled beside the return value with
     each store's door (storeDoor) off the line DIRECTLY under its name, or
     null: a chip line between them is skipped as always, and a street after
     one is not the name's door. See find_stores. */
  function findStores(rawText, doors) {
    var lines = String(rawText || '').split('\n'), at = -1, i;
    for (i = 0; i < lines.length; i++) {
      if (STORES_LINE.test(spaced(lines[i]))) { at = i; break; }
    }
    if (at < 0) return [];
    var out = [], pending = [], doorOf = [], underName = false;
    for (i = at + 1; i < lines.length; i++) {
      var line = lines[i], flat = spaced(line);
      if (STORE_END.test(flat)) break;
      if (STORE_CHIP.test(flat)) { underName = false; continue; }
      if (STORE_STREET.test(flat)) {
        if (pending.length) {
          // Raw, so the apostrophes are made one here: see oneApostrophe.
          out.push(oneApostrophe(pending.join(' ')).slice(0, MAX_PLACE));
          doorOf.push(underName ? storeDoor(line) : null);
        }
        pending = [];
        underName = false;
        continue;
      }
      var name = storeName(line);
      if (!name) {
        // A blank line is no line at all; anything else stands between.
        underName = underName && !line.replace(STORE_EDGES, '');
        continue;
      }
      // A name the card wrapped onto a second line starts with a letter and
      // no icon.
      if (pending.length === 1 && name === line.replace(STORE_EDGES, '')) pending.push(name);
      else pending = [name];
      underName = true;
    }
    if (doors) doors.splice.apply(doors, [0, doors.length].concat(doorOf.slice(0, MAX_PLACES)));
    return out.slice(0, MAX_PLACES);
  }

  function findPickup(places, ends) {
    /* The card's layout narrows both scans and replaces neither. Where it said
       nothing - every card that is not the two-leg shape, which is most of
       them - this reads exactly as it always did.

       The bracket rule is inside the narrowing rather than ahead of it, and
       row 113 of the owner's week is why: `Margdon Rd & Velmi Ct, Wemanee YF
       Long trip (45+ min)` ends in a bracket because UBER'S OWN BADGE is
       bracketed, so PLACE_IS_A_SHOP called the destination a merchant and
       returned it out of a list whose first entry was the real pickup. The
       bracket rule cannot tell a badge from a branch address; the layout can,
       and did, on four frames of eight. */
    var rest = [];
    for (var i = 0; i < (places || []).length; i++) {
      if (!theOtherEnd(ends, i, 0)) rest.push(places[i]);
    }
    for (var j = 0; j < rest.length; j++) {
      if (PLACE_IS_A_SHOP.test(rest[j])) return rest[j];
    }
    if (rest.length) return rest[0];
    /* Every name on this card, the card printed against the SECOND leg: rows
       307 and 1149 of the owner's week, where the pickup never read at all.
       There is no start here to give, and nothing is lost by refusing it -
       findDropoff is about to store that same string at the end it belongs to.
       `rest` is empty only when the layout SPOKE and named every entry an end,
       never merely because the list is: an empty list returned null before and
       still does. */
    return null;
  }

  /* `whose`, when an array is passed, is filled beside the return value with
     the leg each place was found against - an index into `legs`, or null for
     one found against the Pickup or Deliver-by label. Same shape as findPay's
     `_where` and for the same reason: the caller that needs to know where a
     place sat gets this pass's own answer rather than a second search that
     could disagree with it. See laidOutApproach, the rule it feeds.

     `lines` is where the reader began each line, as offsets into `text` - see
     lineStarts. Required: its one caller, parse, always has them, and a
     default for a caller that does not exist was a branch no input reached. */
  function findPlaces(text, legs, lines, whose) {
    var out = [], foundOn = [];
    function keep(value, leg) {
      value = symbolRunsOut(trimPlace(value));
      if (value.length < 3 || value.length > MAX_PLACE) return;
      if (closesWhatItNeverOpened(value)) return;
      if (!/[A-Za-z]{2}/.test(value)) return;
      for (var i = 0; i < out.length; i++) {
        if (out[i].toLowerCase() === value.toLowerCase()) return;
      }
      out.push(value);
      foundOn.push(leg === undefined ? null : leg);
    }

    PICKUP_ALL.lastIndex = 0;
    for (var m; (m = PICKUP_ALL.exec(text)) !== null;) {
      if (PICKUP_NOT_A_LABEL.test(text.slice(Math.max(0, m.index - 14), m.index))) continue;
      keep(m[1]);
      break;
    }

    /* A delivery card without a "Pickup" label puts the merchant straight after
       the deadline: "Deliver by 6:39 PM / Cherry Cricket / 4 items 0.6 mi".
       Not where the deadline line carries the distance - Uber's "Est.
       delivery 4:15 PM • 8.6 mi" - because that card's places follow its line
       the way a total leg's do and are read as a tail below. Read here as
       well, the merchant's branch is cut at its first digit and "Dave's Hot
       Chicken" is stored as a third place beside the two the tail finds. */
    var d = DELIVER_BY.exec(text);
    if (d && d[4] === undefined) {
      var after = text.slice(d.index + d[0].length, d.index + d[0].length + 60);
      keep(after.split(AFTER_DEADLINE_STOP)[0]);
    }

    /* `value` up to its town - see PLACE_ENDS_AT_TOWN, and ends_at_town in
       offer_parser.py for the measurements. Scraps between the comma and the
       town come out first, where the town did not follow the comma. A second
       name is kept unless the reader began a line with it, right after the
       town's first name, and that line is not address-shaped. */
    function endsAtTown(value) {
      value = String(value || '');
      var m = value.match(PLACE_ENDS_AT_TOWN);
      if (!m) {
        var cleaned = townPastScraps(value);
        m = cleaned.match(PLACE_ENDS_AT_TOWN);
        if (!m) return value;
        value = cleaned;
      }
      var town = value.slice(value.lastIndexOf(',', m[1].length - 1), m[0].length);
      // Only an address that has already reached a town, by the parser's own
      // rule for one, PLACE_TOWN - three letters or more. Row 304 of the
      // owner's week reads `Ridgewood Dr & Stillwood Ct, Dy` / `Marrowick 7`:
      // `Dy` is the icon row and `Marrowick`, on the next line, is the town.
      if (m[2] && PLACE_TOWN.test(town)) {
        var first = town.slice(1).trim().split(/\s+/)[0], name = m[3];
        for (var n = 0; n < lines.length; n++) {
          var at = lines[n];
          if (text.slice(at - first.length - 1, at + name.length) !== first + ' ' + name) continue;
          var below = n + 1 < lines.length ? lines[n + 1] : text.length;
          if (!looksLikeAPlace(text.slice(at, below))) return m[1];
        }
      }
      return m[0];
    }

    /* The tail of each leg, and of the deadline line on the card that prints
       its distance there: `Est. delivery 4:15 PM • 8.6 mi` stands where `27
       min (7.3 mi) total` stands on every other Early look card, and the
       merchant and the destination follow it in the same order, so they are
       read by the same code rather than by a second rule for one card. No
       leg, so `whose` records null for them. */
    var tails = [];
    for (var t = 0; t < legs.length; t++) {
      if (typeof legs[t].end !== 'number') continue;
      tails.push([legs[t].end,
                  (t + 1 < legs.length && typeof legs[t + 1].start === 'number')
                    ? legs[t + 1].start : text.length,
                  t]);
    }
    if (d && d[4] !== undefined) tails.push([d.index + d[0].length, text.length, null]);

    for (var q = 0; q < tails.length; q++) {
      var start = tails[q][0], stop = tails[q][1], j = tails[q][2];
      // 130 rather than 80. On the single-total delivery card the tail holds
      // the merchant AND the address, and 80 cut the town off the end of the
      // one that matters: "Triple Branches Ln & Tamarack Ct. Dor".
      var tail = text.slice(start, stop).slice(0, 130);
      tail = tail.split(PLACE_STOP)[0];
      // Trimmed before it is judged, not after. The test asks whether this is
      // an address, and the thing to ask it about is the string that would be
      // stored — `1 min ~ 4 . mins | . = | i oO < * ~~ agama ae ae; i Old
      // Mountain Rd NW, Tellmoor` passes on the address buried at the end of it
      // and then goes into the journal sludge and all.
      var pieces = [tail], bar = dividerBar(tail);
      if (bar >= 0 && looksLikeAPlace(trimPlace(tail.slice(bar + 1)))) {
        pieces = [tail.slice(0, bar), tail.slice(bar + 1)];
      }
      for (var k = 0; k < pieces.length; k++) {
        var piece = trimPlace(pieces[k]);
        // Two places in one tail, when the card wrote them that way. See
        // PLACE_MERCHANT: the merchant is kept without asking looksLikeAPlace,
        // because "Rick's Hotwings (Tellmoor)" names no street and no town and
        // is still exactly where the driver goes first.
        var pair = piece.match(PLACE_MERCHANT);
        if (pair) {
          keep(pair[1], j);
          var drop = endsAtTown(trimPlace(pair[2]));
          if (looksLikeAPlace(drop)) keep(drop, j);
          continue;
        }
        // Too long to store whole, and the reason it is too long is that it
        // holds BOTH ends of the job with no bracket between them.
        //
        // This was a silent drop: `keep` refuses anything over 60 characters,
        // so `Smash Hit Burgers - Tellmoor Ashgood Rd & Monarch Dr, Harrowen`
        // — sixty-one — went in the bin with the merchant, the junction and
        // the town in it, and the card stored no place at all. On the driver's
        // own 272 that happened 15 times. The cap is right: a journal full of
        // half-read map furniture is worse than one that cannot be searched.
        // What was wrong is throwing away a piece the parser's own test had
        // just called a place, and saying nothing.
        if (trimPlace(piece).length > MAX_PLACE && looksLikeAPlace(piece)) {
          PLACE_JUNCTION_AT.lastIndex = 0;
          var seams = [], sm;
          while ((sm = PLACE_JUNCTION_AT.exec(piece)) !== null) seams.push(sm.index);
          // Exactly one, or the parser does not know which ampersand is the
          // seam and does not guess. Two means either the merchant's own name
          // has an ampersand — `Freddy's Frozen Custard & Steakburgers Holby
          // Place Dr NW & Marlestock Pl NW, Ivyhame`, where splitting at
          // either puts half a street name on the wrong side — or the
          // 130-character window cut through a merchant's bracket and left
          // its back end here: `NW & Talletts Lake Blvd) Fenmarrow Dr &
          // Tallwick Dr, Harrowen`.
          //
          // That second one is why refusing is not merely cautious. The
          // destination in it is good, and keeping only that is still WRONG:
          // it goes into the list ahead of the merchant a later leg finds,
          // findPickup takes the first place and findDropoff takes what is
          // left, and the card comes out saying the job ENDED at Jersey
          // Mike's, which is where it began. A missing dropoff is a gap; that
          // is a wrong answer, and this parser may produce the first and not
          // the second.
          if (seams.length === 1) {
            var seam = seams[0];
            var shop = trimPlace(piece.slice(0, seam));
            var dest = endsAtTown(trimPlace(piece.slice(seam)));
            // Neither half is judged here and neither needs to be. `keep`
            // already refuses anything too short, too long or with no letters
            // in it, and a piece that begins at a junction match begins with a
            // capitalised street word and holds an ampersand — so asking
            // looksLikeAPlace about it was a test no input could fail, which
            // reads like a guard and guards nothing.
            //
            // The merchant is kept unasked for the same reason the bracketed
            // branch keeps it: "Smash Hit Burgers" names no street and no
            // town, and it is still where the driver goes first.
            if (shop) keep(shop, j);
            keep(dest, j);
            continue;
          }
        }
        piece = endsAtTown(piece);
        if (looksLikeAPlace(piece)) keep(piece, j);
      }
    }
    if (whose) {
      whose.length = 0;
      for (var w = 0; w < foundOn.length && w < MAX_PLACES; w++) whose.push(foundOn[w]);
    }
    return out.slice(0, MAX_PLACES);
  }

  function findLegs(text) {
    var legs = [], m;
    LEG.lastIndex = 0;
    while ((m = LEG.exec(text)) !== null) {
      // HOUR_ONLY is an empty match by itself, so `…hr (` with no hours and no
      // distance matches nothing at all; stepped past here, before any
      // `continue`, or exec finds the same empty match forever.
      if (m[0] === '') { LEG.lastIndex++; continue; }
      // An hour unit whose number has no real digit — "l hr", the lookalike
      // this file calls the commonest there is — is a leg that did not read,
      // not a leg with no hours. Matched, it silently dropped sixty minutes:
      // "l hr 10 min (4.6 mi) total" read as a ten-minute job, whole, no
      // doubt, $141/hr ACCEPT. Refused, the next frame supplies it.
      if (m[2] !== undefined && m[2] !== null && !/\d/.test(String(m[2]))) continue;
      // ...and an hour with a real digit that still is not a number: `1Lhr
      // 29 min`. LEG is case-insensitive, so DC's `l` also matches an `L`
      // that DIGIT_FIX does not map, toNumber gives null, and `|| 0` made it
      // no hours: a $31.28 89-minute card journalled `go` at 29 minutes on 12
      // Oct. Refused like the digitless hour. See find_legs in the Python port.
      if (m[2] !== undefined && m[2] !== null && toNumber(m[2]) === null) continue;
      // ...and the same leg again, when the hour's number did not read as a
      // number AT ALL. `Thr 21min` is `1hr 21min` with the 1 read as a T, and
      // T is deliberately not in DC - "too risky to match on", which is right,
      // because a T that really is a T must not become a 1. So the hours group
      // cannot match, the scan starts at the minutes, and the guard above
      // never runs: it is gated on that group HAVING matched. Sixty minutes
      // vanish from a leg that then looks clean, and isWhole calls the reading
      // finished. 21 frames of the owner's 5,491 state an hour this way; on 3
      // of 1,166 rows the damaged frames were the majority and all three were
      // journalled as `go` at 4-6x the real rate. See the Python port.
      if ((m[2] === undefined || m[2] === null)
          && HOUR_UNREAD.test(text.slice(0, m.index))) continue;
      var hours = toNumber(m[2]) || 0;
      var mins;
      if (m[3] === undefined || m[3] === null) {
        // A whole hour with no minutes printed (HOUR_ONLY): kept only with
        // its hours and the distance in its bracket. The hour's digit and
        // number were asked above, as they are of every leg.
        if (m[2] === undefined || m[2] === null
            || m[4] === undefined || m[4] === null) continue;
        mins = 0;
      } else {
        mins = toNumber(m[3]);
        // The number has to contain a real digit. "SI min" is two guesses
        // stacked, and stacked guesses are how noise becomes data - unless the
        // hour beside it has one: `1hrO min`, DoorDash's "1 hr 0 min". See
        // hourVouchesForMinutes.
        if (mins === null) continue;
        if (!/\d/.test(String(m[3])) && !hourVouchesForMinutes(m[2], mins)) continue;
      }
      var minutes = hours * 60 + mins;
      if (minutes <= 0 || minutes > 600) continue;

      // The distance printed BEFORE the time, if the card put it there. It
      // keeps the two rules a lone distance already keeps: a real digit, and
      // not preceded by a digit or a decimal point - without the second,
      // "1.9 mi" damaged to ".9 mi" reads as nine miles. When the lead matched
      // it begins the match, so m.index is where it starts.
      var lead = (m[1] === undefined || m[1] === null) ? null : m[1];
      if (lead !== null && (!/\d/.test(lead)
          || (m.index > 0 && '0123456789.,'.indexOf(text.charAt(m.index - 1)) >= 0))) {
        lead = null;
      }
      var start = m.index;
      // DoorDash's "3 stops (7.8 mi) · 30 min": the bracketed distance before
      // the time. See STOPS_LEAD. The leg starts at the bracket, so the
      // distance sits inside it and is not also an orphan.
      if (m[1] === undefined || m[1] === null) {
        var before = text.slice(Math.max(0, m.index - 40), m.index);
        var s = STOPS_LEAD.exec(before);
        if (s && /\d/.test(s[1])) {
          lead = s[1];
          start = text.lastIndexOf('(', m.index - before.length + s.index + s[0].indexOf(s[1]));
        }
      }
      // The bracketed one wins when a card prints both: the bracket is the card
      // saying which time this distance belongs to.
      var side = (m[4] === undefined || m[4] === null) ? lead : m[4];
      var miles = toNumber(side);
      // NOT the real-digit rule money and the lone distance now keep, and the
      // reason is worth writing down so it is not "fixed" later. Refusing
      // "(SO mi)" leaves the leg with a time and no distance, and on a single
      // leg the card labelled `total` that reading calls itself WHOLE: no
      // distance means no mileage charged, so "$12.45 20 min (SO mi) total"
      // goes from $32.85/hr with a distance to $37.35/hr without one,
      // unflagged. Today the same token becomes 50 miles, which checkDistance
      // catches as 150 mph and pulls back. A guard that turns a caught error
      // into a silent one is not a guard.
      if (miles !== null && (miles < 0 || miles > 500)) miles = null;
      // A decimal point is one or two pixels through a camera and is the first
      // thing to be lost, so remember whether this reading actually had one.
      var hadDecimal = side !== null && side !== undefined && /[.,]/.test(String(side));

      // Recover a decimal lost from this leg alone, before it reaches the sum.
      // "20 min (7.3 mi)" read as "(73 mi)" is a 219 mph leg, and left alone it
      // does more than inflate the distance: a merger keying legs by distance
      // files it as a third leg beside the real one, so a 23-minute card
      // reports 43 minutes.
      var fixed = recoverDecimal(minutes, miles, hadDecimal);
      miles = fixed.miles;
      // A bracketed distance with a leading zero and no point is a point the
      // reader lost: no card prints "(09 mi)", and "( 09 mi)" for "(+ 0.9 mi)"
      // is 49 mph over 11 minutes, which recoverDecimal lets stand. The leg is
      // left without its distance - `lostMiles` makes it uncertain and not
      // whole, and another frame supplies the real one. Only inside a bracket
      // the reader saw: "027 mi)" is the bracket itself read as a 0. See the
      // Python port for the measurements.
      if (!fixed.corrected && miles !== null && m[4] !== undefined && m[4] !== null
          && /\($/.test(text.slice(0, m.index + m[0].indexOf(m[4], m[0].indexOf('(') + 1)).replace(/\s+$/, ''))
          && /^[0Oo]\d/.test(side) && !hadDecimal) {
        miles = null;
      }
      // ...and the same lost point UNDER the speed line, where recoverDecimal
      // and checkDistance cannot see it: `50 min (45 mi) total` for a 4.5 mile
      // job is 54 mph, charged 45 miles, -$5.46/hr PASS where the card is
      // $11.55/hr. Uber prints the distance after its time to one decimal
      // place, so one of 10 or more with no point is suspect. Flagged, not
      // corrected: the reading's milesUncertain charges no mileage and caps
      // the verdict at CLOSE CALL until a frame reads the point. Not DoorDash's
      // `8.3 mi + 36 min`. See point_lost in the Python port.
      var pointLost = miles !== null && miles >= 10 && !hadDecimal && !fixed.corrected
        && m[4] !== undefined && m[4] !== null;

      // Uber labels a combined figure "total"; a card that has one is not also
      // listing its legs, so mixing the two would double count the trip.
      var tail = text.slice(m.index + m[0].length, m.index + m[0].length + 14).toLowerCase();
      legs.push({
        minutes: minutes, miles: miles, hadDecimal: hadDecimal || fixed.corrected,
        isTotal: /\btota?l\b/.test(tail), corrected: fixed.corrected,
        // Whether the card called this leg the drive to the pickup. See
        // APPROACH_TAIL and toPickup().
        isApproach: APPROACH_TAIL.test(tail),
        // Whether the card labelled this as part of the journey. Only
        // consulted for a leg with no distance, where it is the difference
        // between a leg that lost its miles and a line that never had any.
        labelled: LEG_TAIL.test(tail),
        // The same question asked of the card's punctuation rather than its
        // vocabulary: a bracket sitting where this leg's distance should be, on
        // a leg that has none. See LEG_LOST_MILES. Only meaningful when the
        // distance did not read, so it is not set when one did — a leg that has
        // its miles is already part of the journey.
        /* ...or the leg's own distance group matched and the token inside it
           would not become a number. The tail test can only ever see a bracket
           the LEG regex FAILED to consume, so it catches damage on the unit -
           "(8.1 m1)" - and is blind to damage on the DIGITS, which is the class
           this rule was written for. "(8.L mi)" is a 1 read as an L, the
           commonest single confusion there is: the bracket is swallowed by the
           match, the tail begins at the address, and the leg drops silently out
           of the journey - 17 minutes charged against 1.8 of 9.9 miles, whole
           and unflagged, a green $72.49/hr where the truth is $63.92. */
        lostMiles: miles === null && (side !== null && side !== undefined
                                      || LEG_LOST_MILES.test(tail)),
        // Whether the distance was printed AFTER the time — `14 min (3.7 mi)`,
        // the Uber layout — rather than before it, `8.3 mi + 36 min`,
        // DoorDash's one-line summary of a whole job. See halfARide.
        milesAfter: m[4] !== undefined && m[4] !== null,
        // A distance after its time, 10 mi or more, with no point read. See
        // pointLost above and distancePointLost.
        pointLost: pointLost,
        // Where this leg sat in the text, so the address printed after it can
        // be found without searching the whole card again.
        start: start, end: m.index + m[0].length
      });

      if (m.index === LEG.lastIndex) LEG.lastIndex++;
    }
    return legs;
  }

  /* ---------- plausibility ---------- */

  // No offer averages highway speed door to door once pickup, lights and
  // parking are in it. A reading above this means the distance was misread —
  // but see UNREADABLE_MPH: the line above which a reading is *treated* as
  // unusable is a good deal higher, because the two questions are not the same.
  var MAX_MPH = 55;

  // Above this a distance is not merely fast, it is not a distance.
  //
  // These were one constant, and conflating them cost real money. Losing a
  // decimal multiplies apparent speed by exactly ten, so a 6 mph shopping
  // errand comes back at 63 mph — which is why MAX_MPH sits at 55, well below
  // it, and why three cases in the shared corpus depend on recovery firing at
  // 63.5. But a reading that keeps its decimal cannot have lost one, and for
  // those the same 55 was being read as "this distance is unusable", which
  // makes rate() drop the mileage cost altogether and show gross as net.
  //
  // The owner's longest real offer is 115 miles in about two hours: 56 mph,
  // genuine, one mile per hour the wrong side of the line. It was shown at
  // $24.96/hr against a truth of $8.40 — a PASS dressed as a near-miss, on the
  // largest commitment on the board. Between 55 and here a distance is at most
  // a third out; ten times out is what zeroing the cost was written for.
  var UNREADABLE_MPH = 75;

  // Deliberately narrower than checkDistance: only ever divides by ten, only
  // when the reading had no decimal at all, and only when that lands the leg
  // back in a believable range. Anything else is left for the total to judge,
  // because leg times are whole minutes and a two-minute leg is too coarse to
  // argue with — a rounded 2 min over 2.0 mi is already "60 mph" and real.
  function recoverDecimal(minutes, miles, hadDecimal) {
    if (miles === null || miles === undefined || !minutes || hadDecimal) {
      return { miles: miles, corrected: false };
    }
    if (miles / (minutes / 60) <= MAX_MPH) return { miles: miles, corrected: false };
    var recovered = miles / 10;
    var mph = recovered / (minutes / 60);
    if (mph <= MAX_MPH) return { miles: recovered, corrected: true };
    return { miles: miles, corrected: false };
  }

  // Guards against the one OCR failure that silently inverts the answer:
  // losing the decimal in "3.6 mi" turns a 6 mph errand into a 63 mph one, and
  // the phantom 32 extra miles can swallow the whole fare as mileage cost.
  /* Whether a reading is enough to judge an offer on.
   *
   * A delivery card is complete without a duration, because its deadline is
   * one — but only once something has told it what time it is. rate() fills
   * that in; parse() must stay a pure function of its text.
   *
   * One function rather than the rule written out wherever it is needed. On the
   * Pi it had been written out twice, and the second copy — in the accumulator,
   * which recomputes it after merging frames — was missing the deadline clause,
   * so every card that gives a deadline instead of a duration parsed complete
   * and came back incomplete. Exported so the two ports cannot drift the same
   * way. */
  function isComplete(pay, minutes, deliverBy) {
    if (pay === null || pay === undefined || !(pay > 0)) return false;
    if (minutes !== null && minutes !== undefined && minutes > 0) return true;
    return deliverBy !== null && deliverBy !== undefined;
  }

  /* Whether a reading has nothing further to gain from another frame.
   *
   * Not the same question as isComplete, and the difference is what to do next:
   * complete means judgeable, whole means finished. A card missing a leg is the
   * same pay over less time, so it always reads *better* than the offer is.
   *
   * Written out by hand in two places before this, and both said `hasTotal or
   * legs >= 2`. A delivery card has neither — a deadline instead of a duration
   * and no legs at all — so every DoorDash offer was permanently a fragment:
   * never spoken, always question-marked, and left out of every figure on the
   * offers page.
   *
   * The deadline branch asks for the distance, which the legs branch gets for
   * free: rate() charges no mileage for a distance it does not have, so without
   * it such a card shows gross wearing net's clothes. There is no second leg to
   * wait for, so the distance is the one thing another frame can still add. */
  /* The leg that is the drive to the pickup, when the card split it out.

     The journal has always stored a card's TOTAL distance and time, which
     includes getting to the pickup. That is the right figure to judge an offer
     on - the driver spends it either way - and it is the wrong figure for
     every question about where the WORK is, because it moves with wherever the
     car happened to be when the card arrived.

     Two jobs at once is the question that needs the difference. How far the
     second pickup sits from the first dropoff cannot be recovered from a total
     with an unknown approach folded into it, and the card states the split
     perfectly plainly. It was being read and thrown away.

     Refuses in four cases rather than guessing, because every one of them
     would produce a wrong distance rather than no distance: fewer than two
     legs, where a lone "away" would let a caller work out a trip of zero; no
     leg the card named as the approach, which is most delivery cards; more
     than one leg claiming to be the approach, which is damage; and a leg whose
     own speed is impossible. The first three are about the SHAPE of the card,
     the fourth about the numbers on the leg that shape picked out - and
     nothing else asks, because checkDistance runs on the summed card, where
     one absurd leg can hide inside a believable total.

     A card names its approach leg with the word "away" or by where it printed
     the pickup - see laidOutApproach, which sets the same flag off the layout
     so this stays the only rule that decides.

     Returns the leg, or null. The caller subtracts. */
  function toPickup(legs) {
    if (!legs || legs.length < 2) return null;
    var approach = legs.filter(function (leg) {
      return leg && leg.isApproach && !leg.isTotal;
    });
    if (approach.length !== 1) return null;
    var leg = approach[0];
    /* The fourth refusal, and the only one about the NUMBERS rather than the
       shape - see the Python port for the measurement. One frame of row 18's
       eight read `1 min (46.0 mi)` where seven saw no approach at all, and the
       merge keeps it because isApproach is ORed so a glare frame cannot lose a
       real leg. UNREADABLE_MPH, not MAX_MPH: the corpus holds a 60 mph leg
       that is plausible and must survive. */
    if (leg.minutes && leg.miles !== null && leg.miles !== undefined
        && leg.miles / (leg.minutes / 60) > UNREADABLE_MPH) return null;
    return leg;
  }

  /* Which leg the card's LAYOUT calls the drive to the pickup, or null.

     APPROACH_TAIL is a word list and this driver's cards stopped using the
     word. Measured on a real week of 1,166 offers: "away" appears on 0 of
     them, while 110 print the split plainly -

         $26.04
         8 min (3.2 mi)                                <- the drive TO the pickup
         Ostor Chase NW & Ostor Overlook NW, Tellmoor  <- the pickup
         39 mins (25.1 mi)                             <- the trip
         Hale St NE & Ilsen Village Pkwy NE, Solvane   <- the dropoff

     The card's own statement is the ORDER: a leg, the place it arrives at, a
     leg, the place THAT one arrives at. So a leg followed by the pickup's name
     is the drive to the pickup, said positionally instead of in words.

     Not by size. On those cards the first leg is the shorter one on 62 of the
     100 that state both distances, so taking the smaller would be a guess
     dressed as a reading, and every fourth one would be wrong.

     Refuses wherever the layout is not that, because toPickup's rule is that a
     wrong split is worse than no split: anything but two legs; a leg the card
     called a `total`, which is the whole journey in one line and is also what
     a frame holding two delivery cards looks like; a card that named only one
     end, which is 10 of the week's 104 two-leg cards; and a pickup not sitting
     against the FIRST leg or a dropoff not against the second, which is the
     other 5 of those 10 - they print a place before any leg at all, a layout
     this rule cannot read and must not pretend to. */
  /* Whether the card printed the shape `leg, place, leg, place`.

     Written once and asked by both the rules that read that shape —
     laidOutApproach, which takes the drive to the pickup off it, and
     placeEndsOf, which takes which end each place is. Two copies of this
     question is the third fault class, and they would drift: the same card has
     to give the same answer to "is this the layout" whichever rule is asking.

     Anything but two legs cannot be this shape; a leg the card called a
     `total` is the whole journey in one line and cannot be half of it, which
     is also what a frame holding two delivery cards looks like; and legTravels
     refuses the pickup-wait line, which the card prints in exactly the slot
     the first leg occupies.

     BOTH legTravels calls are live here, and one looked dead an hour before
     this function existed: laidOutApproach adds a stronger guard of its own —
     the leg it publishes must STATE a distance — which subsumes legTravels for
     the FIRST leg, so while that was the only caller the first call could not
     change an answer and was deleted. placeEndsOf publishes no number and has
     no such guard, so for it that call is the only thing between a wait line
     and being read as where the job starts. A branch is dead only with respect
     to its callers. The Python twin is `two_leg_layout`.

     The distance guard is NOT here, deliberately: it belongs to
     laidOutApproach alone, because that rule publishes a number off the leg
     and this one only reads an order. */
  function twoLegLayout(legs) {
    if (!legs || legs.length !== 2) return false;
    if (legs[0].isTotal || legs[1].isTotal) return false;
    return !!(legTravels(legs[0]) && legTravels(legs[1]));
  }

  /* Which end of the job each place is, as the card's own ORDER states it.

     Returns a list beside `places`: 0 where the card put the name against the
     FIRST leg, which is where the job starts; 1 against the second, which is
     where it ends; null where the card did not say. All null unless the layout
     is the one twoLegLayout reads. The Python twin is `place_ends`, and the
     measurement is there: the merged list is in the order the FRAMES arrived,
     and reading it as the journey's order labelled the two ends wrongly on
     nine of the owner's 1,166 offers, in three shapes. */
  function placeEndsOf(legs, places, whose) {
    var out = [];
    for (var i = 0; i < (places || []).length; i++) out.push(null);
    if (!twoLegLayout(legs)) return out;
    for (var j = 0; j < out.length; j++) {
      var at = (whose && j < whose.length) ? whose[j] : null;
      if (at === 0 || at === 1) out[j] = at;
    }
    return out;
  }

  function laidOutApproach(legs, places, whose, pickup, dropoff) {
    if (!twoLegLayout(legs)) return null;
    /* The leg being PUBLISHED has to state its distance.

       The card prints a pickup-wait line in exactly the place the drive to the
       pickup goes — first, above the merchant — so `Avg. wait time at pickup:
       3 min` was published as the approach. legTravels is the project's test
       for "is this line a leg" and was tried here first; it accepts a leg on
       `lostMiles`, which is right where the question is whether a card is
       MISSING a distance and wrong where a number gets published off the
       answer. One frame whose merchant name fails to read leaves the tail
       after `3 min` beginning with the bracket below it, so the wait line
       looks like a leg — and the Pi's accumulator ORs isApproach across the
       window, so one such frame in five stamps the card.

       twoLegLayout above has already asked legTravels of both lines. For THIS
       leg that call cannot change the answer, because a line failing it has no
       distance and this guard refuses it anyway — but it is not dead, because
       placeEndsOf asks the same predicate and publishes no number. See the
       Python twin for the measurement. */
    if (legs[0].miles === null || legs[0].miles === undefined) return null;
    /* A card that already LABELLED a leg is not skipped here, and the case that
       decides it is a card whose word and whose layout name DIFFERENT legs.
       Skipping, the word would win and the trip would be published as the drive
       to the pickup. Marking both, toPickup sees two legs claiming to be the
       approach and refuses - the rule it already keeps for damage, and a
       contradiction between the two things a card says about itself is exactly
       that. Where the two agree, this marks a flag that is already set. */
    /* Load-bearing, and the two ports fail DIFFERENTLY without it: Python
       raises `ValueError: None is not in list` from places.index below, while
       this one returns null harmlessly because indexOf(null) is -1 and
       whose[-1] is undefined. So no shared-corpus case can catch its removal -
       only rpi/test_parser.py can, and this sentence is the record of why. */
    if (!pickup || !dropoff) return null;
    if (whose[places.indexOf(pickup)] !== 0) return null;
    /* No matching clause for the DROPOFF, and its absence is the measurement:
       findDropoff narrows by the same layout and drops every entry the card
       printed at the START end, so what it returns sits against the second leg
       or against no leg — and the second cannot happen, because a place with no
       leg came off the `Pickup` anchor and findDropoff's own labelled-pickup
       skip always matches it in a single-frame parse. Reached 110 times over
       1,476 real and corpus texts, and saw 1 every time. See the Python twin. */
    return 0;
  }

  function isWhole(parsed) {
    if (!parsed || !parsed.complete) return false;
    // Two shapes reach this. A raw parse() carries the legs themselves and no
    // summary; a reading merged across frames carries `hasTotal` and has
    // already trimmed the legs. Both are asked, because this scanner judges the
    // first and the rig judges the second, and they must agree about one card.
    var detail = parsed.legDetail || [];
    // A journey whose legs disagree about having a distance is not finished,
    // however many legs were found. `legs >= 2` below counts legs; it does not
    // ask whether they read. Another frame is exactly what fixes it.
    if (legsShortADistance(detail, parsed.miles)) return false;
    // ...and its mirror: a distance the card printed that no leg claimed. The
    // leg that lost its minutes was dropped whole, so the journey is short a
    // time AND short a distance, which flatters the rate twice.
    if (parsed.shortATime) return false;
    // A shop order whose item count did not read is not finished either.
    // The count is what the shopping allowance is charged on, and with it
    // lost the same card rated $24.74/hr CLOSE CALL over 38 minutes instead
    // of $16.79/hr PASS over 56. Another frame can still supply the count.
    if (parsed.shop === true && (parsed.items === null || parsed.items === undefined)) return false;
    if (parsed.hasTotal) return true;
    for (var i = 0; i < detail.length; i++) {
      if (detail[i] && detail[i].isTotal) return true;
    }
    if ((parsed.legs || 0) >= 2) return true;
    // One token, and whether it is half a journey or a whole job is decided by
    // whether the card labelled it — the same question legsShortADistance
    // asks, for the same reason. Uber labels every leg of a ride (away, trip,
    // total), so a labelled single leg has a sibling that did not read and
    // another frame can still supply it. An unlabelled one is the "2.4 mi ·
    // 20 min" line of a delivery card: a summary of the whole job, not a leg,
    // and there is no second half coming.
    //
    // This was 37 of the driver's own 309 cards, all reading `complete` and
    // never `whole`: shown with a question mark for the life of the offer,
    // never spoken, set aside on the offers page, and resampled until the card
    // went away — for a reading that had the pay, the distance and the time and
    // nothing left to learn.
    if ((parsed.legs || 0) === 1 && detail.length && !detail[0].labelled) {
      return parsed.miles !== null && parsed.miles !== undefined
        && parsed.minutes !== null && parsed.minutes !== undefined;
    }
    return !(parsed.legs || 0)
      && parsed.deliverBy !== null && parsed.deliverBy !== undefined
      && parsed.miles !== null && parsed.miles !== undefined;
  }

  /* True when some leg of a journey has a distance and another has none.
   *
   * The sum is then a whole journey's *time* against part of its distance, and
   * nothing downstream can tell. Every existing guard looks for a distance that
   * is too big — checkDistance catches a lost decimal turning a 6mph errand
   * into a 63mph one — and this failure produces one that is too small, which
   * reads as an ordinary slow trip and passes every check there is.
   *
   * Measured on a rendered card at three times the brightness it was exposed
   * for: "20 min (7.3 mi) trip" came back as "20 min (7.3 m1) trip", so the
   * second leg contributed its twenty minutes and no distance at all. The
   * reading was 23 minutes over 1.1 miles instead of 8.4, complete, whole,
   * unflagged, and rated — $41.01/hr for an offer worth $35.30/hr, because the
   * missing miles are missing *cost*. It errs optimistic, which is the one
   * direction that turns a pass into an accept. */
  /* A distance the card printed that no leg claimed.
   *
   * The mirror of legsShortADistance, and the more dangerous half: that one
   * catches a leg that lost its miles, this one catches a leg that lost its
   * MINUTES - and minutes are the denominator, so losing them makes the rate
   * look bigger twice over. The leg goes entirely, taking its distance with it.
   *
   * On these cards a bracketed distance belongs to the time printed beside it,
   * which is what LEG's own trailing group says. So a bracketed distance
   * sitting outside every leg is a leg the reader failed on.
   *
   * Five of this driver's 604 cards, two causes, four of them turning a PASS
   * into an ACCEPT: "$9.05 * 5.00 min (44 mi)", where the star rating sits
   * where the duration goes and "00" reads as zero minutes; and "ll min
   * (35 mi)", where the minutes are spelled entirely in stand-ins and are
   * correctly refused. Both refusals are right. What was wrong is that the
   * distance went with them.
   *
   * The answer is not to guess the missing time but to stop calling the
   * reading whole, so the rig keeps looking and a later frame supplies it. */
  var LEG_ORPHAN = new RegExp(
    '\\(\\s*(' + DC + '{1,3}(?:[.,]' + DC + '{1,2})?)\\s*m(?:i|ile|iles)\\b\\s*\\)', 'gi');

  /* Every orphan bracket, handed out so the two questions asked of them -
     is anything missing, and how much - are answered by one scan and one rule
     about what counts. */
  function orphanDistances(text, legs) {
    var m, i, inside, out = [];
    LEG_ORPHAN.lastIndex = 0;
    while ((m = LEG_ORPHAN.exec(text)) !== null) {
      if (m.index === LEG_ORPHAN.lastIndex) LEG_ORPHAN.lastIndex++;
      // The same real-digit rule the minutes beside it keep.
      if (!/\d/.test(m[1])) continue;
      inside = false;
      for (i = 0; i < legs.length; i++) {
        if (legs[i].start <= m.index
            && m.index + m[0].length <= legs[i].end) { inside = true; break; }
      }
      if (!inside) out.push(m);
    }
    return out;
  }

  function distanceWithoutATime(text, legs) {
    return orphanDistances(text, legs).length > 0;
  }

  /* How far the leg that lost its minutes was, if the card said.
   *
   * The same orphan brackets read as numbers rather than counted, because
   * WHICH leg went missing decides how bad the damage is and the card states
   * that in miles whether or not it labelled anything.
   *
   * Losing the approach leg costs a journey the two minutes it takes to reach
   * the rider. Losing the trip leg costs it the job. Both set shortATime, and
   * on this driver's own corpus they differ by a factor of eight:
   *
   *   $16.05 ٣ min (1.1 mi) away 20 min (7.3 mi) trip  -> $48/hr vs a true $42
   *   $16.05 3 min (1.1 mi) away ٢٠ min (7.3 mi) trip  -> $321/hr vs a true $42
   *
   * The largest, where there is more than one: what is asked downstream is how
   * much of the journey went missing, and the biggest missing piece answers it.
   * null when nothing is missing, and ALSO null when an orphan was found and
   * would not become a number - those two are told apart by `shortATime`, which
   * is true only in the second case. See mostOfTheJourneyMissing.
   *
   * LEG_ORPHAN is built with the 'i' flag, so DC matches `L` and `q` as well as
   * the characters it lists, and toNumber has no entry for either: `(3.q mi)`
   * is a bracket this pattern really produces. */
  function untimedMiles(text, legs) {
    var found = orphanDistances(text, legs), worst = null, i, value;
    for (i = 0; i < found.length; i++) {
      value = toNumber(found[i][1]);
      if (worst === null || value > worst) worst = value;
    }
    return worst;
  }

  /* True when the leg this reading could not time is bigger than the ones it
     could - so the minutes it is about to divide by are the small half.

     Compared against the distance the reading ENDED UP with, from any source,
     because that is the journey the rate is actually worked out over. Miles it
     has none of are the same case as miles smaller than the orphan: a reading
     with no distance and a 44-mile leg it could not time knows nothing about
     how long this job takes. */
  function mostOfTheJourneyMissing(parsed) {
    var lost = parsed.untimedMiles, held = parsed.miles;
    // No number for it: either nothing is missing, or a leg IS untimed and its
    // distance would not read either - a journey missing a piece of unknown
    // size, which is refused for the same reason a reading with no distance at
    // all is. `shortATime` is what tells the two apart.
    if (typeof lost !== 'number' || !isFinite(lost)) return !!parsed.shortATime;
    if (typeof held !== 'number' || !isFinite(held)) return true;
    return lost > held;
  }

  /* Whether this line is a leg of the journey or furniture beside it.

     A leg is part of the journey if it states a distance, if the card labelled
     it one, or if a distance is printed beside it that did not read. A
     minutes-only token with none of those is a wait line, a promo chip or an
     ETA badge — `Avg. wait time at pickup: 3 min` — and reading it as a leg
     switched the mileage cost off on a third of every offer read.

     Asked in two places and written once. legsShortADistance has always needed
     it; laidOutApproach needs the same question answered the same way, because
     the card's LAYOUT puts that wait line exactly where the drive to the pickup
     goes — first, above the merchant — so a card printing one had its wait
     published as the approach. The Python twin is `leg_travels`. */
  function legTravels(leg) {
    return (leg.miles !== null && leg.miles !== undefined)
      || !!leg.labelled || !!leg.lostMiles;
  }
  /* `miles` is the distance the READING ended up with, from any source, and is
     consulted only for the single-leg case. null or undefined means the reading
     has no distance at all - which is also the default, so a caller that
     forgets to say lands on doubt rather than on a number nobody checked. */

  /* True when a leg priced into the journey carries a distance of 10 mi or
     more printed after its time with no decimal point read (findLegs'
     `pointLost`). Asked of one frame's legs by parse() and, in the Python
     port, of a window's merged legs. See distance_point_lost. */
  function distancePointLost(legs) {
    return (legs || []).some(function (l) {
      return !!(l && l.pointLost && l.miles !== null && l.miles !== undefined);
    });
  }

  function legsShortADistance(legs, miles) {
    var list = [], i;
    for (i = 0; i < (legs || []).length; i++) if (legs[i]) list.push(legs[i]);
    /* A single leg used to be left alone entirely, because it can be a total,
       which states no distance and is a whole journey by itself. That exemption
       was never about the COUNT - it was about not being able to tell a total
       from a leg whose distance failed to read, and lostMiles is what tells
       them apart: a total prints no bracket where a distance would go, and a
       damaged leg still has one. Once the two-leg hole was closed this became
       the bigger half - 335 of the 337 damaged readings still publishing an
       optimistic rate had ONE leg.

       The miles guard is the whole risk. "Add a delivery" cards have one leg
       whose distance did not read AND a lone distance the branch in parse()
       recovers a few lines later, so they end up with the RIGHT number.
       Doubting those would throw away a good reading, which this project treats
       as exactly as bad as publishing a wrong one. */
    if (list.length === 1) {
      return !!list[0].lostMiles && (miles === null || miles === undefined);
    }
    // Two or more, and it does not ask whether any other leg kept its distance.
    // Both legs losing theirs is the worse case, not the exempt one: it leaves
    // miles null, which reads as "this card states no distance" rather than as
    // damage, so nothing marks it and its gross rate joins net ones in every
    // median. A single leg is left alone because it can be a total, which
    // states no distance and is a whole journey by itself.
    if (list.length < 2) return false;
    // A leg is part of the journey if it states a distance, if the card
    // labelled it one, or if a distance is printed beside it that did not read.
    // A minutes-only token with none of those is a wait line, a promo chip or
    // an ETA badge — not a leg the reader failed on. Their minutes are still
    // counted: the driver really does wait, and dropping the time would raise
    // the rate, the one direction that turns a pass into an accept.
    //
    // `lostMiles` is the third clause, and without it this rule was
    // unreachable: the label words are ride-card vocabulary this driver's cards
    // do not print, so damage that removed a leg's distance also removed the
    // leg from the set counted here. See LEG_LOST_MILES.
    var travel = [];
    for (i = 0; i < list.length; i++) {
      if (legTravels(list[i])) travel.push(list[i]);
    }
    if (travel.length < 2) return false;
    for (i = 0; i < travel.length; i++) {
      if (travel[i].miles === null || travel[i].miles === undefined) return true;
    }
    return false;
  }

  function checkDistance(minutes, miles, hadDecimal) {
    if (miles === null || minutes === null || minutes <= 0) {
      return { miles: miles, corrected: false, uncertain: false };
    }
    var mph = miles / (minutes / 60);
    if (mph <= MAX_MPH) return { miles: miles, corrected: false, uncertain: false };

    // A missing decimal is the likeliest cause, and only when the reading did
    // not have one to begin with. Recovering it must be visible, never silent.
    if (!hadDecimal && (mph / 10) <= MAX_MPH) {
      return { miles: miles / 10, corrected: true, uncertain: false };
    }
    // Nothing to recover, so the only question left is whether this is a fast
    // trip or a broken number — and those get different answers. See
    // UNREADABLE_MPH: calling a genuine 56 mph highway run unreadable makes
    // rate() charge no mileage at all, which is the one direction that turns a
    // PASS into an ACCEPT.
    if (mph <= UNREADABLE_MPH) {
      return { miles: miles, corrected: false, uncertain: false };
    }
    return { miles: miles, corrected: false, uncertain: true };
  }

  /* ---------- public ---------- */

  function parse(rawText) {
    var text = normalize(rawText);
    var legs = findLegs(text);
    // Asked once. The legs need the candidate positions and the reading needs
    // the amount, and they must be the same answer — two calls would be two
    // chances to disagree about which figure is the headline, which is the
    // whole thing this boundary rests on.
    var payWhere = [], payLabelled = [], payPointed = [];
    var pay = findPay(text, payWhere, null, payLabelled, payPointed);
    // cardSpan asks aCardAbove what oneCard asks, of the same legs — oneCard's
    // answer has the upper card's leg cut.
    var foundLegs = legs;
    legs = oneCard(legs, payWhere);
    // ...and the same boundary for every other field the card states. See
    // cardSpan: the legs were bounded and the distance, the deadline, the item
    // count and the merchant were not, so a frame holding two cards priced one
    // of them and described the other.
    var mine = onlyCard(text, cardSpan(payWhere, foundLegs));

    var totals = legs.filter(function (l) { return l.isTotal; });
    var used = totals.length ? totals : legs;

    var minutes = null, miles = null, hadDecimal = false, correctedLeg = false;
    for (var i = 0; i < used.length; i++) {
      minutes = (minutes || 0) + used[i].minutes;
      if (used[i].miles !== null) {
        miles = (miles || 0) + used[i].miles;
        if (used[i].hadDecimal) hadDecimal = true;
        if (used[i].corrected) correctedLeg = true;
      }
    }

    // A card gives distances to one decimal place, so a sum of them has one
    // decimal place. Binary floating point disagrees: 3.5 + 6.1 is
    // 9.600000000000001, and that went into the journal, into the CSV export
    // and into anything reading either. Rounded here rather than at each
    // display, so the stored number and the shown number are the same number.
    if (miles !== null) miles = round2(miles);
    var dist = { miles: miles, corrected: correctedLeg, uncertain: false };

    var itemMatch = mine.match(ITEMS);
    var items = itemMatch ? toNumber(itemMatch[1]) : null;
    if (items !== null && (items < 0 || items > 200)) items = null;
    var stopsMatch = STOPS_COUNT.exec(mine);
    var stops = stopsMatch ? parseInt(stopsMatch[1], 10) : null;


    // A delivery card states no duration and puts its distance on its own, so
    // neither reaches the sum above.
    //
    // "Consulted only when the legs found nothing" is what this used to say,
    // and `!used.length` is not that test. The commonest card this driver is
    // shown reads
    //
    //     $7.20 Guaranteed (incl. tips) 2.4 mi + 20 min @ Pickup McDonald's
    //
    // where the distance and the time are two halves of ONE line, not a
    // journey leg. The "20 min" half is picked up as a minutes-only leg, `used`
    // is therefore non-empty, and the "2.4 mi" sitting four characters away is
    // thrown out. On the driver's own 309-card export that happened 37 times —
    // 12% of every offer read — and all 37 for this one reason. No distance
    // means no mileage charged, which means the panel showed a ceiling as if it
    // were a rate: the exact failure the uncosted cap exists to contain,
    // arriving through the door the cap cannot see.
    //
    // The right test is the one legsShortADistance already uses. A leg is part
    // of the journey if it states a distance or the card labelled it one; an
    // unlabelled minutes-only token was never a leg. So a lone distance is
    // consulted when nothing that travels was found, which still leaves a real
    // ride card alone — its legs carry distances — and still refuses to hand a
    // stray number to a LABELLED leg that lost its own, because that is damage
    // and legsShortADistance is already saying so.
    var deadline = findDeadline(mine);
    var travelled = [];
    for (var t = 0; t < used.length; t++) {
      if (used[t].miles !== null || used[t].labelled) travelled.push(used[t]);
    }
    if (miles === null && !travelled.length) {
      // ...and never a distance inside a leg oneCard cut off: that is the
      // other card's journey, whatever span `mine` was given. A leg this card
      // kept is not asked ("l.S mi + 25 min" is one leg whose lead did not
      // read). See the Python twin.
      var cut = foundLegs.filter(function (l) { return legs.indexOf(l) < 0; });
      var lone = null, loneAll = new RegExp(LONE_MILES.source, 'gi'), lm;
      while ((lm = loneAll.exec(mine)) !== null) {
        // LONE_MILES spends one character in front of the figure where the
        // Python twin looks behind, so the figure starts one in, except at
        // the very start of the text.
        var at1 = lm.index + (lm.index > 0 || lm[0].indexOf(lm[1]) !== 0 ? 1 : 0);
        if (!cut.some(function (l) { return l.start <= at1 && at1 < l.end; })) {
          lone = lm;
          break;
        }
      }
      // "4, Smi ~ fast charger" is on a real card, and S reads as 5. A lone
      // distance is already the least anchored number the parser takes; one
      // spelled entirely in stand-ins is not anchored at all.
      //
      // ...unless it printed a decimal point, which is structure the badge does
      // not have. The badge shapes are bare - "Smi", "Lmi", "Imi" - while a
      // real distance reads "l.S" or "ll.l", and a "1" lost to an l or an I is
      // this OCR's commonest single confusion. Without this clause the card has
      // NO distance, so no mileage is charged, the rate goes UP and the verdict
      // is capped: "l.S mi + 25 min" on a $12.50 offer published $30.00/hr
      // CLOSE CALL where the truth is 1.5 miles and a $28.92/hr ACCEPT.
      if (lone && (/\d/.test(lone[1]) || LONE_DECIMAL.test(lone[1]))) {
        var v = toNumber(lone[1]);
        if (v !== null && v > 0 && v <= 500) {
          miles = round2(v);
          hadDecimal = LONE_DECIMAL.test(lone[1]);
        }
      }
    }

    /* The distance is checked HERE, below the lone-distance branch, and not
     * above it where this call used to sit.
     *
     * Above it, the check ran while `miles` was still null on every card whose
     * distance the legs did not carry — the delivery card that prints
     * "8.0 mi + 25 min", where the "25 min" half is a minutes-only leg and the
     * distance arrives from LONE_MILES a few lines below. So the distance was
     * set after the last check that could have looked at it, and then stamped
     * `milesChecked: true`, whose own comment claims checkDistance has already
     * run against the legs' own minutes. It had not.
     *
     * 140 of the 604 cards on file take that path. Five of them are damaged,
     * and were being published at 98, 117, 157, 196 and 2220 mph — three at a
     * NEGATIVE dollars per hour, because the phantom distance ate the fare as
     * mileage cost. checkDistance never returns null, so `miles === null` in
     * the branch above is unchanged by the motion, and every card whose
     * distance came from a leg gets the identical answer. */
    var checked = checkDistance(minutes, miles, hadDecimal);
    miles = checked.miles;
    dist.corrected = dist.corrected || checked.corrected;
    dist.uncertain = dist.uncertain || checked.uncertain;
    /* Asked HERE, below the lone-distance branch and below checkDistance, not
       up beside the leg sum where it used to sit. The single-leg clause turns
       on whether the reading ended up with a distance from anywhere, and up
       there the answer is only "did the legs carry one" - which on an "Add a
       delivery" card is No a few lines before the lone branch makes it Yes.
       The multi-leg branch does not look at miles at all. */
    dist.uncertain = dist.uncertain || legsShortADistance(used, miles);
    // ...and a distance whose point was lost under the speed line. See
    // pointLost in findLegs: the miles stay as read, uncharged.
    dist.uncertain = dist.uncertain || distancePointLost(used);

    var whose = [];
    // The reader's own line breaks go with it, as offsets into `text` - which
    // are offsets into `mine` too, because onlyCard blanks rather than slices.
    var places = findPlaces(mine, legs, lineStarts(rawText), whose);
    // A corner's or a door's quadrant read with a slip of its W: quadrantSlip.
    places = places.map(quadrantSlip);
    /* Which end of the job the card printed each name against, from this same
       pass's record of where they sat. Asked before the two ends, because it
       is what decides them when the card stated it. */
    var ends = placeEndsOf(legs, places, whose);
    /* DoorDash's stops card names its stores itself, and they are all the
       pickup end: "Multiple dropoffs" prints no customer, so without the ends
       the second store would be offered as the destination. See findStores. */
    var doors = [];
    var stores = findStores(rawText, doors);
    if (stores.length) {
      places = stores;
      ends = stores.map(function () { return 0; });
    } else {
      // ...and on Uber's delivery card a corner is the end, never the start.
      ends = cornerEnds(places, ends, totals.length > 0);
    }
    var pickup = findPickup(places, ends);
    var dropoff = findDropoff(places, text, ends);
    /* ...and that store's door, when the card printed it under the name: only
       ever the PICKUP's, found beside the store and nowhere else, so it cannot
       become the dropoff. See storeDoor. */
    var pickupLine = stores.length && stores.indexOf(pickup) >= 0
      ? doors[stores.indexOf(pickup)] : null;
    // How the card ends its list. See dropoffShape.
    var shape = dropoffShape(mine);
    /* The card can name its approach leg in words or by where it printed the
       pickup, and this is the second one. Written onto the leg rather than
       handed to toPickup, so the one rule that decides keeps deciding and so
       the flag travels: `legDetail` carries it to the accumulator, which ORs it
       across the window exactly as it already ORs a lost "away". A frame whose
       crop cut off the dropoff must not un-say a split a clearer frame read. */
    var laidOut = laidOutApproach(legs, places, whose, pickup, dropoff);
    /* In place, because `used` is these same objects whenever this fires - the
       rule refuses every card with a `total` leg, and `used` is only ever a
       different list when there is one. */
    if (laidOut !== null) legs[laidOut].isApproach = true;
    var approach = toPickup(used);
    return {
      pay: pay,
      // Whether that payout is the figure the card prints over its label (or
      // before the rider's star): see findPay's `labelled`.
      payLabelled: pay !== null && payLabelled.length > 0 && payLabelled[0],
      // ...and whether it was read with its decimal point and cents in the
      // figure itself: see findPay's `pointed` (accumulate.point_lost).
      payPoint: pay !== null && payPointed.length > 0 && payPointed[0],
      minutes: minutes,
      miles: miles,
      // Minutes since midnight, not a duration: converting one to the other
      // needs to know the time, and a parser that reads the clock cannot be
      // checked against a fixed corpus. rate() does the subtraction.
      deliverBy: deadline,
      // Where it goes, for finding this offer again months later. Empty unless
      // the card printed something anchored enough to trust.
      places: places,
      // The two ends, named. `places` is what the card said; these say which of
      // them is which, so a second offer can be judged against the one already
      // in the car. See findDropoff, which is the half that decides.
      pickup: pickup,
      dropoff: dropoff,
      // The pickup's street address off DoorDash's stops card, under the
      // store's name, or null (every Uber card). `pickup` stays the NAME, for
      // showing; Map view searches this for the pickup's pin in its place
      // (live.html mapWants). Never a place, never the dropoff. See
      // pickupLine in offer_parser.py.
      pickupLine: pickupLine,
      // ...and EVERY store's door, beside `places` and the same length, on
      // DoorDash's stops card (null where the line under a name was no door),
      // else []. A two-store offer has two pickups (the owner, 31 Oct: "the
      // pins for the pickup and drop off ... captured and mapped"). See
      // placeDoors in offer_parser.py.
      placeDoors: stores.length ? doors.slice() : [],
      // The card's dropoff shape: customers printed (1, N, or null) and the
      // orders under a lone customer. See dropoffShape.
      dropoffs: shape[0],
      dropoffOrders: shape[1],
      // ...and which end the CARD said each entry of `places` was, beside it,
      // so an accumulator can ask the same question of the merged list.
      // Travels for the same reason `legDetail[].isApproach` travels: this
      // frame knows where the words sat on the screen and a merged view cannot
      // work it out afterwards, because `places` is a union across frames and
      // the text beside it is one frame's. See placeEndsOf.
      placeEnds: ends,
      // A full street address, which an offer card almost never shows - Uber
      // does not say where a delivery ends until it has been accepted. Here so
      // the screen AFTER the accept can go through the same pipeline.
      //
      // "null on every one of the 604 offer cards on file bar three" is what
      // this said. Over the 900 texts on file now it is five: a merchant's
      // branch address carries the same `, ST ZIP` anchor a real one does. The
      // destination scan used to trust that count and had no guard of its own;
      // it refuses any frame carrying a payout now. See findAddress.
      address: findAddress(text),
      // Whether this is a screen rather than an offer. See NOT_AN_OFFER.
      // Reported, not acted on here: parse() says what it read and rate()
      // decides what to do about it, the same division the other doubts keep.
      notAnOffer: NOT_AN_OFFER.test(text || ''),
      // Whether this is the app's zone prompt — a bonus per order, which
      // findPay has already refused as a payout. See PAY_IS_PER_ORDER. Not a
      // doubt: with the bonus refused there is no payout and nothing for
      // rate() to withhold. It only lets the Pi's loop file the frame as a
      // prompt rather than as the screen after a card.
      //
      // `search` and not `test`: the pattern is global for findPay, and a
      // global pattern's test() starts from wherever the last one stopped.
      // search() always starts at the beginning and leaves lastIndex alone.
      promo: (text || '').search(PAY_IS_PER_ORDER) !== -1,
      // Whether the card REFUSED a destination, as opposed to the reader
      // simply not finding one. Uber prints "Customer dropoff" where the
      // address will be, so the address exists and the driver has not earned
      // it yet — one tap on the phone reveals it. Both arrive downstream as a
      // null dropoff and only this one is a state anybody can act on.
      endRefused: DROPOFF_NOT_STATED.test(text || ''),
      // The legs behind the sum, so a caller holding readings from several
      // frames can merge the ones a single frame missed.
      legDetail: used.map(function (l) {
        // `labelled` travels with them: isWhole re-runs legsShortADistance
        // over this projection, and a field the rule needs that does not
        // survive the trip is a rule that quietly stops working.
        return { minutes: l.minutes, miles: l.miles, isTotal: l.isTotal,
                 labelled: l.labelled, isApproach: l.isApproach,
                 lostMiles: l.lostMiles, pointLost: l.pointLost };
      }),
      // How much of the sum above is the drive to the pickup rather than the
      // job. Null whenever the card did not split it, which is most delivery
      // cards. See toPickup() for why it refuses rather than estimating.
      toPickupMinutes: approach ? approach.minutes : null,
      toPickupMiles: approach ? approach.miles : null,
      items: items,
      // DoorDash's "3 stops (7.8 mi)", as printed. Shown, never priced, and
      // not `legs`: the card times the whole job in one figure.
      stops: stops,
      legs: used.length,
      milesCorrected: dist.corrected,
      milesUncertain: dist.uncertain,
      // A distance is only as checkable as the time beside it. Where the card
      // states a time, checkDistance has run against it - whatever the
      // distance's source, since the call moved below the lone-distance branch;
      // on a card with no minutes it returned the number untouched, and this
      // says whether it may still be recovered later. See rate(), which is
      // where the clock is.
      //
      // The wording used to say "on a ride card", and that was the whole
      // defect: the delivery cards this driver is mostly shown DO state a time,
      // so they were stamped checked while their distance had met no check at
      // all - and this flag gates rate()'s second attempt.
      milesChecked: minutes !== null,
      milesHadDecimal: hadDecimal,
      // Whether the card printed a distance no leg claimed, which means a leg
      // lost its minutes and took its miles with it. See distanceWithoutATime:
      // not a number, but the reason the reading is not finished.
      //
      // Asked of THIS card's words against every leg the frame read, not of
      // the whole frame against the legs oneCard kept: that pairing read the
      // bracket of a leg the card boundary had cut as a leg that lost its
      // minutes, so row 908's frames went not whole with 5.4 untimed miles in
      // both ports and nothing could clear it. The Python twin says the rest.
      //
      // ...and a card cut off by the bottom edge after its first leg is short
      // a timed leg too, one whose distance nobody read. See halfARide.
      shortATime: distanceWithoutATime(mine, foundLegs)
        || halfARide(used, payWhere, foundLegs, miles),
      // ...and how far that leg was, which is what decides whether this is a
      // reading to hedge or one to refuse outright. See untimedMiles.
      untimedMiles: untimedMiles(mine, foundLegs),
      // Enough to act on: without pay and time there is no rate to show.
      complete: isComplete(pay, minutes, deadline),
      // Null when the card did not say — the top chip may simply not have been
      // inside the crop — which is different from "not a shop order".
      shop: SHOP_CARD.test(text) ? true : null,
      // ...and whether it is Uber's add-on, carried WITH the order in the car
      // on one trip, never instead of it (server.js placeTook). See isAddon.
      addon: isAddon(mine, pay, payWhere),
      // ...and Uber's Exclusive tag, a label only. See exclusiveTag.
      exclusive: exclusiveTag(text),
      // ...and Uber's ride product, a label only. See rideProduct.
      product: rideProduct(text, pay, payWhere),
      // ...and the Boost+ or Peak Pay part of the payout, a label only. See
      // boostOf.
      boost: boostOf(mine, pay),
      text: text,
      /* ...and the same reading before normalize() flattened it.
       *
       * `text` above is what this parser works on: whitespace collapsed to
       * single spaces, so every rule can be written without caring how the
       * engine broke the lines. That flattening throws away WHICH LINE each
       * figure was on, and the card's meaning is partly in its lines: "2.4 mi
       * + 20 min" is one line and therefore one journey, while a distance and
       * a duration on separate lines are two different facts.
       *
       * Kept beside rather than instead: normalize() is deterministic, so the
       * flattened form can always be made again from this one. */
      rawText: typeof rawText === 'string' ? rawText : String(rawText || '')
    };
  }

  /* ---------- rate ---------- */

  // Mirrors the manual app, plus a per-item allowance because shop-and-deliver
  // offers quote a time that assumes the shopping itself is instant.
  // The defaults, and the only values these ever take if what is in config.json
  // cannot be read as a number.
  var DEFAULT_SETTINGS = { target: 25, band: 15, costPerMile: 0, pad: 0,
                           secondsPerItem: 0 };

  // A number a person typed into config.json, or the default if it is not one.
  //
  // The driver is told to hand-edit this block, so `"target": "30"` with the
  // quotes left on, or a value deleted to `null`, is a keystroke away — and the
  // two languages got it wrong in opposite directions. Python multiplied a
  // string by a float and raised, inside the read guard, which reports a
  // permanent misconfiguration as one bad frame and suppresses the repeat: a
  // whole shift of no verdicts and no journal rows behind a green dot. This
  // side coerced silently, and `s.target || 25` turned a *deliberate* zero into
  // 25 while a deleted target put the accept floor at zero — which makes every
  // offer an ACCEPT.
  //
  // So a number is taken from anything that reads as one — "30" is what the
  // driver meant — and anything else falls back to the documented default.
  // Written the same way as offer_parser.setting so the two cannot answer
  // differently.
  function setting(value, fallback) {
    if (typeof value === 'boolean') return fallback;
    if (value === null || value === undefined) return fallback;
    if (typeof value !== 'number' && typeof value !== 'string') return fallback;
    // `Number('')` and `Number('  ')` are both 0, and 0 is a finite number, so
    // a target left as whitespace in config.json became a target of zero — every
    // offer an ACCEPT — while the Python read the same file and fell back to 25.
    // One config, two rigs, opposite verdicts, and nothing on either screen
    // saying which line it was using. Python's float() strips whitespace and
    // raises on what is left, so this has to do the same.
    if (typeof value === 'string' && value.trim() === '') return fallback;
    // The same guard toNumber uses, for the same reason and now on the same
    // pattern. `Number()` and `float()` are each generous and generous in
    // *different* ways: this read "0x10" as sixteen and refused "1_0", while
    // Python refused "0x10" and read "1_0" as ten. One config file grading the
    // same card against two different targets, with nothing on either screen
    // saying which, is the failure this function already exists to prevent.
    if (typeof value === 'string' && !NUMERIC.test(value.trim())) return fallback;
    var n = Number(value);
    return isFinite(n) ? n : fallback;
  }

  // What a real offer looks like from the outside, used to catch a reading that
  // cannot be true rather than a ride that is merely unusual.
  //
  // These come from 234 offers off a real rig. Three of them had lost a decimal
  // point — $11.84 read as $1184, $12.51 as $1251 — and two more had a misread
  // time that put the trip at 110 and 120 mph. All five were shown as ACCEPT,
  // in green, with a spoken "accept, three thousand five hundred an hour". The
  // journal flagged the first three afterwards and said nothing about the other
  // two, which is the wrong end of the problem: by then the driver has already
  // looked at the screen and decided.
  //
  // The bounds sit well clear of anything genuine in that data — the best real
  // offer was $45/hr, the fastest real trip averaged 56 mph over a 115-mile
  // highway run — so a card has to be misread, not just unusual, to trip them.
  var SANE_PAY = [1.0, 300.0];
  var SANE_MINUTES = [2.0, 240.0];
  var SANE_MPH = 75.0;
  // A rate no offer on these apps pays. Not a judgement about a good job — that
  // is what `target` is for — but the line above which the arithmetic itself
  // cannot be true, so the reading behind it is a misread rather than a
  // windfall. Measured against the owner's own shift of 202 offers: the highest
  // rate among readings whose distance was trusted was $37.29/hr, and
  // everything above $100/hr that shift was a lost decimal point. Five times
  // the highest real one, because a ceiling that clips a genuine surge hides an
  // offer the driver should have seen.
  var SANE_RATE = 200.0;
  // ...and only once the trip is long enough for a rate to describe it. A rate
  // ceiling on its own is wrong, because $/hr is unbounded as the duration
  // shrinks: $10 for a two-minute half-mile hop is $300/hr and is an ordinary
  // offer, which the corpus has held since before this check existed and which
  // the first version of it broke. Below ten minutes a few dollars of tip
  // dominates the rate; above it, the rate is a rate.
  var SANE_RATE_OVER_MINUTES = 10.0;

  // Every reason rate() can withhold a verdict for, in the order it asks them.
  // The twin of offer_parser.DOUBT_REASONS, which carries the argument for why
  // this list exists at all; `rpi/test_lint.py` holds the two side by side and
  // asks every screen to cover them.
  var DOUBT_REASONS = ['pay', 'time', 'rate', 'speed', 'leg', 'screen'];
  // ...and the four a TYPED entry can reach. See the Python twin: the keypad
  // builds its own parsed dict with no legs and no card text, so `leg` and
  // `screen` cannot fire there and naming them would be a dead branch.
  var TYPED_DOUBT_REASONS = ['pay', 'time', 'rate', 'speed'];

  // Why this reading cannot be true, or null if it might be. Written the same
  // way as offer_parser.doubt so the two cannot answer differently.
  //
  // Only the direction that produces a wrong ACCEPT is checked. A reading that
  // understates what an offer pays makes it look worse than it is, and the
  // driver declines something they might have taken — a real cost, but a
  // recoverable one, and the next offer is thirty seconds away. A reading that
  // overstates it puts them in a car for forty minutes for six dollars.
  function doubt(pay, minutes, miles) {
    // Not `isFinite`: Infinity and NaN are numbers, they are the two most
    // impossible values a pay can take, and guarding them out here returned
    // "nothing wrong with this reading" for both. The Python compared them
    // against the bounds and correctly called them doubtful, so the same card
    // was a query on the rig and a verdict on the phone. The bound checks below
    // reject them on their own — every comparison against NaN is false — which
    // is exactly how the Python does it.
    if (typeof pay !== 'number') return null;
    if (!(pay >= SANE_PAY[0] && pay <= SANE_PAY[1])) return 'pay';
    if (typeof minutes !== 'number') return null;
    if (!(minutes >= SANE_MINUTES[0] && minutes <= SANE_MINUTES[1])) return 'time';
    // Each of the two can be sane on its own and impossible together. $136 is
    // inside SANE_PAY and ten minutes is inside SANE_MINUTES, and $816/hr is
    // neither — it is a decimal point that did not survive the read.
    // Math.max, so the ceiling never loosens as the trip gets shorter. Written
    // as two branches first, and that made a STEP: below ten minutes nothing
    // but SANE_PAY's own $300 applied, so $136 over ten minutes was doubted at
    // $810/hr while the same $136 over NINE minutes was a green ACCEPT at
    // $899/hr. A guard a shorter trip walks under is not a guard. Below the
    // boundary this is a flat cap on the PAY — $33.33, the payout that reaches
    // SANE_RATE at ten minutes.
    if (pay / (Math.max(minutes, SANE_RATE_OVER_MINUTES) / 60) > SANE_RATE) {
      return 'rate';
    }
    // No isFinite: an infinite distance is judged by the bound like any
    // other, as the Python port judges it. NaN fails every comparison on
    // its own. The two ports answered this differently and the corpus is
    // what keeps them the same.
    if (typeof miles === 'number' && miles >= 1.0
        && minutes > 0 && miles / (minutes / 60) > SANE_MPH) return 'speed';
    return null;
  }

  // The five settings rate() judges with, and the names of any refused. The
  // twin of offer_parser.rate_settings, which says why at length: a minus sign
  // typed by mistake in config.json ADDED a costPerMile to the pay ($16, 30
  // min, 12 mi: $39.20/hr ACCEPT against $24.80 charged), shortened the trip
  // through pad or secondsPerItem, or with a band over 100 put the CLOSE CALL
  // floor below zero. A refused pad, secondsPerItem or band takes its default;
  // a refused costPerMile leaves the rate uncosted — a ceiling, capped at CLOSE
  // CALL. The target is left alone: 0 is a deliberate "show me everything".
  function rateSettings(settings) {
    var s = settings || {};
    var got = {}, refused = [];
    Object.keys(DEFAULT_SETTINGS).forEach(function (k) {
      got[k] = setting(s[k], DEFAULT_SETTINGS[k]);
    });
    ['costPerMile', 'pad', 'secondsPerItem'].forEach(function (k) {
      if (got[k] < 0) { refused.push(k); got[k] = DEFAULT_SETTINGS[k]; }
    });
    if (!(got.band >= 0 && got.band <= 100)) {
      refused.push('band'); got.band = DEFAULT_SETTINGS.band;
    }
    got.refused = refused;
    return got;
  }

  function rate(parsed, settings) {
    var s = settings || {};
    var rs = rateSettings(s);
    var target = rs.target;
    var band = rs.band;
    var costPerMile = rs.costPerMile;
    var pad = rs.pad;
    var secondsPerItem = rs.secondsPerItem;

    if (!parsed.complete) return { ready: false, state: 'empty' };

    // A delivery card gives a deadline where a ride card gives a duration. The
    // subtraction happens here rather than in parse(), because it needs to know
    // the time and a parser that reads the clock cannot be held to a fixed
    // corpus. `nowMinutes` is minutes since midnight; without it a card that
    // only has a deadline stays unjudged rather than being guessed at.
    var cardMinutes = parsed.minutes;
    var fromDeadline = false;
    if ((cardMinutes === null || cardMinutes === undefined)
        && parsed.deliverBy !== null && parsed.deliverBy !== undefined) {
      cardMinutes = minutesUntil(parsed.deliverBy, setting(s.nowMinutes, null));
      fromDeadline = cardMinutes !== null;
    }
    if (cardMinutes === null || cardMinutes === undefined || !(cardMinutes > 0)) {
      return { ready: false, state: 'empty' };
    }

    // Not on a deadline card. DoorDash prints "4 items" on a restaurant
    // pickup and states a deadline instead of a duration; the time to the
    // deadline already includes the wait at the counter, and charging the
    // allowance on top took a real $23.46/hr CLOSE CALL to $18.05/hr PASS
    // on a card nobody shops for. A shop order is charged whichever way it
    // states its time.
    var shopMinutes = (parsed.shop === true || !fromDeadline)
      ? (parsed.items || 0) * secondsPerItem / 60 : 0;
    var minutes = cardMinutes + pad + shopMinutes;
    // A trip that takes no time pays infinitely well, which is the kind of
    // arithmetic that ends in an ACCEPT on nonsense. parse() will not produce
    // a zero-minute offer, but `pad` is a number a driver edits by hand and a
    // negative one can cancel the trip out. This returned Infinity and state
    // 'go'; the Python threw ZeroDivisionError and took the scan loop with it.
    if (!(minutes > 0)) return { ready: false, state: 'empty' };
    // A distance we do not trust must not be turned into a cost. Falling back
    // to gross pay overstates the rate slightly; using a bad distance can
    // understate it enormously, which is the error that loses you money.
    // A distance is only as checkable as the time beside it, and a delivery
    // card states none — so checkDistance returned the number untouched and a
    // lost decimal went straight into the cost. "2.4 mi" read as "24 mi" is
    // charged $7.20 of mileage instead of $0.72: $18.1/hr becomes $2.5/hr,
    // unflagged. A ride card never had this hole; its legs carry their minutes.
    //
    // The machinery was always there and unreachable — it just needs a
    // denominator, and for a delivery card that is the time left until its
    // deadline, worked out here because it needs the clock. milesHadDecimal is
    // what stops the cure being worse: a card that really says "10.0 mi" must
    // not have its decimal recovered down to 1.0.
    var miles = parsed.miles;
    var milesUncertain = !!parsed.milesUncertain;
    var milesCorrected = !!parsed.milesCorrected;
    // `=== false` and not a falsiness test. A caller that builds this object by
    // hand — the keypad, a test, an older row being re-rated — has no such key,
    // and treating its absence as "not checked" let rate() recover a decimal
    // from a distance that had already been checked, or typed.
    if (parsed.milesChecked === false && miles !== null && miles !== undefined) {
      var rechecked = checkDistance(cardMinutes, miles, !!parsed.milesHadDecimal);
      miles = rechecked.miles;
      milesCorrected = milesCorrected || rechecked.corrected;
      milesUncertain = milesUncertain || rechecked.uncertain;
    }

    var cost = milesUncertain ? 0 : (miles || 0) * costPerMile;
    // ...and whether that leaves a rate the target can be compared against.
    //
    // `target` is a NET line — the driver set it against rates with their
    // running costs already taken off. When no cost could be taken off and a
    // cost per mile is configured, `perHour` is a gross figure and therefore an
    // UPPER BOUND on the offer rather than the offer itself.
    //
    // Measured on the owner's own shift of 202 offers: 108 of them, 53%, were
    // rated with no running cost at all, and the overstatement on the ones that
    // did state a distance ran to a median of 30% and a maximum of 334%. 33 of
    // the 35 ACCEPTs that shift came out of that pool, and 20 fall below the
    // target once the distance printed on the card is charged.
    //
    // The verdict is capped rather than the number withheld: CLOSE CALL is the
    // honest answer to "this might clear your line and I cannot tell".
    var uncosted = (costPerMile > 0 && cost === 0) || rs.refused.indexOf('costPerMile') >= 0;
    var net = parsed.pay - cost;

    var perHour = net / (minutes / 60);
    var floor = target * (1 - band / 100);
    // Judged on what the card said, not on what the arithmetic made of it:
    // `pad` and the shopping allowance are the driver's own additions and a
    // card is not misread for having them applied.
    //
    // `miles`, not `parsed.miles`: the distance this verdict was actually
    // reached with, including the recovery a few lines up. This line said
    // `parsed.miles` and the Python said `miles`, so on a delivery card the
    // browser doubted a reading it had already repaired - it published 2.4
    // miles, charged $0.72 of mileage on 2.4, printed the rate, and then
    // withheld the verdict because the number BEFORE the repair was 75.8 mph.
    // The Pi showed CLOSE CALL and the phone showed no verdict at all, for the
    // same card on the same clock. Introduced by d4cb918, which changed the
    // Python line and touched this file without making the matching change;
    // the shared corpus missed it because its fixture for that card asserts
    // miles and cost but never `state`.
    var why = doubt(parsed.pay, cardMinutes, miles);
    /* ...and the one kind of wrong rate no check on the figures can reach,
     * because every figure in it is a figure the card really printed.
     *
     * A leg that lost its minutes is dropped whole, so the journey comes out
     * over the WRONG leg rather than over a damaged number: $18.40 for the
     * five minutes it takes to reach the rider, on a card whose trip leg says
     * an hour and twenty-four. $220.80/hr, green, against a true $12.40 - and
     * doubt() passes it, correctly, because $18.40 and 5 minutes are each an
     * ordinary thing for a card to say and the pair clears SANE_RATE at the
     * ten-minute floor.
     *
     * What is wrong is not a number, it is that most of the journey is not in
     * the reading at all, and the card says so in the distance it printed
     * beside the minutes that did not read. Asked LAST: a reading already
     * doubted for its figures keeps the more specific reason. */
    if (!why && mostOfTheJourneyMissing(parsed)) why = 'leg';

    /* ...and a screen that is not an offer at all.
     *
     * Last of the reasons, because it is the least likely and the others are
     * about figures this one has no opinion on. Withheld rather than dropped,
     * like every other doubt: if this rule ever fires on a genuine card, a
     * withheld verdict costs one offer the driver can still see on the phone,
     * where refusing to parse would lose the row and leave a hole nothing
     * could account for later. See NOT_AN_OFFER. */
    if (!why && parsed.notAnOffer) why = 'screen';

    return {
      ready: true,
      minutes: minutes,
      shopMinutes: shopMinutes,
      net: net,
      cost: cost,
      // Echoed back so a display can say what it deducted and why, rather
      // than showing a number nobody can reconstruct. The target and band go
      // with it because a verdict outlives the settings that produced it: a
      // stored "PASS" means nothing a month later without the line it was
      // being held to at the time.
      costPerMile: costPerMile,
      target: target,
      band: band,
      perHour: perHour,
      // The same rate before running costs come off, over the same minutes.
      // A display that works this out for itself from the card's own time
      // divides by a different number as soon as `pad` or `secondsPerItem`
      // is set, and then the two rates it shows cannot be reconciled by
      // subtracting the cost it also shows.
      grossPerHour: parsed.pay / (minutes / 60),
      perMin: net / minutes,
      // Net, like perHour, so the two agree about what a dollar means. A
      // display showing one gross and the other net invites exactly the
      // arithmetic that does not add up.
      perMile: (miles && !milesUncertain) ? net / miles : null,
      // The distance this verdict was actually reached with, which is not
      // always the one the card appeared to state. Returned so the row that
      // gets written and the rate that gets shown cannot disagree about it.
      miles: miles === undefined ? null : miles,
      milesUncertain: milesUncertain,
      milesCorrected: milesCorrected,
      // The minutes the arithmetic used from the card, and whether they were a
      // stated duration or the time left until a delivery deadline. Those are
      // different claims and a record that cannot tell them apart cannot be
      // argued with later.
      cardMinutes: cardMinutes,
      fromDeadline: fromDeadline,
      // `ready` stays true and every number is still here, because the row has
      // to reach the journal: a reading this project got wrong is the most
      // useful row in the file, and one that is quietly dropped cannot be
      // studied or counted. What is withheld is only the verdict.
      doubt: why,
      // How much of the journey the reading could not time, when that is why
      // the verdict is being withheld. On the wire because the panel says it
      // out loud, and because a row saying only 'leg' cannot be argued with
      // later.
      untimedMiles: why === 'leg' ? parsed.untimedMiles : null,
      // Whether the rate above is the offer or only a ceiling on it, so a
      // display can say which it is showing rather than leaving two different
      // kinds of number looking identical.
      uncosted: uncosted,
      // Which settings were refused for this verdict (see rateSettings).
      refused: rs.refused,
      state: why ? 'doubt'
           // An upper bound may not clear a net target. Capped, not demoted
           // further: below the floor it is still 'no'.
           : (uncosted && perHour >= target) ? 'warn'
           : perHour >= target ? 'go'
           : perHour >= floor ? 'warn' : 'no'
    };
  }

  // `setting` is exported so the cross-language corpus can check it. It is the
  // function that decides what target an offer is judged against, it had
  // drifted, and nothing could see that because it was not reachable from a
  // test.
  return { parse: parse, rate: rate, normalize: normalize, lineStarts: lineStarts,
           toNumber: toNumber, payIsPrinted: payIsPrinted,
           setting: setting, rateSettings: rateSettings, doubt: doubt, round2: round2,
           DOUBT_REASONS: DOUBT_REASONS,
           TYPED_DOUBT_REASONS: TYPED_DOUBT_REASONS,
           DEFAULT_SETTINGS: DEFAULT_SETTINGS,
           findDeadline: findDeadline, minutesUntil: minutesUntil,
           findPlaces: findPlaces, trimPlace: trimPlace,
           findPickup: findPickup, findDropoff: findDropoff, storeDoor: storeDoor,
           mapLabel: mapLabel,
           placeEnds: placeEndsOf, twoLegLayout: twoLegLayout,
           findAddress: findAddress, findPlanner: findPlanner, sheetDropoff: sheetDropoff,
           navBanner: navBanner,
           quadrantSlip: quadrantSlip,
           placePopup: placePopup, ddPickupFrom: ddPickupFrom,
           plannerBounded: plannerBounded, plannerEnds: plannerEnds,
           plannerTitled: plannerTitled, plannerLaidOut: plannerLaidOut,
           plannerFramed: plannerFramed, plannerFoot: plannerFoot,
           screenType: screenType, SCREENS: SCREENS, exclusiveTag: exclusiveTag, rideProduct: rideProduct, deliveredScreen: deliveredScreen,
           looksLikeAPlace: looksLikeAPlace,
           isComplete: isComplete, isWhole: isWhole, toPickup: toPickup,
           /* Exported so the default can be checked directly. Everything that
              ships passes `miles`, so nothing reachable through parse() or
              isWhole() exercises the omitted argument — and the argument is
              the guard that decides whether a good reading is thrown away. */
           legsShortADistance: legsShortADistance,
           SANE_PAY: SANE_PAY, SANE_MINUTES: SANE_MINUTES, SANE_MPH: SANE_MPH,
           SANE_RATE: SANE_RATE, SANE_RATE_OVER_MINUTES: SANE_RATE_OVER_MINUTES,
           MAX_MPH: MAX_MPH, UNREADABLE_MPH: UNREADABLE_MPH,
           MAX_PLACE: MAX_PLACE, MAX_PLACES: MAX_PLACES};
}));
