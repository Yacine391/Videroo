"""Deux sessions de l'application ne tiennent jamais le même profil Chrome.

20 novembre 2026 : la session principale gardait le profil « principal »
(ouvert au lancement de la chaîne pour vérifier le navigateur). À la bascule
vers le compte Grok « Yacine 92i », dont c'est le profil, la session Grok a
lancé Chrome par-dessus : « browser has been closed », chaîne en pause.
"""
import unittest

import tests
from videroo.adapters import navigateur


class FauxContexte:
    def __init__(self):
        self.ferme = False

    def close(self):
        self.ferme = True


class TestProfilPartage(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.principale = navigateur.SessionNavigateur()
        self.grok = navigateur.SessionNavigateur()
        self.contexte = FauxContexte()
        self.principale._contextes["principal"] = self.contexte
        self.ancien = dict(navigateur._sessions)
        navigateur._sessions.clear()
        navigateur._sessions.update({"principal": self.principale, "grok": self.grok})

    def tearDown(self):
        navigateur._sessions.clear()
        navigateur._sessions.update(self.ancien)

    def test_une_session_au_repos_rend_le_profil(self):
        self.grok._reprendre_aux_autres_sessions("principal")
        self.assertNotIn("principal", self.principale._contextes)
        self.assertTrue(self.contexte.ferme)

    def test_un_autre_profil_n_est_pas_touche(self):
        self.grok._reprendre_aux_autres_sessions("grok-dariya")
        self.assertIn("principal", self.principale._contextes)

    def test_une_session_occupee_n_est_pas_derangee(self):
        self.principale._occupe.set()
        try:
            with self.assertRaises(navigateur.NavigateurIndisponible):
                self.grok._reprendre_aux_autres_sessions("principal")
        finally:
            self.principale._occupe.clear()
        self.assertIn("principal", self.principale._contextes)


if __name__ == "__main__":
    unittest.main()
