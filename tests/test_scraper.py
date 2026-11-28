import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scraper  # noqa: E402


LISTING = """<script type="application/ld+json">
{"@context":"https://schema.org","@type":"ItemList","itemListElement":[
 {"@type":"ListItem","position":1,"name":"Electrician abator",
  "url":"https://cariere.carmistin.ro/jobs/electrician-abator-fancesti-valcea/"},
 {"@type":"ListItem","position":2,"name":"Operator",
  "url":"https://cariere.carmistin.ro/jobs/operator-craiova/"}
]}</script>"""


def job_page(title="Electrician abator", locality="Fancesti", posted=None,
             region="Vâlcea", tag="La fața locului"):
    posted = posted or date.today().isoformat()
    return f"""<!doctype html><html><body>
<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "JobPosting",
  "title": "{title}",
  "url": "https://cariere.carmistin.ro/jobs/test/",
  "datePosted": "{posted}",
  "validThrough": "2027-01-01T00:00:00Z",
  "hiringOrganization": {{"@type": "Organization", "name": "Carmistin"}},
  "jobLocation": {{
    "@type": "Place",
    "address": {{"@type": "PostalAddress",
                "addressLocality": "{locality}", "addressRegion": "{region}"}}
  }},
  "identifier": {{"@type": "PropertyValue", "value": "job_0006"}}
}}
</script>
<span class="tag">{tag}</span>
</body></html>"""


class TestFindJobUrls(unittest.TestCase):
    def test_reads_itemlist(self):
        self.assertEqual(scraper.find_job_urls(LISTING), [
            "https://cariere.carmistin.ro/jobs/electrician-abator-fancesti-valcea/",
            "https://cariere.carmistin.ro/jobs/operator-craiova/",
        ])

    def test_no_itemlist(self):
        self.assertEqual(scraper.find_job_urls("<html></html>"), [])


class TestParseJobPage(unittest.TestCase):
    def test_fields(self):
        job = scraper.parse_job_page(job_page())
        self.assertEqual(job["title"], "Electrician abator")
        self.assertEqual(job["locality"], "Fancesti")
        self.assertEqual(job["region"], "Vâlcea")
        self.assertEqual(job["employer"], "Carmistin")
        self.assertEqual(job["identifier"], "job_0006")
        self.assertEqual(job["posted"], date.today().isoformat())

    def test_missing_or_weird_types(self):
        page = """<script type="application/ld+json">
        {"@type":"JobPosting","title":"X","url":"u",
         "hiringOrganization":"Carmistin","jobLocation":[],"datePosted":null}
        </script>"""
        job = scraper.parse_job_page(page)
        self.assertEqual(job["employer"], "Carmistin")
        self.assertEqual(job["locality"], "")
        self.assertEqual(job["posted"], "")


class TestFindWorkmode(unittest.TestCase):
    def test_on_site(self):
        self.assertEqual(scraper.find_workmode(job_page()), "on-site")

    def test_hybrid(self):
        self.assertEqual(scraper.find_workmode(job_page(tag="Hibrid")), "hybrid")

    def test_unknown(self):
        self.assertIsNone(scraper.find_workmode(job_page(tag="Altceva")))


class TestNormalizeLocality(unittest.TestCase):
    def test_adds_diacritics(self):
        for raw in ("Fancesti", "Fancesti, Valcea", "Fâncesti", "Fâncești"):
            with self.subTest(raw=raw):
                self.assertEqual(scraper.normalize_locality(raw), "Fâncești")

    def test_unknown_locality_kept(self):
        self.assertEqual(scraper.normalize_locality("Craiova"), "Craiova")


class TestIsTarget(unittest.TestCase):
    def test_fancesti_accepted(self):
        self.assertTrue(scraper.is_target({"locality": "Fancesti, Valcea"}))
        self.assertTrue(scraper.is_target({"locality": "Frâncești"}))

    def test_other_localities_skipped(self):
        self.assertFalse(scraper.is_target({"locality": "Craiova"}))
        self.assertFalse(scraper.is_target({"locality": "București"}))


class TestIsFresh(unittest.TestCase):
    def test_180_days(self):
        today = date(2026, 11, 28)
        self.assertTrue(scraper.is_fresh({"posted": "2026-06-01"}, today))
        self.assertFalse(scraper.is_fresh({"posted": "2026-05-31"}, today))

    def test_no_date(self):
        self.assertFalse(scraper.is_fresh({"posted": ""}))
        self.assertFalse(scraper.is_fresh({"posted": "nu e data"}))


class TestBuildJob(unittest.TestCase):
    def test_fields(self):
        job = scraper.build_job(scraper.parse_job_page(job_page()), "on-site")
        self.assertEqual(job["company"], "AVIROM POULTRY TWO S.R.L.")
        self.assertEqual(job["cif"], "44107883")
        self.assertEqual(job["location"], ["Fâncești"])
        self.assertEqual(job["workmode"], "on-site")
        self.assertEqual(job["status"], "scraped")
        self.assertRegex(job["date"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_no_personal_data(self):
        job = scraper.build_job(scraper.parse_job_page(job_page()))
        for key in ("email", "phone", "cv", "person"):
            self.assertNotIn(key, job)


class TestMain(unittest.TestCase):
    def fake_fetch(self, url):
        if url == scraper.JOBS_URL:
            return LISTING
        if "fancesti" in url:
            return job_page(posted=date.today().isoformat())
        return job_page(title="Operator", locality="Craiova")

    def run_main(self, argv):
        out = io.StringIO()
        with patch.object(scraper, "fetch_html", side_effect=self.fake_fetch), \
             patch.object(scraper, "upload", return_value='{"count":1}') as upload_mock, \
             patch.object(sys, "argv", ["scraper.py"] + argv), \
             redirect_stdout(out):
            scraper.main()
        return out.getvalue(), upload_mock

    def test_dry_run_does_not_upload(self):
        output, upload_mock = self.run_main([])
        self.assertIn("DRY RUN", output)
        upload_mock.assert_not_called()
        payload = json.loads(output.split("JSON pentru peviitor:\n", 1)[1].split("\nDRY RUN", 1)[0])
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["location"], ["Fâncești"])

    def test_upload_sends_only_fresh_target_jobs(self):
        output, upload_mock = self.run_main(["--upload"])
        self.assertIn("Uploading...", output)
        upload_mock.assert_called_once()
        self.assertEqual(len(upload_mock.call_args[0][0]), 1)


if __name__ == "__main__":
    unittest.main()
