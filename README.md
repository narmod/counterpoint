# Counterpoint

**Every side of the story.** Counterpoint is a self-hosted news reader that puts mainstream and independent
media side by side, so you can see who covers a story, with which words, and who stays silent.

- **The essentials**: a front page of the stories covered by the most outlets, laid out like a newspaper.
- **Compare**: each story opens on two columns, mainstream media on one side, independent media on the other,
  plus a third column *“Seen from the country concerned”* with that country's own press.
- **In short, without AI**: the most representative sentences from all the articles (TextRank), the names and
  figures every source agrees on, and the words each side uses more than the other.
- **Financial independence score**: who pays for each newsroom. The more an outlet lives on its readers,
  the higher; the more it depends on a billionaire, a group, the State or advertising, the lower.
  Every point comes with its reason and its source. It measures money, not truth.
- **Around me, department, region, country, world**: local articles are placed on the map using the
  official list of French communes, and filtered by a radius around your home.
- **Themes**: politics, geopolitics, economy, health, technology, science, environment, society…
- **Sources in one click**: switch outlets on or off, move them between camps, or paste any website address
  and Counterpoint finds its RSS feed.
- **Multilingual**: English and French to start; adding a language means translating one JSON file.

Counterpoint only shows headlines and short excerpts, and always links to the original article.

## Run it

```bash
docker run -d --name counterpoint -p 8780:8780 -v counterpoint-data:/data ghcr.io/narmod/counterpoint:latest
```

Then open http://localhost:8780, go to **Settings**, enter your town, and pick your sources.

With Docker Compose (QNAP Container Station, Synology, Unraid…), see [`docker-compose.yml`](docker-compose.yml).
Keep `/data` on a folder you back up: it holds the database and the cached reference data.

### Admin page

**Admin** (`#/admin`) edits everything without touching files: each source (name, side, scope, region,
paywall, RSS feeds with a test button, owners, funding and press aid with evidence links), the advanced
settings (refresh, retention, how articles are grouped into topics), the independence score scale, and a
backup / restore of the whole configuration. Changes are stored in `/data`; the shipped catalogue is never
modified, and "Back to the original entry" undoes an edit.

Set `COUNTERPOINT_ADMIN_PASSWORD` to protect it. Without it, anyone who can reach the app can open the
admin page, which is fine on a home network but not on the internet.

### Countries

The catalogue has one file per country in `counterpoint/data/sources/` (`fr.yaml`, `be.yaml`, `us.yaml`…).
Each reader chooses **their country** in the settings: it sets the "national" tab, which press counts as
foreign in investigations, and which outlets are on by default (those of that country, in its language,
or international). The Sources and Admin pages can be filtered by country.

### Investigation mode

**Investigate** (`#/investigate`) searches one subject as widely as possible, for a period you choose:
the articles already collected, Google News (home edition and foreign editions, with the keywords
translated into each language), [GDELT](https://www.gdeltproject.org/) (world press in 65 languages,
last 3 months) and Wikipedia for background. Results are deduplicated, foreign headlines translated,
grouped into events, and shown as a timeline, mainstream / independent / foreign columns, outlets,
countries and the names most often quoted. Each investigation is kept as a case file (export to
Markdown or CSV). No AI.

### Translation

Foreign headlines and articles are translated into the interface language. The engine is chosen in
**Admin > Translation**: LibreTranslate (default, open source, the `libretranslate` service of
`docker-compose.yml`), DeepL or Microsoft Translator (your own API key), Google Translate (no key,
unofficial) or none. Translations are cached in the database.

### Without Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .[dev]
COUNTERPOINT_DATA=./data counterpoint      # http://localhost:8780
pytest -q
```

## How it works

| Part | File | Notes |
| --- | --- | --- |
| Feed fetching | `counterpoint/fetcher.py` | RSS/Atom, ETag caching, feed auto-discovery |
| Topics | `counterpoint/cluster.py` | TF-IDF + cosine similarity, 48 h window |
| Digest | `counterpoint/summarize.py` | TextRank summary, shared facts, log-odds words per camp |
| Seen from abroad | `counterpoint/abroad.py` | country detection, Google News edition of that country |
| Places | `counterpoint/geo.py` | communes from geo.api.gouv.fr (Etalab open licence) |
| Owners | `counterpoint/ownership.py` | Le Monde diplomatique & Acrimed dataset, downloaded at runtime |
| Score | `counterpoint/scoring.py` | transparent formula, every reason returned |
| Catalogue | `counterpoint/data/sources/<country>.yaml` | outlets, feeds, camp, funding model |
| Interface | `counterpoint/static/` | plain HTML/CSS/JS, no build step, installable as an app |
| Translations | `counterpoint/i18n/*.json` | one file per language |

### The financial independence score

1. Revenue: when an outlet publishes its accounts, each euro is weighted by who paid it
   (readers 1.0, small donations 0.95, foundations 0.6, advertising 0.35, State 0.25, owner's subsidies 0.1).
   Otherwise a base is taken from its business model (reader-funded 85, mixed 55, advertising 40, public service 35).
2. Ownership: the ultimate owners are found by walking the shareholder chain in the
   [“Médias français, qui possède quoi ?”](https://github.com/mdiplo/Medias_francais) dataset. The largest
   shareholder holding 25 % or more is considered in control. Billionaire −30, company −15, State −10,
   cooperative −8, individual −5, non-profit 0, scaled by the share held.
3. Public press subsidies: −1 point per million euros, up to −10.

Scores marked ≈ are estimates waiting for published figures. Found a mistake? Open an issue with a link to the source.

## Roadmap

- Home Assistant add-on (same image) with sensors and a dashboard card
- Optional AI summary of what differs between the two sides (Claude or a local model)
- More languages and country catalogues

## Licence

AGPL-3.0. Ownership data © Le Monde diplomatique & Acrimed; commune data © Etalab (Licence Ouverte).

## AI analysis (optional)

Off by default: Counterpoint's own digest needs no AI. In **Admin › AI**, choose an engine and paste a key:
Mistral AI, Anthropic's Claude, OpenAI (ChatGPT), Google Gemini, any OpenAI-compatible service (DeepSeek, Groq,
OpenRouter, LM Studio…) or a local Ollama server (nothing leaves home). The AI then writes, on demand,
the analysis of a story (consensus, divergences between mainstream and independent outlets, angles, open
questions), the synthesis of an investigation, and today's brief. Answers are cached in the database.

## Alerts

**Alerts** (`#/watch`) are saved keyword searches checked after every refresh, with a count of new articles.
Alerts marked 🔔 push a notification after each refresh: set an [ntfy](https://ntfy.sh) topic or a JSON webhook
(Home Assistant `/api/webhook/<id>`, n8n…) in **Admin › Notifications**.

## Followed stories

On a story page, **Follow this story** keeps it over days and weeks, even after it leaves the front page. After
every refresh it takes in the topics that continue it (shared articles) and new articles that use its key words.
Its page (`#/story/<id>`) shows the timeline day by day with the names that appear, which outlets still cover it
and which stopped, an optional AI account of how it evolved, and notifications like alerts. Its articles are
kept past the retention period while it is followed.
