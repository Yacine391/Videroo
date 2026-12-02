"""Contrôle de diction : comparer ce qu'on entend aux répliques, sans rien relancer.

Les exemples viennent des vraies vidéos du 27 novembre 2026 (« Le pote de mon
frère », scènes 1 et 3), transcrites par Whisper.
"""
import unittest
from unittest import mock

import tests
from videroo import condense, db, diction, services


class TestComparer(unittest.TestCase):
    def test_scene_1_mots_deformes(self):
        r = diction.comparer(
            ["C'est mon mug, ça.", "Il y avait ton prénom dessus ?",
             "Y a du rose, j'pensais que ça suffisait."],
            "C'est mon moque ça ! Y avait ton prénom dessus ? Y a du pro je pensais que ça suisse.")
        voulus = [d["voulu"] for d in r["deformes"]]
        self.assertEqual(voulus, ["mug", "rose", "suffisait"])
        self.assertEqual(r["deformes"][0]["entendu"], "moque")
        self.assertLess(r["score"], 0.85)

    def test_scene_3_mots_inventes(self):
        r = diction.comparer(
            ["J'ai quand même le droit de parler.", "T'as pas à traîner avec mes potes.",
             "Mehdi, tranquille. On a dit trois mots."],
            "J'ai quand même le droit de parler, mais non, c'est qu'est-ce. T'as pas à traver "
            "avec mes potes. Meride, tranquille, on a dit trois mots.")
        self.assertIn("traver", [d["entendu"] for d in r["deformes"]])
        self.assertTrue(r["en_trop"])
        self.assertLess(r["score"], 0.85)

    def test_bien_dit_malgre_l_orthographe_de_whisper(self):
        r = diction.comparer(
            ["Et ce soir, tu rentres direct.", "Je finis à dix-neuf heures.",
             "Boutique, maison. Pas de détour.", "Il a capté ?", "Mehdi, t'as vu ?"],
            "Et ce soir tu rentres directe. J'finis à 19h. Boutique, maison, pas de détours. "
            "Il a capter ? Médi, tu as vu ?")
        self.assertEqual(r["deformes"], [])
        self.assertEqual(r["en_trop"], [])
        self.assertEqual(r["score"], 1.0)

    def test_les_petits_mots_ne_comptent_pas(self):
        r = diction.comparer(["Y a du rose."], "Il y a du rose.")
        self.assertEqual(r["score"], 1.0)

    def test_silence_total(self):
        r = diction.comparer(["Passe-moi Inaya."], "")
        self.assertEqual(r["score"], 0.0)


class TestControle(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Le pote de mon frère")
        dossier = db.dossier_projet(self.pid)
        self.video = tests.fabriquer_image_test(f"{dossier}/scenes/scene-01_video.png")
        self.sid = db.exec1(
            "INSERT INTO scenes (projet_id, numero, titre, duree, dialogues, video_path)"
            " VALUES (?, 1, 'MON MUG', 8, ?, ?)",
            (self.pid, '[{"texte": "C\'est mon mug, ça."}]', self.video))

    def scene(self):
        return db.q1("SELECT * FROM scenes WHERE id=?", (self.sid,))

    def test_eteint_par_defaut_rien_ne_tourne(self):
        with mock.patch.object(diction.threading, "Thread") as fil:
            diction.controler_plus_tard(self.pid, self.sid)
        fil.assert_not_called()

    def test_mal_dit_la_scene_est_marquee_a_revoir(self):
        with mock.patch.object(diction, "transcrire", return_value="C'est mon moque ça"):
            r = diction.controler(self.pid, self.sid)
        self.assertEqual(r["etat"], "a_revoir")
        self.assertIn("« mug » entendu « moque »", diction.constat(self.scene()))
        # un avis seulement : aucune tâche créée, la vidéo reste rattachée
        self.assertIsNone(db.q1("SELECT id FROM taches WHERE projet_id=?", (self.pid,)))
        self.assertEqual(self.scene()["video_path"], self.video)

    def test_bien_dit_pas_de_constat(self):
        with mock.patch.object(diction, "transcrire", return_value="C'est mon mug, ça."):
            r = diction.controler(self.pid, self.sid)
        self.assertEqual(r["etat"], "ok")
        self.assertEqual(diction.constat(self.scene()), "")

    def test_meme_fichier_pas_de_seconde_transcription(self):
        with mock.patch.object(diction, "transcrire", return_value="C'est mon mug") as t:
            diction.controler(self.pid, self.sid)
            diction.controler(self.pid, self.sid)
        self.assertEqual(t.call_count, 1)

    def test_whisper_absent_c_est_dit_sans_rien_casser(self):
        with mock.patch.object(diction, "chemin_whisper", return_value=""):
            r = diction.controler(self.pid, self.sid)
        self.assertEqual(r["etat"], "indisponible")
        self.assertEqual(diction.constat(self.scene()), "")


class TestConsigneVoix(unittest.TestCase):
    """La consigne qui faisait avaler les mots ne revient pas."""

    def test_la_consigne_demande_des_mots_entiers(self):
        v = condense.CONSIGNE_VOIX.lower()
        self.assertIn("chaque mot dit en entier", v)
        self.assertIn("plus personne ne parle", v)
        for interdit in ("mots liés", "contractions", "ni syllabé", "débit vivant"):
            self.assertNotIn(interdit, v)

    def test_seule_la_ligne_voix_change(self):
        court = "RÈGLES : x.\nVOIX : débit vivant, mots liés.\nDURÉE : 7 s.\nMEHDI — « Boutique, maison. »"
        neuf = condense.avec_consigne_voix(court).split("\n")
        self.assertEqual(neuf[1], condense.CONSIGNE_VOIX)
        self.assertEqual([neuf[0]] + neuf[2:], ["RÈGLES : x.", "DURÉE : 7 s.",
                                                 "MEHDI — « Boutique, maison. »"])


if __name__ == "__main__":
    unittest.main()


class TestApprendreDesVideos(unittest.TestCase):
    """Un mot mal dit deux fois est signalé avant l'envoi de la scène suivante."""

    def setUp(self):
        tests.reinitialiser()

    def rate(self, replique, entendu):
        diction.retenir([replique], diction.comparer([replique], entendu))

    def test_un_seul_echec_ne_suffit_pas(self):
        self.rate("T'as pas à traîner avec mes potes.", "T'as pas à traver avec mes potes.")
        self.assertEqual(diction.risques(["Faut pas traîner."]), [])

    def test_deux_echecs_le_mot_est_signale_avec_ce_qu_on_entend(self):
        self.rate("T'as pas à traîner avec mes potes.", "T'as pas à traver avec mes potes.")
        self.rate("T'as pas à traîner avec mes potes.", "T'as pas à travailler avec mes potes.")
        alertes = diction.risques(["Faut pas traîner, Inaya."])
        self.assertEqual(len(alertes), 1)
        self.assertIn("« trainer » : mal dit 2 fois sur 2", alertes[0])
        self.assertIn("travailler", alertes[0])
        self.assertEqual(diction.risques(["Mes potes arrivent."]), [])  # « potes » a été bien dit

    def test_un_mot_souvent_bien_dit_n_est_pas_signale(self):
        for _ in range(2):
            self.rate("C'est mon mug.", "C'est mon moque.")
        for _ in range(3):
            self.rate("C'est mon mug.", "C'est mon mug.")
        self.assertEqual(diction.risques(["Ton mug."]), [])

    def test_le_controle_d_une_video_alimente_l_apprentissage(self):
        pid = services.creer_projet("Le pote de mon frère")
        video = tests.fabriquer_image_test(f"{db.dossier_projet(pid)}/scenes/scene-01_video.png")
        sid = db.exec1(
            "INSERT INTO scenes (projet_id, numero, titre, duree, dialogues, video_path)"
            " VALUES (?, 1, 'MUG', 8, ?, ?)", (pid, '[{"texte": "C\'est mon mug, ça."}]', video))
        with mock.patch.object(diction, "transcrire", return_value="C'est mon moque ça"):
            diction.controler(pid, sid)
        ligne = db.q1("SELECT * FROM diction_mots WHERE mot='mug'")
        self.assertEqual((ligne["dits"], ligne["rates"], ligne["entendu"]), (1, 1, "moque"))
