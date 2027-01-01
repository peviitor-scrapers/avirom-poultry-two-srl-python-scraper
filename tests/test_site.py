"""Avirom Poultry Two on the Carmistin portal (ported from the previous scraper's tests;
the 180-day rule is gone)."""

import pytest

from scraper import site
from scraper.sources import SourceError

JOBS = "https://cariere.carmistin.ro/jobs/"
FANCESTI = JOBS + "electrician-abator-fancesti-valcea/"
CRAIOVA = JOBS + "operator-craiova/"

LISTING = f"""<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"ItemList","itemListElement":[
 {{"@type":"ListItem","position":1,"name":"Electrician abator","url":"{FANCESTI}"}},
 {{"@type":"ListItem","position":2,"name":"Operator","url":"{CRAIOVA}"}},
 {{"@type":"ListItem","position":3,"name":"Operator","url":"{CRAIOVA}"}}
]}}</script>"""


def job_page(title="Electrician abator", locality="Fancesti", tag="La fața locului", badge=""):
    return f"""<!doctype html><html><body>
<script type="application/ld+json">
{{"@context": "https://schema.org", "@type": "JobPosting", "title": "{title}",
  "url": "https://cariere.carmistin.ro/jobs/test/", "datePosted": "2025-02-10",
  "hiringOrganization": {{"@type": "Organization", "name": "Carmistin"}},
  "jobLocation": {{"@type": "Place", "address": {{"@type": "PostalAddress",
      "addressLocality": "{locality}", "addressRegion": "Vâlcea"}}}}}}
</script>
<span class="tag">{tag}</span>{badge}
</body></html>"""


class Resp:
    def __init__(self, text="", status=200):
        self.text, self.status_code = text, status


def test_reads_the_itemlist_without_duplicates():
    assert site.find_job_urls(LISTING) == [FANCESTI, CRAIOVA]


def test_no_itemlist_is_none_not_an_empty_list():
    assert site.find_job_urls("<html></html>") is None


@pytest.mark.parametrize("spelling", ["Fancesti", "Fâncești", "Frâncești", "Francesti, Valcea"])
def test_every_spelling_of_the_seat_counts(spelling):
    job = site.parse_job(FANCESTI, job_page(locality=spelling))
    assert job == {"url": FANCESTI, "title": "Electrician abator",
                   "location": ["Frâncești"], "workmode": "on-site"}


def test_a_job_elsewhere_is_not_avirom():
    assert site.parse_job(CRAIOVA, job_page(locality="Craiova")) is None


def test_a_closed_job_is_skipped():
    assert site.parse_job(FANCESTI, job_page(badge='<span class="badge">Închis</span>')) is None


def test_workmode_from_the_tag():
    assert site.parse_job(FANCESTI, job_page(tag="Hibrid"))["workmode"] == "hybrid"
    assert site.parse_job(FANCESTI, job_page(tag="Altceva"))["workmode"] == "on-site"


def test_old_jobs_are_kept_now_there_is_no_180_day_rule():
    assert site.parse_job(FANCESTI, job_page()) is not None  # datePosted 2025-02-10


def test_job_page_without_jobposting_is_an_error():
    with pytest.raises(SourceError):
        site.parse_job(FANCESTI, "<html>redesign</html>")


def routes(mapping):
    return lambda url, label="": mapping.get(url, Resp(LISTING))


def test_fetch_jobs_keeps_only_frâncești(monkeypatch):
    monkeypatch.setattr(site.fetch, "get", routes({
        FANCESTI: Resp(job_page()), CRAIOVA: Resp(job_page(title="Operator", locality="Craiova"))}))
    assert [j["url"] for j in site.fetch_jobs({"url": JOBS})] == [FANCESTI]


def test_open_jobs_but_none_in_frâncești_is_a_clear_zero(monkeypatch):
    monkeypatch.setattr(site.fetch, "get", routes({
        FANCESTI: Resp(job_page(locality="București")), CRAIOVA: Resp(job_page(locality="Craiova"))}))
    assert site.fetch_jobs({"url": JOBS}) == []


def test_listing_without_itemlist_is_an_error(monkeypatch):
    monkeypatch.setattr(site.fetch, "get", lambda url, label="": Resp("<html>redesign</html>"))
    with pytest.raises(SourceError):
        site.fetch_jobs({"url": JOBS})


def test_a_job_page_error_stops_the_source(monkeypatch):
    monkeypatch.setattr(site.fetch, "get", routes({FANCESTI: Resp("", 503), CRAIOVA: Resp(job_page())}))
    with pytest.raises(SourceError):
        site.fetch_jobs({"url": JOBS})
