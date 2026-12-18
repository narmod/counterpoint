"""Fill a data folder with sample articles to preview the interface without network access.

Usage: COUNTERPOINT_DATA=/tmp/demo python tools/demo_seed.py
The headlines are made up for the preview; they are not real articles.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from counterpoint.core import Engine  # noqa: E402

NOW = time.time()
SAMPLES = [
    ("lemonde", "Ukraine : Zelensky réclame 20 milliards d'euros d'aide militaire à l'Union européenne",
     "Le président ukrainien Volodymyr Zelensky a demandé jeudi à Bruxelles 20 milliards d'euros d'aide militaire supplémentaire. Les Vingt-Sept restent divisés sur le financement.", 2, "international"),
    ("lefigaro", "À Bruxelles, Zelensky plaide pour une aide militaire accrue de l'Union européenne",
     "Volodymyr Zelensky était à Bruxelles pour convaincre les dirigeants européens de débloquer 20 milliards d'euros. La Hongrie bloque toujours l'accord.", 3, "international"),
    ("franceinfo", "Aide à l'Ukraine : les Européens toujours divisés face à la demande de Zelensky",
     "Zelensky a réclamé 20 milliards d'euros. Plusieurs pays, dont la Hongrie, refusent un nouvel emprunt commun.", 4, "international"),
    ("lescrises", "Zelensky demande encore 20 milliards : qui paiera la facture ?",
     "Zelensky est revenu à Bruxelles réclamer 20 milliards d'euros. Les contribuables européens paieront, alors que les négociations de paix piétinent et que l'opinion se lasse.", 5, "international"),
    ("mondediplo", "Ukraine, l'Europe face au coût d'une guerre sans fin",
     "Derrière la demande de 20 milliards formulée par Zelensky, la question du financement à long terme divise l'Union européenne.", 9, "international"),
    ("ledauphine", "Isère : 120 communes en alerte sécheresse renforcée, l'arrosage interdit",
     "La préfecture de l'Isère restreint l'usage de l'eau dans 120 communes, dont Vienne et Saint-Jean-de-Bournay. L'arrosage des jardins est interdit.", 1, "local"),
    ("reporterre", "Sécheresse hivernale : l'Isère place 120 communes en alerte renforcée",
     "La préfecture de l'Isère a pris un arrêté de restriction d'eau pour 120 communes après un automne très sec. Les nappes sont au plus bas.", 6, "national"),
    ("france3ara", "Sécheresse en Isère : 120 communes concernées par les restrictions d'eau",
     "Après un automne très sec, la préfecture de l'Isère a placé 120 communes en alerte renforcée.", 3, "regional"),
    ("mediapart", "Hôpital : les urgences de Vienne ferment la nuit faute de médecins",
     "Les urgences du centre hospitalier de Vienne fermeront la nuit pendant les fêtes. Les soignants dénoncent un manque chronique de médecins.", 2, "national"),
    ("ledauphine", "Vienne : les urgences de l'hôpital fermées la nuit pendant les fêtes",
     "Faute de médecins, les urgences de l'hôpital de Vienne fermeront la nuit du 20 décembre au 3 janvier. Le Samu reste joignable.", 4, "local"),
    ("lemonde", "Intelligence artificielle : l'Union européenne repousse l'application de l'AI Act",
     "Bruxelles a confirmé le report d'un an de plusieurs obligations de l'AI Act, sous la pression des industriels.", 7, "national"),
    ("next", "AI Act : Bruxelles cède aux industriels et repousse les obligations",
     "Le report de l'AI Act, présenté comme une simplification, profite d'abord aux grandes plateformes, selon plusieurs associations.", 8, "national"),
]


def main():
    data = Path(os.environ.get("COUNTERPOINT_DATA", "./data"))
    e = Engine(data)
    e.load_reference_data()
    home = e.geo.find_commune("Saint-Sorlin-de-Vienne")
    if home:
        e.update_settings({"language": "fr", "home": {
            "name": home["name"], "insee": home["insee"], "lat": home["lat"], "lon": home["lon"],
            "dept": home["dept"], "region": home["region"],
            "dept_name": e.geo.department_name(home["dept"]), "region_name": e.geo.region_name(home["region"])}})
    smap = {s["id"]: s for s in e.catalogue}
    for i, (sid, title, summary, hours, scope) in enumerate(SAMPLES):
        src = smap[sid]
        item = {"guid": f"demo-{i}", "url": src["site"], "title": title, "summary": summary, "image": None,
                "author": None, "published": NOW - hours * 3600}
        e._store([item], {**src, "scope": scope}, {"url": "demo", "scope": scope}, {"lang": "fr"})
    n = e.rebuild_topics()
    print(f"{len(SAMPLES)} sample articles, {n} topics in {data}")


if __name__ == "__main__":
    main()
