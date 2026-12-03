#!/usr/bin/env python3
"""Render the QNX Global Hackathon demo video (1920x1080, H.264 + AAC, English TTS narration).

Every terminal line and number on screen is read from real output files:
  docs/demo/capture/transcript.txt   - QNX 8.0 x86_64 QEMU run (docs/demo/capture_qemu_run.sh), with elapsed seconds
  docs/demo/capture/linux_repro.txt  - repro/run.sh on stock and patched Linux builds
  reentrant-init.patch               - the fix (diff excerpts)
  logs/qnx_uname.txt, logs/sdp_versions.txt
Narration: ffmpeg's built-in flite filter (offline, voice "slt"), one clip per caption line.
Usage: python3 docs/demo/make_video.py   (writes docs/demo/qnx-tbb-demo.mp4; scratch in docs/demo/build/)
"""
import os, re, shutil, subprocess, json
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
WORK = os.path.join(HERE, "build")
OUT = os.path.join(HERE, "qnx-tbb-demo.mp4")
W, H = 1920, 1080
FPS = 30
VOICE = "slt"
PAD = 0.45  # silence after each narration clip (s)

FD = "/usr/share/fonts/truetype/sand-box/google/"
MONO = FD + "IBM Plex Mono/IBMPlexMono-Regular.ttf"
MONO_B = FD + "IBM Plex Mono/IBMPlexMono-SemiBold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def font(path, size, weight=None):
    f = ImageFont.truetype(path, size)
    return f

def inter(size, wght):
    p = FD + "Inter/Inter-VariableFont_opsz,wght.ttf"
    try:
        f = ImageFont.truetype(p, size)
        axes = f.get_variation_axes()
        vals = []
        for a in axes:
            n = a.get("name", b"")
            n = n.decode() if isinstance(n, bytes) else n
            vals.append(wght if "eight" in n or n == "wght" else (min(max(size, a["minimum"]), a["maximum"]) if "ptical" in n or n == "opsz" else a["default"]))
        f.set_variation_by_axes(vals)
        return f
    except Exception:
        return ImageFont.truetype(SANS_B if wght >= 600 else SANS, size)

BG = (13, 17, 23); PANEL = (22, 27, 34); FG = (230, 237, 243); DIM = (139, 148, 158)
ACC = (88, 166, 255); RED = (248, 81, 73); GREEN = (63, 185, 80); YEL = (210, 153, 34); PURP = (188, 140, 255)

def read(rel):
    with open(os.path.join(REPO, rel)) as f:
        return f.read()

# ----------------------------------------------------------------------------------------------------- real inputs
TRANSCRIPT = [l.rstrip("\n") for l in read("docs/demo/capture/transcript.txt").splitlines() if l.strip()]
# the shell pipeline echoes the final tee'd lines twice at EOF if any; keep the run as-is but drop exact trailing repeats
while len(TRANSCRIPT) >= 6 and TRANSCRIPT[-3:] == TRANSCRIPT[-6:-3]:
    TRANSCRIPT = TRANSCRIPT[:-3]
LINUX = [l.rstrip("\n") for l in read("docs/demo/capture/linux_repro.txt").splitlines() if l.strip()]
UNAME = read("logs/qnx_uname.txt").strip()
SDPVER = re.search(r"com\.qnx\.qnx800/(\S+?)T", read("logs/sdp_versions.txt")).group(1)
PATCH = read("reentrant-init.patch").splitlines()

def patch_stats():
    add = sum(1 for l in PATCH if l.startswith("+") and not l.startswith("+++"))
    rem = sum(1 for l in PATCH if l.startswith("-") and not l.startswith("---"))
    return add, rem
ADD, REM = patch_stats()

def results():
    r = {}
    for l in TRANSCRIPT:
        m = re.search(r"RESULT (\w+)/(\w+): (.*)$", l)
        if m:
            r[(m.group(1), m.group(2))] = m.group(3)
    return r
RES = results()
assert RES[("stock", "two_ctors")].startswith("HANG") and RES[("patched", "two_ctors")] == "exit 0", RES

# ----------------------------------------------------------------------------------------------------- drawing
def wrap(d, text, f, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines

def base(title, caption, step=None):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    if title:
        d.rectangle([0, 0, W, 92], fill=PANEL)
        d.text((60, 46), title, font=inter(38, 700), fill=FG, anchor="lm")
        d.text((W - 60, 46), "oneTBB on QNX 8.0  ·  build-files#344", font=inter(24, 500), fill=DIM, anchor="rm")
    if caption:
        f = inter(34, 500)
        lines = wrap(d, caption, f, W - 240)
        top = H - 40 - 46 * len(lines)
        d.rectangle([0, top - 22, W, H], fill=(8, 10, 14))
        for i, l in enumerate(lines):
            d.text((W // 2, top + 46 * i + 20), l, font=f, fill=(255, 255, 255), anchor="mm")
    return im, d

def terminal(d, box, lines, colorize, fsize=24, title="terminal"):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=14, fill=(1, 4, 9), outline=(48, 54, 61), width=2)
    d.rounded_rectangle([x0, y0, x1, y0 + 40], radius=14, fill=(33, 38, 45))
    d.rectangle([x0, y0 + 26, x1, y0 + 40], fill=(33, 38, 45))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([x0 + 18 + i * 26, y0 + 12, x0 + 34 + i * 26, y0 + 28], fill=c)
    d.text((x0 + 110, y0 + 20), title, font=inter(20, 500), fill=DIM, anchor="lm")
    f = font(MONO, fsize); fb = font(MONO_B, fsize); lh = int(fsize * 1.32)
    y = y0 + 56
    for l in lines:
        segs = colorize(l)
        x = x0 + 24
        for text, col, bold in segs:
            ff = fb if bold else f
            d.text((x, y), text, font=ff, fill=col)
            x += d.textlength(text, font=ff)
        y += lh
    return y

def color_line(l):
    m = re.match(r"^\s*(\d+\.\d)\s(.*)$", l)
    ts, body = (m.group(1), m.group(2)) if m else (None, l)
    segs = []
    if ts is not None:
        segs.append((f"[{ts:>5}s] ", (110, 118, 129), False))
    if body.startswith("$"):
        cmd, _, cmt = body.partition("#") if " #" in body else (body, "", "")
        segs.append((cmd, ACC, True))
        if cmt: segs.append(("#" + cmt, DIM, False))
    elif "HANG" in body:
        segs.append((body, RED, True))
    elif body.startswith("RESULT") and "exit 0" in body:
        segs.append((body, GREEN, True))
    elif body.startswith("QNX "):
        segs.append((body, YEL, True))
    else:
        segs.append((body, FG, False))
    return segs

# ----------------------------------------------------------------------------------------------------- scenes
def s_title(cap):
    im, d = base(None, cap)
    d.text((W // 2, 300), "QNX Global Hackathon 2026", font=inter(34, 500), fill=ACC, anchor="mm")
    d.text((W // 2, 410), "Fixing a start-up deadlock in oneTBB", font=inter(78, 800), fill=FG, anchor="mm")
    d.text((W // 2, 505), "on QNX 8.0", font=inter(78, 800), fill=FG, anchor="mm")
    d.text((W // 2, 610), "Re-entrancy-safe allocator initialization  ·  qnx-ports/build-files#344",
           font=inter(32, 400), fill=DIM, anchor="mm")
    return im

def s_problem(n):
    def r(cap):
        im, d = base("1  The problem", cap)
        items = [
            ("Programs hang before main()", "when shared libraries allocate through TBB in constructors and libtbbmalloc.so.2 can be found"),
            ("Reported with OpenUSD", "every USD tool hung at load (qnx-ports/build-files#344)"),
            ("Only workaround: don't ship libtbbmalloc", "the whole application loses TBB's scalable allocator"),
        ]
        y = 190
        for i, (h, s) in enumerate(items[:n]):
            col = RED if i == 0 else FG
            d.rounded_rectangle([160, y, W - 160, y + 170], radius=18, fill=PANEL, outline=(48, 54, 61), width=2)
            d.text((210, y + 55), h, font=inter(46, 700), fill=col, anchor="lm")
            d.text((210, y + 118), s, font=inter(30, 400), fill=DIM, anchor="lm")
            y += 200
        return im
    return r

def arrow(d, a, b, col, w=5):
    d.line([a, b], fill=col, width=w)
    import math
    ang = math.atan2(b[1] - a[1], b[0] - a[0]); L = 20
    p1 = (b[0] - L * math.cos(ang - 0.45), b[1] - L * math.sin(ang - 0.45))
    p2 = (b[0] - L * math.cos(ang + 0.45), b[1] - L * math.sin(ang + 0.45))
    d.polygon([b, p1, p2], fill=col)

def s_cause(stage):
    def r(cap):
        im, d = base("2  Root cause: same-thread re-entry into std::call_once", cap)
        boxes = [
            ("library A constructor", "cache_aligned_allocate()", FG),
            ("first TBB allocation", "std::call_once(initialization_state, ...)", ACC),
            ("initialize_handler_pointers()", "dlopen(\"libtbbmalloc.so.2\")", ACC),
            ("QNX 8.0 loader, inside dlopen", "runs library B's pending constructor", YEL),
            ("library B constructor", "cache_aligned_allocate() -> std::call_once again", RED),
        ]
        shown = [0, 3, 4, 5, 5][stage]
        bw, bh, x = 1060, 104, 170
        ys = [130 + i * 142 for i in range(5)]
        for i in range(shown):
            t, s, col = boxes[i]
            d.rounded_rectangle([x, ys[i], x + bw, ys[i] + bh], radius=16, fill=PANEL, outline=col, width=3)
            d.text((x + 30, ys[i] + 32), t, font=inter(26, 500), fill=DIM, anchor="lm")
            d.text((x + 30, ys[i] + 72), s, font=font(MONO_B, 28), fill=col, anchor="lm")
            if i: arrow(d, (x + 90, ys[i - 1] + bh), (x + 90, ys[i] - 2), (110, 118, 129))
        if stage >= 4:
            # loop back from box 5 to box 2: waits for the call_once it is already inside
            xr = x + bw + 40
            d.line([(x + bw, ys[4] + bh // 2), (xr + 60, ys[4] + bh // 2), (xr + 60, ys[1] + bh // 2)], fill=RED, width=6)
            arrow(d, (xr + 60, ys[1] + bh // 2), (x + bw + 4, ys[1] + bh // 2), RED, 6)
            d.text((xr + 100, ys[2] + 20), "waits for itself", font=inter(40, 800), fill=RED)
            d.text((xr + 100, ys[2] + 80), "call_once is still in", font=inter(28, 400), fill=FG)
            d.text((xr + 100, ys[2] + 118), "progress on this thread", font=inter(28, 400), fill=FG)
            d.text((xr + 100, ys[3] + 40), "-> deadlock,", font=inter(32, 700), fill=RED)
            d.text((xr + 100, ys[3] + 84), "main() never runs", font=inter(32, 700), fill=RED)
        elif stage >= 1:
            d.text((x + bw + 80, ys[0] + 40), "glibc does not run other", font=inter(28, 400), fill=DIM)
            d.text((x + bw + 80, ys[0] + 78), "constructors inside dlopen;", font=inter(28, 400), fill=DIM)
            d.text((x + bw + 80, ys[0] + 116), "the QNX 8.0 loader does", font=inter(28, 400), fill=DIM)
        return im
    return r

def s_term(title, lines, ttitle, fsize=26, note=None):
    def r(cap):
        im, d = base(title, cap)
        y1 = 130 + 56 + int(fsize * 1.32) * max(len(lines), 8) + 20
        assert y1 <= 915, (title, len(lines))
        terminal(d, (110, 130, W - 110, y1), lines, color_line, fsize=fsize, title=ttitle)
        if note:
            d.text((W - 136, 150), note, font=inter(19, 400), fill=DIM, anchor="rm")
        return im
    return r

def diff_excerpt():
    keep = []
    want = [
        "+static thread_local bool initialization_in_progress = false;",
        "+static bool initialize_cache_aligned_allocator_checked() {",
        "+    if (initialization_in_progress) {",
        "+        reentered_during_initialization = true;",
        "+        return false;",
        "+    }",
        "+    std::call_once(initialization_state, &initialize_handler_pointers_guarded);",
        "+    return true;",
        "+}",
        None,
        " static void* initialize_allocate_handler(std::size_t size) {",
        "-    initialize_cache_aligned_allocator();",
        "+    if (!initialize_cache_aligned_allocator_checked()) return std::malloc(size);",
        None,
        "     bool success = dynamic_link(MALLOCLIB_NAME, MallocLinkTable, 4);",
        "+    if (success && reentered_during_initialization) {",
        "+        // Blocks were already handed out by the standard allocator during the nested call; keep using it.",
        "+        success = false;",
        "+    }",
    ]
    pl = set(PATCH)
    for w in want:
        if w is None:
            keep.append("@@ ... @@"); continue
        assert w in pl, "diff excerpt line not in patch: " + w
        keep.append(w)
    return keep
DIFF = diff_excerpt()

def s_diff(hl):
    def r(cap):
        im, d = base(f"3  The fix: src/tbb/allocator.cpp  (1 file, +{ADD} / -{REM})", cap)
        groups = {0: range(0, 9), 1: range(10, 13), 2: range(14, 19)}
        def col(i, l):
            on = hl is None or i in groups.get(hl, [])
            if l.startswith("@@"): return [(l, PURP, False)]
            c = GREEN if l.startswith("+") else RED if l.startswith("-") else FG
            if not on: c = tuple(int(v * 0.38 + 13 * 0.62) for v in c)
            return [(l, c, on and l[0] in "+-")]
        x0, y0 = 90, 125
        d.rounded_rectangle((x0, y0, W - 90, 870), radius=14, fill=(1, 4, 9), outline=(48, 54, 61), width=2)
        f = font(MONO, 23); fb = font(MONO_B, 23); y = y0 + 22
        for i, l in enumerate(DIFF):
            for text, c, b in col(i, l):
                d.text((x0 + 24, y), text, font=fb if b else f, fill=c)
            y += 37
        d.text((W - 110, 862), "excerpt of reentrant-init.patch", font=inter(22, 400), fill=DIM, anchor="rd")
        return im
    return r

def s_table(cap):
    im, d = base("5  Result on QNX 8.0 x86_64 (QEMU)", cap)
    cols = [140, 820, 1340]; y = 170
    hdr = ["program", "stock oneTBB", "patched oneTBB"]
    for c, h in zip(cols, hdr):
        d.text((c, y), h, font=inter(34, 700), fill=DIM)
    d.line([(120, y + 60), (W - 120, y + 60)], fill=(48, 54, 61), width=2)
    desc = {"two_ctors": "two libraries allocate in constructors (#344)",
            "normal_path": "no re-entry, real libtbbmalloc",
            "shim_main": "stand-in libtbbmalloc allocates in its constructor"}
    alloc = {}
    cur = None
    for l in TRANSCRIPT:
        m = re.search(r"\$ \./(\w+)\s+# (\w+) oneTBB", l)
        if m: cur = (m.group(2), m.group(1))
        m = re.search(r"allocator=(\w+)", l)
        if m and cur: alloc[cur] = m.group(1)
    y += 100
    for p in ["two_ctors", "normal_path", "shim_main"]:
        d.text((cols[0], y), "./" + p, font=font(MONO_B, 34), fill=FG)
        d.text((cols[0], y + 52), desc[p], font=inter(24, 400), fill=DIM)
        for c, v in zip(cols[1:], ["stock", "patched"]):
            res = RES[(v, p)]
            txt = "HANG" if res.startswith("HANG") else res
            colr = RED if res.startswith("HANG") else GREEN
            d.text((c, y), txt, font=inter(40, 800), fill=colr)
            sub = res[res.find("("):] if res.startswith("HANG") else (f"allocator={alloc[(v, p)]}" if (v, p) in alloc else "")
            d.text((c, y + 54), sub, font=font(MONO, 24), fill=DIM)
        y += 150
    d.text((140, y + 10), f"QNX SDP 8.0 ({SDPVER}), qcc 12.2.0, build-files ports/oneTBB recipe, qnx-ports/oneTBB qnx-v2022.3.0-rc1",
           font=inter(24, 400), fill=DIM)
    d.text((140, y + 48), "target: " + UNAME + "   ·   qemu-system-x86_64, TCG (no KVM)", font=inter(24, 400), fill=DIM)
    return im

def s_ship(n):
    def r(cap):
        im, d = base("6  Shipping it", cap)
        cards = [
            ("qnx-ports/build-files", "ports/oneTBB recipe: APPLY_PATCHES step applies the fix at build time",
             "draft patch in the repository; findings posted on issue #344", YEL),
            ("qnx-ports/oneTBB  pull request #1", "Fix start-up deadlock when allocator initialization is re-entered on the same thread",
             "github.com/qnx-ports/oneTBB/pull/1   (open)", ACC),
            ("uxlfoundation/oneTBB  pull request #2306", "Fix deadlock when the allocator initialization is re-entered on the same thread",
             "github.com/uxlfoundation/oneTBB/pull/2306   (open)", ACC),
        ]
        y = 160
        for i, (h, s, u, col) in enumerate(cards[:n]):
            d.rounded_rectangle([150, y, W - 150, y + 190], radius=18, fill=PANEL, outline=col, width=3)
            d.text((200, y + 50), h, font=inter(40, 700), fill=col, anchor="lm")
            d.text((200, y + 105), s, font=inter(28, 400), fill=FG, anchor="lm")
            d.text((200, y + 150), u, font=font(MONO, 25), fill=DIM, anchor="lm")
            y += 220
        return im
    return r

def s_close(cap):
    im, d = base(None, cap)
    d.text((W // 2, 330), "One small patch.", font=inter(80, 800), fill=FG, anchor="mm")
    d.text((W // 2, 440), "TBB-based software can start on QNX 8.0 again.", font=inter(50, 600), fill=GREEN, anchor="mm")
    d.text((W // 2, 590), "github.com/whhhh1500/qnx-tbb-reentrant-init", font=font(MONO_B, 38), fill=ACC, anchor="mm")
    d.text((W // 2, 660), "uxlfoundation/oneTBB#2306  ·  qnx-ports/oneTBB#1  ·  qnx-ports/build-files#344",
           font=inter(30, 400), fill=DIM, anchor="mm")
    return im

# transcript slices
def upto(pred):
    for i, l in enumerate(TRANSCRIPT):
        if pred(l): return TRANSCRIPT[: i + 1]
    raise SystemExit("transcript line not found")
Q_BOOT = upto(lambda l: " QNX " in l)
Q_STOCK = upto(lambda l: "RESULT stock/shim_main" in l)
Q_ALL = TRANSCRIPT
L_STOCK = LINUX[: [i for i, l in enumerate(LINUX) if "HANG" in l][0] + 1]
L_CMD = LINUX[:1]
qnote = "docs/demo/capture/transcript.txt  ·  [elapsed s] since QEMU start"
lnote = "repro/run.sh, 10 s timeout, Linux x86_64 GCC 14.2"
QT = "host -> QNX 8.0 x86_64 target (QEMU)"
LT = "Linux host"

# (caption shown, text spoken or None = same, renderer)
SEGMENTS = [
    ("This is a fix for a start-up deadlock in oneTBB on QNX 8.0, reported in qnx-ports/build-files issue 344.",
     "This is a fix for a start up deadlock in one T B B, on Q N X 8.0, reported in Q N X ports, build files, issue 344.", s_title),
    ("On QNX 8.0, a program can hang before main() when its shared libraries allocate through TBB in their constructors.",
     "On Q N X 8.0, a program can hang before main, when its shared libraries allocate through T B B in their constructors.", s_problem(1)),
    ("The reporter hit it with OpenUSD: every USD tool hung at load.",
     "The reporter hit it with Open U S D. Every U S D tool hung at load.", s_problem(2)),
    ("The only workaround was to stop shipping libtbbmalloc, giving up the scalable allocator for the whole application.",
     "The only workaround was to stop shipping lib T B B malloc, giving up the scalable allocator for the whole application.", s_problem(3)),
    ("The first TBB allocation sets up the allocator inside std::call_once, and that calls dlopen on libtbbmalloc.",
     "The first T B B allocation sets up the allocator inside call once, and that calls D L open on lib T B B malloc.", s_cause(1)),
    ("On QNX, that dlopen also runs the constructors of other libraries that are not initialized yet.",
     "On Q N X, that D L open also runs the constructors of other libraries that are not initialized yet.", s_cause(2)),
    ("If one of them allocates through TBB, the same thread enters the same call_once while it is still in progress.",
     "If one of them allocates through T B B, the same thread enters the same call once, while it is still in progress.", s_cause(3)),
    ("call_once waits for itself. The thread never returns, and main() is never reached.",
     "Call once waits for itself. The thread never returns, and main is never reached.", s_cause(4)),
    ("glibc does not do this, so on Linux I built a fake libtbbmalloc whose constructor allocates through TBB.",
     "G lib C does not do this. So on Linux, I built a fake lib T B B malloc, whose constructor allocates through T B B.",
     s_term("4  Reproducer on Linux", L_CMD, LT, note=lnote)),
    ("Stock oneTBB hangs. Upstream master hangs the same way.",
     "Stock one T B B hangs. Upstream master hangs the same way.", s_term("4  Reproducer on Linux", L_STOCK, LT, note=lnote)),
    (f"The fix touches one file, allocator.cpp: {ADD} lines added, {REM} removed.",
     f"The fix touches one file, allocator dot C P P. {ADD} lines added, {REM} removed.", s_diff(None)),
    ("A thread-local flag marks the thread that is running the initialization. A nested call on that thread skips call_once.",
     "A thread local flag marks the thread that is running the initialization. A nested call on that thread skips call once.", s_diff(0)),
    ("The nested allocation is served by the standard allocator.",
     None, s_diff(1)),
    ("The outer initialization then settles on the standard allocator too, so every block is freed by the allocator that made it.",
     None, s_diff(2)),
    ("Other threads still wait normally, and a process without re-entry still uses libtbbmalloc.",
     "Other threads still wait normally, and a process without re entry still uses lib T B B malloc.", s_diff(None)),
    ("Patched, the Linux reproducer exits cleanly, with no allocator mismatch.",
     None, s_term("4  Reproducer on Linux: patched", LINUX, LT, note=lnote)),
    (f"Now the real target: QNX SDP 8.0, built with qcc through the build-files recipe, running a QNX 8.0 x86_64 image under QEMU.",
     "Now the real target. Q N X S D P 8.0, built with Q C C through the build files recipe, running a Q N X 8.0 image under Q E M U.",
     s_term("5  On QNX 8.0 (QEMU)", Q_BOOT, QT, fsize=19, note=qnote)),
    ("Stock oneTBB: the two-constructor program from the issue never reaches main() and is killed after the 20-second timeout. The shim program hangs too.",
     "Stock one T B B. The two constructor program from the issue never reaches main, and is killed after the 20 second timeout. The shim program hangs too.",
     s_term("5  On QNX 8.0 (QEMU)", Q_STOCK, QT, fsize=19, note=qnote)),
    ("Patched oneTBB: all three programs exit 0 within a second, and the normal path still selects the scalable allocator.",
     "Patched one T B B. All three programs exit zero within a second, and the normal path still selects the scalable allocator.",
     s_term("5  On QNX 8.0 (QEMU)", Q_ALL, QT, fsize=19, note=qnote)),
    ("Stock hangs in both re-entry cases. Patched starts every time.",
     None, s_table),
    ("The fix is packaged for the QNX ports: a build-files recipe change applies the patch at build time.",
     "The fix is packaged for the Q N X ports. A build files recipe change applies the patch at build time.", s_ship(1)),
    ("The same change is open as a pull request to qnx-ports/oneTBB,",
     "The same change is open as a pull request to Q N X ports one T B B,", s_ship(2)),
    ("and upstream, as uxlfoundation/oneTBB pull request 2306.",
     "and upstream, as U X L foundation one T B B, pull request 2306.", s_ship(3)),
    ("One small patch, and TBB-based software like OpenUSD can start on QNX again. Thanks for watching.",
     "One small patch, and T B B based software like Open U S D can start on Q N X again. Thanks for watching.", s_close),
]

def check_patched_timing():
    # caption claims "within a second": verify from elapsed timestamps of the patched runs
    t = [float(l.split()[0]) for l in TRANSCRIPT if re.match(r"^\s*\d", l)]
    idx = [i for i, l in enumerate(TRANSCRIPT) if "./" in l and "patched" in l]
    for i in idx:
        start = float(TRANSCRIPT[i].split()[0])
        j = next(k for k in range(i, len(TRANSCRIPT)) if "RESULT patched" in TRANSCRIPT[k])
        assert float(TRANSCRIPT[j].split()[0]) - start < 1.0, TRANSCRIPT[j]
check_patched_timing()

def run(cmd):
    subprocess.run(cmd, check=True)

def dur(p):
    o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", p],
                       capture_output=True, text=True, check=True).stdout
    return float(json.loads(o)["format"]["duration"])

def main():
    if os.path.isdir(WORK): shutil.rmtree(WORK)
    os.makedirs(WORK)
    concat_v, concat_a, total = [], [], 0.0
    for i, (cap, spoken, render) in enumerate(SEGMENTS):
        png = os.path.join(WORK, f"f{i:02d}.png"); render(cap).save(png)
        txt = os.path.join(WORK, f"t{i:02d}.txt")
        with open(txt, "w") as f: f.write(spoken or cap.replace("()", "").replace("_", " ").replace("/", " "))
        raw = os.path.join(WORK, f"r{i:02d}.wav"); wav = os.path.join(WORK, f"a{i:02d}.wav")
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"flite=textfile={txt}:voice={VOICE}", raw])
        d = dur(raw) + PAD + (0.8 if i == 0 else 0)
        run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-af", f"aresample=48000,apad,atrim=0:{d:.3f}",
             "-ac", "1", "-ar", "48000", wav])
        concat_v.append(f"file '{png}'\nduration {d:.3f}\n"); concat_a.append(f"file '{wav}'\n"); total += d
        print(f"{i:02d} {d:5.2f}s  {cap[:70]}")
    concat_v.append(f"file '{os.path.join(WORK, f'f{len(SEGMENTS) - 1:02d}.png')}'\n")
    with open(os.path.join(WORK, "v.txt"), "w") as f: f.write("".join(concat_v))
    with open(os.path.join(WORK, "a.txt"), "w") as f: f.write("".join(concat_a))
    print(f"total {total:.2f}s")
    assert total < 180, "video must be under 3 minutes"
    run(["ffmpeg", "-v", "error", "-y", "-threads", "2",
         "-f", "concat", "-safe", "0", "-i", os.path.join(WORK, "v.txt"),
         "-f", "concat", "-safe", "0", "-i", os.path.join(WORK, "a.txt"),
         "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage", "-crf", "20",
         "-threads", "2", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", "-movflags", "+faststart", OUT])
    print("wrote", OUT, f"{os.path.getsize(OUT) / 1e6:.1f} MB")

if __name__ == "__main__":
    main()
