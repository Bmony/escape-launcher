#!/usr/bin/env python3
"""Fetch Keyescape timetables for every branch/theme and merge them into data/keyescape.json.

Slot numbers (themeTimeNum) depend on the day type ("gubun"): A=Mon-Thu, B=Fri, C=Sat, D=Sun,
other letters = special/holiday schedules. We keep the latest list per gubun, plus exact lists
for every date that is currently open, so the page can pre-open the step-2 form for dates that
have not opened yet.
"""
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request

API = "https://keyescape.com/controller/run_proc.php"
PAGE = "https://keyescape.com/reservation1.php"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "keyescape.json")
KST = datetime.timezone(datetime.timedelta(hours=9))

# Opening time of the next date (official notice + measured). Unknown branches fall back to None.
OPEN_TIME = {
    "31": "09:30", "14": "10:00", "16": "10:00", "19": "10:00", "20": "10:00",
    "18": "10:30", "23": "11:00", "22": "11:30", "25": "13:30", "29": "18:00",
    "3": "18:00", "9": "18:00", "7": "18:00", "10": "20:00",
}


EXCLUDE = {"26", "25", "29", "9", "7"}  # 에버랜드, 무비무드, 무비무드 전주, 부산점, 전주점: 사용자 요청으로 제외


def post(data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(API, data=body, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def branches():
    req = urllib.request.Request(PAGE, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    start = html.find('id="zizum"')
    end = html.find("</select>", start)
    out = []
    for part in html[start:end].split("<option")[1:]:
        value = part.split('value="', 1)[1].split('"', 1)[0]
        name = part.split(">", 1)[1].split("<", 1)[0].strip()
        if value:
            out.append((value, name))
    if not out:
        raise RuntimeError("branch list not found (page changed?)")
    return out


def main():
    now = datetime.datetime.now(KST)
    today = now.date()
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except FileNotFoundError:
        old = {"branches": []}
    old_themes = {(b["zizum"], t["themeNum"]): t for b in old["branches"] for t in b["themes"]}
    old_branches = {b["zizum"]: b for b in old["branches"]}

    result = []
    for zn, zname in branches():
        if zn in EXCLUDE:
            continue
        info = post({"t": "get_theme_info_list", "zizum_num": zn})
        b = {"zizum": zn, "name": zname, "openTime": OPEN_TIME.get(zn), "leadDays": None, "themes": []}
        last_open = None
        for th in info.get("data") or []:
            key = (zn, str(th["theme_num"]))
            prev = old_themes.get(key, {})
            t = {
                "themeNum": str(th["theme_num"]),
                "infoNum": str(th["info_num"]),
                "name": th["info_name"],
                "byGubun": dict(prev.get("byGubun", {})),
                "dates": {},
            }
            for k in range(0, 16):
                d = today + datetime.timedelta(days=k)
                r = post({"t": "get_theme_time", "date": d.isoformat(), "zizumNum": zn, "themeNum": t["themeNum"]})
                if not r.get("status"):
                    break
                rows = r.get("data") or []
                if not rows:
                    continue
                last_open = max(last_open or d, d)
                g = rows[0]["gubun"]
                slots = [[row["num"], f'{row["hh"]}:{row["mm"]}'] for row in rows]
                t["dates"][d.isoformat()] = {"gubun": g, "slots": slots}
                t["byGubun"][g] = {"slots": slots, "seen": d.isoformat()}
                time.sleep(0.1)
            # keep exact lists for dates still in the future that we saw before
            for day, v in prev.get("dates", {}).items():
                if day >= today.isoformat() and day not in t["dates"]:
                    t["dates"][day] = v
            b["themes"].append(t)
        if last_open:
            ot = b["openTime"]
            opened_today = ot is None or now.strftime("%H:%M") >= ot
            b["leadDays"] = (last_open - today).days + (0 if opened_today else 1)
        elif zn in old_branches:
            b["leadDays"] = old_branches[zn].get("leadDays")
        result.append(b)
        print(zname, len(b["themes"]), "themes, leadDays", b["leadDays"], file=sys.stderr)

    data = {"updated": now.strftime("%Y-%m-%d %H:%M"), "branches": result}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
