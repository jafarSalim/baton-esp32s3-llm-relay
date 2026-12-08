"""Record the README GIFs from the demo server with a headless Chrome (Playwright), then turn the
videos into GIFs with ffmpeg (palette per GIF). Usage: python3 demo/record.py [chat|research|settings|mobile|all]"""
import pathlib, shutil, subprocess, sys, time
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from demo.answers import YAGI_Q, LIFI_Q, BATON_Q
OUT = ROOT / "assets"
VID = pathlib.Path("/tmp/baton_vid")


def gif(webm, name, width, fps=12, start=0.0, end=None):
    dur = ["-t", str(end - start)] if end else []
    pal = "/tmp/pal.png"
    vf = f"fps={fps},scale={width}:-1:flags=lanczos"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), *dur, "-i", str(webm), "-vf", vf + ",palettegen=max_colors=160:stats_mode=diff", pal], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), *dur, "-i", str(webm), "-i", pal, "-lavfi",
                    vf + "[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", str(OUT / name)], check=True)
    print(name, round((OUT / name).stat().st_size / 1e6, 2), "MB")


def _record(p, url, size, theme, fn, mobile=False):
    shutil.rmtree(VID, ignore_errors=True)
    br = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = br.new_context(viewport=size, record_video_dir=str(VID), record_video_size=size, device_scale_factor=1,
                         is_mobile=mobile, has_touch=mobile)
    ctx.add_init_script(f"localStorage.setItem('baton.theme','{theme}');localStorage.setItem('baton.side','1');"
                        "localStorage.setItem('baton.convs',JSON.stringify(["
                        "{id:'a1',title:'Link budget for a 2 km FSO hop',t:Date.now()-3600e3,msgs:[]},"
                        "{id:'a2',title:'ESP32-S3 PSRAM vs SRAM for buffers',t:Date.now()-26*3600e3,msgs:[]},"
                        "{id:'a3',title:'Explain OFDM cyclic prefix simply',t:Date.now()-3*86400e3,msgs:[]},"
                        "{id:'a4',title:'Kalman filter tuning checklist',t:Date.now()-9*86400e3,msgs:[]}]))")
    page = ctx.new_page()
    t0 = time.time()
    page.goto(url)
    page.wait_for_timeout(300)
    lead = time.time() - t0
    fn(page)
    page.close()
    ctx.close()
    br.close()
    return next(VID.glob("*.webm")), lead


def type_slow(page, text, delay=28):
    page.click("#input")
    page.keyboard.type(text, delay=delay)


def chat(page):
    page.wait_for_timeout(1200)
    type_slow(page, YAGI_Q)
    page.wait_for_timeout(400)
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg.ai .meta", timeout=60000)
    page.wait_for_timeout(600)
    page.hover(".seam >> nth=0")
    page.wait_for_timeout(2600)


def research(page):
    page.wait_for_timeout(1000)
    page.click("#research")
    page.wait_for_timeout(500)
    type_slow(page, LIFI_Q)
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg.ai .meta", timeout=60000)
    page.wait_for_timeout(800)
    page.hover(".cite >> nth=0")
    page.wait_for_timeout(2600)


def settings(page):
    page.wait_for_timeout(900)
    page.click("button[onclick='openSettings()']")
    page.wait_for_timeout(1200)
    for k in ("Claude", "Cerebras"):
        page.select_option("#preset", k)
        page.wait_for_timeout(500)
        page.click("text=Add")
        page.wait_for_timeout(700)
    page.click(".prov[data-i='3'] [title='Up']")
    page.wait_for_timeout(900)
    page.fill(".prov[data-i='2'] [data-k='key']", "sk-ant-••••••••••••")
    page.wait_for_timeout(600)
    page.click(".prov[data-i='4'] .tog")
    page.wait_for_timeout(500)
    page.select_option("#skind", "serper")
    page.wait_for_timeout(700)
    page.click("text=Save")
    page.wait_for_timeout(1800)


def mobile(page):
    page.wait_for_timeout(1000)
    type_slow(page, BATON_Q, 22)
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg.ai .meta", timeout=60000)
    page.wait_for_timeout(2200)


def run(which):
    srv = None

    def session(p, url, size, theme, fn, mobile=False):
        nonlocal srv
        if srv:
            srv.terminate(); srv.wait()
        srv = subprocess.Popen([sys.executable, str(ROOT / "demo" / "demo_server.py"), "--port", "8091",
                                "--chain", "Groq,Gemini,OpenRouter", "--scale", "0.35" if mobile else "1"], stdout=subprocess.PIPE)
        srv.stdout.readline()
        return _record(p, url, size, theme, fn, mobile)
    try:
        with sync_playwright() as p:
            if which in ("chat", "all"):
                v, lead = session(p, "http://127.0.0.1:8091/", {"width": 1280, "height": 800}, "light", chat)
                gif(v, "demo-chat.gif", 960, 12, start=lead)
            if which in ("research", "all"):
                v, lead = session(p, "http://127.0.0.1:8091/", {"width": 1280, "height": 800}, "dark", research)
                gif(v, "demo-research.gif", 960, 12, start=lead)
            if which in ("settings", "all"):
                v, lead = session(p, "http://127.0.0.1:8091/", {"width": 1280, "height": 800}, "light", settings)
                gif(v, "demo-settings.gif", 880, 10, start=lead)
            if which in ("mobile", "all"):
                v, lead = session(p, "http://127.0.0.1:8091/", {"width": 390, "height": 760}, "dark", mobile, mobile=True)
                gif(v, "demo-mobile.gif", 300, 12, start=lead)
    finally:
        if srv:
            srv.terminate()


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "all")
