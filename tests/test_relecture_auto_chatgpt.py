"""Une image ChatGPT sans réponse n'arrête plus la chaîne pendant des heures.

28 novembre 2026, épisode 2 : l'image 7 est partie à 7 h 22, ChatGPT n'a rien
répondu, et à 7 h 29 la chaîne ENTIÈRE s'est mise en attente — y compris les
vidéos des scènes 2 à 6, dont les images étaient là. Personne ne regardait :
quatre heures perdues. Désormais :

- l'application relit la conversation toute seule (une lecture, aucun envoi) ;
- pendant ce temps, l'autre fournisseur continue ;
- si la lecture PROUVE que ChatGPT a fini sans rien produire, le prompt est
  renvoyé UNE fois (décision de Yacine le 28/11/2026) ; une seconde réponse
  vide arrête la chaîne ChatGPT sur cette image et rend la décision.
"""
import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import db, runner, services
from videroo.adapters import base


class _Socle(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        runner._derniere_recolte.clear()
        self.pid = services.creer_projet("Le pote de mon frère")
        db.exec1("UPDATE projets SET pipeline=1, pipeline_mode='auto' WHERE id=?", (self.pid,))

    def tache(self, cible_id=7, statut="a_verifier", envoye=1, fournisseur="chatgpt",
              cible_type="image", mode="auto", origine="auto", **colonnes):
        tid = db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
            " origine, statut, envoye, cree_le) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.pid, cible_type, cible_id, f"Image scene {cible_id}", fournisseur, mode,
             origine, statut, envoye, db.maintenant()),
        )
        for nom, valeur in colonnes.items():
            db.exec1(f"UPDATE taches SET {nom}=? WHERE id=?", (valeur, tid))
        return tid

    def ligne(self, tid):
        return db.q1("SELECT * FROM taches WHERE id=?", (tid,))


class TestEtatDeLImage(_Socle):
    def etat(self):
        with mock.patch.object(runner, "controles_avant_lancement"):
            return runner.etat_cible(self.pid, "image", 7)

    def test_envoyee_sans_reponse_elle_est_suivie_pas_bloquee(self):
        self.tache()
        etat, motif = self.etat()
        self.assertEqual(etat, runner.ATTENTE)
        self.assertIn("relit", motif)

    def test_apres_trop_de_relectures_la_decision_te_revient(self):
        self.tache(relectures=runner.RELECTURES_MAX)
        self.assertEqual(self.etat()[0], runner.BLOQUE)

    def test_en_mode_assiste_rien_ne_change(self):
        self.tache(mode="assiste")
        self.assertEqual(self.etat()[0], runner.BLOQUE)

    def test_une_reponse_vide_prouvee_donne_droit_a_un_renvoi(self):
        self.tache(statut="echec", sans_resultat=1)
        self.assertEqual(self.etat()[0], runner.A_FAIRE)

    def test_le_second_constat_arrete_la_chaine_sur_cette_image(self):
        self.tache(statut="echec", sans_resultat=1)
        self.tache(statut="echec", origine="auto")
        self.assertEqual(self.etat()[0], runner.BLOQUE)

    def test_un_echec_apres_envoi_sans_preuve_reste_bloque(self):
        self.tache(statut="echec")
        self.assertEqual(self.etat()[0], runner.BLOQUE)


class TestUneSeuleGenerationAutomatique(_Socle):
    def refus(self):
        return runner._generation_auto_deja_faite(runner.taches_cible(self.pid, "image", 7))

    def test_une_reponse_vide_prouvee_ne_compte_pas(self):
        self.tache(statut="echec", sans_resultat=1)
        self.assertIsNone(self.refus())

    def test_la_seconde_reponse_vide_compte(self):
        self.tache(statut="echec", sans_resultat=1)
        second = self.tache(statut="echec")
        self.assertEqual(self.refus()["id"], second)

    def test_la_base_interdit_deux_generations_auto_apres_le_renvoi(self):
        self.tache(statut="echec", sans_resultat=1)
        self.tache(statut="echec")
        with self.assertRaises(Exception):
            self.tache(statut="en_attente")

    def test_la_base_laisse_passer_l_unique_renvoi(self):
        self.tache(statut="echec", sans_resultat=1)
        self.tache(statut="en_attente")

    def test_une_image_a_verifier_compte_toujours(self):
        tid = self.tache()
        self.assertEqual(self.refus()["id"], tid)

    def test_une_image_terminee_compte_toujours(self):
        tid = self.tache(statut="termine")
        self.assertEqual(self.refus()["id"], tid)


class TestRelectureAutomatique(_Socle):
    def test_l_image_envoyee_a_verifier_est_relue(self):
        tid = self.tache()
        with mock.patch.object(runner, "recuperer_resultat",
                               return_value={"ok": True, "message": "ok"}) as lire, \
                mock.patch.object(runner, "planifier") as planifier:
            runner.recolter_a_verifier("chatgpt")
        lire.assert_called_once_with(self.pid, "image", 7, discret=True)
        planifier.assert_called_once_with(self.pid)
        self.assertEqual(self.ligne(tid)["relectures"], 1)

    def test_pas_de_relecture_en_rafale(self):
        self.tache()
        with mock.patch.object(runner, "recuperer_resultat",
                               return_value={"ok": False, "message": "pas fini"}) as lire:
            runner.recolter_a_verifier("chatgpt")
            runner.recolter_a_verifier("chatgpt")
        self.assertEqual(lire.call_count, 1)

    def test_chaine_arretee_rien_n_est_relu(self):
        self.tache()
        db.exec1("UPDATE projets SET pipeline=0 WHERE id=?", (self.pid,))
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            self.assertEqual(runner.recolter_a_verifier("chatgpt"), [])
        lire.assert_not_called()

    def test_rien_d_envoye_rien_a_relire(self):
        self.tache(envoye=0)
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            runner.recolter_a_verifier("chatgpt")
        lire.assert_not_called()

    def test_pendant_une_generation_on_ne_relit_pas(self):
        self.tache()
        self.tache(cible_id=8, statut="en_cours")
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            runner.recolter_a_verifier("chatgpt")
        lire.assert_not_called()

    def test_apres_le_plafond_on_ne_relit_plus(self):
        self.tache(relectures=runner.RELECTURES_MAX)
        with mock.patch.object(runner, "recuperer_resultat") as lire:
            runner.recolter_a_verifier("chatgpt")
        lire.assert_not_called()

    def test_une_reponse_vide_prouvee_rend_la_main_a_la_chaine(self):
        tid = self.tache()

        def lecture(*a, **k):
            db.exec1("UPDATE taches SET statut='echec', sans_resultat=1 WHERE id=?", (tid,))
            return {"ok": False, "message": "aucune image"}

        with mock.patch.object(runner, "recuperer_resultat", side_effect=lecture), \
                mock.patch.object(runner, "planifier") as planifier:
            runner.recolter_a_verifier("chatgpt")
        planifier.assert_called_once_with(self.pid)


class TestLaPreuveEstEnregistree(_Socle):
    def lire(self, resultat):
        outil = mock.Mock()
        session = mock.Mock()
        session.executer.return_value = resultat
        with mock.patch.object(runner, "adaptateur", return_value=outil), \
                mock.patch.object(runner, "construire_contexte",
                                  return_value=mock.Mock(extras={}, libelle="Image scene 7")), \
                mock.patch.object(runner, "chemin_attendu", return_value=Path("/nulle/part.png")), \
                mock.patch.object(runner, "_libelle_de", return_value="Image scene 7"), \
                mock.patch.object(runner.nav, "session", return_value=session):
            return runner.recuperer_resultat(self.pid, "image", 7, discret=True)

    def test_reponse_vide_prouvee(self):
        tid = self.tache()
        self.lire(base.ResultatGeneration(base.A_VERIFIER, "aucune image", sans_resultat=True))
        ligne = self.ligne(tid)
        self.assertEqual(ligne["statut"], "echec")
        self.assertEqual(ligne["sans_resultat"], 1)

    def test_second_constat_echec_ordinaire_qui_verrouille(self):
        self.tache(statut="echec", sans_resultat=1)
        tid = self.tache()
        self.lire(base.ResultatGeneration(base.A_VERIFIER, "aucune image", sans_resultat=True))
        ligne = self.ligne(tid)
        self.assertEqual(ligne["statut"], "echec")
        self.assertEqual(ligne["sans_resultat"], 0)
        self.assertIn("deux fois", ligne["message"])
        with mock.patch.object(runner, "controles_avant_lancement"):
            self.assertEqual(runner.etat_cible(self.pid, "image", 7)[0], runner.BLOQUE)

    def test_pas_encore_fini_la_tache_reste_a_verifier(self):
        tid = self.tache()
        self.lire(base.ResultatGeneration(base.A_VERIFIER, "ChatGPT n'a pas fini"))
        ligne = self.ligne(tid)
        self.assertEqual(ligne["statut"], "a_verifier")
        self.assertEqual(ligne["sans_resultat"], 0)

    def test_l_adaptateur_chatgpt_signale_la_reponse_vide(self):
        import inspect
        from videroo.adapters import chatgpt
        source = inspect.getsource(chatgpt)
        vide = source.index("produit aucune image en réponse")
        self.assertIn("sans_resultat=True", source[vide:vide + 400])


class TestLaChaineNeSEteintPlus(_Socle):
    def test_image_chatgpt_envoyee_en_auto_la_chaine_reste_allumee(self):
        t = self.ligne(self.tache())
        self.assertTrue(runner._suivie_automatiquement(t, base.A_VERIFIER, True))

    def test_video_dreamina_comme_avant(self):
        t = self.ligne(self.tache(fournisseur="dreamina", cible_type="video"))
        self.assertTrue(runner._suivie_automatiquement(t, base.A_VERIFIER, True))

    def test_rien_d_envoye_la_chaine_s_arrete_comme_avant(self):
        t = self.ligne(self.tache(envoye=0))
        self.assertFalse(runner._suivie_automatiquement(t, base.A_VERIFIER, False))

    def test_un_autre_fournisseur_s_arrete_comme_avant(self):
        t = self.ligne(self.tache(fournisseur="grok", cible_type="video"))
        self.assertFalse(runner._suivie_automatiquement(t, base.A_VERIFIER, True))


if __name__ == "__main__":
    unittest.main()
