"""Un plan sans étiquette de durée n'est plus laissé de côté.

1er décembre 2026, saison 2 épisode 3 : les 16 plans du pack donnaient leur
durée dans le titre (« CLIP 01 — … | 00:00–00:09 | CIBLE 9 s ») et nulle part
ailleurs sous une étiquette. Les 16 scènes étaient refusées : « durée
introuvable dans le pack ». Une durée manquante ne doit plus bloquer : elle se
déduit du texte du plan, sinon de la longueur des répliques.
"""
import json
import unittest

import tests
from videroo import reglages, services


def clip(numero: int, titre: str, entete: str, consigne: str, repliques: str) -> str:
    return f"""
========================================================================
CLIP {numero:02d} — {titre}{entete}
PLANCHES À JOINDRE : Amine, Ilyes.

PROMPT IMAGE DE DÉPART
Image photoréaliste verticale 9:16. Amine et Ilyes au bowling.

PROMPT VIDÉO GROK
{consigne}
PAROLES EXACTES, DANS CET ORDRE :
{repliques}
FIN : couper sur la dernière action utile.
"""


COURTES = 'AMINE : « Vas-y. »\nILYES : « Ouais. »'
LONGUES = (
    "AMINE : « Elle a raconté à Nour qu’on était sortis ensemble, alors que c’est "
    "complètement faux, tu le sais très bien depuis le début. »\n"
    "ILYES : « Vous deux ? Franchement j’y crois pas, elle m’a jamais parlé de "
    "ça, ni avant ni après le mariage, wallah. »"
)


def pack(*clips: str) -> str:
    return "LA SÉRIE — SAISON 2 — ÉPISODE 03\n\n" + "".join(clips)


class TestDureeDeRepli(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Saison 2", type_histoire="serie")
        # Le réglage de l'utilisateur : Grok accepte de 4 à 15 s.
        reglages.definir("durees_grok", ",".join(str(d) for d in range(4, 16)))

    def scenes(self, texte: str) -> dict[int, dict]:
        res = services.analyser_pack(texte, "serie", self.pid)
        return {s["numero"]: s for s in res.scenes}, res

    def test_la_cible_du_titre_donne_la_duree(self):
        scenes, _ = self.scenes(pack(
            clip(1, "C’EST FAUX, FRÈRE", " | 00:00–00:09 | CIBLE 9 s", "Fiction.", COURTES),
            clip(2, "LA PHOTO", " | 00:09–00:19 | CIBLE 10 s", "Fiction.", COURTES),
        ))
        self.assertEqual(scenes[1]["duree"], 9)

    def test_environ_n_secondes_dans_le_prompt_donne_la_duree(self):
        scenes, res = self.scenes(pack(
            clip(1, "SANS DURÉE AU TITRE", "",
                 "Produire UN clip indépendant d'environ 8 secondes maximum.", COURTES),
            clip(2, "AUTRE", "", "Fiction.", COURTES),
        ))
        self.assertEqual(scenes[1]["duree"], 8)
        self.assertTrue(any("déduite" in a.message for a in res.avertissements))

    def test_sans_rien_la_duree_vient_des_repliques(self):
        scenes, res = self.scenes(pack(
            clip(1, "COURT", "", "Fiction.", COURTES),
            clip(2, "LONG", "", "Fiction.", LONGUES),
        ))
        self.assertIsNotNone(scenes[1]["duree"])
        self.assertIsNotNone(scenes[2]["duree"])
        self.assertLess(scenes[1]["duree"], scenes[2]["duree"])
        self.assertTrue(any("déduite" in a.message for a in res.avertissements))

    def test_aucune_scene_n_est_bloquee_pour_sa_duree(self):
        scenes, res = self.scenes(pack(
            clip(1, "COURT", "", "Fiction.", COURTES),
            clip(2, "LONG", "", "Fiction.", LONGUES),
        ))
        codes = {p["code"] for p in res.personnages}
        for s in scenes.values():
            s = {**s, "refs_codes": json.dumps(s.get("refs_codes") or [])}
            soucis = services.problemes_scene(s, codes)
            self.assertFalse([x for x in soucis if "durée" in x], soucis)


if __name__ == "__main__":
    unittest.main()
