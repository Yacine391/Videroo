"""Diction ratée : la vidéo est redemandée UNE fois, prononciation renforcée.

29 novembre 2026, partie 11 du Mariage forcé : la scène 1 arrive à 71 %
(« T'as menti » entendu « Amantus », « en face » entendu « en passe »).
Décision de Yacine : « relance la génération en étant plus dur sur les
prononciations quand ça rate ». Désormais :

- la chaîne automatique redemande la vidéo une fois, avec une consigne qui cite
  les mots mal dits ;
- jamais deux fois (garde-fou en base), jamais après une régénération manuelle ;
- la meilleure des deux prises reste en place, l'autre est gardée à côté ;
- si la reprise n'aboutit pas, la première prise est remise et la chaîne continue.
"""
import json
import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import condense, db, diction, reglages, runner, services

REPLIQUES = ["T’as menti sur mon mari, maintenant tu viens habiter en face ?",
             "J’ai pris un appart, Nour. Redescends."]
CONSTAT = {"etat": "a_revoir", "score": 0.714, "en_trop": [],
           "deformes": [{"voulu": "menti", "entendu": "amantus"},
                        {"voulu": "face", "entendu": "passe"},
                        {"voulu": "appart", "entendu": "napa"}]}


class _Socle(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        reglages.definir("diction_reprise", True)
        self.pid = services.creer_projet("Le mariage forcé")
        db.exec1("UPDATE projets SET pipeline=1, pipeline_mode='auto', statut='valide'"
                 " WHERE id=?", (self.pid,))
        self.sid = db.exec1(
            "INSERT INTO scenes (projet_id, numero, titre, duree, dialogues, prompt_video,"
            " prompt_video_court) VALUES (?, 1, 'En face', 10, ?, ?, ?)",
            (self.pid, json.dumps([{"texte": r} for r in REPLIQUES]),
             "ACTION : elle parle.", "VOIX : nette.\nACTION : elle parle."),
        )
        self.cible = runner.chemin_attendu(self.pid, "video", self.sid)
        self.cible.parent.mkdir(parents=True, exist_ok=True)
        self.cible.write_bytes(b"premiere prise" * 200)
        db.exec1("UPDATE scenes SET video_path=? WHERE id=?", (str(self.cible), self.sid))
        self.premiere = self.tache("auto", "termine")
        for nom in ("controles_avant_lancement", "_enregistrer_resultat_existant", "planifier"):
            p = mock.patch.object(runner, nom)
            setattr(self, nom, p.start())
            self.addCleanup(p.stop)

    def tache(self, origine, statut, envoye=1, **colonnes):
        tid = db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
            " origine, statut, envoye, cree_le) VALUES (?, 'video', ?, 'Video scene 1',"
            " 'dreamina', 'auto', ?, ?, ?, ?)",
            (self.pid, self.sid, origine, statut, envoye, db.maintenant()),
        )
        for nom, valeur in colonnes.items():
            db.exec1(f"UPDATE taches SET {nom}=? WHERE id=?", (valeur, tid))
        return tid

    def reprise(self):
        return db.q1("SELECT * FROM taches WHERE projet_id=? AND origine='diction'", (self.pid,))


class TestLaConsigne(unittest.TestCase):
    def test_elle_cite_les_mots_rates_tels_qu_ils_sont_ecrits(self):
        texte = diction.consigne_renforcee(REPLIQUES, CONSTAT)
        for mot in ("« menti »", "« face »", "« appart »"):
            self.assertIn(mot, texte)
        self.assertNotIn("« mari »", texte)

    def test_les_accents_et_apostrophes_sont_rendus(self):
        detail = {"deformes": [{"voulu": "eviter"}, {"voulu": "repondu"}]}
        mots = diction.mots_a_soigner(["On va pas s’éviter.", "Elle t’a répondu."], detail)
        self.assertEqual(mots, ["éviter", "répondu"])

    def test_des_mots_en_trop_interdisent_tout_ajout(self):
        texte = diction.consigne_renforcee(REPLIQUES, {"deformes": [], "en_trop": ["he"]})
        self.assertIn("aucun mot hors des guillemets", texte)


class TestLaReprisePart(_Socle):
    def test_diction_ratee_une_reprise_est_mise_en_file(self):
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        t = self.reprise()
        self.assertEqual(t["statut"], "en_attente")
        self.assertIn("« menti »", t["consigne"])
        self.assertAlmostEqual(t["score_avant"], 0.714)
        # La première prise n'est pas effacée : elle est mise de côté.
        self.assertFalse(self.cible.exists())
        self.assertTrue(Path(t["remplace"]).exists())

    def test_diction_correcte_rien_ne_part(self):
        runner.apres_diction(self.pid, self.sid, {"etat": "ok", "score": 0.95})
        self.assertIsNone(self.reprise())
        self.assertTrue(self.cible.exists())

    def test_reglage_eteint_rien_ne_part(self):
        reglages.definir("diction_reprise", False)
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertIsNone(self.reprise())

    def test_jamais_deux_reprises(self):
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        db.exec1("UPDATE taches SET statut='termine', solde=1 WHERE origine='diction'")
        self.cible.write_bytes(b"reprise" * 200)
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertEqual(len(db.q("SELECT id FROM taches WHERE origine='diction'")), 1)
        self.assertTrue(self.cible.exists())

    def test_la_base_interdit_une_seconde_reprise(self):
        self.tache("diction", "echec")
        with self.assertRaises(Exception):
            self.tache("diction", "en_attente")

    def test_une_video_refaite_a_la_main_ne_repart_pas_seule(self):
        self.tache("manuel", "termine")
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertIsNone(self.reprise())

    def test_chaine_arretee_en_cours_de_route_rien_ne_part(self):
        db.exec1("UPDATE projets SET pipeline=0 WHERE id=?", (self.pid,))
        db.exec1("INSERT INTO scenes (projet_id, numero, titre) VALUES (?, 2, 'suite')",
                 (self.pid,))
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertIsNone(self.reprise())

    def test_derniere_video_de_l_episode_la_chaine_se_rallume(self):
        db.exec1("UPDATE projets SET pipeline=0 WHERE id=?", (self.pid,))
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertIsNotNone(self.reprise())
        self.assertEqual(db.q1("SELECT pipeline FROM projets WHERE id=?", (self.pid,))[0], 1)

    def test_refus_a_la_mise_en_file_la_video_reste_en_place(self):
        self.controles_avant_lancement.side_effect = runner.GenerationRefusee("pas d'illimité")
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertIsNone(self.reprise())
        self.assertTrue(self.cible.exists())


class TestLePromptDeLaReprise(_Socle):
    def contexte(self, tache):
        with mock.patch.object(runner, "pieces_jointes_video", return_value=[]):
            return runner.construire_contexte(tache, self.cible)

    def test_la_consigne_est_ajoutee_au_prompt_envoye(self):
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        court = self.contexte(self.reprise()).extras["prompt_court"]
        self.assertTrue(court.startswith("VOIX : nette."))
        self.assertIn("DICTION RENFORCÉE", court)
        self.assertLessEqual(len(court), condense.BUDGET)

    def test_la_premiere_generation_n_a_pas_de_consigne(self):
        t = db.q1("SELECT * FROM taches WHERE id=?", (self.premiere,))
        self.assertNotIn("DICTION RENFORCÉE", self.contexte(t).extras["prompt_court"])

    def test_un_prompt_deja_plein_est_resserre_pour_tenir(self):
        long = "RÈGLES : x.\n" + "\n".join(f"DÉTAIL {i} : " + "mot " * 40 for i in range(40))
        db.exec1("UPDATE scenes SET prompt_video=?, prompt_video_court=? WHERE id=?",
                 (long, "a" * condense.BUDGET, self.sid))
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        court = self.contexte(self.reprise()).extras["prompt_court"]
        self.assertIn("DICTION RENFORCÉE", court)
        self.assertLessEqual(len(court), condense.BUDGET)

    def test_la_suivante_est_preparee_avec_sa_consigne(self):
        autre = db.exec1("INSERT INTO scenes (projet_id, numero, titre) VALUES (?, 2, 'b')",
                         (self.pid,))
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        with mock.patch.object(runner, "pieces_jointes_video", return_value=[]):
            ctx = runner.contexte_de_la_suivante("dreamina", self.pid, autre)
        self.assertIn("DICTION RENFORCÉE", ctx.extras["prompt_court"])


class TestLaMeilleureDesDeux(_Socle):
    def arrivee(self, score, etat):
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.ancien = Path(self.reprise()["remplace"])
        self.cible.write_bytes(b"reprise" * 300)
        db.exec1("UPDATE taches SET statut='termine' WHERE origine='diction'")
        runner.apres_diction(self.pid, self.sid, {"etat": etat, "score": score})

    def test_reprise_meilleure_elle_reste(self):
        self.arrivee(0.93, "ok")
        self.assertTrue(self.cible.read_bytes().startswith(b"reprise"))
        self.assertTrue(self.ancien.exists())
        self.assertEqual(self.reprise()["solde"], 1)

    def test_reprise_moins_bonne_la_premiere_revient(self):
        self.arrivee(0.50, "a_revoir")
        self.assertTrue(self.cible.read_bytes().startswith(b"premiere prise"))
        gardees = list(self.cible.parent.glob("*_remplace_reprise50_*"))
        self.assertEqual(len(gardees), 1)
        self._enregistrer_resultat_existant.assert_called_once()

    def test_toujours_a_revoir_plus_rien_ne_repart(self):
        self.arrivee(0.80, "a_revoir")
        self.assertEqual(len(db.q("SELECT id FROM taches WHERE origine='diction'")), 1)
        self.assertEqual(
            db.q1("SELECT COUNT(*) FROM taches WHERE statut='en_attente'")[0], 0)


class TestLaReprisePerdue(_Socle):
    def perdue(self, statut, envoye=1):
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        db.exec1("UPDATE taches SET statut=?, envoye=? WHERE origine='diction'", (statut, envoye))
        return runner.restaurer_reprises_diction_perdues("dreamina")

    def test_echec_la_premiere_prise_est_remise(self):
        self.assertEqual(len(self.perdue("echec")), 1)
        self.assertTrue(self.cible.read_bytes().startswith(b"premiere prise"))
        self.planifier.assert_called_with(self.pid)

    def test_jamais_partie_la_premiere_prise_est_remise(self):
        self.perdue("a_verifier", envoye=0)
        self.assertTrue(self.cible.exists())

    def test_envoyee_et_attendue_on_ne_touche_a_rien(self):
        self.assertEqual(self.perdue("a_verifier"), [])
        self.assertFalse(self.cible.exists())

    def test_en_file_on_ne_touche_a_rien(self):
        runner.apres_diction(self.pid, self.sid, CONSTAT)
        self.assertEqual(runner.restaurer_reprises_diction_perdues("dreamina"), [])
        self.assertFalse(self.cible.exists())


if __name__ == "__main__":
    unittest.main()
