"""En illimité, Dreamina ne calcule qu'une génération à la fois.

27 novembre 2026 : la vidéo 3 attendait encore sa file quand la vidéo 5 est
partie. Dreamina a affiché « Tu peux lancer jusqu'à 1 génération à la fois avec
les générations illimitées » sur la carte de la scène 5 et n'a rien calculé ;
l'application, elle, l'a crue envoyée et attendait une vidéo qui ne viendrait pas.
"""
import unittest
from pathlib import Path

import tests
from videroo.adapters import base, dreamina, navigateur


class PageFactice:
    """Rejoue une suite de réponses à evaluate(), selon le script demandé."""

    def __init__(self, en_cours=(), cartes=()):
        self.en_cours = list(en_cours)
        self.cartes = list(cartes)
        self.attentes = 0
        self.url = "https://dreamina.capcut.com/ai-tool/generate?workspace=1"

    def evaluate(self, script, *args):
        file = self.en_cours if script is dreamina._JS_EN_COURS else self.cartes
        return file.pop(0) if len(file) > 1 else file[0]

    def wait_for_timeout(self, ms):
        self.attentes += 1


def contexte():
    journal = []
    ctx = base.ContexteTache(projet_id=1, tache_id=1, cible_type="video", cible_id=1,
                             libelle="Video scene 5", prompt="p", dossier_projet=Path("."),
                             chemin_sortie=Path("scene-05_video.mp4"),
                             journaliser=journal.append)
    return ctx, journal


class TestUneGenerationALaFois(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        navigateur.ARRET.clear()

    def tearDown(self):
        navigateur.ARRET.clear()

    def test_on_attend_que_la_place_se_libere_avant_d_envoyer(self):
        page = PageFactice(en_cours=[["scene-03_image"], ["scene-03_image"], []])
        ctx, journal = contexte()
        libre, _ = dreamina.AdaptateurDreamina()._attendre_place_libre(page, ctx)
        self.assertTrue(libre)
        self.assertEqual(page.attentes, 2)
        self.assertIn("scene-03_image", journal[0])
        self.assertFalse(ctx.envoye)

    def test_place_toujours_prise_rien_n_est_envoye(self):
        navigateur.ARRET.set()  # l'arrêt coupe l'attente, comme son délai
        page = PageFactice(en_cours=[["scene-03_image"]])
        ctx, _ = contexte()
        libre, occupee = dreamina.AdaptateurDreamina()._attendre_place_libre(page, ctx)
        self.assertFalse(libre)
        self.assertEqual(occupee, "scene-03_image")
        self.assertFalse(ctx.envoye)

    def test_le_refus_sur_la_carte_est_lu(self):
        page = PageFactice(cartes=[
            {"trouve": False},
            {"trouve": True, "cartes": 1, "une_a_la_fois": False},
            {"trouve": True, "cartes": 1, "une_a_la_fois": True},
        ])
        issue = dreamina.AdaptateurDreamina._issue_envoi(page, "scene-05_image", 0, delai=5)
        self.assertEqual(issue, "une_a_la_fois")

    def test_une_carte_sans_refus_est_une_generation_lancee(self):
        page = PageFactice(cartes=[{"trouve": True, "cartes": 2, "une_a_la_fois": False}])
        issue = dreamina.AdaptateurDreamina._issue_envoi(page, "scene-05_image", 1, delai=5)
        self.assertEqual(issue, "lancee")

    def test_le_refus_rend_la_tache_non_envoyee(self):
        ctx, _ = contexte()
        ctx.envoye = True
        r = dreamina.AdaptateurDreamina._refus_une_a_la_fois(ctx, PageFactice(cartes=[{}]))
        self.assertEqual(r.etat, base.ECHEC)
        self.assertFalse(ctx.envoye)

    def test_les_scripts_lisent_la_derniere_carte_et_le_refus(self):
        self.assertIn("cartes[cartes.length - 1]", dreamina._JS_VIDEO_DE)
        self.assertIn("à la fois", dreamina._JS_VIDEO_DE)
        self.assertIn("file d.attente", dreamina._JS_EN_COURS)


if __name__ == "__main__":
    unittest.main()
