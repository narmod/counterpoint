"""Theme detection by keywords (French and English)."""
from __future__ import annotations

from .text import fold, stem, tokens

THEMES = ["politics", "geopolitics", "economy", "health", "tech", "science",
          "environment", "society", "crime", "sport", "culture"]

_KEYWORDS = {
    "politics": """gouvernement ministre député députés sénat sénateur assemblée élection élections président
        présidentielle municipales législatives parti macron premier-ministre motion censure loi réforme vote
        government minister parliament senate election elections party president vote bill congress lawmakers""",
    "geopolitics": """guerre ukraine russie israël gaza palestine iran chine taïwan otan nato onu diplomatie
        sanctions frontière armée militaire missile drone frappe cessez-le-feu sommet poutine zelensky trump
        war ukraine russia israel china taiwan nato diplomacy sanctions military missile strike ceasefire summit""",
    "economy": """économie inflation croissance chômage emploi bourse entreprise entreprises budget dette impôt
        impôts taxe prix salaire salaires banque bce pib faillite industrie commerce
        economy inflation growth unemployment jobs stocks market company budget debt tax prices wages bank gdp""",
    "health": """santé hôpital hôpitaux médecin médecins maladie virus vaccin vaccins épidémie grippe covid
        cancer patients soins médicament médicaments ars urgences
        health hospital doctor disease virus vaccine epidemic flu covid cancer patients drug drugs""",
    "tech": """numérique internet intelligence-artificielle ia smartphone apple google meta microsoft
        cybersécurité cyberattaque piratage données logiciel startup robot réseau réseaux 5g électrique
        tech technology ai artificial-intelligence software startup cyberattack hacking data smartphone chip chips""",
    "science": """science scientifique scientifiques chercheurs recherche étude espace nasa esa fusée
        astronomie physique biologie découverte
        science scientists researchers research study space rocket astronomy physics biology discovery""",
    "environment": """climat climatique environnement écologie pollution sécheresse inondation inondations
        canicule biodiversité carbone énergie nucléaire solaire éolien météo tempête neige
        climate environment pollution drought flood floods heatwave biodiversity carbon energy nuclear storm""",
    "society": """société éducation école écoles enseignants grève grèves manifestation retraite retraites
        logement immigration justice tribunal religion famille
        society education school teachers strike protest pensions housing immigration court family""",
    "crime": """police gendarmerie gendarmes enquête meurtre agression vol cambriolage accident incendie
        interpellé garde-à-vue procès condamné mort blessé blessés
        police investigation murder assault robbery burglary accident fire arrested trial sentenced killed injured""",
    "sport": """football rugby tennis cyclisme match championnat coupe ligue olympiques joueur équipe
        football soccer rugby tennis cycling match championship league olympics player team""",
    "culture": """culture cinéma film musique concert festival livre exposition musée théâtre série artiste
        culture cinema film music concert festival book exhibition museum theatre series artist""",
}

KEYWORDS = {theme: {stem(fold(w)) for w in text.split()} for theme, text in _KEYWORDS.items()}


def themes_for(title: str, summary: str, feed_theme: str | None = None, max_themes: int = 2) -> list[str]:
    if feed_theme:
        return [feed_theme]
    toks = tokens(title) * 2 + tokens(summary)
    scores = {t: sum(1 for tok in toks if tok in kw) for t, kw in KEYWORDS.items()}
    ranked = [t for t, s in sorted(scores.items(), key=lambda kv: -kv[1]) if s >= 2]
    return ranked[:max_themes]
