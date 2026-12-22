# Counterpoint

**Every side of the story.** Counterpoint is a self-hosted news reader that puts mainstream and independent
media side by side, so you can see who covers a story, with which words, and who stays silent.

*[Version française](README.fr.md)* · Current version: **0.20.2** · Licence AGPL-3.0

## What it does

- **In brief**: the news of the day (or of the last days) summarised without AI, top stories then theme by theme,
  printable.
- **Archives**: every headline kept for months (12 by default) after the articles are deleted, with a full-text
  search, a week-by-week curve and who covered it first.
- **Explore**: trends (stories rising and fading), people in the news with how each camp talks about them,
  loaded words of each camp, a calendar of upcoming dates quoted in the news, your own news diet, and any story
  shared as an image. Blind spots, Behind the news and Archives are grouped there too.
- **The essentials**: a front page of the stories covered by the most outlets, laid out like a newspaper.
- **Compare**: each story opens on two columns, mainstream media on one side, independent media on the other,
  plus a third column *“Seen from the country concerned”* with that country's own press.
- **In short, without AI**: the most representative sentences from all the articles (TextRank), the names and
  figures every source agrees on, and the words each side uses more than the other.
- **Financial independence score**: who pays for each newsroom (details below). It measures money, not truth.
  Sort and filter articles by score, and give your own trust stars to each outlet.
- **Blind spots**: the stories covered by one camp only, what mainstream media say while no independent outlet
  picks it up, and the reverse.
- **Behind the news**: wire copies (the same text, word for word, in several outlets), headlines changed after
  publication with every version, and each outlet's statistics (themes, stories it ignores, own words, speed).
- **Around me, department, region, country, world**: local articles are placed on the map using the
  official list of French communes, and filtered by a radius around your home.
- **Themes**: politics, geopolitics, economy, health, technology, science, environment, society, sport, culture…
- **155 outlets, one file per country**, easy to switch on or off; paste any website address and Counterpoint
  finds its RSS feed.
- **Reader mode**: the full text inside the app when the article is freely published, otherwise its opening
  and a link. Foreign articles are translated.
- **Investigate**: one subject searched as widely as possible (collected articles, Google News in several
  countries, GDELT world press, Wikipedia, other search engines through SearXNG, each outlet's own search, and open networks kept apart as
  unverified), kept as a case file.
- **Taken-down articles**: articles deleted or unpublished after publication, with their Internet Archive copy.
- **Alerts and followed stories**: keyword alerts and stories followed over weeks, with phone notifications.
- **Sports**: scores, fixtures and standings for football, rugby, basketball, F1, tennis… and your teams.
- **Optional AI**: analysis of a story, synthesis of an investigation and a daily brief, with the engine of
  your choice (Mistral, Claude, ChatGPT, Gemini, any compatible service, or a local Ollama). Off by default.
- **Installable app**: on a phone or a computer, with offline reading. On a phone, five tabs at the bottom (Front,
  In brief, Explore, Investigate, More) and the filters in one button; on a computer, the newspaper masthead with a
  short menu, *More ▾* and two filter menus.
- **Multilingual**: English and French; adding a language means translating one JSON file.

Counterpoint only shows headlines and short excerpts in its lists, and always links to the original article.

## Install

Counterpoint is one Docker image, `ghcr.io/narmod/counterpoint:latest` (amd64 and arm64), listening on port
**8780** and keeping everything in **`/data`**. Put `/data` on a folder you back up.

### Quick try (any computer with Docker)

```bash
docker run -d --name counterpoint -p 8780:8780 -v counterpoint-data:/data ghcr.io/narmod/counterpoint:latest
```

Open http://localhost:8780 and go to **Settings** (your country, your town, the radius around you).
The first refresh of all feeds takes a minute or two.

### On a NAS (QNAP, Synology, Unraid…) with Docker Compose

1. Create a folder for the data, e.g. `/share/Container/counterpoint` on a QNAP.
2. **QNAP Container Station**: *Applications › Create*, name it `counterpoint`, paste
   [`docker-compose.yml`](docker-compose.yml), *Validate*, *Create*.
   **Synology Container Manager**: *Project › Create*, same file (change the data path to e.g. `/volume1/docker/counterpoint`).
   **Elsewhere**: `docker compose up -d` next to the file.
3. Open `http://<your-nas>:8780`.

The compose file also starts **LibreTranslate** (open source translation that runs at home). Its first start
downloads the language models (2-3 GB, 10-30 minutes). Don't need translation? Delete the `libretranslate`
block and pick another engine, or none, in *Admin › Translation*.

To protect the admin page, set `COUNTERPOINT_ADMIN_PASSWORD` in the compose file. Without it, anyone who can
reach the app can change its settings: fine on a home network, not on the internet.

### Updates

- **By hand**: pull the new image and recreate the container (`docker compose pull && docker compose up -d`,
  or *Recreate* in Container Station). Data stays in `/data`.
- **Automatically**: [`deploy/auto-update.yml`](deploy/auto-update.yml) is a tiny second application
  (`docker:cli`) that checks every hour for a new image and recreates the `counterpoint` container only.
  It needs the Docker socket; keep its copy of the compose file identical to yours. Stop or remove it to go
  back to manual updates.

### On your phone (installable app)

Open Counterpoint in the phone's browser, then:

- **iPhone / iPad**: Safari › *Share* › *Add to Home Screen*.
- **Android**: Chrome › menu ⋮ › *Install app* (or *Add to Home screen*).
- **Computer**: the install icon in the address bar (Chrome, Edge).

It then opens full screen like an app, with shortcuts to Latest, Alerts, Saved and Sports.

**Offline reading** (pages already opened, saved articles, and *Settings › Prepare for offline reading*)
needs the app to be served over **HTTPS**: browsers only allow it on secure addresses. Over plain
`http://` on your home network the home-screen icon works, but the phone needs the network.
Ways to get HTTPS: a reverse proxy with a certificate (Caddy, Nginx Proxy Manager, Traefik), or
`tailscale serve` (also gives access away from home).

### In Home Assistant (remote access, one profile per person)

The **Counterpoint** app in [narmod/hassio-addons](https://github.com/narmod/hassio-addons/tree/main/counterpoint) is a
small gateway: Counterpoint keeps running on the NAS, and Home Assistant shows it in the sidebar for **all its users**.

- It is reachable **remotely** over **HTTPS** the same way as Home Assistant (Nabu Casa or other), including in the
  Home Assistant phone app. No other password: Home Assistant's sign-in is used.
- Home Assistant tells Counterpoint who is signed in: each person has **their own profile** (favourites, reading diet,
  trust stars, alerts, followed stories). Sources, settings and investigations stay shared.
- Opened directly on the home network (`http://…:8780`), Counterpoint uses the “Home network” profile, which keeps
  everything recorded before. *Admin › Profiles* can copy it to a Home Assistant user.
- These headers are not a password: on the home network someone could pose as another profile. Administration keeps
  its own password (*Admin › Backup*).
- Inside Home Assistant there is no offline reading and no separate icon: use the Home Assistant app.

### Without Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .[dev]
COUNTERPOINT_DATA=./data counterpoint      # http://localhost:8780
pytest -q
```

### Environment variables

| Variable | Default | Use |
| --- | --- | --- |
| `COUNTERPOINT_DATA` | `/data` in the image | database, settings, cached reference data |
| `COUNTERPOINT_ADMIN_PASSWORD` | empty | password for the admin page |
| `PORT` / `HOST` | `8780` / `0.0.0.0` | where the web server listens |
| `TZ` | UTC | time zone for dates and the daily brief |
| `LOG_LEVEL` | `INFO` | logging |

API keys (translation, AI) are never set in variables: paste them in the admin page. They stay in the
database, are never shown again, and are left out of configuration exports.

## Using it

### Admin page

**Admin** (`#/admin`) edits everything without touching files: each source (name, side, scope, region,
paywall, RSS feeds with a test button, owners, funding and press aid with evidence links), the advanced
settings (refresh every 20 min, 7-day retention, how articles are grouped into topics), the independence
score scale, translation, AI, notifications, and a backup / restore of the whole configuration. Changes are
stored in `/data`; the shipped catalogue is never modified, and "Back to the original entry" undoes an edit.

### Countries

The catalogue has one file per country in `counterpoint/data/sources/` (`fr.yaml`, `be.yaml`, `us.yaml`…).
Each reader chooses **their country** in the settings: it sets the "national" tab, which press counts as
foreign in investigations, and which outlets are on by default (those of that country, in its language,
or international). The Sources and Admin pages can be filtered by country.

### Investigation mode

**Investigate** (`#/investigate`) searches one subject as widely as possible, for a period you choose:
the articles already collected, Google News (home edition and foreign editions, with the keywords
translated into each language), [GDELT](https://www.gdeltproject.org/) (world press in 65 languages,
last 3 months), Wikipedia for background, other search engines through a
[SearXNG](https://docs.searxng.org/) service run next to Counterpoint (Bing, DuckDuckGo, Qwant, Mojeek, Brave…,
open source and without logs; the `searxng` service of the compose file, whose settings Counterpoint writes in
`searxng/settings.yml` of its data folder), and the search page of every enabled outlet that answers as a feed
(WordPress sites, most independent outlets), independents first. Open networks are searched too through their
public interfaces, without an account, and kept in a separate *Networks (unverified)* column: Mastodon (hashtags
on mastodon.social, piaille.fr, mamot.fr), Bluesky, Lemmy, Reddit, Hacker News and PeerTube (SepiaSearch). To keep
the load light, one investigation runs at a time (the others wait their turn), requests share 8 connections, and an
investigation keeps at most 800 results (150 network posts), known outlets first. Above 250 results, it proposes
narrower searches: a word to add (the names most often quoted) or the busiest weeks. Results are deduplicated, foreign headlines translated,
grouped into events, and shown as a timeline, mainstream / independent / foreign columns, outlets,
countries and the names most often quoted. Each investigation is kept as a case file (export to
Markdown or CSV).

### Translation

Foreign headlines and articles are translated into the interface language. The engine is chosen in
**Admin › Translation**: LibreTranslate (default, open source, the `libretranslate` service of
`docker-compose.yml`), DeepL or Microsoft Translator (your own API key), Google Translate (no key,
unofficial) or none. Translations are cached in the database.

### Alerts

**Alerts** (`#/watch`) are saved keyword searches checked after every refresh, with a count of new articles.
Alerts marked 🔔 push a notification after each refresh: set an [ntfy](https://ntfy.sh) topic or a JSON webhook
(Home Assistant `/api/webhook/<id>`, n8n…) in **Admin › Notifications**.

### Followed stories

On a story page, **Follow this story** keeps it over days and weeks, even after it leaves the front page. After
every refresh it takes in the topics that continue it (shared articles) and new articles that use its key words.
Its page (`#/story/<id>`) shows the timeline day by day with the names that appear, which outlets still cover it
and which stopped, an optional AI account of how it evolved, and notifications like alerts. Its articles are
kept past the retention period while it is followed.

### Explore

The **Explore** tab (`#/explore`) groups the analysis pages, all computed without AI:

- **Outlets** (`#/media`, also in the More menu): the benchmark of every outlet in the catalogue, in one sortable,
  filterable table (search, kind, country, followed or all): country, kind, reach, ultimate owner and what it is,
  funding, paywall, independence score, your stars, then what was measured over the period (articles, share of own
  texts, texts copied by others, agency credits, median delay, share of stories covered, changed headlines, removed
  articles). CSV export. An outlet's page (`#/source/<id>`) adds the full ownership chain and how the score is computed.
- **Trends** (`#/trends`): articles per hour for each story over 24 hours, with the stories rising (last 3 hours
  compared with the 9 before), fading, and most covered.
- **People in the news** (`#/people`): names found in headlines and summaries over 48 hours, with the share of
  mainstream and independent outlets. Each name has its page (`#/person/<name>`): mentions week by week from the
  archives, the words each camp uses about them, names often quoted alongside, current stories and latest articles.
- **Loaded words** (`#/words`): words one camp uses much more than the other over 7 days, then story by story.
- **News calendar** (`#/agenda`): upcoming dates quoted in the last week's articles (French and English dates),
  with the sentence around them, sorted by day and tagged vote, justice, meeting, protest, launch or deadline.
  Found automatically, so check before relying on them.
- **My news diet** (`#/diet`): the articles you opened from Counterpoint over 7 to 365 days: mainstream /
  independent split, outlets, themes, average independence score, and a warning with stories from the other camp
  when 80 % of your reads come from one side. Reads stay in your server's database and can be cleared.
- **Share as an image**: on each story page, a 1080×1350 image with the headline, the balance bar and both
  columns' headlines, shared from a phone or downloaded.

- **Taken-down articles** (`#/removed`): each article is checked again about 6 hours, 1 day and 3 days after it
  came out. It counts as taken down when its page answers 404 / 410, 451 (unavailable for legal reasons) or now
  sends to the home page, twice at least an hour apart; pages that refuse robots are not counted. The headline and
  summary are kept, with the Internet Archive copy when there is one, and the article card shows *Taken down*.

Blind spots, Behind the news and Archives are reached from Explore too.

### Blind spots

**Blind spots** (`#/blindspots`) lists the stories covered by one camp only: on one side what at least two
mainstream outlets cover while no independent outlet does, on the other the reverse. Outlets are counted once
however many articles they post. The zone and theme filters apply, and the minimum number of outlets can be raised.

### Behind the news

**Behind the news** (`#/behind`) has three tabs, all computed from the articles collected, without AI:

- **Wire copies**: articles from different outlets whose text is largely the same word for word (4-word
  shingles, 60 % of the shorter text), usually an agency story reprinted as is. The first published comes first,
  and agency credits (AFP, Reuters, AP…) are shown.
- **Changed headlines**: when a feed sends an article already known with another headline or summary, the old
  version is kept. Every version is listed, with the added words highlighted.
- **Outlets compared**: a sortable table (articles, share of own texts, texts reprinted by others, agency
  credits, median delay on a story, changed headlines, independence score).

Each outlet also has its page (`#/source/<id>`, from the Sources list or the score window): themes compared with
the other outlets, the big stories it does not cover, the words it uses more than others, publication hours,
and its changed headlines.

The same information follows the articles everywhere in the app: each card shows *copy of …*, *reprinted by n
outlets*, the agency credit and *Headline changed*, and the outlet's name opens its page. The zone and theme filters
also apply to the copies and changed headlines.

### In brief and archives

**In brief** (`#/summary`) sums up the last 24 hours (or the topic window): the five top stories with their two most
representative sentences and the names every outlet quotes, the stories around your home, then the others theme by
theme, each with its mainstream / independent split. No AI; when AI is on, the written brief appears at the top.

**Archives** (`#/archive`) keep the headline, the start of the summary, the link, the date and the themes of every
article for `archive_months` (12 by default, *Admin › Advanced settings*, about 1 MB a day), in an SQLite FTS5
index. Search with words, "exact phrases" and -excluded words, filter by dates, camp and outlet, and see how often
the subject came up week by week on each side. Each story page links to its archives.

### Sports

**Sports** (`#/sports`) shows the week's results and fixtures, standings and team pages for the main
leagues (Ligue 1, Premier League, Top 14, Champions League, NBA, F1, tennis…), from ESPN's public data,
no key needed. Pick your favourite teams to see them first. Tabs filter the page: *All*, *My teams*, *Live*,
*Results*, *Upcoming*, *Tables*, then by sport, competition and team name (kept during the visit). Your teams'
matches are highlighted.

### Sections

Under the menu, a strip of newspaper sections (Front page, Politics, Health, Sport…). On Today, Latest and In
brief, move to the next section with a swipe on the phone, the ← → keys, or the buttons at the bottom of the page.
The Sport section also links to the Sports page.

### AI analysis (optional)

Off by default: Counterpoint's own digest needs no AI. In **Admin › AI**, choose an engine and paste a key:
Mistral AI, Anthropic's Claude, OpenAI (ChatGPT), Google Gemini, any OpenAI-compatible service (DeepSeek, Groq,
OpenRouter, LM Studio…) or a local Ollama server (nothing leaves home). *List models* shows what your key can
use. The AI then writes, on demand, the analysis of a story (consensus, divergences between mainstream and
independent outlets, angles, open questions), the synthesis of an investigation, the account of a followed
story, and today's brief. Answers are cached in the database.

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
3. Outlets outside France: when the Monde diplomatique data doesn't cover an outlet, its owners come from
   [Wikidata](https://www.wikidata.org) (owner, parent organisation, then one level up), flagged “to be checked”.
   Each outlet is checked at most once every 30 days, in batches of 15 with 5 s between batches.
4. Public and state media: the [State Media Monitor 2026](https://statemediamonitor.com) (CC BY 4.0, 649 outlets
   worldwide) rates each public outlet by its actual independence from government: state-controlled −25,
   captured −20 to −15, independent +5 to +10. Adjustable in Admin › Scale.
5. Public press subsidies: −1 point per million euros, up to −10.

Each outlet page adds “Further reading” links by country: Euromedia Ownership Monitor, Media Pluralism Monitor (EU),
RSF's Media Ownership Monitor (about twenty countries).

### Polite fetching

- Feeds: at most 8 at once, 2 per site, 1 s between two requests to the same site, conditional requests (ETag).
  A feed that publishes nothing is read less and less often (up to 6 cycles). A site that refuses (403, 429, 503)
  is paused 30 min, then 1 h, 2 h… up to 24 h, honouring Retry-After.
- GDELT: one queue for the whole app, one request every 6.5 s (longer after a refusal, 4 attempts), period split
  into 15-day slices (at most 6), answers kept 6 h in memory.
- Investigations: an identical search run less than 6 h ago is reused, with a “Run again anyway” button.
- Topic grouping: a word index limits comparisons to topics that share words. A few seconds for 2,000 articles, instead of over an hour before 0.20.1.
- Pages: compressed answers (gzip), only the cards shown are enriched, and heavy computations (wire copies, outlet data) are prepared after each refresh instead of on first display.

Scores marked ≈ are estimates waiting for published figures. Found a mistake? Open an issue with a link to the source.

## Roadmap

- Home Assistant add-on (same image) with sensors and a dashboard card
- Fact-checks shown next to the stories they concern
- More languages and country catalogues

## Licence

AGPL-3.0. Ownership data © Le Monde diplomatique & Acrimed; commune data © Etalab (Licence Ouverte);
sports data from ESPN's public endpoints.
