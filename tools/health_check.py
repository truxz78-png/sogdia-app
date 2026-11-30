#!/usr/bin/env python3
"""Sogdia weekly health robot (Mondays). It only CHECKS and REPORTS: it never changes the app, the links or the texts.
(Pages and store links are already checked every Monday by check-links.yml, so they are not repeated here.)

1. Start-up: opens the site like a phone in Spanish and in English, measures how long until the store count
   shows in the phone's language, and takes a photo of the first screen.
2. Maintenance: Google Play targetSdk deadline (every 31 August) and old versions of the GitHub actions.
The report is posted as a closed Issue (it arrives by e-mail). If something needs attention, an open Issue is added.
Model: truxz78-png/kyphara-app tools/health_check.py
"""
import datetime, json, os, re, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.environ.get("SITE", "https://truxz78-png.github.io/sogdia-app/").rstrip("/") + "/"
OUT = os.path.join(ROOT, "health")
SLOW = 3.0      # seconds: more than this is "slow"
OWNER = "truxz78-png"   # mentioned in the report so GitHub always e-mails it
problems, notes, lines = [], [], []

# 1. Start-up ---------------------------------------------------------------
lines.append("\n## 1. Arranque (como un teléfono)")
try:
    from playwright.sync_api import sync_playwright
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for lang, tz, word in (("es-DO", "America/Santo_Domingo", "tiendas disponibles"), ("en-US", "America/New_York", "stores available")):
            ctx = b.new_context(**p.devices["Pixel 7"], locale=lang, timezone_id=tz)
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:100]))
            try:
                t0 = time.time()
                pg.goto(SITE, wait_until="domcontentloaded", timeout=30000)
                # Sogdia has no ready signal: it is ready when the store count shows in the phone's language.
                pg.wait_for_function("w => document.body && document.body.innerText.toLowerCase().includes(w)", arg=word, timeout=12000)
                secs = time.time() - t0
            except Exception:
                secs = None
            pg.wait_for_timeout(800)
            shot = os.path.join(OUT, f"arranque-{lang}.png")
            pg.screenshot(path=shot)
            text = pg.inner_text("body") if secs is not None else ""
            translated = word in text
            label = lang.split("-")[0].upper()
            if secs is None:
                problems.append(f"Arranque {label}: no apareció el conteo de tiendas en su idioma en 12 s")
                lines.append(f"- ❌ {label}: no quedó lista")
            else:
                mark = "✅" if secs <= SLOW else "⚠️"
                lines.append(f"- {mark} {label}: lista en {secs:.1f} s" + ("" if translated else f" — no aparece '{word}'"))
                if secs > SLOW:
                    notes.append(f"Arranque {label} lento: {secs:.1f} s (más de {SLOW:.0f} s).")
                if not translated:
                    problems.append(f"Arranque {label}: no aparece '{word}' (¿traducción incompleta?)")
            if errs:
                problems.append(f"Arranque {label}: errores de JavaScript: {errs[0]}")
            ctx.close()
        b.close()
    lines.append("\nFotos de la primera pantalla: en Actions > este robot > Artifacts > sogdia-arranque.")
except ImportError:
    lines.append("- (sin Playwright aquí: esta parte solo corre en GitHub)")

# 2. Maintenance ------------------------------------------------------------
lines.append("\n## 2. Mantenimiento")
today = datetime.date.today()
gradle = open(os.path.join(ROOT, "android/app/build.gradle"), encoding="utf-8").read()
m = re.search(r"targetSdk\s+(\d+)", gradle)
target = int(m.group(1)) if m else 0
need = today.year - 1990          # Google asks for this targetSdk from 31 August of each year (2026 → 36)
deadline = datetime.date(today.year, 8, 31)
if target >= need:
    lines.append(f"- ✅ targetSdk {target} (Google pide {need} desde el 31 ago {today.year}; el próximo año pedirá {need + 1})")
    if today.month >= 5 and target < need + 1:
        notes.append(f"Preparar targetSdk {need + 1} antes del 31 ago {today.year + 1}.")
elif today > deadline:
    problems.append(f"targetSdk {target}: Google exige {need} desde el 31 ago {today.year}. Hay que subir versión.")
    lines.append(f"- ❌ targetSdk {target} (exigido {need})")
else:
    notes.append(f"targetSdk {target}: subirlo a {need} antes del 31 ago {today.year}.")
    lines.append(f"- ⚠️ targetSdk {target}: subir a {need} antes del 31 ago {today.year}")

wf_dir = os.path.join(ROOT, ".github/workflows")
uses = set()
for f in os.listdir(wf_dir) if os.path.isdir(wf_dir) else []:
    uses |= set(re.findall(r"uses:\s*([\w.-]+/[\w.-]+)(?:/[\w./-]+)?@v(\d+)", open(os.path.join(wf_dir, f)).read()))
tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
for repo, major in sorted(uses):
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                     headers={"User-Agent": "sogdia-health", **({"Authorization": "Bearer " + tok} if tok else {})})
        tag = json.load(urllib.request.urlopen(req, timeout=20))["tag_name"]
        latest = int(re.match(r"v?(\d+)", tag).group(1))
    except Exception:
        continue
    if latest > int(major):
        notes.append(f"GitHub: {repo}@v{major} tiene versión nueva v{latest} (actualizar el workflow con calma).")
        lines.append(f"- ⚠️ {repo}: v{major} -> hay v{latest}")
    else:
        lines.append(f"- ✅ {repo}@v{major}")
lines.append("\nRecordatorio: abrir la app instalada una vez al mes y mirar cómo arranca (ningún robot reemplaza eso).")

# Report --------------------------------------------------------------------
status = "❌ Necesita atención" if problems else ("⚠️ Bien, con avisos" if notes else "✅ Todo bien")
head = [f"@{OWNER}", "", f"# Sogdia · informe semanal · {today:%d %b %Y}", "", f"**Estado: {status}**", ""]
if problems:
    head += ["### Problemas"] + [f"- {x}" for x in problems] + [""]
if notes:
    head += ["### Avisos"] + [f"- {x}" for x in notes] + [""]
head += ["Este robot solo revisa y avisa: no cambia nada. Las correcciones se hacen a mano, revisadas.", ""]
report = "\n".join(head + lines) + "\n"
print(report)
os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write(report)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(report)

if os.environ.get("GITHUB_ACTIONS") and tok:
    def gh(*a):
        return subprocess.run(["gh", *a], capture_output=True, text=True)
    r = gh("issue", "create", "--title", f"Weekly health report {today:%Y-%m-%d} – {status}", "--body-file", os.path.join(OUT, "report.md"))
    url = r.stdout.strip()
    if url:
        gh("issue", "close", url)
    if problems:
        gh("issue", "create", "--title", f"⚠️ Sogdia needs attention {today:%Y-%m-%d}", "--body-file", os.path.join(OUT, "report.md"))
sys.exit(0)
