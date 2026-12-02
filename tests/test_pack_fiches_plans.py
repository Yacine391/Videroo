"""Pack « fiches par plan » (Le pote de mon frère, épisode 1, 26 novembre 2026).

Quatre défauts de lecture sur ce format :
* « RÉFÉRENCES DE DÉCOR ET DE RACCORD : dernier photogramme du plan 2 » était lu
  comme les personnages : 36 faux personnages (« CEINTURES »…), aucun vrai ;
* « PLANCHES À JOINDRE : Inaya, Rayan. » était ignoré ;
* la durée « PLAN 01 — MON MUG | 8 s | 00:00–00:08 » n'était pas lue ;
* « aucune accélération ×1,4 ou ×1,6 imposée » réglait l'export sur ×1,4 ;
* « VISUEL À PRODUIRE DANS CE CLIP PAR GROK — MUET : titre… », placé après la
  note de RACCORD, n'arrivait jamais dans le prompt vidéo.
"""
import unittest

import tests
from videroo import config, lecteur_souple, reglages, services

FICHE = """------------------------------------------------------------------------
PLAN {n:02d} — TITRE {n} | {d} s | 00:00–00:0{d}
PLANCHES À JOINDRE : Inaya, Rayan.
RÉFÉRENCES DE DÉCOR ET DE RACCORD : Dernier photogramme utile du plan {p} ; mêmes portières.

PROMPT IMAGE DE DÉPART
Créer UNE image photoréaliste verticale 9:16 dans la cuisine, plan {n}.

PROMPT VIDÉO GROK
Créer UN clip photoréaliste vertical 9:16 depuis l'image de départ.
RÉPLIQUES EXACTES — NOMS ET INDICATIONS ENTRE CROCHETS NON PRONONCÉS
INAYA — « C'est mon mug, ça. »
RACCORD : Mug rose sans texte, tenu par Rayan.
VISUEL À PRODUIRE DANS CE CLIP PAR GROK — MUET : Grok affiche « ÉPISODE 1 » pendant deux secondes.
"""
PACK = (
    "LE POTE DE MON FRÈRE\nAucun coefficient d'accélération : aucune accélération ×1,4 "
    "ou ×1,6 imposée pour corriger une diction lente.\n\n"
    + "".join(FICHE.format(n=n, d=d, p=max(1, n - 1)) for n, d in ((1, 8), (2, 7), (3, 9)))
)


class TestPackFichesParPlan(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        # Durées du moteur vidéo actuel (Dreamina : toute durée de 4 à 15 s).
        reglages.definir("durees_grok", ",".join(str(d) for d in range(4, 16)))
        self.pid = services.creer_projet("Le pote de mon frère", type_histoire="serie")
        self.r = services.analyser_pack(PACK, "serie", self.pid)

    def tearDown(self):
        reglages.definir("durees_grok", ",".join(str(d) for d in config.DUREES_GROK))

    def test_les_planches_a_joindre_sont_les_personnages(self):
        self.assertEqual([p["surnom"] for p in self.r.personnages], ["INAYA", "RAYAN"])
        self.assertEqual([s["refs_codes"] for s in self.r.scenes], [["R1", "R2"]] * 3)

    def test_la_duree_entre_barres_du_titre_est_lue(self):
        self.assertEqual([s["duree"] for s in self.r.scenes], [8, 7, 9])

    def test_une_acceleration_niee_n_est_pas_prevue(self):
        self.assertIsNone(getattr(self.r, "vitesse", None))
        self.assertEqual(lecteur_souple.analyser_serie("Montage : accélération ×1,3.").vitesse, 1.3)

    def test_le_visuel_a_produire_rejoint_le_prompt_video(self):
        video = self.r.scenes[0]["prompt_video"]
        self.assertIn("« ÉPISODE 1 »", video)
        self.assertIn("C'est mon mug", video)
        self.assertNotIn("Mug rose sans texte", video)
        self.assertNotIn("-----", video)
        self.assertEqual(video.count("MUET"), 1)




class TestDureeNommeeDansLeTitre(unittest.TestCase):
    """« CLIP 01 — … | 00:00–00:09 | CIBLE 9 s » : la durée porte son nom.

    1er décembre 2026, saison 2 épisode 3 : les 16 plans restaient « durée
    introuvable », aucun ne pouvait être validé.
    """

    def test_cible_avant_le_nombre(self):
        from videroo import lecteur_souple

        durees = lecteur_souple._durees_dans_les_titres([
            "CLIP 01 — C’EST FAUX, FRÈRE | 00:00–00:09 | CIBLE 9 s",
            "CLIP 02 — LA PHOTO | 00:09–00:19 | DURÉE CIBLE : 10 s",
            "CLIP 03 — SANS DURÉE | 00:19–00:27",
            "CLIP 04 — MON MUG | 8 s | 00:27–00:35",
        ])
        self.assertEqual(durees, {1: 9, 2: 10, 4: 8})


if __name__ == "__main__":
    unittest.main()
