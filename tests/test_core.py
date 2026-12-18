import time

from counterpoint.abroad import detect_country, google_news_url, query_terms
from counterpoint.classify import themes_for
from counterpoint.cluster import cluster
from counterpoint.fetcher import normalise_url, parse_feed
from counterpoint.scoring import score_source
from counterpoint.summarize import digest

NOW = time.time()


def art(i, src, camp, title, summary, h=1):
    return {"id": i, "source_id": src, "camp": camp, "title": title, "summary": summary, "published": NOW - h * 3600}


ARTICLES = [
    art(1, "lemonde", "mainstream", "Ukraine : Zelensky réclame de nouvelles livraisons d'armes à l'Union européenne",
        "Le président ukrainien Volodymyr Zelensky a demandé jeudi à Bruxelles 20 milliards d'euros d'aide militaire "
        "supplémentaire. Les Vingt-Sept restent divisés sur le financement."),
    art(2, "lefigaro", "mainstream", "À Bruxelles, Zelensky plaide pour une aide militaire accrue de l'Union européenne",
        "Volodymyr Zelensky était à Bruxelles pour convaincre les dirigeants européens de débloquer 20 milliards d'euros. "
        "La Hongrie bloque toujours l'accord."),
    art(3, "lescrises", "independent", "Aide à l'Ukraine : Zelensky demande encore 20 milliards à l'Union européenne",
        "Zelensky est revenu à Bruxelles réclamer 20 milliards d'euros. Les contribuables européens paieront, alors que "
        "les négociations de paix piétinent."),
    art(4, "reporterre", "independent", "Sécheresse : l'Isère place 120 communes en alerte renforcée",
        "La préfecture de l'Isère a pris un arrêté de restriction d'eau pour 120 communes après un automne très sec."),
    art(5, "ledauphine", "mainstream", "Isère : 120 communes en alerte sécheresse renforcée, l'arrosage interdit",
        "La préfecture de l'Isère restreint l'usage de l'eau dans 120 communes. L'arrosage des jardins est interdit."),
    art(6, "franceinfo", "mainstream", "Football : l'OL s'impose face à Marseille",
        "Lyon a battu Marseille 2-1 dimanche soir au Groupama Stadium."),
]


def test_cluster_groups_same_story():
    topics = cluster(ARTICLES)
    groups = sorted(sorted(t.article_ids) for t in topics)
    assert [1, 2, 3] in groups
    assert [4, 5] in groups
    assert [6] in groups


def test_digest():
    d = digest([a for a in ARTICLES if a["id"] in (1, 2, 3)])
    assert 1 <= len(d["summary"]) <= 4
    assert "Zelensky" in d["shared"]["names"]
    assert any("20 milliards" in f for f in d["shared"]["figures"])
    assert d["camp_words"]["mainstream"] or d["camp_words"]["independent"]


def test_themes():
    assert "geopolitics" in themes_for(ARTICLES[0]["title"], ARTICLES[0]["summary"])
    assert themes_for("x", "y", "health") == ["health"]


def test_abroad():
    story = [a for a in ARTICLES if a["id"] in (1, 2, 3)]
    assert detect_country(story) == "UA"
    terms = query_terms(story, "UA")
    assert "Zelensky" in terms
    assert "hl=uk" in google_news_url(terms, "UA")


def test_score():
    reader = score_source({"funding": {"model": "reader_funded"}, "ownership": {"independent": True}}, None)
    billionaire = score_source({"funding": {"model": "mixed"}}, {
        "ultimate": [{"name": "X", "kind": "billionaire"}], "credit": {"url": "https://example.org"}})
    assert reader["score"] > 80
    assert billionaire["score"] < 40
    shares = score_source({"funding": {"shares": {"readers": 90, "advertising": 10}, "evidence": "https://e.org"}}, None)
    assert shares["confidence"] == "high" and shares["score"] > 90


def test_parse_feed_and_urls():
    rss = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title><language>fr</language>
    <item><title>Hello &amp; welcome</title><link>https://ex.org/a?utm_source=x</link>
    <description>&lt;p&gt;Body text&lt;/p&gt;</description><pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate></item>
    </channel></rss>"""
    meta, items = parse_feed(rss, "https://ex.org/feed")
    assert meta["lang"] == "fr"
    assert items[0]["title"] == "Hello & welcome"
    assert items[0]["summary"] == "Body text"
    assert normalise_url("https://EX.org/a/?utm_source=x&id=2") == "https://ex.org/a?id=2"


def test_catalogue_ships_with_package():
    from counterpoint.core import CATALOGUE
    import yaml
    sources = yaml.safe_load(CATALOGUE.read_text("utf-8"))
    assert len(sources) > 30
    assert len({s["id"] for s in sources}) == len(sources)


def test_google_news_titles_lose_outlet_suffix():
    from counterpoint.fetcher import parse_feed
    xml = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
    <item><title>Budget : le vote repousse - Le JDD</title><link>https://news.google.com/rss/articles/x</link>
    <description>Budget : le vote repousse&amp;nbsp;&amp;nbsp;Le JDD</description></item></channel></rss>"""
    _, items = parse_feed(xml, "https://news.google.com/rss/search?q=site:lejdd.fr")
    assert items[0]["title"] == "Budget : le vote repousse"
    assert items[0]["source_name"] == "Le JDD" and items[0]["summary"] == ""


def test_cluster_keeps_apart_two_stories_about_the_same_person():
    import random
    rnd = random.Random(1)
    filler_words = ("gouvernement budget police match incendie tempête hôpital école prix entreprise grève accident "
                    "tribunal ministre député sénat climat guerre paix récolte trafic retraite salaire loyer "
                    "vaccin festival orage neige route train usine").split()
    filler = [art(1000 + k, f"f{k % 20}", "mainstream", " ".join(rnd.sample(filler_words, 8)),
                  " ".join(rnd.sample(filler_words, 20)), h=(k % 40)) for k in range(400)]
    name = "Paul Durandeau"
    story = [
        art(101, "lemonde", "mainstream", f"Polémique après le baptême d'un tunnelier « Rachel Carson » par {name}",
            f"Les héritiers de la biologiste dénoncent une usurpation après l'inauguration du tunnelier par {name}."),
        art(102, "reporterre", "independent", f"{name} baptise un tunnelier du nom de Rachel Carson, les écologistes outrés",
            f"Le maire {name} a inauguré un microtunnelier nommé Rachel, en hommage à la biologiste Carson."),
        art(103, "sudradio", "independent", f"Que vaut la proposition de {name} de privatiser l'assurance maladie ?",
            f"{name} veut confier les remboursements de base à des assureurs privés."),
        art(104, "ledauphine", "mainstream", f"À droite, le soutien à {name} se cristallise",
            f"La dynamique de {name} inquiète les autres candidats de la droite avant le premier tour."),
        art(105, "franceinfo", "mainstream", f"{name} veut supprimer les agences régionales de santé",
            f"Le candidat {name} propose de confier leurs missions aux préfets."),
        art(106, "lefigaro", "mainstream", f"{name} se met en retrait de son association d'élus",
            f"{name} veut se consacrer à sa campagne présidentielle."),
    ]
    groups = [sorted(t.article_ids) for t in cluster(filler + story)]
    assert [101, 102] in groups
    for g in groups:
        mine = set(g) & {101, 102, 103, 104, 105, 106}
        assert mine <= {101, 102} or len(mine) == 1, g
