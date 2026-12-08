"""Grok annonce l'HEURE de retour de ses crédits : elle doit être lue.

8 décembre 2026, Le mariage forcé partie 15, scène 7. Sous la réponse de Grok :
« You've used all your credits — Resets mar. 8 déc. at 15:05. Increase usage
to keep going. » L'application ne citait que « Increase usage to keep going. »,
ne lisait aucune heure, et annonçait « le fournisseur ne dit pas quand le quota
revient » : chaîne arrêtée jusqu'au lendemain, relances au hasard. Au quatrième
essai Grok écrivait en plus « The user is out of media generation credits » :
non reconnu, la tâche finissait « à vérifier » après 900 s d'attente.
"""
import unittest
from datetime import datetime, timedelta

import tests
from videroo import comptes
from videroo.adapters import navigateur as nav
from videroo.adapters import selecteurs

BANNIERE = (
    "You've used all your credits\n"
    "Resets mar. 8 déc. at 15:05. Increase usage to keep going."
)
REPONSE = (
    "Toujours impossible de générer le clip.\n"
    "Le service renvoie encore : « The user is out of media generation credits. "
    "Nothing was generated. »\n"
    "Rien n'a été créé.\n" + BANNIERE
)
MIDI = datetime(2026, 12, 8, 12, 30)


class TestHeureDeRetourGrok(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()

    def test_l_heure_annoncee_est_lue(self):
        self.assertEqual(comptes.delai_annonce(BANNIERE, maintenant=MIDI),
                         timedelta(hours=2, minutes=35))

    def test_heure_anglaise_en_pm(self):
        self.assertEqual(
            comptes.delai_annonce("Resets Dec 8 at 3:05 PM.", maintenant=MIDI),
            timedelta(hours=2, minutes=35),
        )

    def test_heure_deja_passee_sans_date_c_est_demain(self):
        self.assertEqual(
            comptes.delai_annonce("Resets at 09:00.", maintenant=MIDI),
            timedelta(hours=20, minutes=30),
        )

    def test_date_donnee_un_autre_jour(self):
        self.assertEqual(
            comptes.delai_annonce("Resets jeu. 10 déc. at 09:00.", maintenant=MIDI),
            timedelta(days=1, hours=20, minutes=30),
        )

    def test_les_delais_relatifs_restent_lus(self):
        self.assertEqual(comptes.delai_annonce("Try again in 23 minutes."),
                         timedelta(minutes=23))

    def test_un_horaire_de_scene_n_est_pas_une_annonce(self):
        self.assertIsNone(comptes.delai_annonce(
            "Plan à 15:05 dans le hall de la gare, Nour arrive.", maintenant=MIDI))

    def test_out_of_media_generation_credits_est_un_refus_de_quota(self):
        motifs = selecteurs.DEFAUT["grok"]["refus_quota"]
        self.assertTrue(nav.citer_refus(
            "The user is out of media generation credits. Nothing was generated.", motifs))
        self.assertTrue(nav.citer_refus("You've used all your credits", motifs))

    def test_la_citation_garde_l_heure_de_retour(self):
        from videroo.adapters.grok import citer_refus_quota
        motifs = selecteurs.DEFAUT["grok"]["refus_quota"]
        cite = citer_refus_quota(REPONSE, motifs)
        self.assertIn("15:05", cite)
        self.assertEqual(comptes.delai_annonce(cite, maintenant=MIDI),
                         timedelta(hours=2, minutes=35))


if __name__ == "__main__":
    unittest.main()
