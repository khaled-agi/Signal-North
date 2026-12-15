"""Build the analysis layer for Signal North.

Joins the separate datasets (CAFC reported-fraud aggregates, Canadian news
leads, worldwide reporting, and regulator enforcement) around one shared
taxonomy of fraud patterns, then derives:

* where each pattern repeats across provinces and countries,
* whether it is rising or easing, and how far the sources agree,
* a plain-language expectation for the coming months, and
* a "what to do" playbook for compliance / AML teams and researchers.

Outputs (all small enough for a static site):
  data/insights.json      patterns, regions, brief
  data/enforcement_unified.json  one table of regulator actions
  data/orgs_index.json    compact organization lookup

Everything here is derived from public, already-collected files. Counts of
headlines measure coverage, not crime; CAFC figures are self-reported and
unverified. Those caveats travel with the output.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load(name, default=None):
    p = DATA / name
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


# ---------------------------------------------------------------- taxonomy
# Each pattern joins the same idea across sources: CAFC categories, the news
# topics assigned by build_article_index, and title keywords (used for
# worldwide English headlines and enforcement text).
PATTERNS = [
    {
        "id": "investment",
        "name": "Investment & crypto scams",
        "short": "Fake trading platforms, crypto 'opportunities' and pump-and-dumps, often found through social media ads or a new online friend.",
        "cafc": ["Investments", "Pyramid"],
        "topics": ["Investment scams", "Crypto platform fraud", "Crypto investment and exchange", "Investment enforcement", "Investment schemes", "Securities investigations", "Securities investor warnings"],
        "kw": [r"invest", r"crypto", r"bitcoin", r"trading platform", r"ponzi", r"pyramid", r"pump.and.dump", r"forex", r"securities fraud"],
        "agencies": ["CIRO", "BCSC", "AMF", "OSC", "ASC", "FCA", "SEC"],
        "actions": {
            "red_flags": [
                "Customer sends repeated, growing transfers to a crypto exchange or overseas account they opened recently",
                "Customer mentions a 'mentor', trading group or platform they found through social media",
                "Requests to raise e-transfer or wire limits shortly after account changes",
                "Remote-access software or a third party coaching the customer during a branch or phone call",
            ],
            "controls": [
                "Monitor first-time payments to crypto platforms and newly added overseas payees, with a hold-and-call step above a threshold",
                "Check unregistered platforms against the CSA registration search and securities-regulator warning lists",
                "Train front-line staff to ask open questions when a customer is moving savings to 'invest'",
            ],
            "report": [
                "File a suspicious transaction report with FINTRAC when there are reasonable grounds to suspect laundering of scam proceeds",
                "Point the customer to the Canadian Anti-Fraud Centre and their provincial securities regulator",
            ],
        },
    },
    {
        "id": "romance",
        "name": "Romance scams",
        "short": "A long online relationship that turns into requests for money, gifts or a joint 'investment'.",
        "cafc": ["Romance"],
        "topics": ["Romance investment"],
        "kw": [r"romance", r"dating", r"pig.butcher", r"sweetheart", r"love scam"],
        "agencies": [],
        "actions": {
            "red_flags": [
                "Repeated transfers to a new payee the customer has never met in person",
                "Older or recently bereaved customer making unusual withdrawals or gift-card purchases",
                "Customer is secretive or defensive about the purpose of payments",
            ],
            "controls": [
                "Flag rapid outflows from long-dormant savings to new payees",
                "Offer a 'trusted contact' option and use it when exploitation is suspected",
                "Use scripted, non-judgmental conversations; victims often return after the first intervention",
            ],
            "report": [
                "Report to the CAFC; file a FINTRAC STR if the account may be moving others' proceeds (money mule)",
            ],
        },
    },
    {
        "id": "impersonation",
        "name": "Bank & authority impersonation",
        "short": "Callers or texts posing as a bank's fraud team, police, CRA or a delivery company to get codes, cards or transfers.",
        "cafc": ["Bank Investigator", "Spoofing", "Phishing", "Personal Info", "Telecom Fraud"],
        "topics": ["Wealthsimple impersonation"],
        "kw": [r"impersonat", r"phishing", r"smishing", r"spoof", r"bank investigator", r"posing as", r"pretend(ed|ing)? to be", r"fake (bank|police|cra|officer)", r"courier", r"\bcra scam", r"phone scam"],
        "agencies": ["FCAC"],
        "actions": {
            "red_flags": [
                "Card, PIN or one-time code handed to a 'courier' or read out over the phone",
                "New device or phone number added just before large transfers",
                "Customer says the bank or police told them to move money to a 'safe account'",
            ],
            "controls": [
                "Tell customers plainly and often what your bank will never ask for",
                "Add friction (cool-off or call-back) when a new device and a new payee appear together",
                "Review how fraud reports are handled end to end; recent FCAC decisions involved card credits not carried over after customers reported fraud",
            ],
            "report": [
                "Report spoofed numbers and domains to the CAFC and the telecom provider; take down look-alike sites",
            ],
        },
    },
    {
        "id": "emergency",
        "name": "Emergency & grandparent scams",
        "short": "A panicked call about a relative in jail or hospital, followed by a courier who collects cash.",
        "cafc": ["Emergency (Jail, Accident, Hospital, Help)"],
        "topics": ["Senior victimization"],
        "kw": [r"grandparent", r"emergency scam", r"bail", r"senior", r"elderly"],
        "agencies": [],
        "actions": {
            "red_flags": [
                "Older customer withdrawing a large amount of cash urgently, sometimes on consecutive days",
                "Customer mentions a lawyer, bail or a 'gag order' not to tell family",
            ],
            "controls": [
                "Brief tellers on the script; a single question about bail often stops it",
                "Set cash-withdrawal alerts for customers who have opted into elder-protection programs",
            ],
            "report": ["Contact local police quickly: couriers often return to the same victim"],
        },
    },
    {
        "id": "job",
        "name": "Job & task scams",
        "short": "Online 'jobs' that pay small amounts at first, then require deposits, or recruit people as money mules.",
        "cafc": ["Job"],
        "topics": ["Job task scams"],
        "kw": [r"job scam", r"task scam", r"employment scam", r"work.from.home", r"money mule", r"recruit"],
        "agencies": [],
        "actions": {
            "red_flags": [
                "Young or newcomer customers receiving third-party funds and forwarding them quickly",
                "Many small incoming e-transfers from unrelated people, then crypto purchases",
            ],
            "controls": [
                "Mule-detection rules on in-and-out flows within 24 to 48 hours",
                "Campus and newcomer outreach about fake jobs and 'reshipping' work",
            ],
            "report": ["FINTRAC STR for suspected mule activity; CAFC for the job offer itself"],
        },
    },
    {
        "id": "rental",
        "name": "Rental, shopping & ticket scams",
        "short": "Fake listings for apartments, cars, pets, concert tickets or goods that never arrive.",
        "cafc": ["Merchandise", "Vacation", "Counterfeit Merchandise", "Timeshare"],
        "topics": ["Student rental scams"],
        "kw": [r"rental scam", r"fake listing", r"ticket scam", r"marketplace", r"online shopping", r"puppy scam", r"counterfeit"],
        "agencies": [],
        "actions": {
            "red_flags": [
                "Deposits sent before a viewing, often by e-transfer to a personal account",
                "Peaks before the school year (rentals) and the holiday season (shopping)",
            ],
            "controls": [
                "Seasonal customer messages before September and November–December",
                "Payee-name checks where the payee name doesn't match the business or landlord",
            ],
            "report": ["Report listings to the platform and the CAFC"],
        },
    },
    {
        "id": "identity",
        "name": "Identity fraud & account takeover",
        "short": "Stolen identities used to open accounts or take over existing ones, including e-transfer and card fraud.",
        "cafc": ["Identity Fraud", "Unauthorized Charge", "Credit Card"],
        "topics": ["Identity theft accounts", "E-transfer losses", "Fintech account scams"],
        "kw": [r"identity theft", r"identity fraud", r"account takeover", r"sim swap", r"e-transfer", r"interac", r"credit card fraud", r"synthetic identit"],
        "agencies": ["FCAC"],
        "actions": {
            "red_flags": [
                "Contact details changed, then a new device, then transfers, all within hours",
                "Several new accounts sharing a phone number, device or address",
            ],
            "controls": [
                "Re-verify identity on contact-detail changes; delay high-risk actions after a change",
                "Use credit-bureau alerts and document-verification checks at onboarding",
            ],
            "report": ["Report to the CAFC and credit bureaus; customers should also report to police for a file number"],
        },
    },
    {
        "id": "extortion",
        "name": "Extortion & sextortion",
        "short": "Threats to release images or information, or fake legal threats, unless the victim pays.",
        "cafc": ["Extortion"],
        "topics": [],
        "kw": [r"extortion", r"sextortion", r"blackmail"],
        "agencies": [],
        "actions": {
            "red_flags": [
                "Young customers making sudden gift-card or crypto purchases",
                "Repeated small payments to the same overseas recipient",
            ],
            "controls": [
                "Youth-account alerts on gift-card and crypto purchases",
                "Point affected customers to Cybertip.ca and NeedHelpNow.ca",
            ],
            "report": ["Report to police and Cybertip.ca; consider a FINTRAC STR when payments are traced"],
        },
    },
    {
        "id": "business",
        "name": "Business email & vendor fraud",
        "short": "Fake invoices, changed banking details or a spoofed executive asking for an urgent payment.",
        "cafc": ["Vendor Fraud", "False Billing", "Spear Phishing", "Office Supplies", "Directory"],
        "topics": [],
        "kw": [r"business email", r"\bbec\b", r"invoice fraud", r"ceo fraud", r"vendor fraud", r"payment diversion"],
        "agencies": [],
        "actions": {
            "red_flags": [
                "Supplier banking details changed by email shortly before a large payment",
                "Urgent, confidential payment requests outside normal approval routes",
            ],
            "controls": [
                "Call-back to a known number before changing supplier banking details",
                "Dual approval for new payees and large wires; payee-name match where available",
            ],
            "report": ["Ask the receiving bank to freeze funds quickly; report to police and the CAFC"],
        },
    },
    {
        "id": "recovery",
        "name": "Recovery scams",
        "short": "People who already lost money are targeted again by 'recovery agents' or fake law firms.",
        "cafc": ["Recovery Pitch"],
        "topics": ["Recovery scams"],
        "kw": [r"recovery scam", r"recover (your|lost) (money|funds)", r"fund recovery"],
        "agencies": [],
        "actions": {
            "red_flags": ["Prior fraud victim paying an upfront fee to get money back"],
            "controls": ["After any fraud claim, warn the customer that recovery offers are a known follow-up scam"],
            "report": ["Report to the CAFC; check law firms with the provincial law society"],
        },
    },
    {
        "id": "cyber",
        "name": "Ransomware & cyber attacks",
        "short": "Breaches and ransomware hitting institutions and their suppliers, exposing customer data.",
        "cafc": [],
        "topics": ["Ransomware and banking"],
        "kw": [r"ransomware", r"data breach", r"cyber.?attack", r"\bhack(ed|ers?|ing)?\b"],
        "agencies": ["OSFI"],
        "actions": {
            "red_flags": ["A supplier or partner discloses a breach involving your customers' data"],
            "controls": [
                "Third-party risk reviews and incident-reporting clauses with suppliers",
                "After a breach, step up monitoring for account-takeover and phishing aimed at affected customers",
            ],
            "report": ["Federally regulated institutions report technology incidents to OSFI; privacy breaches to the Privacy Commissioner"],
        },
    },
    {
        "id": "laundering",
        "name": "Money laundering & AML failures",
        "short": "Laundering through casinos, crypto and banks, and penalties for weak anti-money-laundering programs.",
        "cafc": [],
        "topics": ["Casino money laundering", "Money laundering", "Virtual currency AML", "Online gambling compliance", "Online gambling fraud", "Casino and iGaming AML", "Police-reported financial crime"],
        "kw": [r"money laundering", r"launder", r"\baml\b", r"anti-money", r"casino", r"proceeds of crime", r"fintrac"],
        "agencies": ["FINTRAC", "OCC", "FCA", "Federal Reserve", "AUSTRAC", "MAS"],
        "actions": {
            "red_flags": [
                "Large cash buy-ins with little play, or chips cashed out by cheque",
                "Rapid movement through crypto, money services businesses or third-party accounts",
            ],
            "controls": [
                "Map recent FINTRAC penalties to your own program: notices commonly cite missing or late reports, weak risk assessments and gaps in written compliance policies",
                "Test that suspicious and large-cash reports are filed on time and are complete",
            ],
            "report": ["FINTRAC STRs, large cash and virtual-currency transaction reports within the required deadlines"],
        },
    },
    {
        "id": "consumer",
        "name": "Fraud-claim handling & consumer protection",
        "short": "How institutions treat customers after fraud: refunds, complaints and regulator decisions.",
        "cafc": [],
        "topics": [],
        "kw": [r"refund", r"complaint", r"ombudsman", r"obsi", r"fcac", r"compensat", r"refuses? to"],
        "agencies": ["FCAC", "OBSI", "CFPB"],
        "actions": {
            "red_flags": ["Rising complaint volumes about denied fraud claims or slow reimbursement"],
            "controls": [
                "Audit fraud-claim timelines and outcomes against your published policies",
                "Read recent FCAC decisions (RBC 2026, CIBC 2023): both involved credits lost when cards were replaced after fraud reports",
            ],
            "report": ["Escalated complaints go to OBSI or ADR Chambers; FCAC oversees federally regulated institutions"],
        },
    },
]

# Province reference: names in CAFC data -> code; 2025 population (approx., StatCan Q3 2025, rounded)
PROV = {
    "Ontario": ("ON", 16_200_000), "Quebec": ("QC", 9_050_000), "British Columbia": ("BC", 5_720_000),
    "Alberta": ("AB", 5_000_000), "Manitoba": ("MB", 1_520_000), "Saskatchewan": ("SK", 1_240_000),
    "Nova Scotia": ("NS", 1_090_000), "New Brunswick": ("NB", 870_000),
    "Newfoundland And Labrador": ("NL", 545_000), "Prince Edward Island": ("PE", 180_000),
    "North West Territories": ("NT", 45_000), "Yukon": ("YT", 47_000), "Nunavut": ("NU", 41_000),
}
PROV_NAME = {v[0]: k.replace(" And ", " and ") for k, v in PROV.items()}
PROV_NAME["NT"] = "Northwest Territories"
PROV_FROM_TEXT = {
    "ontario": "ON", "quebec": "QC", "québec": "QC", "british columbia": "BC", "alberta": "AB",
    "manitoba": "MB", "saskatchewan": "SK", "nova scotia": "NS", "new brunswick": "NB",
    "newfoundland": "NL", "prince edward island": "PE", "yukon": "YT", "nunavut": "NU",
    "northwest territories": "NT",
}

COMPILED = [(p, [re.compile(k, re.I) for k in p["kw"]]) for p in PATTERNS]


def match_text(text: str) -> list[str]:
    out = []
    for p, rx in COMPILED:
        if any(r.search(text or "") for r in rx):
            out.append(p["id"])
    return out


def parse_dt(s):
    if not s:
        return None
    try:
        s = s.replace("Z", "+00:00")
        if len(s) == 10:
            return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def pct(new, old):
    if not old:
        return None
    return round((new - old) / old * 100, 1)


# ---------------------------------------------------------------- CAFC layer
def cafc_layer():
    c = load("cafc_aggregates.json", {}) or {}
    rows = c.get("rows", [])
    years = sorted({r["year"] for r in rows if r.get("year", "").isdigit()})
    last = years[-1] if years else None
    # Coverage of last year: dataset_coverage like "2021-01-01 through 2025-09-30"
    m = re.search(r"through (\d{4})-(\d{2})-(\d{2})", c.get("dataset_coverage", ""))
    months_last = int(m.group(2)) if m and last and m.group(1) == last else 12
    factor = 12 / months_last if months_last else 1
    by_cat = defaultdict(lambda: defaultdict(lambda: [0, 0, 0.0]))
    year_tot = defaultdict(lambda: [0, 0, 0.0])
    prov_tot = defaultdict(lambda: defaultdict(lambda: [0, 0, 0.0]))
    by_prov = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0, 0.0])))
    for r in rows:
        rep, vic, loss = r.get("report_rows") or 0, r.get("reported_victims_sum") or 0, r.get("reported_dollar_loss_sum") or 0.0
        if r["dimension"] == "year":
            v = year_tot[r["year"]]; v[0] += rep; v[1] += vic; v[2] += loss
        elif r["dimension"] == "province" and r.get("label") in PROV:
            v = prov_tot[PROV[r["label"]][0]][r["year"]]; v[0] += rep; v[1] += vic; v[2] += loss
        elif r["dimension"] == "category":
            v = by_cat[r["label"]][r["year"]]
            v[0] += rep; v[1] += vic; v[2] += loss
        elif r["dimension"] == "province_category" and r.get("province") in PROV:
            v = by_prov[r["label"]][PROV[r["province"]][0]][r["year"]]
            v[0] += rep; v[1] += vic; v[2] += loss
    return {
        "years": years, "last_year": last, "months_last": months_last, "factor": factor,
        "by_cat": by_cat, "by_prov": by_prov, "year_tot": year_tot, "prov_tot": prov_tot, "coverage": c.get("dataset_coverage"),
        "source_url": c.get("dataset_url"),
    }


# ---------------------------------------------------------------- build
def main():
    now = datetime.now(timezone.utc)
    cafc = cafc_layer()
    arts = (load("article_index.json", {}) or {}).get("articles", [])
    world = (load("world_reporting.json", {}) or {}).get("leads", [])

    # Reference date = newest article, so the analysis is stable between runs
    ref = max((parse_dt(a.get("published_at")) for a in arts if parse_dt(a.get("published_at"))), default=now)
    d90, d180, d365 = ref - timedelta(days=90), ref - timedelta(days=180), ref - timedelta(days=365)

    topic_to_pat = {}
    for p in PATTERNS:
        for t in p["topics"]:
            topic_to_pat.setdefault(t, set()).add(p["id"])

    # ---- Canadian news
    news = {p["id"]: {"year": Counter(), "month": Counter(), "prov": Counter(), "recent": 0, "prior": 0,
                      "last12": 0, "prev12": 0, "examples": []} for p in PATTERNS}
    totals = {"last12": 0, "prev12": 0, "recent": 0, "prior": 0, "month": Counter(), "year": Counter()}
    for a in arts:
        dt = parse_dt(a.get("published_at"))
        if not dt:
            continue
        pats = set()
        for t in a.get("topics", []):
            pats |= topic_to_pat.get(t, set())
        pats |= set(match_text(a.get("title", "")))
        y, mo = dt.strftime("%Y"), dt.strftime("%Y-%m")
        totals["year"][y] += 1
        totals["month"][mo] += 1
        in_recent, in_prior = dt >= d90, d180 <= dt < d90
        in_12, in_prev12 = dt >= d365, (d365 - timedelta(days=365)) <= dt < d365
        totals["recent"] += in_recent; totals["prior"] += in_prior
        totals["last12"] += in_12; totals["prev12"] += in_prev12
        a["_pats"] = sorted(pats)
        for pid in pats:
            n = news[pid]
            n["year"][y] += 1; n["month"][mo] += 1
            n["recent"] += in_recent; n["prior"] += in_prior
            n["last12"] += in_12; n["prev12"] += in_prev12
            if a.get("map_province"):
                n["prov"][a["map_province"]] += 1
            if len(n["examples"]) < 400:
                n["examples"].append(a)

    # ---- worldwide English headlines
    wpat = {p["id"]: Counter() for p in PATTERNS}
    wrecent = {p["id"]: Counter() for p in PATTERNS}
    country_names = {}
    for w in world:
        if (w.get("query_language") or w.get("search_language")) not in ("en", None):
            continue
        cc = w.get("country_code")
        if not cc or cc == "CA":
            continue
        country_names[cc] = w.get("country")
        dt = parse_dt(w.get("published_at"))
        for pid in match_text(w.get("title", "")):
            wpat[pid][cc] += 1
            if dt and dt >= d90:
                wrecent[pid][cc] += 1

    # ---- unified enforcement
    enf = build_enforcement()
    enf_by_pat = defaultdict(list)
    for e in enf:
        for pid in e["patterns"]:
            enf_by_pat[pid].append(e)

    # ---- per-pattern analysis
    years = cafc["years"]
    last, prev = (years[-1], years[-2]) if len(years) >= 2 else (None, None)
    f = cafc["factor"]
    out_patterns = []
    for p in PATTERNS:
        pid = p["id"]
        cy = {}
        for y in years:
            rep = vic = loss = 0
            for cat in p["cafc"]:
                v = cafc["by_cat"].get(cat, {}).get(y)
                if v:
                    rep += v[0]; vic += v[1]; loss += v[2]
            cy[y] = {"reports": rep, "victims": vic, "loss": round(loss)}
        # provinces
        prov = {}
        for code_name, (code, pop) in PROV.items():
            series = {}
            for y in years:
                rep = loss = vic = 0
                for cat in p["cafc"]:
                    v = cafc["by_prov"].get(cat, {}).get(code, {}).get(y)
                    if v:
                        rep += v[0]; vic += v[1]; loss += v[2]
                series[y] = [rep, vic, round(loss)]
            pt = cafc["prov_tot"].get(code, {})
            if last:
                lp, pp = series[last][0] * f, series[prev][0]
                lossp, lossprev = series[last][2] * f, series[prev][2]
                tl, tp = (pt.get(last) or [0])[0], (pt.get(prev) or [0])[0]
            else:
                lp = pp = lossp = lossprev = tl = tp = 0
            loss_ch = pct(lossp, lossprev) if lossprev >= 250_000 and lossp > 0 and pp >= 30 else None
            share_ch = pct(series[last][0] / tl, series[prev][0] / tp) if last and tl and tp and pp >= 30 else None
            prov[code] = {
                "series": series,
                "reports_pace": round(lp),
                "change_pct": loss_ch if loss_ch is not None else share_ch,
                "change_basis": "reported losses" if loss_ch is not None else "share of reports" if share_ch is not None else None,
                "loss_pace": round(lossp),
                "per100k": round(lp / pop * 100_000, 1) if pop else None,
                "loss_per100k": round(lossp / pop * 100_000) if pop else None,
                "news": news[pid]["prov"].get(code, 0),
            }
        reported_in = [c for c, v in prov.items() if v["reports_pace"] > 0]
        rising_in = [c for c, v in prov.items() if (v["change_pct"] or 0) >= 10]
        falling_in = [c for c, v in prov.items() if v["change_pct"] is not None and v["change_pct"] <= -10]

        cafc_change = cafc_loss_change = cafc_share_change = None
        yt = cafc["year_tot"]
        if last and cy.get(prev, {}).get("reports"):
            cafc_change = pct(cy[last]["reports"] * f, cy[prev]["reports"])
            if cy[prev]["loss"] >= 500_000 and cy[last]["loss"] > 0:
                cafc_loss_change = pct(cy[last]["loss"] * f, cy[prev]["loss"])
            if yt.get(last) and yt.get(prev) and yt[last][0] and yt[prev][0]:
                cafc_share_change = pct(cy[last]["reports"] / yt[last][0], cy[prev]["reports"] / yt[prev][0])
        cafc_vote = cafc_loss_change if cafc_loss_change is not None else cafc_share_change
        loss_per_victim = {y: (round(v["loss"] / v["victims"]) if v["victims"] else None) for y, v in cy.items()}

        n = news[pid]
        share12 = n["last12"] / totals["last12"] if totals["last12"] else 0
        sharep = n["prev12"] / totals["prev12"] if totals["prev12"] else 0
        news_share_change = pct(share12, sharep) if n["prev12"] >= 8 else None
        share90 = n["recent"] / totals["recent"] if totals["recent"] else 0
        share90p = n["prior"] / totals["prior"] if totals["prior"] else 0
        news_q_change = pct(share90, share90p) if n["prior"] >= 5 else None

        world_countries = [{"code": c, "name": country_names.get(c, c), "headlines": k}
                           for c, k in wrecent[pid].most_common(12)]

        sig = signal(cafc_vote, news_share_change, news_q_change, len(rising_in), len(falling_in), bool(p["cafc"]))
        months = sorted(m for m in totals["month"] if m >= (ref - timedelta(days=365 * 2)).strftime("%Y-%m"))
        out = {
            "id": pid, "name": p["name"], "short": p["short"],
            "cafc_categories": p["cafc"], "news_topics": p["topics"],
            "cafc": {
                "years": cy, "last_year": last, "months_in_last_year": cafc["months_last"],
                "reports_change_pct": cafc_change, "loss_change_pct": cafc_loss_change,
                "share_of_reports_change_pct": cafc_share_change,
                "share_of_reports": round(cy[last]["reports"] / yt[last][0] * 100, 1) if last and yt.get(last) and yt[last][0] else None,
                "share_of_losses": round(cy[last]["loss"] / yt[last][2] * 100, 1) if last and yt.get(last) and yt[last][2] else None,
                "loss_per_victim": loss_per_victim,
            } if p["cafc"] else None,
            "provinces": prov if p["cafc"] else None,
            "reported_in": reported_in, "rising_in": rising_in, "falling_in": falling_in,
            "news": {
                "by_year": dict(sorted(n["year"].items())),
                "by_month": {m: n["month"].get(m, 0) for m in months},
                "last_12m": n["last12"], "prev_12m": n["prev12"],
                "share_change_pct": news_share_change,
                "last_90d": n["recent"], "prior_90d": n["prior"], "quarter_share_change_pct": news_q_change,
                "by_province": dict(n["prov"].most_common()),
            },
            "world": {"countries_last_90d": len(wrecent[pid]), "top": world_countries,
                      "all_time_countries": len(wpat[pid])},
            "enforcement": {
                "count": len(enf_by_pat[pid]),
                "last_12m": sum(1 for e in enf_by_pat[pid] if (parse_dt(e["date"]) or ref) >= d365),
                "recent": sorted(enf_by_pat[pid], key=lambda e: e["date"] or "", reverse=True)[:6],
            },
            "signal": sig,
            "analysis": analysis_text(p, sig, cafc_change, cafc_share_change, cafc_loss_change, news_share_change, news_q_change,
                                      rising_in, reported_in, prov, loss_per_victim, last, prev, world_countries,
                                      len(enf_by_pat[pid]), cafc["months_last"]),
            "actions": p["actions"],
            "examples": [ex(a) for a in sorted(n["examples"], key=lambda a: a["published_at"], reverse=True)[:8]],
        }
        out_patterns.append(out)

    order = {"Rising": 0, "Mixed": 1, "Steady": 2, "Easing": 3, "Not enough data": 4}
    out_patterns.sort(key=lambda o: (order.get(o["signal"]["status"], 9), -(o["news"]["last_12m"])))

    regions = build_regions(out_patterns, cafc, news, arts, enf)
    world_regions = build_world(wrecent, country_names, enf)

    insights = {
        "generated_at": now.isoformat(timespec="seconds"),
        "reference_date": ref.date().isoformat(),
        "method": (
            "Each pattern joins CAFC reported-fraud categories, Canadian news topics and headline keywords, "
            "worldwide English headlines and regulator actions. Trends compare CAFC reports for the latest year "
            "(scaled to a full-year pace) with the year before, and each pattern's SHARE of Canadian fraud coverage "
            "over the last 12 months and 90 days, so growth in how much news we collect does not read as growth in fraud. "
            "CAFC data are self-reported and unverified; headlines are leads, not confirmed cases."
        ),
        "cafc_coverage": cafc["coverage"], "cafc_source": cafc["source_url"],
        "totals": {
            "headlines_last_12m": totals["last12"], "headlines_last_90d": totals["recent"],
            "headlines_by_year": dict(sorted(totals["year"].items())),
            "enforcement_actions": len(enf),
            "enforcement_last_12m": sum(1 for e in enf if (parse_dt(e["date"]) or ref) >= d365),
        },
        "patterns": out_patterns,
        "regions": regions,
        "world": world_regions,
        "brief": build_brief(out_patterns, regions, enf, ref),
        "provinces": PROV_NAME,
    }
    write("insights.json", insights)
    write("enforcement_unified.json", {"generated_at": insights["generated_at"],
                                       "note": "One row per published action. Penalties are costs for compliance failures, not fraud losses. Hearing notices may be allegations.",
                                       "actions": enf})
    build_orgs()
    print(f"insights: {len(out_patterns)} patterns, {len(enf)} enforcement actions, ref {ref.date()}")


def signal(cafc_change, news12, news90, n_rising, n_falling, has_cafc):
    votes = []
    if cafc_change is not None:
        votes.append(1 if cafc_change >= 10 else -1 if cafc_change <= -10 else 0)
    if news12 is not None:
        votes.append(1 if news12 >= 15 else -1 if news12 <= -15 else 0)
    if news90 is not None:
        votes.append(1 if news90 >= 25 else -1 if news90 <= -25 else 0)
    if not votes:
        return {"status": "Not enough data", "confidence": "Low", "agree": 0, "sources": 0}
    up, down = votes.count(1), votes.count(-1)
    half = len(votes) / 2
    if up and not down and up >= half:
        status = "Rising"
    elif down and not up and down >= half:
        status = "Easing"
    elif up and down:
        status = "Mixed"
    else:
        status = "Steady"
    agree = max(up, down, votes.count(0))
    conf = "High" if len(votes) >= 3 and agree == len(votes) else "Medium" if agree >= 2 else "Low"
    if has_cafc and n_rising >= 6 and status == "Rising":
        conf = "High"
    return {"status": status, "confidence": conf, "agree": agree, "sources": len(votes),
            "votes": votes}


def fmt_money(v):
    if v is None:
        return "n/a"
    if v >= 1e9:
        return f"${v/1e9:.1f}B"
    if v >= 1e6:
        return f"${v/1e6:.1f}M"
    if v >= 1e3:
        return f"${v/1e3:.0f}K"
    return f"${v:,.0f}"


def analysis_text(p, sig, cafc_change, cafc_share_change, cafc_loss_change, news12, news90, rising_in, reported_in, prov,
                  lpv, last, prev, world, n_enf, months_last):
    """Plain-language 'what is happening / where / what to expect'."""
    happening, where, expect = [], [], []
    if cafc_change is not None:
        bits = []
        if cafc_loss_change is not None:
            bits.append(f"reported losses {'up' if cafc_loss_change > 0 else 'down'} {abs(cafc_loss_change):.0f}%")
        bits.append(f"reports {'up' if cafc_change > 0 else 'down'} {abs(cafc_change):.0f}%")
        if cafc_share_change is not None:
            bits.append(f"its share of all fraud reports {'up' if cafc_share_change > 0 else 'down'} {abs(cafc_share_change):.0f}%")
        happening.append(
            f"Canadian Anti-Fraud Centre data for {last} (first {months_last} months, at a full-year pace) versus {prev}: "
            + ", ".join(bits) + ".")
        if lpv.get(last) and lpv.get(prev):
            ch = pct(lpv[last], lpv[prev])
            if ch is not None and abs(ch) >= 10:
                happening.append(f"The average reported loss per victim {'rose' if ch > 0 else 'fell'} to {fmt_money(lpv[last])} (from {fmt_money(lpv[prev])}).")
    if news12 is not None:
        happening.append(
            f"Its share of Canadian fraud news over the last 12 months is {'up' if news12 > 0 else 'down'} {abs(news12):.0f}% on the year before"
            + (f", and {'up' if news90 > 0 else 'down'} {abs(news90):.0f}% in the latest 90 days." if news90 is not None else "."))
    if n_enf:
        happening.append(f"{n_enf} regulator action{'s' if n_enf != 1 else ''} on file relate{'s' if n_enf == 1 else ''} to this pattern.")
    if not happening:
        happening.append("Too little linked data yet to measure a trend; examples are listed below.")

    if prov:
        names = [PROV_NAME.get(c, c) for c in rising_in]
        if reported_in:
            where.append(f"Reported in {len(reported_in)} of 13 provinces and territories.")
        if names:
            where.append(f"Growing (10%+) in {len(names)}: {', '.join(names[:6])}{'…' if len(names) > 6 else ''}.")
        top = sorted(((c, v) for c, v in prov.items() if v["per100k"] and c not in ("YT", "NT", "NU")), key=lambda x: -x[1]["per100k"])[:3]
        if top:
            where.append("Highest reports per 100,000 people (provinces): " + ", ".join(f"{PROV_NAME[c]} ({v['per100k']:.0f})" for c, v in top) + ".")
    if world:
        where.append(f"Also in recent headlines from {len(world)} other countr{'y' if len(world) == 1 else 'ies'}, led by "
                     + ", ".join(w["name"] for w in world[:3]) + ".")

    st, conf = sig["status"], sig["confidence"]
    if st == "Rising":
        expect.append("Expect more of this in the coming months." if conf != "Low" else "An early sign of growth from one source; treat it as a watch item until a second source confirms it.")
        if len(rising_in) >= 6:
            expect.append("Because it is rising in many regions at once, it is likely a national campaign rather than a local spike: treat it as a priority for monitoring rules and customer messages.")
    elif st == "Easing":
        expect.append("Likely to keep easing, but scams in this family tend to return under new names; keep the controls in place.")
    elif st == "Mixed":
        expect.append("Sources disagree: coverage and reported cases are moving in different directions. Watch the next CAFC release before shifting resources.")
    elif st == "Steady":
        expect.append("Expect a similar level: a persistent, baseline risk rather than a new wave.")
    else:
        expect.append("Not enough linked data to forecast; use the examples and regulator actions as qualitative evidence.")
    if lpv.get(last) and lpv.get(prev) and lpv[prev] and lpv[last] > lpv[prev] * 1.1:
        expect.append("Fewer, larger losses can follow when scams target savings rather than small purchases; prioritize high-value transfers.")
    return {"happening": happening, "where": where, "expect": expect,
            "confidence_note": f"Confidence: {conf}. {sig.get('agree', 0)} of {sig.get('sources', 0)} indicators agree."}


def ex(a):
    return {"title": a.get("title"), "url": a.get("url"), "publisher": a.get("publisher"),
            "date": (a.get("published_at") or "")[:10], "province": a.get("map_province")}


# ---------------------------------------------------------------- enforcement
def build_enforcement():
    rows = []

    def sector_of(t):
        t = (t or "").lower()
        for keys, name in [(("money serv",), "Money services business"), (("real estate",), "Real estate"),
                           (("casino", "lotter", "gaming"), "Casino & gaming"), (("credit union", "caisse"), "Credit union"),
                           (("precious", "jewel"), "Precious metals & stones"), (("securities", "investment dealer", "wealth", "exempt market"), "Securities"),
                           (("crypto", "virtual"), "Crypto / virtual currency"), (("accounting", "accountant"), "Accountant"),
                           (("bank",), "Bank")]:
            if any(k in t for k in keys):
                return name
        return None

    def add(agency, country, entity, date, amount, currency, title, url, kind, text="", province=None, status=None):
        blob = " ".join(filter(None, [title, text, entity]))
        pats = set(match_text(blob))
        for p in PATTERNS:
            if agency in p["agencies"]:
                if agency in ("FINTRAC",):
                    pats.add("laundering")
                elif agency in ("FCAC",):
                    pats.add("consumer")
                elif agency in ("CIRO", "BCSC", "AMF", "OSC", "SEC") and not pats:
                    pats.add("investment")
        rows.append({
            "agency": agency, "country": country, "entity": entity, "date": (date or "")[:10] or None,
            "amount": amount, "currency": currency, "title": title, "url": url, "kind": kind,
            "province": province, "status": status, "patterns": sorted(pats),
            "sector": sector_of(" ".join(filter(None, [title, (text or "")[:300]]))) if country == "CA" else None,
        })

    for r in (load("fintrac_penalties_official.json", {}) or {}).get("records", []):
        txt = r.get("source_text", "")
        seg = txt.split(" was imposed")[0]
        low = seg.lower()
        hits = [(low.rfind(name), code) for name, code in PROV_FROM_TEXT.items() if name in low]
        prov = max(hits)[1] if hits else None
        sector = re.search(r"a reporting entity in the ([a-z ]+?) sector", seg) or re.search(
            r", (?:an?|the) ([a-z][a-z -]{2,60}?)(?= in | headquartered| with | incorporated| based| located|,)", seg)
        add("FINTRAC", "CA", r.get("entity_name"), r.get("published"), r.get("penalty_cad"), "CAD",
            f"Administrative monetary penalty, {r.get('violation_count') or '?'} violation(s)" + (f" · {sector.group(1)}" if sector else ""),
            r.get("source_url"), "Penalty", txt, prov, r.get("status_summary"))
    for r in (load("canadian_enforcement_verified.json", {}) or {}).get("records", []):
        if r.get("agency") == "FINTRAC":
            continue
        add(r.get("agency"), "CA", r.get("name"), r.get("published") or r.get("action_date"), r.get("penalty_cad"), "CAD",
            r.get("topic") or r.get("title"), r.get("url"), "Penalty", r.get("topic", ""), None, r.get("status"))
    for r in (load("ciro_named_enforcement.json", {}) or {}).get("records", []):
        amt = sum(x for x in [r.get("fine_cad"), r.get("disgorgement_cad"), r.get("costs_cad")] if x)
        add("CIRO", "CA", r.get("institution"), r.get("publication_date"), amt or None, "CAD", r.get("topic"),
            r.get("notice_url") or r.get("case_url"), "Settlement", r.get("topic", ""), None, r.get("status"))
    for r in (load("bcsc_official_rss.json", {}) or {}).get("records", []):
        d = parse_dt(_rss_date(r.get("publication_text")))
        add("BCSC", "CA", r.get("title"), d.date().isoformat() if d else None, None, None,
            r.get("summary") or r.get("type"), r.get("url"),
            "Hearing notice" if "hearing" in (r.get("type") or "") else "Discipline", r.get("summary", ""), "BC")
    for r in (load("global_enforcement.json", {}) or {}).get("events", []):
        add(r.get("regulator"), r.get("country_code"), r.get("institution"), r.get("published_at"), r.get("penalty_amount"),
            r.get("penalty_currency"), r.get("title"), r.get("source_url"), r.get("category") or "Enforcement",
            r.get("summary", ""), None, r.get("status"))
    for r in (load("us_regulatory_signal_publications.json", {}) or {}).get("records", []):
        add(r.get("agency"), "US", None, r.get("publication_date"), None, None, r.get("title"), r.get("url"),
            "Publication", r.get("title", ""))
    occ = (load("us_occ_enforcement_actions.json", {}) or {}).get("records", [])
    for r in occ:
        if (r.get("start_date") or "") < "2023-01-01":
            continue
        sm = ", ".join(r.get("subject_matters") or [])
        add("OCC", "US", r.get("individual_party") or r.get("institution"), r.get("start_date"),
            r.get("amount_usd") or None, "USD", f"{r.get('action_description')}" + (f" · {sm}" if sm else ""),
            "https://apps.occ.gov/EASearch/", "Enforcement action", sm)
    rows.sort(key=lambda e: e["date"] or "", reverse=True)
    return rows


def _rss_date(s):
    if not s:
        return None
    try:
        return datetime.strptime(s[:25].strip(), "%a, %d %b %Y %H:%M:%S").replace(tzinfo=timezone.utc).isoformat()
    except Exception:
        return None


# ---------------------------------------------------------------- regions
def build_regions(pats, cafc, news, arts, enf):
    regions = {}
    for name, (code, pop) in PROV.items():
        top, rising = [], []
        for p in pats:
            pv = (p.get("provinces") or {}).get(code)
            if not pv:
                continue
            top.append((p["id"], p["name"], pv["per100k"] or 0, pv["loss_pace"], pv["change_pct"]))
            if (pv["change_pct"] or 0) >= 10:
                rising.append({"id": p["id"], "name": p["name"], "change_pct": pv["change_pct"]})
        top.sort(key=lambda x: -x[2])
        heads = [ex(a) for a in sorted((a for a in arts if a.get("map_province") == code and a.get("_pats")), key=lambda a: a["published_at"], reverse=True)[:6]]
        e = [x for x in enf if x.get("province") == code][:6]
        total_loss = sum(t[3] for t in top)
        regions[code] = {
            "name": PROV_NAME[code], "population": pop,
            "top_patterns": [{"id": t[0], "name": t[1], "per100k": t[2], "loss_pace": t[3], "change_pct": t[4]} for t in top[:5]],
            "rising": sorted(rising, key=lambda r: -r["change_pct"]),
            "loss_pace_linked": total_loss,
            "headlines": heads, "enforcement": e,
            "headline_count": sum(1 for a in arts if a.get("map_province") == code),
        }
    # regions that share the same rising patterns -> "repeat" clusters
    shared = []
    for p in pats:
        if p.get("rising_in") and len(p["rising_in"]) >= 3:
            shared.append({"id": p["id"], "name": p["name"], "provinces": p["rising_in"]})
    return {"provinces": regions, "shared_rising": shared}


def build_world(wrecent, names, enf):
    countries = defaultdict(lambda: {"patterns": Counter(), "headlines": 0, "enforcement": 0})
    for pid, cnt in wrecent.items():
        for cc, k in cnt.items():
            countries[cc]["patterns"][pid] += k
            countries[cc]["headlines"] += k
    for e in enf:
        if e["country"] and e["country"] != "CA":
            countries[e["country"]]["enforcement"] += 1
    pname = {p["id"]: p["name"] for p in PATTERNS}
    out = []
    for cc, v in countries.items():
        out.append({"code": cc, "name": names.get(cc, cc), "headlines_90d": v["headlines"], "enforcement": v["enforcement"],
                    "top_patterns": [{"id": k, "name": pname[k], "headlines": n} for k, n in v["patterns"].most_common(3)]})
    out.sort(key=lambda x: -(x["headlines_90d"] + 3 * x["enforcement"]))
    return {"countries": out[:60], "note": "English-language headlines matched by keyword over the last 90 days; the country is named in the headline and may not be where the crime happened."}


def build_brief(pats, regions, enf, ref):
    rising = [p for p in pats if p["signal"]["status"] == "Rising"][:3]
    recent_enf = [e for e in enf if e["country"] == "CA"][:5]
    big = sorted((e for e in enf if e["country"] == "CA" and e["amount"]), key=lambda e: -e["amount"])[:3]
    return {
        "rising": [p["id"] for p in rising],
        "watch": [p["id"] for p in pats if p["signal"]["status"] == "Mixed"][:3],
        "shared_rising": regions["shared_rising"][:4],
        "latest_canadian_actions": recent_enf,
        "largest_canadian_penalties": big,
    }


# ---------------------------------------------------------------- orgs
def build_orgs():
    d = load("institution_intelligence.json", {}) or {}
    out = []
    for i in d.get("institutions", []):
        c = i.get("counts") or {}
        score = sum(v for v in c.values() if isinstance(v, (int, float)))
        evid = []
        for e in (i.get("evidence") or [])[:5]:
            evid.append({"kind": e.get("kind"), "date": (e.get("date") or "")[:10], "title": e.get("title"),
                         "url": e.get("source_url") or e.get("url"), "source": e.get("source")})
        out.append({"id": i.get("id"), "name": i.get("name"), "aliases": (i.get("aliases") or [])[:6],
                    "country": i.get("country") or ("CA" if not i.get("jurisdiction") else i.get("jurisdiction")),
                    "counts": c, "themes": (i.get("themes") or [])[:5] if isinstance(i.get("themes"), list) else [],
                    "evidence": evid, "_s": score})
    out.sort(key=lambda o: -o["_s"])
    for o in out:
        o.pop("_s")
    write("orgs_index.json", {"generated_at": d.get("generated_at"), "methodology": d.get("methodology"), "orgs": out})


def write(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
