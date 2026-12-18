# Source catalogue, one file per country

Each file lists the outlets of one country (ISO code, e.g. `fr.yaml`, `be.yaml`).
To add a country, create its file; to add an outlet, append an entry to its country's file.

```
Counterpoint source catalogue.

camp:   mainstream | independent  (the reader can change it in the settings)
scope:  local | regional | national | international
region / dept: INSEE codes (84 = Auvergne-Rhône-Alpes, 38 = Isère) for local and regional outlets
ownership_name: name of the outlet in the Monde diplomatique / Acrimed dataset (owners are looked up there)
funding.model: reader_funded | donation_funded | mixed | ad_funded | public_service | unknown
funding.shares (optional): revenue breakdown in %, only with funding.evidence (URL of the published accounts)
feeds: all URLs were tested from a home connection on 2026-12-18. Outlets that block feed readers go through a Google News "site:" search (headlines only, link via Google).

Leanings are deliberately not stored: the app compares camps (mainstream vs independent), not opinions.
```
