#!/usr/bin/env python3
"""
DataLocater — Universal Google Places Scraper
Flask web application
"""

from flask import Flask, render_template, request, jsonify, Response, redirect, url_for, session
import urllib.request
import urllib.parse
import json
import csv
import os
import time
import threading
import uuid
import sqlite3
import re
from datetime import datetime
from io import StringIO

app = Flask(__name__)
app.secret_key = os.urandom(24)

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'datalocater.db')
BASE_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"

# ═══════════════════════════════════════════════════════
# DATABASE
# ═══════════════════════════════════════════════════════

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS clients (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT,
            company TEXT,
            api_key TEXT,
            notes TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS scrapes (
            id TEXT PRIMARY KEY,
            client_id TEXT,
            name TEXT,
            keywords TEXT,
            regions TEXT,
            status TEXT DEFAULT 'pending',
            records INTEGER DEFAULT 0,
            queries INTEGER DEFAULT 0,
            cost REAL DEFAULT 0,
            budget REAL DEFAULT 10,
            radius INTEGER DEFAULT 15000,
            country TEXT DEFAULT 'Australia',
            created_at TEXT DEFAULT (datetime('now')),
            completed_at TEXT,
            FOREIGN KEY (client_id) REFERENCES clients(id)
        );
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scrape_id TEXT,
            place_id TEXT,
            name TEXT,
            street_address TEXT,
            suburb TEXT,
            state TEXT,
            postcode TEXT,
            full_address TEXT,
            latitude REAL,
            longitude REAL,
            rating REAL,
            review_count INTEGER,
            place_types TEXT,
            search_keyword TEXT,
            search_region TEXT,
            scraped_at TEXT,
            FOREIGN KEY (scrape_id) REFERENCES scrapes(id)
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        INSERT OR IGNORE INTO settings (key, value) VALUES ('app_name', 'DataLocater');
        INSERT OR IGNORE INTO settings (key, value) VALUES ('default_country', 'Australia');
        INSERT OR IGNORE INTO settings (key, value) VALUES ('default_radius', '15000');
        INSERT OR IGNORE INTO settings (key, value) VALUES ('default_budget', '10');
    ''')
    conn.commit()
    conn.close()

# ═══════════════════════════════════════════════════════
# REGIONS DATA
# ═══════════════════════════════════════════════════════

REGIONS = {
    "Australia": {
        "NSW": [
            ("Sydney CBD",-33.8688,151.2093),("Parramatta",-33.815,151.0011),
            ("Liverpool",-33.92,150.9237),("Penrith",-33.7507,150.6942),
            ("Chatswood",-33.7966,151.1814),("Randwick",-33.9146,151.24),
            ("Westmead",-33.807,150.987),("Hurstville",-33.9667,151.1),
            ("Campbelltown",-34.0657,150.8142),("Blacktown",-33.771,150.9065),
            ("Newcastle",-32.9283,151.7817),("Wollongong",-34.4278,150.8931),
            ("Central Coast",-33.4242,151.3414),("Albury",-36.0737,146.9135),
            ("Wagga Wagga",-35.1082,147.3598),("Coffs Harbour",-30.2986,153.1094),
            ("Port Macquarie",-31.4333,152.9082),("Tamworth",-31.0833,150.9167),
            ("Dubbo",-32.2569,148.6011),("Lismore",-28.8174,153.2796),
            ("Nowra",-34.8833,150.6),("Bathurst",-33.4167,149.5833),
            ("Orange",-33.2833,149.1),("Maitland",-32.7167,151.55),
        ],
        "VIC": [
            ("Melbourne CBD",-37.8136,144.9631),("Dandenong",-37.987,145.216),
            ("Frankston",-38.144,145.126),("Box Hill",-37.8197,145.1228),
            ("Heidelberg",-37.7558,145.063),("Footscray",-37.7997,144.8997),
            ("Geelong",-38.1499,144.3617),("Ballarat",-37.5622,143.8503),
            ("Bendigo",-36.757,144.2794),("Shepparton",-36.3833,145.399),
            ("Traralgon",-38.195,146.5408),("Warrnambool",-38.3833,142.4833),
            ("Mildura",-34.185,142.1625),("Wodonga",-36.1214,146.8883),
        ],
        "QLD": [
            ("Brisbane CBD",-27.4698,153.0251),("Gold Coast",-28.0167,153.4),
            ("Sunshine Coast",-26.65,153.0667),("Ipswich",-27.6143,152.7619),
            ("North Lakes",-27.2489,153.0221),("Toowoomba",-27.5598,151.9507),
            ("Townsville",-19.2589,146.8169),("Cairns",-16.9186,145.7781),
            ("Rockhampton",-23.3791,150.51),("Mackay",-21.1411,149.1861),
            ("Bundaberg",-24.8661,152.3489),("Hervey Bay",-25.2886,152.8389),
        ],
        "SA": [
            ("Adelaide CBD",-34.9285,138.6007),("Norwood",-34.9167,138.6333),
            ("Elizabeth",-34.7167,138.6667),("Mount Gambier",-37.8311,140.7822),
            ("Whyalla",-33.0333,137.5667),
        ],
        "WA": [
            ("Perth CBD",-31.9505,115.8605),("Fremantle",-32.0569,115.7439),
            ("Joondalup",-31.7443,115.7666),("Midland",-31.8894,116.0056),
            ("Rockingham",-32.2783,115.7297),("Bunbury",-33.3271,115.6414),
            ("Mandurah",-32.5269,115.7219),("Geraldton",-28.7744,114.6153),
        ],
        "ACT": [
            ("Canberra CBD",-35.2809,149.13),("Belconnen",-35.235,149.068),
            ("Tuggeranong",-35.4244,149.0644),
        ],
        "TAS": [
            ("Hobart",-42.8806,147.325),("Launceston",-41.4332,147.1441),
            ("Devonport",-41.1806,146.3497),
        ],
        "NT": [
            ("Darwin",-12.4634,130.8456),("Alice Springs",-23.698,133.8807),
        ],
    },
    "United Kingdom": {
        "England": [
            ("London City",-0.0918,51.5074),("Manchester",53.4808,-2.2426),
            ("Birmingham",52.4862,-1.8904),("Leeds",53.8008,-1.5491),
            ("Sheffield",53.3811,-1.4701),("Bristol",51.4545,-2.5879),
            ("Liverpool",53.4084,-2.9916),("Newcastle",54.9783,-1.6178),
            ("Nottingham",52.9548,-1.1581),("Leicester",52.6369,-1.1398),
            ("Brighton",50.8225,-0.1372),("Southampton",50.9097,-1.4044),
            ("Portsmouth",50.8198,-1.0873),("Oxford",51.752,-1.2577),
            ("Cambridge",52.2053,0.1218),("Exeter",50.7184,-3.5339),
            ("Plymouth",50.3755,-4.1427),("Norwich",52.6309,1.2974),
            ("Derby",52.9225,-1.4746),("Coventry",52.4068,-1.5197),
        ],
        "Scotland": [
            ("Glasgow",55.8642,-4.2518),("Edinburgh",55.9533,-3.1883),
            ("Aberdeen",57.1497,-2.0943),("Dundee",56.462,-2.9707),
            ("Inverness",57.4778,-4.2247),
        ],
        "Wales": [
            ("Cardiff",51.4816,-3.1791),("Swansea",51.6214,-3.9436),
            ("Newport",51.5842,-2.9977),
        ],
        "Northern Ireland": [
            ("Belfast",54.5973,-5.9301),("Londonderry",54.9966,-7.3086),
        ],
    },
    "United States": {
        "California": [
            ("Los Angeles",34.0522,-118.2437),("San Francisco",37.7749,-122.4194),
            ("San Diego",32.7157,-117.1611),("San Jose",37.3382,-121.8863),
            ("Sacramento",38.5816,-121.4944),
        ],
        "New York": [
            ("New York City",40.7128,-74.006),("Buffalo",42.8864,-78.8784),
            ("Rochester",43.1566,-77.6088),
        ],
        "Texas": [
            ("Houston",29.7604,-95.3698),("Dallas",32.7767,-96.797),
            ("Austin",30.2672,-97.7431),("San Antonio",29.4241,-98.4936),
        ],
        "Florida": [
            ("Miami",25.7617,-80.1918),("Orlando",28.5383,-81.3792),
            ("Tampa",27.9506,-82.4572),("Jacksonville",30.3322,-81.6557),
        ],
        "Illinois": [("Chicago",41.8781,-87.6298)],
        "Washington": [("Seattle",47.6062,-122.3321),("Spokane",47.6588,-117.426)],
        "Colorado": [("Denver",39.7392,-104.9903),("Colorado Springs",38.8339,-104.8214)],
        "Georgia": [("Atlanta",33.749,-84.388)],
        "Massachusetts": [("Boston",42.3601,-71.0589)],
        "Arizona": [("Phoenix",33.4484,-112.074),("Tucson",32.2226,-110.9747)],
    },
    "Canada": {
        "Ontario": [
            ("Toronto",43.6532,-79.3832),("Ottawa",45.4215,-75.6972),
            ("Hamilton",43.2557,-79.8711),("London",42.9849,-81.2453),
        ],
        "British Columbia": [
            ("Vancouver",49.2827,-123.1207),("Victoria",48.4284,-123.3656),
            ("Kelowna",49.888,-119.496),
        ],
        "Alberta": [
            ("Calgary",51.0447,-114.0719),("Edmonton",53.5461,-113.4938),
        ],
        "Quebec": [
            ("Montreal",45.5017,-73.5673),("Quebec City",46.8139,-71.2082),
        ],
        "Manitoba": [("Winnipeg",49.8951,-97.1384)],
        "Nova Scotia": [("Halifax",44.6488,-63.5752)],
    },
}

KEYWORD_PRESETS = {
    "pain_clinics": {
        "label": "Pain & Chronic Pain Clinics",
        "icon": "🩺",
        "keywords": [
            "pain management clinic","chronic pain clinic","pain specialist",
            "pain medicine physician","multidisciplinary pain clinic",
            "interventional pain clinic","pain rehabilitation centre",
            "spinal pain clinic","nerve pain clinic","back pain specialist",
            "fibromyalgia clinic","headache migraine clinic","pelvic pain clinic",
            "pain physiotherapy","pain psychology clinic",
        ]
    },
    "physiotherapy": {
        "label": "Physiotherapy & Rehab",
        "icon": "🏃",
        "keywords": [
            "physiotherapy clinic","physiotherapist","sports physiotherapy",
            "rehabilitation centre","exercise physiology clinic",
            "occupational therapy","hydrotherapy clinic",
        ]
    },
    "imaging": {
        "label": "Medical Imaging & Radiology",
        "icon": "🔬",
        "keywords": [
            "radiology clinic","medical imaging centre","MRI scan centre",
            "CT scan clinic","diagnostic imaging","ultrasound clinic",
            "X-ray clinic","nuclear medicine",
        ]
    },
    "acupuncture": {
        "label": "Acupuncture & Myotherapy",
        "icon": "🌿",
        "keywords": [
            "acupuncture clinic","myotherapy clinic","traditional chinese medicine",
            "dry needling clinic","chinese medicine practitioner",
            "remedial massage clinic",
        ]
    },
    "electrotherapy": {
        "label": "TENS / EMS / Electrotherapy",
        "icon": "⚡",
        "keywords": [
            "TENS therapy clinic","electrotherapy clinic","EMS treatment centre",
            "neuromuscular therapy","electrical stimulation therapy",
            "shockwave therapy clinic",
        ]
    },
    "elite_training": {
        "label": "Elite Training & Performance",
        "icon": "💪",
        "keywords": [
            "strength conditioning gym","sports performance centre",
            "elite athletic training","high performance gym",
            "sports science centre","athletic development centre",
        ]
    },
    "allied_health": {
        "label": "Allied Health (General)",
        "icon": "🏥",
        "keywords": [
            "allied health clinic","medical centre","health clinic",
            "GP clinic","specialist medical centre","private hospital",
        ]
    },
    "mental_health": {
        "label": "Mental Health",
        "icon": "🧠",
        "keywords": [
            "psychology clinic","psychologist","psychiatrist",
            "mental health clinic","counselling centre",
            "cognitive behavioural therapy","anxiety clinic",
        ]
    },
    "custom": {
        "label": "Custom Keywords",
        "icon": "✏️",
        "keywords": []
    }
}

# ═══════════════════════════════════════════════════════
# IN-MEMORY JOB STATE
# ═══════════════════════════════════════════════════════

jobs = {}

# ═══════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════

def parse_address(formatted_address, fallback_state):
    addr = formatted_address.replace(", Australia","").replace(", United Kingdom","").replace(", USA","").replace(", Canada","").strip()
    parts = [p.strip() for p in addr.split(",")]
    suburb, state, postcode = "", fallback_state, ""
    pattern = re.compile(r'^([A-Za-z\s\-]+)\s+([A-Z]{2,3})\s+(\d{4,6})$')
    for part in reversed(parts):
        m = pattern.match(part.strip())
        if m:
            suburb = m.group(1).strip().title()
            state  = m.group(2)
            postcode = m.group(3)
            break
    return parts[0] if parts else "", suburb, state, postcode

def places_fetch(params):
    url = BASE_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "DataLocater/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8"))
    status = data.get("status", "")
    if status == "REQUEST_DENIED":
        raise Exception(f"API key denied: {data.get('error_message','')}")
    if status == "OVER_QUERY_LIMIT":
        raise Exception("Query limit reached")
    if status not in ("OK", "ZERO_RESULTS"):
        raise Exception(f"API error: {status}")
    return data.get("results", []), data.get("next_page_token")

def get_setting(key, default=""):
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else default

def set_setting(key, value):
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (key, value))
    conn.commit()
    conn.close()

# ═══════════════════════════════════════════════════════
# SCRAPER THREAD
# ═══════════════════════════════════════════════════════

def run_scrape(job_id, scrape_id, api_key, keywords, region_list, budget, radius):
    job = jobs[job_id]
    job["status"] = "running"
    job["log"] = []
    job["records"] = []
    job["seen"] = set()
    job["queries"] = 0
    job["markers"] = []

    conn = get_db()
    conn.execute("UPDATE scrapes SET status='running' WHERE id=?", (scrape_id,))
    conn.commit()

    def log(msg, kind="info"):
        job["log"].append({"msg": msg, "kind": kind, "ts": datetime.now().strftime("%H:%M:%S")})

    total = len(keywords) * len(region_list)
    job["total"] = total
    log(f"Starting — {len(keywords)} keywords × {len(region_list)} regions = {total} queries")

    ts = datetime.now().isoformat()

    for ki, keyword in enumerate(keywords):
        if job.get("stop"):
            break
        for ri, (region, lat, lng, state) in enumerate(region_list):
            if job.get("stop"):
                break

            done = ki * len(region_list) + ri + 1
            cost = job["queries"] * 0.017
            job["progress"] = int(done / total * 100)
            job["cost"] = round(cost, 3)
            job["current"] = f'"{keyword}" / {region}'

            if cost >= budget:
                job["status"] = "budget_pause"
                log(f"Budget ${budget:.2f} reached — paused", "warn")
                while job["status"] == "budget_pause":
                    if job.get("stop"):
                        break
                    time.sleep(0.5)
                if job.get("stop"):
                    break
                budget = job.get("new_budget", budget)

            try:
                results, token = places_fetch({
                    "query": keyword, "location": f"{lat},{lng}",
                    "radius": radius, "key": api_key,
                })
                job["queries"] += 1

                if token:
                    time.sleep(2.2)
                    try:
                        r2, token2 = places_fetch({"pagetoken": token, "key": api_key})
                        results += r2
                        if token2:
                            time.sleep(2.2)
                            r3, _ = places_fetch({"pagetoken": token2, "key": api_key})
                            results += r3
                    except:
                        pass

                added = 0
                for p in results:
                    pid = p.get("place_id", "")
                    if not pid or pid in job["seen"]:
                        continue
                    job["seen"].add(pid)

                    fa = p.get("formatted_address", "")
                    street, suburb, rstate, pc = parse_address(fa, state)
                    plat = p.get("geometry", {}).get("location", {}).get("lat", "")
                    plng = p.get("geometry", {}).get("location", {}).get("lng", "")
                    name = p.get("name", "")
                    rating = p.get("rating", "")
                    reviews = p.get("user_ratings_total", "")
                    types = "|".join(p.get("types", []))

                    rec = {
                        "name": name, "street_address": street,
                        "suburb": suburb, "state": rstate or state,
                        "postcode": pc, "full_address": fa,
                        "latitude": plat, "longitude": plng,
                        "rating": rating, "review_count": reviews,
                        "place_types": types, "search_keyword": keyword,
                        "search_region": region, "place_id": pid,
                        "scraped_at": ts,
                    }
                    job["records"].append(rec)

                    if plat and plng:
                        job["markers"].append({
                            "lat": plat, "lng": plng,
                            "name": name, "address": fa,
                            "rating": rating,
                        })

                    conn.execute("""
                        INSERT OR IGNORE INTO results
                        (scrape_id,place_id,name,street_address,suburb,state,postcode,
                         full_address,latitude,longitude,rating,review_count,place_types,
                         search_keyword,search_region,scraped_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (scrape_id, pid, name, street, suburb, rstate or state, pc,
                          fa, plat, plng, rating, reviews, types, keyword, region, ts))
                    conn.commit()
                    added += 1

                log(f"+{added} — \"{keyword[:20]}\" / {region} ({len(job['records'])} total)")

            except Exception as e:
                log(f"Error — {region}: {e}", "error")

            time.sleep(0.4)

    job["status"] = "complete"
    job["progress"] = 100
    final_cost = round(job["queries"] * 0.017, 3)
    job["cost"] = final_cost
    log(f"Complete — {len(job['records'])} records · ${final_cost:.2f} USD", "ok")

    conn.execute("""
        UPDATE scrapes SET status='complete', records=?, queries=?, cost=?, completed_at=datetime('now')
        WHERE id=?
    """, (len(job["records"]), job["queries"], final_cost, scrape_id))
    conn.commit()
    conn.close()

# ═══════════════════════════════════════════════════════
# ROUTES — PAGES
# ═══════════════════════════════════════════════════════

@app.route("/")
def index():
    conn = get_db()
    recent = conn.execute("""
        SELECT s.*, c.name as client_name
        FROM scrapes s LEFT JOIN clients c ON s.client_id=c.id
        ORDER BY s.created_at DESC LIMIT 5
    """).fetchall()
    stats = conn.execute("""
        SELECT COUNT(*) as scrapes,
               COALESCE(SUM(records),0) as total_records,
               COALESCE(SUM(cost),0) as total_cost,
               COUNT(DISTINCT client_id) as clients
        FROM scrapes WHERE status='complete'
    """).fetchone()
    conn.close()
    return render_template("index.html",
        recent=recent, stats=stats,
        presets=KEYWORD_PRESETS, regions=REGIONS)

@app.route("/scrape")
def scrape_page():
    conn = get_db()
    clients = conn.execute("SELECT * FROM clients ORDER BY name").fetchall()
    conn.close()
    return render_template("scrape.html",
        presets=KEYWORD_PRESETS, regions=REGIONS,
        clients=clients)

@app.route("/results")
def results_page():
    conn = get_db()
    scrapes = conn.execute("""
        SELECT s.*, c.name as client_name
        FROM scrapes s LEFT JOIN clients c ON s.client_id=c.id
        ORDER BY s.created_at DESC
    """).fetchall()
    conn.close()
    return render_template("results.html", scrapes=scrapes)

@app.route("/results/<scrape_id>")
def result_detail(scrape_id):
    conn = get_db()
    scrape = conn.execute("SELECT * FROM scrapes WHERE id=?", (scrape_id,)).fetchone()
    if not scrape:
        return redirect(url_for("results_page"))
    records = conn.execute("SELECT * FROM results WHERE scrape_id=? LIMIT 2000", (scrape_id,)).fetchall()
    conn.close()
    scrape = dict(scrape)
    records = [dict(r) for r in records]
    return render_template("result_detail.html", scrape=scrape, records=records)

@app.route("/clients")
def clients_page():
    conn = get_db()
    clients = conn.execute("""
        SELECT c.*, COUNT(s.id) as scrape_count, COALESCE(SUM(s.records),0) as total_records
        FROM clients c LEFT JOIN scrapes s ON c.id=s.client_id
        GROUP BY c.id ORDER BY c.name
    """).fetchall()
    conn.close()
    return render_template("clients.html", clients=clients)

@app.route("/clients/new", methods=["GET","POST"])
def new_client():
    if request.method == "POST":
        cid = str(uuid.uuid4())[:8]
        conn = get_db()
        conn.execute("""
            INSERT INTO clients (id,name,email,company,api_key,notes)
            VALUES (?,?,?,?,?,?)
        """, (cid, request.form["name"], request.form.get("email",""),
              request.form.get("company",""), request.form.get("api_key",""),
              request.form.get("notes","")))
        conn.commit()
        conn.close()
        return redirect(url_for("clients_page"))
    return render_template("client_form.html", client=None)

@app.route("/clients/<cid>/edit", methods=["GET","POST"])
def edit_client(cid):
    conn = get_db()
    client = conn.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()
    if request.method == "POST":
        conn.execute("""
            UPDATE clients SET name=?,email=?,company=?,api_key=?,notes=?,updated_at=datetime('now')
            WHERE id=?
        """, (request.form["name"], request.form.get("email",""),
              request.form.get("company",""), request.form.get("api_key",""),
              request.form.get("notes",""), cid))
        conn.commit()
        conn.close()
        return redirect(url_for("clients_page"))
    conn.close()
    return render_template("client_form.html", client=client)

@app.route("/clients/<cid>/delete", methods=["POST"])
def delete_client(cid):
    conn = get_db()
    conn.execute("DELETE FROM clients WHERE id=?", (cid,))
    conn.commit()
    conn.close()
    return redirect(url_for("clients_page"))

@app.route("/help")
def help_page():
    return render_template("help.html")

@app.route("/settings", methods=["GET","POST"])
def settings_page():
    if request.method == "POST":
        for key in ["app_name","default_country","default_radius","default_budget"]:
            if key in request.form:
                set_setting(key, request.form[key])
        return redirect(url_for("settings_page"))
    conn = get_db()
    all_settings = {row["key"]: row["value"] for row in conn.execute("SELECT * FROM settings").fetchall()}
    conn.close()
    return render_template("settings.html", settings=all_settings)

# ═══════════════════════════════════════════════════════
# ROUTES — API
# ═══════════════════════════════════════════════════════

@app.route("/api/start", methods=["POST"])
def api_start():
    d = request.json
    api_key = d.get("api_key", "").strip()
    if not api_key:
        return jsonify({"error": "API key required"}), 400

    keywords = d.get("keywords", [])
    if not keywords:
        return jsonify({"error": "No keywords provided"}), 400

    selected_regions = d.get("regions", {})  # {state: [region names]}
    country = d.get("country", "Australia")
    budget = float(d.get("budget", 10))
    radius = int(d.get("radius", 15000))
    scrape_name = d.get("name", f"Scrape {datetime.now().strftime('%d %b %Y %H:%M')}")
    client_id = d.get("client_id") or None

    # Build flat region list from selected states
    region_list = []
    country_regions = REGIONS.get(country, {})
    for state, region_names in selected_regions.items():
        for rname in region_names:
            for name, lat, lng in country_regions.get(state, []):
                if name == rname:
                    region_list.append((name, lat, lng, state))
                    break

    # Add custom global locations
    custom_locations = d.get("custom_locations", [])
    for loc in custom_locations:
        region_list.append((loc.get("query", loc.get("name", "Custom")),
                           float(loc["lat"]), float(loc["lng"]), "Global"))

    if not region_list:
        return jsonify({"error": "No regions or locations selected"}), 400

    # Create scrape record
    scrape_id = str(uuid.uuid4())[:12]
    conn = get_db()
    conn.execute("""
        INSERT INTO scrapes (id,client_id,name,keywords,regions,status,budget,radius,country)
        VALUES (?,?,?,?,?,?,?,?,?)
    """, (scrape_id, client_id, scrape_name,
          json.dumps(keywords), json.dumps(selected_regions),
          "running", budget, radius, country))
    conn.commit()
    conn.close()

    job_id = str(uuid.uuid4())[:8]
    jobs[job_id] = {
        "status": "starting", "progress": 0, "records": [], "log": [],
        "queries": 0, "cost": 0, "total": 0, "current": "",
        "seen": set(), "markers": [], "scrape_id": scrape_id,
    }

    t = threading.Thread(
        target=run_scrape,
        args=(job_id, scrape_id, api_key, keywords, region_list, budget, radius),
        daemon=True
    )
    t.start()

    return jsonify({"job_id": job_id, "scrape_id": scrape_id})

@app.route("/api/status/<job_id>")
def api_status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    return jsonify({
        "status":   job["status"],
        "progress": job["progress"],
        "records":  len(job["records"]),
        "queries":  job["queries"],
        "cost":     job["cost"],
        "total":    job["total"],
        "current":  job["current"],
        "log":      job["log"][-60:],
        "markers":  job["markers"][-500:],
    })

@app.route("/api/extend/<job_id>", methods=["POST"])
def api_extend(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    amt = float(request.json.get("amount", 5))
    job["new_budget"] = job.get("cost", 0) + amt
    job["status"] = "running"
    return jsonify({"ok": True})

@app.route("/api/stop/<job_id>", methods=["POST"])
def api_stop(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    job["stop"] = True
    job["status"] = "stopped"
    scrape_id = job.get("scrape_id")
    if scrape_id:
        conn = get_db()
        conn.execute("UPDATE scrapes SET status='stopped',records=?,queries=?,cost=?,completed_at=datetime('now') WHERE id=?",
                     (len(job["records"]), job["queries"], job["cost"], scrape_id))
        conn.commit()
        conn.close()
    return jsonify({"ok": True})

@app.route("/api/download/<job_id>")
def api_download(job_id):
    job = jobs.get(job_id)
    if not job or not job["records"]:
        return jsonify({"error": "No data"}), 404

    fields = ["name","street_address","suburb","state","postcode","full_address",
              "latitude","longitude","rating","review_count","place_types",
              "search_keyword","search_region","place_id","scraped_at"]
    si = StringIO()
    w = csv.DictWriter(si, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(job["records"])
    si.seek(0)

    fname = f"datalocater_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    return Response(si.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={fname}"})

@app.route("/api/download/scrape/<scrape_id>")
def api_download_scrape(scrape_id):
    conn = get_db()
    records = conn.execute("SELECT * FROM results WHERE scrape_id=?", (scrape_id,)).fetchall()
    conn.close()
    if not records:
        return jsonify({"error": "No data"}), 404

    fields = ["name","street_address","suburb","state","postcode","full_address",
              "latitude","longitude","rating","review_count","place_types",
              "search_keyword","search_region","place_id","scraped_at"]
    si = StringIO()
    w = csv.DictWriter(si, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for r in records:
        w.writerow({f: r[f] for f in fields if f in r.keys()})
    si.seek(0)

    fname = f"datalocater_{scrape_id}_{datetime.now().strftime('%Y%m%d')}.csv"
    return Response(si.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={fname}"})

@app.route("/api/regions/<country>")
def api_regions(country):
    return jsonify(REGIONS.get(country, {}))

@app.route("/api/clients")
def api_clients():
    conn = get_db()
    clients = conn.execute("SELECT id,name,company FROM clients ORDER BY name").fetchall()
    conn.close()
    return jsonify([dict(c) for c in clients])

@app.route("/api/delete/scrape/<scrape_id>", methods=["POST"])
def api_delete_scrape(scrape_id):
    conn = get_db()
    conn.execute("DELETE FROM results WHERE scrape_id=?", (scrape_id,))
    conn.execute("DELETE FROM scrapes WHERE id=?", (scrape_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/save-key", methods=["POST"])
def save_key():
    key = request.json.get("key", "").strip()
    if key:
        set_setting("saved_api_key", key)
    return jsonify({"ok": True})

@app.route("/api/load-key")
def load_key():
    key = get_setting("saved_api_key", "")
    return jsonify({"key": key})


@app.route("/api/dashboard-data")
def dashboard_data():
    conn = get_db()
    # Get most recent completed scrape
    scrape = conn.execute(
        "SELECT id FROM scrapes WHERE status='complete' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if not scrape:
        conn.close()
        return jsonify({"markers": [], "by_state": {}})
    
    records = conn.execute(
        "SELECT name, full_address, latitude, longitude, state FROM results WHERE scrape_id=? LIMIT 1000",
        (scrape["id"],)
    ).fetchall()
    conn.close()

    markers = [{"name": r["name"], "address": r["full_address"],
                "lat": r["latitude"], "lng": r["longitude"]}
               for r in records if r["latitude"] and r["longitude"]]

    by_state = {}
    for r in records:
        by_state[r["state"]] = by_state.get(r["state"], 0) + 1

    return jsonify({"markers": markers, "by_state": by_state})

import hashlib, hmac, secrets
from functools import wraps

def hash_password(password):
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000)
    return f"{salt}:{h.hex()}"

def verify_password(password, stored):
    try:
        salt, h = stored.split(":")
        new_h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000)
        return hmac.compare_digest(h, new_h.hex())
    except:
        return False

def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    return dict(user) if user else None

def send_verification_email(email, token):
    resend_key = get_setting("resend_api_key", "")
    base_url = get_setting("app_url", "http://127.0.0.1:8888")
    verify_url = f"{base_url}/verify/{token}"
    if not resend_key:
        print(f"[EMAIL] Verify: {verify_url}")
        return True
    payload = {"from":"DataLocater <onboarding@resend.dev>","to":[email],"subject":"Verify your DataLocater account","html":f'<p>Click to verify: <a href="{verify_url}">{verify_url}</a></p><p>250 free records await!</p>'}
    req = urllib.request.Request("https://api.resend.com/emails",data=json.dumps(payload).encode(),headers={"Authorization":f"Bearer {resend_key}","Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=10) as r:
            return r.status < 300
    except Exception as e:
        print(f"Email error: {e}")
        return False

def get_user_credits(user_id):
    conn = get_db()
    user = conn.execute("SELECT free_records, paid_records FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    if not user: return 0, 0
    return (user["free_records"] or 0), (user["paid_records"] or 0)

def get_total_credits(user_id):
    free, paid = get_user_credits(user_id)
    return free + paid

@app.route("/signup", methods=["GET","POST"])
def signup_page():
    if session.get("user_id"): return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        if not email or not password: error = "Email and password required"
        elif len(password) < 8: error = "Password must be at least 8 characters"
        else:
            conn = get_db()
            # Ensure users table exists
            conn.execute("""CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, verified INTEGER DEFAULT 0, verify_token TEXT, free_records INTEGER DEFAULT 0, paid_records INTEGER DEFAULT 0, api_key TEXT, is_admin INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')), last_login TEXT)""")
            conn.commit()
            existing = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            if existing: error = "Account already exists"; conn.close()
            else:
                uid = str(uuid.uuid4())[:12]
                token = secrets.token_urlsafe(32)
                conn.execute("INSERT INTO users (id,email,password_hash,verify_token,free_records) VALUES (?,?,?,?,0)",(uid,email,hash_password(password),token))
                conn.commit(); conn.close()
                print(f"[VERIFY] http://127.0.0.1:8888/verify/{token}")
                send_verification_email(email, token)
                return render_template("auth/verify_sent.html", email=email)
    return render_template("auth/signup.html", error=error)

@app.route("/login", methods=["GET","POST"])
def login_page():
    if session.get("user_id"): return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        if not user or not verify_password(password, user["password_hash"]): error = "Invalid email or password"
        elif not user["verified"]: error = "Please verify your email first."
        else:
            session["user_id"] = user["id"]
            conn = get_db(); conn.execute("UPDATE users SET last_login=datetime('now') WHERE id=?", (user["id"],)); conn.commit(); conn.close()
            return redirect(url_for("index"))
    return render_template("auth/login.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))

@app.route("/verify/<token>")
def verify_email(token):
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, verified INTEGER DEFAULT 0, verify_token TEXT, free_records INTEGER DEFAULT 0, paid_records INTEGER DEFAULT 0, api_key TEXT, is_admin INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')), last_login TEXT)""")
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE verify_token=?", (token,)).fetchone()
    if not user: conn.close(); return render_template("auth/verify_error.html")
    conn.execute("UPDATE users SET verified=1, verify_token=NULL, free_records=250 WHERE id=?", (user["id"],))
    conn.commit(); conn.close()
    session["user_id"] = user["id"]
    return render_template("auth/verified.html")

@app.route("/api/user/credits")
def api_user_credits():
    user = get_current_user()
    if not user: return jsonify({"credits":0,"free":0,"paid":0,"logged_in":False})
    free, paid = get_user_credits(user["id"])
    return jsonify({"credits":free+paid,"free":free,"paid":paid,"logged_in":True,"email":user["email"]})

if __name__ == "__main__":
    init_db()
    print("\n" + "="*50)
    print("  DataLocater running at http://127.0.0.1:5000")
    print("="*50 + "\n")
    app.run(debug=False, port=8888, host='127.0.0.1', threaded=True)
