#!/usr/bin/env python3
"""
שרת דשבורד - שדרוג מערך הגרילים
הרץ: python server.py
פתח: http://localhost:8080
"""
import http.server, json, urllib.request, threading, time, os, re
from datetime import datetime

TOKEN = "2/1213389715516056/1213390067151215:9b5a3877605639776a784be42c1a02e4"
PORT = int(os.environ.get("PORT", 8080))
CACHE_FILE = "cache.json"
REFRESH_MINUTES = 30
BINUI_PORTFOLIO = "1213390575240884"
HADRACHA_NAME = "הדרכות - שדרוג גרילים"
BASE = "https://app.asana.com/api/1.0"
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"}

status = {"state": "init", "updated": None, "progress": 0, "total": 0}

def asana(path):
    req = urllib.request.Request(f"{BASE}/{path}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

def get_all(path):
    items, offset = [], None
    while True:
        url = path + ("&" if "?" in path else "?") + f"limit=100"
        if offset: url += f"&offset={offset}"
        data = asana(url)
        items.extend(data["data"])
        offset = (data.get("next_page") or {}).get("offset")
        if not offset: break
    return items

def project_pcts(gid):
    try:
        secs = {s["gid"]: s["name"] for s in asana(f"projects/{gid}/sections?opt_fields=name,gid")["data"]}
        counts = {}
        offset = None
        while True:
            url = f"tasks?project={gid}&opt_fields=completed,memberships.section.gid&limit=100"
            if offset: url += f"&offset={offset}"
            data = asana(url)
            for t in data["data"]:
                mem = t.get("memberships", [])
                sec = secs.get(mem[0]["section"]["gid"] if mem and mem[0].get("section") else None)
                if sec:
                    counts.setdefault(sec, [0, 0])
                    counts[sec][0] += 1
                    if t.get("completed"): counts[sec][1] += 1
            offset = (data.get("next_page") or {}).get("offset")
            if not offset: break
        def pct(n): c = counts.get(n); return round(c[1]/c[0]*100) if c and c[0] else None
        return pct("תשתיות"), pct("התקנה")
    except: return None, None

def hadracha_pct(gid):
    try:
        tasks = get_all(f"tasks?project={gid}&opt_fields=completed")
        if not tasks: return 0
        done = sum(1 for t in tasks if t.get("completed"))
        return round(done / len(tasks) * 100)
    except: return None

def build_cache():
    global status
    status["state"] = "loading"
    print(f"\n[{datetime.now():%H:%M:%S}] 🔄 טוען נתונים מאסנה...")
    try:
        user = asana("users/me")["data"]
        ws = user["workspaces"][0]["gid"]
        ports = asana(f"portfolios?workspace={ws}&owner=me&limit=50")["data"]
        h_port = next((p for p in ports if p["name"] == HADRACHA_NAME), None)

        print("  📋 טוען רשימות פרויקטים...")
        b_items = get_all(f"portfolios/{BINUI_PORTFOLIO}/items?opt_fields=name,gid,custom_fields")
        h_items = get_all(f"portfolios/{h_port['gid']}/items?opt_fields=name,gid") if h_port else []

        def num(name): m = re.match(r"^(\d+)", name); return int(m.group(1)) if m else None
        def clean(name): return re.sub(r"^\d+\s*\|\s*", "", re.sub(r"\s*\|\s*הדרכה$", "", name)).strip()

        ORDER_FIELD  = "1213419569507032"
        CAT_FIELD    = "1213367747358680"
        HATZ_GID     = "1213367747358682"
        PP_GID       = "1213367747358681"

        def get_order(project):
            for cf in project.get("custom_fields", []):
                if cf.get("gid") == ORDER_FIELD:
                    return cf.get("display_value") or cf.get("enum_value", {}).get("name") if cf.get("enum_value") else None
            return None

        def get_category(project):
            for cf in project.get("custom_fields", []):
                if cf.get("gid") == CAT_FIELD:
                    ev = cf.get("enum_value") or {}
                    gid = ev.get("gid", "")
                    if gid == HATZ_GID:  return "hatzracha"
                    if gid == PP_GID:    return "pp"
            return "other"

        b_map = {num(p["name"]): p for p in b_items if num(p["name"])}
        h_map = {num(p["name"]): p for p in h_items if num(p["name"])}
        all_nums = sorted(set(list(b_map) + list(h_map)))

        status["total"] = len(all_nums)
        print(f"  🏢 {len(all_nums)} סניפים")

        branches = []
        for i, n in enumerate(all_nums):
            b, h = b_map.get(n), h_map.get(n)
            t_pct, i_pct = project_pcts(b["gid"]) if b else (None, None)
            h_pct = hadracha_pct(h["gid"]) if h else None
            order    = get_order(b)    if b else None
            category = get_category(b) if b else "other"
            branches.append({
                "num": str(n).zfill(3),
                "name": clean(b["name"] if b else h["name"]),
                "tashtiPct": t_pct, "hatkanaPct": i_pct, "hadrachaPct": h_pct,
                "orderNum": order,
                "category": category,
                "binuiGid": b["gid"] if b else None,
                "hadrachaGid": h["gid"] if h else None,
            })
            status["progress"] = i + 1
            if (i+1) % 20 == 0 or (i+1) == len(all_nums):
                print(f"  ✓ {i+1}/{len(all_nums)}")
            time.sleep(0.05)

        updated = datetime.now().strftime("%d/%m/%Y %H:%M")
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"branches": branches, "updated": updated, "total": len(branches)}, f, ensure_ascii=False)

        status.update({"state": "ready", "updated": updated})
        print(f"[{datetime.now():%H:%M:%S}] ✅ הושלם – {len(branches)} סניפים נשמרו")
    except Exception as e:
        status["state"] = "error"
        print(f"❌ שגיאה: {e}")

def auto_refresh():
    while True:
        time.sleep(REFRESH_MINUTES * 60)
        print(f"\n[{datetime.now():%H:%M:%S}] ⏰ רענון אוטומטי...")
        build_cache()

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            self.file("dashboard.html", "text/html")
        elif p == "/cache.json":
            self.file(CACHE_FILE, "application/json")
        elif p == "/status":
            self.json(status)
        elif p == "/refresh":
            threading.Thread(target=build_cache, daemon=True).start()
            self.json({"ok": True})
        elif p.startswith("/api/"):
            self.proxy(p[5:])
        else:
            self.send_error(404)

    def proxy(self, path):
        try:
            req = urllib.request.Request(f"{BASE}/{path}", headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as r: data = r.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers(); self.wfile.write(data)
        except Exception as e:
            self.send_response(500); self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def file(self, name, ct):
        try:
            with open(name, "rb") as f: data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", f"{ct}; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers(); self.wfile.write(data)
        except FileNotFoundError: self.send_error(404)

    def json(self, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers(); self.wfile.write(data)

    def log_message(self, *a): pass

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print("=" * 45)
    print("🍔  דשבורד שדרוג מערך הגרילים")
    print("=" * 45)

    if os.path.exists(CACHE_FILE):
        try:
            c = json.load(open(CACHE_FILE, encoding="utf-8"))
            status.update({"state": "ready", "updated": c.get("updated")})
            print(f"✅  קאש קיים מ-{c.get('updated')} ({c.get('total')} סניפים)")
            print(f"🔄  לרענון: http://localhost:{PORT}/refresh")
        except:
            threading.Thread(target=build_cache, daemon=True).start()
    else:
        print("📡  טוען נתונים מאסנה בפעם הראשונה...")
        print("    (לאחר מכן – הדשבורד יהיה מיידי תמיד)")
        threading.Thread(target=build_cache, daemon=True).start()

    threading.Thread(target=auto_refresh, daemon=True).start()
    print(f"\n🌐  http://0.0.0.0:{PORT}")
    print(f"⏹   Ctrl+C לעצור\n")
    http.server.HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
