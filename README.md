# AVIROM POULTRY TWO S.R.L. - Python scraper

Scraper pentru joburile **AVIROM POULTRY TWO S.R.L.** (CIF 44107883), brand CARMISTIN, publicate pe
[portalul de cariere al Grupului Carmistin](https://cariere.carmistin.ro/jobs/). Joburile sunt trimise către
[peviitor.ro](https://peviitor.ro).

## How it works

1. Descarcă pagina de joburi (`GET`) și citește lista de URL-uri din JSON-LD `ItemList`.
2. Deschide fiecare pagină de job și citește `JobPosting` (titlu, dată, locație, angajator).
3. Păstrează **doar joburile din Fâncești / Frâncești**, sediul ANAF al acestei firme.
4. Nu atribuie acestei firme celelalte joburi ale grupului (portalul nu publică entitatea legală:
   `hiringOrganization = "Carmistin"` ).
5. Păstrează doar joburile cu `datePosted` de cel mult 180 de zile.
6. Citește modul de lucru din eticheta vizibilă (`La fața locului` / `Hibrid` / `Remote`).
7. Nu colectează date personale: nu citește CV-uri, aplicări sau date de contact.
8. Afișează joburile în format peviitor; le trimite doar cu `--upload`.

> La data verificării, cele 5 joburi din Fâncești erau active în portal, dar publicate în februarie 2026,
> deci sunt mai vechi de 180 de zile și nu sunt încărcate.

## Run

```
python scraper.py            # dry run - nimic nu se trimite
python scraper.py --upload   # trimite joburile proaspete către peviitor
```

## Tests

```
python -m unittest discover tests -v
```

No external dependencies - Python 3 standard library only.
