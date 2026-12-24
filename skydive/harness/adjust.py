"""Turns "down a little", "bigger" or "take it" into changes to a box on the screen, without asking the model.

Only whole phrases made of known words count. Anything else is left for Claude, so ordinary talk never moves the box.
"""
from __future__ import annotations

import re

DIRS = {"up": (0, -1), "higher": (0, -1), "upward": (0, -1), "upwards": (0, -1), "down": (0, 1), "lower": (0, 1), "downward": (0, 1),
        "downwards": (0, 1), "left": (-1, 0), "right": (1, 0)}
SIZES = {"bigger": (1, 1), "larger": (1, 1), "expand": (1, 1), "grow": (1, 1), "smaller": (-1, -1), "tighter": (-1, -1), "shrink": (-1, -1),
         "wider": (1, 0), "narrower": (-1, 0), "thinner": (-1, 0), "skinnier": (-1, 0), "taller": (0, 1), "shorter": (0, -1)}
LITTLE = {"little", "bit", "tad", "slightly", "touch", "smidge", "smidget", "smidgen", "smidgeon", "hair", "tiny", "teeny", "inch", "notch", "nudge", "small", "slight", "littler", "lil", "pinch"}
LOT = {"lot", "way", "much", "far", "tons", "ton", "lots", "bunch", "big"}
AGAIN = {"more", "again", "another", "one", "time", "same", "further", "farther", "keep", "going"}
FILL = {"a", "the", "it", "that", "to", "go", "move", "scoot", "shift", "nudge", "slide", "bring", "make", "just", "please", "now", "some", "um", "uh",
        "of", "box", "over", "like", "okay", "ok", "even", "take", "can", "you", "side", "whole", "thing", "diagonal", "diagonally", "direction", "towards", "toward", "corner", "by", "an", "in", "my", "this", "me", "could", "would", "want", "need", "and", "also", "no", "wait", "actually", "still"}
TAKE = re.compile(r"(okay |ok |yeah |yes |alright |all right )*(take (it|that|the (shot|picture|screenshot|photo)|a (picture|screenshot))|capture( it| that)?|snap( it| that)?|"
                  r"(that s |that is |it s |looks |look )?(good|perfect|great|right there|it)|right there|there|stop there|done|yes|yeah|yep|okay|ok|go ahead|shoot|bet|cool|nice|awesome|sweet|lock it in|lock it|lock that in|grab (it|that)|get (it|that)|screenshot (it|that)|"
                  r"(that s|that is) (it|the one|fire|what i want|what i wanted)|(we|you) (re )?good|works( for me)?|that works|sounds good|love it|i like (it|that)|don t move( it)?|leave it( there)?|"
                  r"keep it( there)?|yup|sure|do it|cheese|now)( now| please| there| bro| man)*")
DROP = re.compile(r"(no )?(cancel( it| that)?|never ?mind|forget (it|about it)|don t take it|no screenshot|scrap (it|that)|forget that|stop the screenshot|get rid of (it|that))")
WHOLE = {"start over": ("reset",), "reset": ("reset",), "reset it": ("reset",), "from the start": ("reset",), "the way it was": ("reset",), "back to the start": ("reset",),
         "wrong way": ("flip",), "other way": ("flip",), "the other way": ("flip",), "no the other way": ("flip",), "opposite": ("flip",), "opposite way": ("flip",), "wrong direction": ("flip",),
         "other side": ("mirror",), "the other side": ("mirror",)}
WHOLE |= {k: ("half",) for k in ("too much", "too far", "that s too much", "that s too far", "not that much", "not that far", "not so much", "a little less", "less")}
WHOLE |= {k: ("back",) for k in ("go back", "back", "undo", "undo that", "put it back", "scratch that", "how it was", "take that back", "nah go back", "no go back")}
WHOLE |= {k: ("hold",) for k in ("wait", "hold on", "hang on", "hold up", "one second", "one sec", "give me a second", "give me a sec", "not yet", "hold it", "hmm", "let me think", "let me see")}
WHOLE |= {k: ("size", 1, 1, 1.0) for k in ("double it", "double the size", "twice as big", "two times bigger", "way bigger", "zoom way out")}
WHOLE |= {k: ("size", -1, -1, 1.0) for k in ("half the size", "half as big", "cut it in half", "way smaller", "zoom way in")}
WHOLE |= {k: ("size", -1, -1, .2) for k in ("zoom in", "closer", "too big", "it s too big", "that s too big")}
WHOLE |= {k: ("size", 1, 1, .2) for k in ("zoom out", "too small", "it s too small", "that s too small", "more room")}
WHOLE |= {k: ("size", *v, .2) for k, v in {"too wide": (-1, 0), "too narrow": (1, 0), "too tall": (0, -1), "too short": (0, 1)}.items()}
WHOLE |= {f"too {k}": (*v, "") for k, v in {"high": ("move", 0, 1), "low": ("move", 0, -1)}.items()}
HALF = re.compile(r"(just |only |get |take |do |make it )*(the |my )*(left|right|top|bottom|upper|lower) half( of the screen)?")
EDGE = re.compile(r"(go |move |move it |push it |bring it |take it )*(all the way|to the very|to the far|to the edge|as far as it goes)( to)?( the)? (left|right|up|down|top|bottom)( side| edge)?( of the screen)?")
FILLS = re.compile(r"(make it |go )*(the )?(full|whole|entire) (width|height)( of the screen)?")
FULL = re.compile(r"(no )?(take |just |get |do )*(the |a )*((picture|screenshot|shot) of )?(the |my )*(full|whole|entire) (screen|thing)( please| instead| now)*|"
                  r"(no |actually |please |just |can you |could you )*((take |get |grab |do )?(a |another )?(picture|pic|screenshot|screen shot|shot|capture) (of )?|capture |get |grab )"
                  r"((the |my |this )?(full |whole |entire )?(screen|desktop|monitor)|everything|it all|all of it)( please| instead| now)*")
MIDDLE = {"middle", "center", "centre"}
CORNER = re.compile(r"(go |move |put )*(it )?(to |in |at )*(the )?(?:(top|bottom|upper|lower) (left|right)|(center|centre|middle))( corner)?( of the screen)?")


def parse(text: str) -> list | None:
    """Steps like ("move", 0, 1, .07), ("size", 1, 1, .2), ("again", None), ("back",), ("corner", 1, 0), ("part", x, y, w, h), ("flip",), ("reset",), ("full",), ("hold",), ("take",), ("drop",)."""
    out = []
    text = re.sub(r"(?<=[a-z]) (?=[A-Z][a-z])", ". ", text).lower()       # two phrases the recognizer ran together
    text = re.sub(r"\b(up|down) ?(right|left|rite)\b", lambda m: f"{m[1]} {'left' if m[2] == 'left' else 'right'}", text)     # it writes "upright"
    for part in _parts(text):
        s = " ".join(re.sub(r"[^a-z0-9% ]", " ", part).split())
        if not s:
            continue
        step = _one(s)
        if step is None:
            return None
        if step:
            out.append(step)
    return out or None


def _parts(text: str) -> list:
    """Sentences, split at "and" too, except inside one diagonal such as "down and to the left a bit"."""
    out = []
    for part in re.split(r"[.;!?]+|\band then\b|\bthen\b", re.sub(r"-", " ", text)):
        whole = _one(" ".join(re.sub(r"[^a-z0-9% ]", " ", part).split()))
        out += [part] if whole and whole[0] == "move" and whole[1] and whole[2] else re.split(r",|\band\b", part)
    return out


def _one(s: str):
    if DROP.fullmatch(s):
        return ("drop",)
    if FULL.fullmatch(s):
        return ("full",)
    if m := CORNER.fullmatch(s):
        return ("corner", .5, .5) if m[7] else ("corner", float(m[6] == "right"), float(m[5] in ("bottom", "lower")))
    share = re.search(r" ?(?:by )?\b(\d{1,3}) ?(?:%|percent)", s)
    if share:                                    # "20 percent wider"
        s = " ".join((s[:share.start()] + s[share.end():]).split())
    s = s.replace("%", " ").strip()
    if s in WHOLE:
        step = WHOLE[s]
        return (*step[:3], .07) if step[0] == "move" else step
    if m := HALF.fullmatch(s):
        return ("part", *{"left": (0, 0, .5, 1), "right": (.5, 0, .5, 1), "top": (0, 0, 1, .5), "upper": (0, 0, 1, .5)}.get(m[3], (0, .5, 1, .5)))
    if m := EDGE.fullmatch(s):
        return ("corner", *{"left": (0., None), "right": (1., None), "up": (None, 0.), "top": (None, 0.)}.get(m[5], (None, 1.)))
    if m := FILLS.fullmatch(s):
        return ("part", *((0, None, 1, None) if m[4] == "width" else (None, 0, None, 1)))
    words = s.split()
    if MIDDLE & set(words) and all(w in MIDDLE | LITTLE | LOT | AGAIN | FILL for w in words):
        return ("toward", 0, 0, .2 if LITTLE & set(words) else .7 if LOT & set(words) else .4)      # part of the way to the middle
    known = [w for w in words if w in DIRS or w in SIZES]
    if all(w in DIRS or w in SIZES or w in LITTLE | LOT | AGAIN | FILL for w in words):
        size = "little" if LITTLE & set(words) else "lot" if LOT & set(words) else ""
        dirs = [DIRS[w] for w in dict.fromkeys(known) if w in DIRS]
        if dirs and len(set(known)) == len(dirs):
            dx, dy = sum(d[0] for d in set(dirs)), sum(d[1] for d in set(dirs))         # "down left" is one diagonal move
            if len(set(dirs)) <= 2 and (len(set(dirs)) == 1 or dx and dy):
                return ("move", dx, dy, _share(share) or {"little": .03, "lot": .16}.get(size, .07))
        elif len(set(known)) == 1:
            w = known[0]
            return ("size", *SIZES[w], _share(share) or {"little": .08, "lot": .45}.get(size, .2))
        elif not known and AGAIN & set(words):
            return ("again", size)
        elif not known and size == "little" and len(words) <= 3:
            return ("again", size)
    if TAKE.fullmatch(s):
        return ("take",)
    return () if all(w in FILL for w in words) else None


def _share(m) -> float:
    return min(100, int(m[1])) / 100 if m else 0


def apply(step: tuple, box: tuple, area: tuple, past: list) -> tuple:
    """The new box (x, y, width, height), kept inside the area. `past` holds (box before, step) and is updated."""
    x, y, w, h = box
    ax, ay, aw, ah = area
    kind = step[0]
    if kind == "reset":
        if past:
            box = past[0][0]
            past.clear()
        return box
    if kind == "flip":                           # undo the last move and go that far the other way
        if not past or past[-1][1][0] not in ("move", "size"):
            return box
        box, s = past.pop()
        return apply((s[0], -s[1], -s[2], s[3]), box, area, past)
    if kind == "back":
        return past.pop()[0] if past else box
    if kind == "half":
        if not past:
            return box
        a = past.pop()[0]
        return tuple((p + q) / 2 for p, q in zip(a, box))
    if kind == "again":
        last = next((s for _, s in reversed(past) if s[0] in ("move", "size", "toward")), None)
        if not last:
            return box
        step = (*last[:3], ({"move": .03, "size": .08, "toward": .2}[last[0]] if step[1] == "little" else last[3]))
        kind = step[0]
    if kind == "move":
        x, y = x + step[1] * step[3] * aw, y + step[2] * step[3] * ah
    elif kind == "size":
        nw, nh = (v * ((1 + step[3]) if d > 0 else 1 / (1 + step[3]) if d < 0 else 1) for v, d in ((w, step[1]), (h, step[2])))
        nw, nh = min(aw, max(40, nw)), min(ah, max(40, nh))
        x, y, w, h = x + (w - nw) / 2, y + (h - nh) / 2, nw, nh
    elif kind == "toward":
        x, y = x + (ax + (aw - w) / 2 - x) * step[3], y + (ay + (ah - h) / 2 - y) * step[3]
    elif kind == "corner":
        x, y = x if step[1] is None else ax + (aw - w) * step[1], y if step[2] is None else ay + (ah - h) * step[2]
    elif kind == "mirror":
        x = 2 * ax + aw - x - w
    elif kind == "part":
        x, y, w, h = (old if f is None else base + f * size for old, f, base, size in
                      zip(box, step[1:], (ax, ay, 0, 0), (aw, ah, aw, ah)))
    past.append((box, step))
    del past[1:-30]                              # the first one stays, for "start over"
    return min(max(x, ax), ax + aw - w), min(max(y, ay), ay + ah - h), w, h
