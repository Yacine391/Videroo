"""La place de Dreamina prise n'est pas un échec, et un envoi noté reste noté.

27 novembre 2026 : pendant que Dreamina calculait la scène 6, les scènes 7 et 8
ont attendu leur tour, puis ont été rangées en « échec ». Trois attentes de ce
genre auraient bloqué la chaîne (« 3 tentatives automatiques »), et les remettre
en file à la main les faisait partir après les scènes 9 à 16.

Autre défaut de la même famille : un envoi noté juste avant le clic était effacé
(« rien envoyé ») si la carte n'apparaissait pas — la chaîne aurait renvoyé seule.
"""
import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import db, runner, services
from videroo.adapters import base, navigateur


class _Session:
    """Remplace le fil du navigateur : exécute l'appel sur place."""

    def executer(self, fonction, ctx):
        return fonction(ctx)


class _Adaptateur(base.Adaptateur):
    nom = "factice"
    MARQUE_ENVOI = True

    def __init__(self, generer):
        self._generer = generer

    def generer(self, ctx):
        return self._generer(ctx)


class TestPlaceEtEnvoi(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        navigateur.ARRET.clear()
        runner._derniere_recolte.clear()
        from videroo.adapters import registre
        registre.installer()
        self.pid = services.creer_projet("Le pote de mon frère")
        db.exec1("UPDATE projets SET pipeline=1 WHERE id=?", (self.pid,))
        self.dossier = Path(db.dossier_projet(self.pid))

    def tearDown(self):
        navigateur.ARRET.clear()

    def tache(self, cible_id, statut="en_attente", envoye=1, origine="auto"):
        return db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
            " origine, statut, envoye, cree_le) VALUES (?, 'video', ?, ?, 'dreamina', 'auto',"
            " ?, ?, ?, ?)",
            (self.pid, cible_id, f"Video scene {cible_id}", origine, statut, envoye,
             db.maintenant()),
        )

    def ligne(self, tid):
        return db.q1("SELECT * FROM taches WHERE id=?", (tid,))

    def executer(self, tid, generer):
        cible = self.dossier / "scenes" / "scene-07_video.mp4"

        def contexte(t, chemin):
            return base.ContexteTache(
                projet_id=self.pid, tache_id=t["id"], cible_type="video",
                cible_id=t["cible_id"], libelle=t["libelle"], prompt="p",
                dossier_projet=self.dossier, chemin_sortie=chemin)

        with mock.patch.object(runner, "controles_avant_lancement"), \
                mock.patch.object(runner, "chemin_attendu", return_value=cible), \
                mock.patch.object(runner, "construire_contexte", side_effect=contexte), \
                mock.patch.object(runner, "adaptateur", return_value=_Adaptateur(generer)), \
                mock.patch.object(runner.nav, "session", return_value=_Session()), \
                mock.patch.object(runner.comptes, "a_des_comptes", return_value=False), \
                mock.patch.object(runner, "planifier") as planifier:
            statut = runner.Worker.executer(tid)
        return statut, planifier

    # ---------------------------------------------------------- place prise

    def test_place_prise_la_tache_est_reportee_sans_essai_compte(self):
        tid = self.tache(7)
        statut, planifier = self.executer(tid, lambda ctx: base.ResultatGeneration(
            base.REPORTE, "Dreamina calcule encore une autre vidéo.", rien_envoye=True))
        self.assertEqual(statut, base.REPORTE)
        ligne = self.ligne(tid)
        self.assertEqual(ligne["statut"], "annule")
        self.assertEqual(ligne["envoye"], 0)
        planifier.assert_called_once_with(self.pid)  # même élément, même place

    def test_des_reports_ne_bloquent_jamais_l_element(self):
        for _ in range(5):
            self.tache(7, statut="annule", envoye=0)
        with mock.patch.object(runner, "controles_avant_lancement"), \
                mock.patch.object(runner, "_media_de", side_effect=lambda p, genre, c:
                                  "" if genre == "video" else __file__):
            etat, _ = runner.etat_cible(self.pid, "video", 7)
        self.assertEqual(etat, runner.A_FAIRE)

    def test_l_adaptateur_reporte_quand_la_place_reste_prise(self):
        from videroo.adapters import dreamina
        import inspect
        source = inspect.getsource(dreamina.AdaptateurDreamina.generer)
        bloc = source[source.index("if not libre"):source.index("etapes = self._etapes")]
        self.assertIn("base.REPORTE", bloc)
        self.assertNotIn("base.ECHEC", bloc)

    def test_rien_ne_part_tant_qu_une_video_envoyee_n_est_pas_recuperee(self):
        self.tache(6, statut="a_verifier", envoye=1)
        suivante = self.tache(7)
        self.assertIsNone(runner.Worker.prochaine("dreamina"))
        db.exec1("UPDATE taches SET statut='termine' WHERE cible_id=6")
        self.assertEqual(runner.Worker.prochaine("dreamina")["id"], suivante)

    def test_une_video_jamais_envoyee_ne_retient_pas_la_file(self):
        self.tache(4, statut="a_verifier", envoye=0)
        suivante = self.tache(5)
        self.assertEqual(runner.Worker.prochaine("dreamina")["id"], suivante)

    def test_a_faire_veut_dire_que_la_mise_en_file_accepte(self):
        """Tâche auto « à vérifier » jamais envoyée : l'élément repart, pour de bon."""
        self.tache(4, statut="a_verifier", envoye=0)
        with mock.patch.object(runner, "controles_avant_lancement"), \
                mock.patch.object(runner, "chemin_attendu",
                                  return_value=self.dossier / "scenes" / "absent.mp4"), \
                mock.patch.object(runner, "_libelle_de", return_value="Video scene 4"), \
                mock.patch.object(runner, "_prompt_de", return_value="p"):
            tid = runner.demander(self.pid, "video", 4, fournisseur="dreamina", mode="auto",
                                  origine="auto")
        self.assertEqual(self.ligne(tid)["statut"], "en_attente")

    def test_envoyee_a_verifier_la_mise_en_file_refuse_toujours(self):
        self.tache(4, statut="a_verifier", envoye=1)
        with mock.patch.object(runner, "controles_avant_lancement"), \
                mock.patch.object(runner, "chemin_attendu",
                                  return_value=self.dossier / "scenes" / "absent.mp4"), \
                mock.patch.object(runner, "_libelle_de", return_value="Video scene 4"), \
                mock.patch.object(runner, "_prompt_de", return_value="p"):
            with self.assertRaises(runner.GenerationRefusee):
                runner.demander(self.pid, "video", 4, fournisseur="dreamina", mode="auto",
                                origine="auto")

    # ------------------------------------------------------ envoi noté

    def test_envoi_note_puis_plantage_reste_envoye(self):
        tid = self.tache(7)

        def generer(ctx):
            ctx.sur_envoi()
            raise RuntimeError("page fermée")

        statut, _ = self.executer(tid, generer)
        ligne = self.ligne(tid)
        self.assertEqual(statut, base.A_VERIFIER)
        self.assertEqual(ligne["envoye"], 1)  # jamais renvoyée seule

    def test_video_encore_en_calcul_la_chaine_reste_en_marche(self):
        """Attente dépassée chez Dreamina : la chaîne ne s'éteint pas, elle relira."""
        tid = self.tache(7)

        def generer(ctx):
            ctx.sur_envoi()
            return base.ResultatGeneration(base.A_VERIFIER, "pas encore prête")

        self.executer(tid, generer)
        self.assertEqual(db.q1("SELECT pipeline FROM projets WHERE id=?", (self.pid,))["pipeline"], 1)
        self.assertEqual([v["id"] for v in runner.videos_en_calcul("dreamina")], [tid])

    def test_envoi_note_sans_carte_reste_envoye(self):
        tid = self.tache(7)

        def generer(ctx):
            ctx.sur_envoi()
            return base.ResultatGeneration(base.A_VERIFIER, "aucune carte")

        self.executer(tid, generer)
        self.assertEqual(self.ligne(tid)["envoye"], 1)

    def test_refus_net_apres_le_clic_redevient_rien_envoye(self):
        tid = self.tache(7)

        def generer(ctx):
            ctx.sur_envoi()
            ctx.envoye = False  # Dreamina a écrit son refus sur la carte
            return base.ResultatGeneration(base.ECHEC, "une à la fois", rien_envoye=True)

        self.executer(tid, generer)
        self.assertEqual(self.ligne(tid)["envoye"], 0)

    def test_arret_avant_envoi_n_est_pas_un_rate(self):
        tid = self.tache(7)
        db.exec1("UPDATE projets SET pipeline=0 WHERE id=?", (self.pid,))

        def generer(ctx):
            raise RuntimeError("Target page, context or browser has been closed")

        statut, planifier = self.executer(tid, generer)
        self.assertEqual(statut, base.REPORTE)
        self.assertEqual(self.ligne(tid)["statut"], "annule")

    def test_plantage_avant_envoi_chaine_en_marche_compte_un_essai(self):
        tid = self.tache(7)
        statut, _ = self.executer(tid, lambda ctx: (_ for _ in ()).throw(RuntimeError("x")))
        self.assertEqual(statut, base.A_VERIFIER)
        self.assertEqual(self.ligne(tid)["envoye"], 0)

    # ------------------------------------------------------ arrêt

    def test_arreter_vide_la_file(self):
        tid = self.tache(7)
        runner.arreter_production(self.pid)
        self.assertEqual(self.ligne(tid)["statut"], "annule")
        self.assertIsNone(runner.Worker.prochaine("dreamina"))

    # ------------------------------------------------------ carte introuvable

    def test_carte_introuvable_trois_fois_rend_la_decision(self):
        tid = self.tache(6, statut="a_verifier", envoye=1)
        db.exec1("UPDATE taches SET recup_introuvable=? WHERE id=?",
                 (runner.INTROUVABLE_MAX, tid))
        self.assertEqual(runner.videos_en_calcul("dreamina"), [])
        with mock.patch.object(runner, "_media_de", return_value=""):
            etat, motif = runner.etat_cible(self.pid, "video", 6)
        self.assertEqual(etat, runner.BLOQUE)
        self.assertIn("aucune génération à ce nom", motif)

    def test_regeneration_en_calcul_l_ancienne_tache_ne_bloque_pas(self):
        self.tache(3, statut="termine", envoye=1)            # ancienne vidéo, mise de côté
        self.tache(3, statut="a_verifier", envoye=1, origine="manuel")  # la nouvelle, chez Dreamina
        with mock.patch.object(runner, "_media_de", return_value=""):
            etat, _ = runner.etat_cible(self.pid, "video", 3)
        self.assertEqual(etat, runner.ATTENTE)

    def test_fichier_disparu_sans_regeneration_reste_une_decision(self):
        self.tache(3, statut="termine", envoye=1)
        with mock.patch.object(runner, "_media_de", return_value=""):
            etat, motif = runner.etat_cible(self.pid, "video", 3)
        self.assertEqual(etat, runner.BLOQUE)
        self.assertIn("n'est plus sur le disque", motif)

    def test_carte_pas_encore_prete_on_attend_toujours(self):
        self.tache(6, statut="a_verifier", envoye=1)
        with mock.patch.object(runner, "_media_de", return_value=""):
            etat, _ = runner.etat_cible(self.pid, "video", 6)
        self.assertEqual(etat, runner.ATTENTE)


class TestAttenteDeLaCarte(unittest.TestCase):
    """« Pas encore prête » et « aucune carte à ce nom » ne sont pas la même chose."""

    def setUp(self):
        tests.reinitialiser()
        navigateur.ARRET.clear()

    def attendre(self, etat):
        from videroo.adapters import dreamina

        class Page:
            url = "https://dreamina.capcut.com/ai-tool/generate?workspace=1"

            def evaluate(self, script, *a):
                return etat

            def wait_for_timeout(self, ms):
                pass

        ctx = base.ContexteTache(projet_id=1, tache_id=1, cible_type="video", cible_id=1,
                                 libelle="Video scene 6", prompt="p", dossier_projet=Path("."),
                                 chemin_sortie=Path("scene-06_video.mp4"))
        import itertools
        horloge = itertools.chain([0, 0, 1], itertools.repeat(10 ** 9))
        with mock.patch.object(dreamina.time, "time", side_effect=lambda: next(horloge)):
            return dreamina.AdaptateurDreamina()._attendre(Page(), ctx, "scene-06_image", attente=60)

    def test_aucune_carte(self):
        r = self.attendre({"trouve": False})
        self.assertEqual(r.etat, base.A_VERIFIER)
        self.assertTrue(r.introuvable)

    def test_carte_en_calcul(self):
        r = self.attendre({"trouve": True, "cartes": 1, "src": "", "pct": None})
        self.assertEqual(r.etat, base.A_VERIFIER)
        self.assertFalse(r.introuvable)
        self.assertIn("pas encore prête", r.message)


if __name__ == "__main__":
    unittest.main()


class TestDireOuEnEstDreamina(unittest.TestCase):
    """Pendant l'attente, l'application répète ce que Dreamina écrit sur la carte."""

    def test_file_d_attente(self):
        from videroo.adapters import dreamina
        phrase = dreamina.AdaptateurDreamina._dire_phase(
            {"trouve": True, "en_file": True, "forte_demande": True, "pct": None})
        self.assertIn("file d'attente de Dreamina", phrase)
        self.assertIn("Forte demande", phrase)
        self.assertIn("pas de l'application", phrase)

    def test_calcul(self):
        from videroo.adapters import dreamina
        self.assertEqual(dreamina.AdaptateurDreamina._dire_phase({"pct": 24}),
                         "Dreamina la calcule (24 %).")

    def test_le_message_d_attente_le_dit(self):
        r = TestAttenteDeLaCarte.attendre(
            None, {"trouve": True, "cartes": 1, "src": "", "pct": None, "en_file": True})
        self.assertIn("file d'attente de Dreamina", r.message)
        self.assertIn("pas encore prête", r.message)


class TestPourcentageEnTempsReel(unittest.TestCase):
    """Le % que Dreamina affiche est relevé à chaque regard et montré dans l'atelier."""

    def setUp(self):
        base.AVANCEMENT.clear()

    def test_le_pourcentage_de_la_carte_est_releve(self):
        from videroo.adapters import dreamina
        import itertools

        class Page:
            url = "https://dreamina.capcut.com/ai-tool/generate?workspace=1"

            def evaluate(self, script, *a):
                return {"trouve": True, "cartes": 1, "src": "", "pct": 37}

            def wait_for_timeout(self, ms):
                pass

        ctx = base.ContexteTache(projet_id=1, tache_id=77, cible_type="video", cible_id=1,
                                 libelle="Video scene 6", prompt="p", dossier_projet=Path("."),
                                 chemin_sortie=Path("scene-06_video.mp4"))
        horloge = itertools.chain([0, 0, 1], itertools.repeat(10 ** 9))
        with mock.patch.object(dreamina.time, "time", side_effect=lambda: next(horloge)):
            dreamina.AdaptateurDreamina()._attendre(Page(), ctx, "scene-06_image")
        self.assertEqual(base.AVANCEMENT[77]["pct"], 37)
        self.assertEqual(base.AVANCEMENT[77]["phase"], "calcul")

    def test_un_releve_trop_vieux_n_est_plus_affiche(self):
        base.noter_avancement(5, "calcul", 50)
        self.assertEqual(base.avancement(5)["pct"], 50)
        base.AVANCEMENT[5]["vu"] -= 3600
        self.assertIsNone(base.avancement(5))

    def test_la_page_affiche_le_pourcentage(self):
        page = (Path(services.__file__).parent / "templates" / "atelier.html").read_text()
        self.assertIn("av.pct + ' %", page)
        self.assertIn("av.phase === 'file'", page)
