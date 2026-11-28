#!/usr/bin/env python3
"""Scraper pentru AVIROM POULTRY TWO S.R.L. (CIF 44107883) - peviitor.ro.

Sursa: https://cariere.carmistin.ro/jobs/ (portalul de cariere al Grupului Carmistin).

Portalul este comun mai multor firme din grup si NU publica entitatea legala in
campul angajator (hiringOrganization = "Carmistin"). De aceea pastram doar
joburile a caror locatie este Frâncești/Fancesti, sediul ANAF al acestei firme,
nu toate cele 29 de posturi ale grupului.

Reguli respectate:
  - numai GET catre sursa;
  - nu folosim ANOFM / agregatoare;
  - nu colectam date personale (CV-urile si aplicarile nu sunt citite);
  - incarcam doar joburile cu datePosted de cel mult 180 de zile.

Rulare:
    python scraper.py            # dry run, nimic nu se trimite
    python scraper.py --upload   # trimite joburile proaspete catre peviitor
"""

import html
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

CIF = "44107883"
COMPANY = "AVIROM POULTRY TWO S.R.L."
JOBS_URL = "https://cariere.carmistin.ro/jobs/"
UPLOAD_URL = "https://api.peviitor.ro/v1/scraper/jobs/upload/"
USER_AGENT = "avirom-poultry-two-srl-python-scraper"
FRESH_DAYS = 180

# Sediul ANAF: Com. Frâncești, Vâlcea. Portalul scrie localitatea si fara diacritice.
TARGET_LOCALITIES = {"Fâncești", "Frâncești"}
LOCALITY_FIXES = {
    "Fancesti": "Fâncești",
    "Fancesti, Valcea": "Fâncești",
    "Fâncesti": "Fâncești",
    "Fancesti, Vâlcea": "Fâncești",
    "Francesti": "Frâncești",
    "Frâncesti": "Frâncești",
    "Francesesti": "Frâncești",
}
WORKMODE_BY_TAG = {
    "La fața locului": "on-site",
    "La fata locului": "on-site",
    "Hibrid": "hybrid",
    "Remote": "remote",
}

JSONLD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
TAG_RE = re.compile(r'<span[^>]+class="[^"]*tag[^"]*"[^>]*>(.*?)</span>', re.S)


def fetch_html(url):
    """Download a page with a plain GET and return its text."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", "replace")


def clean_text(text):
    """Decode HTML entities and collapse whitespace."""
    return " ".join(html.unescape(text).split())


def extract_jsonld(page_html):
    """Return all parseable JSON-LD blocks from a page."""
    blocks = []
    for raw in JSONLD_RE.findall(page_html):
        try:
            blocks.append(json.loads(raw.strip()))
        except (ValueError, TypeError):
            continue
    return blocks


def find_job_urls(page_html):
    """Read the server-rendered ItemList and return the job URLs, in order."""
    urls = []
    for block in extract_jsonld(page_html):
        if not isinstance(block, dict) or block.get("@type") != "ItemList":
            continue
        for item in block.get("itemListElement", []):
            url = item.get("url") if isinstance(item, dict) else None
            if url and isinstance(url, str) and url not in urls:
                urls.append(url)
    return urls


def parse_job_page(page_html):
    """Extract the interesting fields from a JobPosting JSON-LD block."""
    for block in extract_jsonld(page_html):
        if not isinstance(block, dict) or block.get("@type") != "JobPosting":
            continue

        location = block.get("jobLocation") or {}
        if isinstance(location, list):
            location = location[0] if location else {}
        address = location.get("address") or {}
        if not isinstance(address, dict):
            address = {}

        identifier = block.get("identifier") or {}
        if isinstance(identifier, dict):
            identifier = identifier.get("value", "")
        if not isinstance(identifier, str):
            identifier = ""

        employer = block.get("hiringOrganization") or ""
        if isinstance(employer, dict):
            employer = employer.get("name", "")
        if not isinstance(employer, str):
            employer = ""

        return {
            "url": block.get("url", ""),
            "title": clean_text(block.get("title", "")),
            "locality": clean_text(address.get("addressLocality", "")),
            "region": clean_text(address.get("addressRegion", "")),
            "posted": (block.get("datePosted") or "")[:10],
            "valid_through": (block.get("validThrough") or "")[:10],
            "identifier": identifier,
            "employer": clean_text(employer),
        }
    return {}


def find_workmode(page_html):
    """Map the visible 'La fața locului / Hibrid / Remote' tag to peviitor workmode."""
    for raw in TAG_RE.findall(page_html):
        tag = clean_text(raw)
        if tag in WORKMODE_BY_TAG:
            return WORKMODE_BY_TAG[tag]
    return None


def normalize_locality(raw):
    """'Fancesti' -> 'Fâncești' (the spelling used in the ANAF record)."""
    locality = clean_text(raw).split(",")[0].strip()
    return LOCALITY_FIXES.get(locality, locality)


def is_target(job):
    """Keep only jobs located at the headquarters of this legal entity."""
    return normalize_locality(job.get("locality", "")) in TARGET_LOCALITIES


def is_fresh(job, today=None):
    """Only jobs posted in the last 180 days may be uploaded (project rule)."""
    posted = job.get("posted", "")
    if not posted:
        return False
    try:
        posted_date = date.fromisoformat(posted)
    except ValueError:
        return False
    today = today or date.today()
    return today - posted_date <= timedelta(days=FRESH_DAYS)


def build_job(job, workmode=None):
    """Convert one portal job into the peviitor JSON format."""
    result = {
        "url": job["url"],
        "title": job["title"],
        "company": COMPANY,
        "cif": CIF,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "scraped",
    }
    locality = normalize_locality(job.get("locality", ""))
    if locality:
        result["location"] = [locality]
    if workmode:
        result["workmode"] = workmode
    return result


def upload(jobs):
    """Send the jobs to peviitor and return the API's answer."""
    body = json.dumps(jobs, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        UPLOAD_URL,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def main():
    listing = fetch_html(JOBS_URL)
    job_urls = find_job_urls(listing)

    target = []
    other_locations = 0
    broken = 0
    for url in job_urls:
        try:
            page = fetch_html(url)
        except Exception as exc:  # pragma: no cover - retea
            print("EROARE la citire:", url, exc)
            broken += 1
            continue

        job = parse_job_page(page)
        if not job.get("url"):
            broken += 1
            continue
        if not is_target(job):
            other_locations += 1
            continue

        job["workmode"] = find_workmode(page)
        target.append(job)

    today = date.today()
    fresh = [job for job in target if is_fresh(job, today)]
    stale = [job for job in target if not is_fresh(job, today)]
    peviitor_jobs = [build_job(job, job.get("workmode")) for job in fresh]

    print(f"Sursa: {JOBS_URL}")
    print(f"Joburi in portal: {len(job_urls)}")
    print(f"Joburi la Fâncești (CIF {CIF}): {len(target)}")
    print(f"Alte locatii (nu le atribuim acestei firme): {other_locations}")
    print(f"Pagini cu structura necunoscuta: {broken}")
    print(f"Proaspete (<= {FRESH_DAYS} zile): {len(fresh)} | Mai vechi: {len(stale)}")

    if stale:
        print("\nJoburi active, dar mai vechi de 180 de zile (nu se incarca):")
        for job in stale:
            print(f"  - {job['title']} | {job['locality']} | publicat {job['posted']}")

    print("\nJSON pentru peviitor:")
    print(json.dumps(peviitor_jobs, indent=2, ensure_ascii=False))

    if "--upload" in sys.argv:
        if peviitor_jobs:
            print("Uploading...")
            print(upload(peviitor_jobs))
        else:
            print("No valid jobs - nothing to upload.")
    else:
        print("DRY RUN - nothing was sent. Run with --upload to send the jobs.")


if __name__ == "__main__":
    main()
