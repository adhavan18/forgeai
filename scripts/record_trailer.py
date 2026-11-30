"""records the raw footage for the short trailer (scripts/make_trailer.py turns it into the finished cut).

unlike record_demo.py, nothing is zoomed inside the page. the browser is captured as sharp 2x frames straight from
chromium's screencast, and every moment worth a camera move, a click, a keystroke or a title card is written to
notes/trailer/events.json with its timestamp. the camera, speed ramps and sound are all done afterwards.

needs the console running: uvicorn forgeai.server:app --port 7860

    python scripts/record_trailer.py
"""
import base64
import json
import re
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record_demo import DIRECTOR, URL  # noqa: E402  (same cursor and card layer as the walkthrough)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "notes" / "trailer"
W, H, DPR = 1440, 810, 2

# trailer cards: dark, big, words rise in one after another
CARD_CSS = r"""
(() => {
  if (window.__tcss) return; window.__tcss = 1;
  const s = document.createElement('style');
  s.textContent = `
    #__card { background: #0d0d0c !important; transition: opacity 260ms ease !important; }
    #__card .t { color: #f4f1ea !important; font-size: 124px !important; line-height: 1.0 !important; letter-spacing: -.025em !important; }
    #__card .t em { color: #ff6a2b !important; }
    #__card .s { color: #a8a397 !important; font-size: 26px !important; }
    #__card .m { color: #6f6b62 !important; }
    #__card .w { display: inline-block; opacity: 0; transform: translateY(38%); filter: blur(10px);
      animation: __rise 620ms cubic-bezier(.23,1,.32,1) forwards; }
    @keyframes __rise { to { opacity: 1; transform: none; filter: blur(0); } }
    #__cap { display: none !important; }
  `;
  document.documentElement.appendChild(s);
})();
"""


class Rec:
    def __init__(self, page, cdp):
        self.p, self.cdp = page, cdp
        self.t0 = time.time()
        self.events: list[dict] = []
        self.missing: list[str] = []

    # waits through playwright so screencast frames keep flowing (time.sleep would stall the event loop)
    def wait(self, s: float):
        self.p.wait_for_timeout(int(s * 1000))

    def js(self, code, arg=None):
        self.p.evaluate(DIRECTOR)
        self.p.evaluate(CARD_CSS)
        return self.p.evaluate(code, arg)

    def ev(self, kind: str, **kw):
        self.events.append({"kind": kind, "t": round(time.time(), 3), **kw})

    def rect(self, sel: str):
        r = self.js("""s => { const e = document.querySelector(s); if (!e) return null;
                         const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }""", sel)
        if r is None:
            self.missing.append(sel)
        return r

    def cam(self, sel: str | None = None, z: float = 1.0, pad: float = 1.0, top: bool = False):
        """camera key: frame an element (zoom z), or z=1 for the whole window, or z='full' for full-bleed.
        top=True frames the top of a tall element (an answer, not the sources listed under it)."""
        if sel is None:
            self.ev("cam", x=W / 2, y=H / 2, z=z)
            return
        r = self.rect(sel)
        if not r:
            return
        x, y, w, h = r
        if z == "fit":                         # zoom so the element fills ~80% of the frame
            z = max(1.0, min(2.4, 0.8 * min(W / max(w * pad, 1), H / max(h * pad, 1))))
        cy = y + min(h, 0.8 * H / z) / 2 if top else y + h / 2
        self.ev("cam", x=x + w / 2, y=cy, z=round(z, 3))

    def speed(self, v: float):
        self.ev("speed", v=v)

    def card(self, html: str, sub: str = "", hold: float = 1.6):
        # each space-separated word rises on its own; <em> may open or close mid-word ("forge<em>ai</em>")
        words, em = [], False
        for i, tok in enumerate(html.split(" ")):
            inner = ""
            for part in re.split(r"(</?em>)", tok):
                if part in ("<em>", "</em>"):
                    em = part == "<em>"
                elif part:
                    inner += f"<em>{part}</em>" if em else part
            words.append(f'<span class="w" style="animation-delay:{i * 70}ms">{inner}</span>')
        t = " ".join(words)
        i = len(words)
        self.cam(None, "full")
        self.js("a => window.__dir.card(a[0], a[1], '')", [t, sub])
        self.ev("card", words=i)
        self.wait(hold)

    def uncard(self, settle: float = 0.35):
        self.js("() => window.__dir.uncard()")
        self.cam(None, 1.0)
        self.wait(settle)

    def point(self, sel: str, settle: float = 0.75):
        if not self.js("s => window.__dir.point(s)", sel):
            self.missing.append(sel)
        self.wait(settle)

    def click(self, sel: str, hold: float = 0.5):
        self.point(sel)
        self.js("() => window.__dir.press()")
        self.ev("click")
        self.p.click(sel)
        self.wait(hold)

    def type(self, sel: str, text: str, delay: int = 22):
        self.point(sel, 0.5)
        self.p.click(sel)
        self.ev("type_start")
        self.p.type(sel, text, delay=delay)
        self.ev("type_end", n=len(text))

    def scroll(self, sel: str, offset: int = 90, settle: float = 1.0):
        self.js("""a => { const el = document.querySelector(a[0]); if (!el) return;
                   window.scrollTo({ top: el.getBoundingClientRect().top + scrollY - a[1], behavior: 'smooth' }); }""", [sel, offset])
        self.wait(settle)


def goto(r: Rec, path: str):
    r.p.goto(f"{URL}/{path}")
    r.p.wait_for_selector(".title, #bb")
    r.wait(1.2)
    r.js("() => 0")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    frames = OUT / "frames"
    frames.mkdir(parents=True)
    index: list[list] = []
    hr = ROOT / "data" / "rehearsal" / "hr_shore"

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=DPR, color_scheme="light")
        page = ctx.new_page()
        page.add_init_script("localStorage.setItem('forge-theme', 'light')")
        cdp = ctx.new_cdp_session(page)

        def on_frame(f):
            n = len(index)
            (frames / f"{n:05d}.jpg").write_bytes(base64.b64decode(f["data"]))
            index.append([round(f["metadata"]["timestamp"], 4), n])
            cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})

        cdp.on("Page.screencastFrame", on_frame)
        r = Rec(page, cdp)
        goto(r, "#/build")
        cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": W * DPR, "maxHeight": H * DPR,
                                         "everyNthFrame": 1})
        r.wait(0.3)
        r.ev("start")

        # 1. the promise
        r.card("one paragraph <em>in.</em>", hold=1.5)
        r.uncard()

        # 2. the brief, typed fast, then documents, then go
        r.cam("#bb", 1.9)
        r.speed(2.2)
        r.type("#bb", (hr / "brief.md").read_text(encoding="utf-8").strip(), delay=14)
        r.speed(1.0)
        r.wait(0.3)
        page.set_input_files("#fi", [str(p) for p in sorted((hr / "docs").iterdir())])
        r.cam(".drop", 1.8)
        r.wait(1.2)
        page.fill("#bm", "hr_shore_live")
        r.cam("#go", 2.2)
        r.wait(0.5)
        r.click("#go", 0.6)

        # 3. the unattended build, ramped hard
        r.cam("#lp", 1.45)
        r.wait(1.2)
        r.speed(12.0)
        for _ in range(1800):
            if page.query_selector("#open"):
                break
            r.wait(0.5)
        r.speed(1.0)
        r.ev("done")
        r.wait(0.6)
        r.cam(None, 1.0)
        r.wait(0.6)
        r.click("#open", 0.2)
        r.wait(1.0)

        # 4. what comes back
        r.card("a tested agent <em>out.</em>", hold=1.4)
        r.uncard(0.2)
        r.cam(".fig", 2.0)
        r.wait(2.2)
        r.cam(None, 1.0)
        r.wait(0.5)
        target = "#s-requirements .note" if page.query_selector("#s-requirements .note") else "#s-requirements .precheck"
        r.scroll(target, offset=260, settle=1.1)
        r.cam(target, "fit", pad=1.1)
        r.wait(2.6)

        # 5. the part that matters
        r.card("then it tries to <em>prove itself wrong.</em>", hold=1.9)
        goto(r, "#/run/procurement_assistant")
        r.uncard(0.2)
        r.scroll("#s-judge", settle=1.1)
        r.cam(".matrix", "fit", pad=1.05)
        r.wait(2.6)
        r.cam(None, 1.0)
        r.scroll("#s-iterations", settle=1.1)
        r.cam(".timeline", "fit", pad=1.05)
        r.wait(2.6)
        r.cam(None, 1.0)

        # 6. the agent it built, live
        page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        r.wait(0.9)
        r.click("#askBtn", 0.9)
        r.cam("#cq", 1.8)
        r.speed(1.8)
        r.type("#cq", "What would 6 units of fire pump impeller cost in total?", delay=20)
        r.speed(1.0)
        page.keyboard.press("Enter")
        r.ev("click")
        r.speed(6.0)
        for _ in range(180):
            r.wait(0.5)
            if not page.query_selector(".typing"):
                break
        r.speed(1.0)
        r.ev("pop")
        page.evaluate("() => { const t = document.querySelector('.m-bot details.trace'); if (t) t.open = true; }")
        r.wait(0.4)
        r.cam(".m-bot", 1.75, top=True)
        r.wait(2.8)
        r.cam("#cq", 1.8)
        r.speed(1.8)
        r.type("#cq", "Can you show me live stock levels at the supplier's warehouse?", delay=20)
        r.speed(1.0)
        page.keyboard.press("Enter")
        r.ev("click")
        r.speed(6.0)
        for _ in range(180):
            r.wait(0.5)
            if not page.query_selector(".typing"):
                break
        r.speed(1.0)
        r.ev("pop")
        r.wait(0.3)
        r.cam(".m-bot.refused", 1.75, top=True)
        r.wait(2.6)
        r.cam(None, 1.0)
        r.wait(0.8)

        # 7. sign-off
        r.card("forge<em>ai</em>", sub="github.com/adhavan18/forgeai", hold=3.2)
        r.ev("end")
        cdp.send("Page.stopScreencast")
        r.wait(0.2)
        ctx.close()
        browser.close()

    (OUT / "frames.json").write_text(json.dumps(index), encoding="utf-8")
    (OUT / "events.json").write_text(json.dumps({"viewport": [W, H], "dpr": DPR, "events": r.events}, indent=1),
                                     encoding="utf-8")
    print(f"recorded {len(index)} frames | missing selectors: {r.missing or 'none'}")


if __name__ == "__main__":
    main()
