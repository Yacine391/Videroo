"""Une vidéo Dreamina « à vérifier » est relue toute seule, jamais renvoyée.

27 novembre 2026 : après un arrêt du PC, la vidéo 3 est restée « à vérifier »
alors que Dreamina la calculait encore. La chaîne s'arrêtait sur elle jusqu'à
un clic sur « Récupérer le résultat ». Chaque carte Dreamina porte le nom de sa
scène : la relire ne peut pas ramener une autre vidéo, l'application le fait donc
elle-même — une lecture, aucun envoi.
"""
import unittest
from unittest import mock

import tests
from videroo import db, runner, services


class TestRecolteAutoDreamina(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        runner._derniere_recolte.clear()
        self.pid = services.creer_projet("Le pote de mon frère")

    def tache(self, cible_id, statut="a_verifier", envoye=1, fournisseur="dreamina"):
        return db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
            " origine, statut, envoye, cree_le) VALUES (?, 'video', ?, ?, ?, 'auto', 'auto',"
            " ?, ?, ?)",
            (self.pid, cible_id, f"Video scene {cible_id}", fournisseur, statut, envoye,
             db.maintenant()),
        )

    def test_la_video_envoyee_a_verifier_est_relue(self):
        self.tache(3)
        with mock.patch.object(runner, "recuperer_resultat",
                               return_value={"ok": True, "message": "ok"}) as lire, \
                mock.patch.object(runner, "planifier") as planifier:
            rapports = runner.recolter_a_verifier("dreamina")
        lire.assert_called_once_with(self.pid, "video", 3, discret=True)
        planifier.assert_called_once_with(self.pid)
        self.assertTrue(rapports[0]["ok"])

    def test_pas_de_relecture_en_rafale(self):
        self.tache(3)
        with mock.patch.object(runner, "recuperer_resultat",
                               return_value={"ok": False, "message": "pas prête"}) as lire:
            runner.recolter_a_verifier("dreamina")
            runner.recolter_a_verifier("dreamina")
        self.assertEqual(lire.call_count, 1)

    def test_rien_d_envoye_rien_a_relire(self):
        self.tache(4, envoye=0)
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            self.assertEqual(runner.recolter_a_verifier("dreamina"), [])
        lire.assert_not_called()

    def test_seule_la_derniere_tache_de_la_scene_compte(self):
        self.tache(5, statut="echec", envoye=0)
        self.tache(5)
        with mock.patch.object(runner, "recuperer_resultat",
                               return_value={"ok": False, "message": "pas prête"}) as lire:
            runner.recolter_a_verifier("dreamina")
        lire.assert_called_once_with(self.pid, "video", 5, discret=True)

    def test_les_autres_fournisseurs_ne_sont_pas_relus_seuls(self):
        self.tache(6, fournisseur="grok")
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            self.assertEqual(runner.recolter_a_verifier("grok"), [])
        lire.assert_not_called()

    def test_pendant_une_generation_on_ne_relit_pas(self):
        self.tache(3)
        self.tache(7, statut="en_cours")
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            self.assertEqual(runner.recolter_a_verifier("dreamina"), [])
        lire.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class TestArretAvantEnvoi(unittest.TestCase):
    """Un arrêt pendant que la vidéo attend sa place ne la fait pas croire envoyée."""

    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Le pote de mon frère")

    def tache(self, envoye):
        return db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
            " origine, statut, envoye, cree_le) VALUES (?, 'video', 9, 'Video scene 9',"
            " 'dreamina', 'auto', 'auto', 'en_cours', ?, ?)",
            (self.pid, envoye, db.maintenant()),
        )

    def statut(self, tid):
        return db.q1("SELECT statut FROM taches WHERE id=?", (tid,))["statut"]

    def test_rien_parti_la_tache_reprend_sa_place(self):
        tid = self.tache(envoye=0)
        runner.recuperer_apres_plantage()
        self.assertEqual(self.statut(tid), "en_attente")

    def test_parti_la_tache_est_a_verifier(self):
        tid = self.tache(envoye=1)
        runner.recuperer_apres_plantage()
        self.assertEqual(self.statut(tid), "a_verifier")

    def test_dreamina_note_l_envoi_avant_le_clic(self):
        from videroo.adapters import dreamina
        self.assertTrue(dreamina.AdaptateurDreamina.MARQUE_ENVOI)
        import inspect
        source = inspect.getsource(dreamina.AdaptateurDreamina.generer)
        self.assertLess(source.index("ctx.sur_envoi()"), source.index("submit-button"))


class TestAffichageEnCalcul(unittest.TestCase):
    """Une vidéo envoyée, pas encore prête, n'est pas « à vérifier » par l'utilisateur."""

    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Le pote de mon frère")

    def tache(self, envoye):
        return db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
            " origine, statut, envoye, message, cree_le) VALUES (?, 'video', 9, 'Video scene 9',"
            " 'dreamina', 'auto', 'auto', 'a_verifier', ?, 'pas encore prête', ?)",
            (self.pid, envoye, db.maintenant()))

    def test_envoyee_elle_est_en_calcul_sans_bouton(self):
        tid = self.tache(1)
        etat = services._etat_element(self.pid, "video", 9, False, {})
        self.assertEqual(etat["etat"], "en_calcul")
        self.assertEqual(etat["tache_id"], tid)
        self.assertIn("Rien à faire", etat["message"])

    def test_jamais_envoyee_elle_reste_a_verifier(self):
        self.tache(0)
        etat = services._etat_element(self.pid, "video", 9, False, {})
        self.assertEqual(etat["etat"], "a_verifier")

    def test_la_page_sait_afficher_cet_etat(self):
        from pathlib import Path
        page = (Path(services.__file__).parent / "templates" / "atelier.html").read_text()
        self.assertIn("en_calcul:", page)
        self.assertIn("e.etat === 'en_calcul'", page)
        style = (Path(services.__file__).parent / "static" / "style.css").read_text()
        self.assertIn("[hidden]{display:none !important}", style)
