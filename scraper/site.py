"""AVIROM POULTRY TWO S.R.L. (CIF 44107883), Frâncești (Vâlcea): the Carmistin group portal.

https://cariere.carmistin.ro/jobs/ lists the group's OPEN jobs in a JSON-LD ItemList; each job
page has a JobPosting block. The portal is shared by the group and never names the legal
employer ("Carmistin"), so a job counts as Avirom Poultry Two only when it is located at this
company's seat, Frâncești (the portal also writes "Fancesti" / "Fâncești").
The sitemap is NOT used: it keeps closed jobs (badge "Închis").
robots.txt (checked 2027-01-01): /jobs/ allowed; /apply/, /api/, /admin/, /cms/ are never read.

Contract: see scraper/sources.py.
  * no ItemList on /jobs/, or a job page without JobPosting -> SourceError (nothing deleted)
  * open jobs, none of them in Frâncești                     -> [] (no opening here now)
"""

from __future__ import annotations

import html
import json
import re
import unicodedata

from . import fetch
from .sources import SourceError

JSONLD_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
TAG_RE = re.compile(r'<span[^>]+class="[^"]*tag[^"]*"[^>]*>(.*?)</span>', re.S)
CLOSED_RE = re.compile(r">\s*Închis\s*<")
SEAT_NAMES = {"francesti", "fancesti"}
SEAT = "Frâncești"
WORKMODE_BY_TAG = {
    "la fata locului": "on-site",
    "hibrid": "hybrid",
    "remote": "remote",
}


def clean_text(text: str) -> str:
    return " ".join(html.unescape(text or "").split())


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", clean_text(text))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def jsonld_blocks(page: str) -> list:
    blocks = []
    for raw in JSONLD_RE.findall(page):
        try:
            data = json.loads(raw.strip())
        except (ValueError, TypeError):
            continue
        blocks.extend(data if isinstance(data, list) else [data])
    return blocks


def find_job_urls(listing: str) -> list[str] | None:
    """Job URLs of the ItemList, in order; None when the page has no ItemList at all."""
    lists = [b for b in jsonld_blocks(listing) if isinstance(b, dict) and b.get("@type") == "ItemList"]
    if not lists:
        return None
    urls: list[str] = []
    for block in lists:
        for item in block.get("itemListElement") or []:
            url = item.get("url") if isinstance(item, dict) else None
            if isinstance(url, str) and url and url not in urls:
                urls.append(url)
    return urls


def job_posting(page: str) -> dict | None:
    for block in jsonld_blocks(page):
        if isinstance(block, dict) and block.get("@type") == "JobPosting":
            return block
    return None


def locality(posting: dict) -> str:
    loc = posting.get("jobLocation") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    address = loc.get("address") if isinstance(loc, dict) else {}
    if not isinstance(address, dict):
        return ""
    return clean_text(address.get("addressLocality", "")).split(",")[0].strip()


def workmode(page: str) -> str:
    for raw in TAG_RE.findall(page):
        mode = WORKMODE_BY_TAG.get(plain(re.sub(r"<[^>]+>", " ", raw)))
        if mode:
            return mode
    return "on-site"


def parse_job(url: str, page: str) -> dict | None:
    """The Avirom job of one job page; None when it is elsewhere or closed."""
    posting = job_posting(page)
    if posting is None:
        raise SourceError(f"site: no JobPosting on {url} -- the job page changed")
    title = clean_text(posting.get("title", ""))
    if not title or plain(locality(posting)) not in SEAT_NAMES or CLOSED_RE.search(page):
        return None
    return {"url": url, "title": title, "location": [SEAT], "workmode": workmode(page)}


def fetch_jobs(spec: dict) -> list[dict]:
    resp = fetch.get(spec["url"], label="site")
    if resp.status_code != 200:
        raise SourceError(f"site: HTTP {resp.status_code} for {spec['url']}")
    urls = find_job_urls(resp.text)
    if urls is None:
        raise SourceError("site: no JSON-LD ItemList on the Carmistin job list -- the page changed")
    jobs = []
    for url in urls:
        page = fetch.get(url, label="site")
        if page.status_code == 404:
            continue
        if page.status_code != 200:
            raise SourceError(f"site: HTTP {page.status_code} for {url}")
        job = parse_job(url, page.text)
        if job:
            jobs.append(job)
    return jobs
