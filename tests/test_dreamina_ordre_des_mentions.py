"""Les mentions @ arrivent dans le bon ordre, quel que soit le sens d'insertion.

28 novembre 2026, épisode 2 scène 1 : jusque-là Dreamina plaçait chaque nouvelle
mention AVANT les précédentes, et l'application les tapait donc à l'envers. Ce
matin-là, la page les a placées APRÈS : la zone lisait « R2 R1 scène », le
contrôle d'ordre refusait l'envoi (à raison) et la scène échouait en boucle.
L'application ne suppose plus le sens : elle regarde ce que la page a fait et,
si l'ordre lu est l'inverse exact, elle efface le texte et retape dans l'autre
sens. L'envoi reste interdit tant que l'ordre lu n'est pas le bon.
"""
import unittest

from videroo.adapters import dreamina


class _Clavier:
    def __init__(self, page):
        self.page = page

    def type(self, texte):
        pass

    def press(self, touche):
        if touche == "Control+Home" and self.page.obeit_au_curseur:
            self.page.curseur = "debut"
        if touche == "Control+End" and self.page.obeit_au_curseur:
            self.page.curseur = "fin"
        if touche in ("Delete", "Backspace") and self.page.tout_selectionne:
            self.page.effacements += 1
            if self.page.effacements <= self.page.effacements_sans_effet:
                return
            self.page.texte = ""
            if self.page.effacer_retire_les_references:
                self.page.references = 0
        self.page.tout_selectionne = touche == "Control+A"

    def insert_text(self, texte):
        self.page.texte += texte


class _Cible:
    def __init__(self, page, nom=None):
        self.page, self.nom = page, nom
        self.first = self.last = self

    def click(self, timeout=0):
        if self.nom is None:
            return
        p = self.page
        if p.curseur == "debut":
            p.texte = f"{self.nom} {p.texte}"
        else:
            p.texte = f"{p.texte}{self.nom} "
        p.poses += 1
        # Après la pose, la page laisse le curseur devant ou derrière la mention.
        p.curseur = "debut" if p.sens() == "avant" else "fin"

    def inner_text(self, timeout=0):
        return self.page.texte


class _Page:
    """Une zone de saisie qui place les mentions avant ou après les précédentes."""

    def __init__(self, sens, effacer_retire_les_references=False, obeit_au_curseur=True,
                 effacements_sans_effet=0):
        self._sens = sens
        self.curseur = "debut"
        self.obeit_au_curseur = obeit_au_curseur
        self.effacements = 0
        self.effacements_sans_effet = effacements_sans_effet
        self.texte = ""
        self.poses = 0
        self.references = 3
        self.tout_selectionne = False
        self.effacer_retire_les_references = effacer_retire_les_references
        self.keyboard = _Clavier(self)

    def sens(self):
        return self._sens(self) if callable(self._sens) else self._sens

    def locator(self, selecteur):
        return _Cible(self)

    def get_by_text(self, nom, exact=True):
        return _Cible(self, nom)

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, js, quoi=None):
        if quoi == "vide":
            return not self.texte
        return {"vide": not self.texte, "references": self.references}


NOMS = ["scene-01_image", "R1_inaya", "R2_rayan"]
PROMPT = "Inaya entre.\nElle sourit à Rayan."


class TestOrdreDesMentions(unittest.TestCase):
    def saisir(self, page):
        return dreamina.AdaptateurDreamina._saisir(page, NOMS, PROMPT)

    def test_la_page_place_chaque_mention_avant_les_precedentes(self):
        page = _Page("avant")
        ok, detail = self.saisir(page)
        self.assertTrue(ok, detail)
        self.assertTrue(page.texte.startswith("scene-01_image R1_inaya R2_rayan"))
        self.assertEqual(page.poses, 3)

    def test_la_page_place_chaque_mention_apres_les_precedentes(self):
        # Le curseur remis au début avant chaque mention : un seul passage suffit.
        page = _Page("apres")
        ok, detail = self.saisir(page)
        self.assertTrue(ok, detail)
        self.assertTrue(page.texte.startswith("scene-01_image R1_inaya R2_rayan"))
        self.assertEqual(page.poses, 3)
        self.assertTrue(page.texte.rstrip().endswith("Elle sourit à Rayan."))

    def test_si_le_curseur_n_obeit_pas_on_retape_dans_l_autre_sens(self):
        page = _Page("apres", obeit_au_curseur=False)
        page.curseur = "fin"
        ok, detail = self.saisir(page)
        self.assertTrue(ok, detail)
        self.assertTrue(page.texte.startswith("scene-01_image R1_inaya R2_rayan"))
        self.assertEqual(page.poses, 6)

    def test_un_effacement_sans_effet_est_recommence(self):
        page = _Page("apres", obeit_au_curseur=False, effacements_sans_effet=2)
        page.curseur = "fin"
        ok, detail = self.saisir(page)
        self.assertTrue(ok, detail)
        self.assertEqual(page.effacements, 3)

    def test_le_sens_constate_sert_au_coup_suivant(self):
        premiere = _Page("apres", obeit_au_curseur=False)
        premiere.curseur = "fin"
        self.saisir(premiere)
        page = _Page("apres", obeit_au_curseur=False)
        page.curseur = "fin"
        ok, _ = self.saisir(page)
        self.assertTrue(ok)
        self.assertEqual(page.poses, 3)

    def test_un_ordre_incomprehensible_n_est_jamais_envoye(self):
        # La page change de sens à chaque essai et ignore le curseur : aucun ordre fiable.
        page = _Page(lambda p: "avant" if p.poses % 2 else "apres", obeit_au_curseur=False)
        ok, detail = self.saisir(page)
        self.assertFalse(ok)
        self.assertIn("mentions", detail)

    def test_si_effacer_retire_les_references_on_refuse(self):
        page = _Page("apres", effacer_retire_les_references=True, obeit_au_curseur=False)
        page.curseur = "fin"
        ok, detail = self.saisir(page)
        self.assertFalse(ok)
        self.assertIn("référence", detail)

    def test_un_texte_qui_ne_s_efface_pas_n_est_jamais_envoye(self):
        page = _Page("apres", obeit_au_curseur=False, effacements_sans_effet=99)
        page.curseur = "fin"
        ok, detail = self.saisir(page)
        self.assertFalse(ok)
        self.assertIn("ne se laisse pas corriger", detail)

    def setUp(self):
        dreamina.AdaptateurDreamina._mentions_a_l_envers = True


if __name__ == "__main__":
    unittest.main()
