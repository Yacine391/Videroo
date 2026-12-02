"""Un onglet Grok figé ne doit plus jamais bloquer la chaîne.

Incident du 1er décembre 2026, projet 62, scène 7 « ELLE GAGNE ». Le prompt est
parti à 14:27:08 ; chez Grok la vidéo était prête en 3 min 51 s (video23.mp4,
dans sa réponse). Mais l'onglet piloté par Videroo avait perdu le fil en direct :
deux heures plus tard il affichait encore « Travaille depuis 112 min — Creating
video ». Trois fautes en ont découlé :

  14:42:08  « Aucune vidéo détectée après 900 s » : on a regardé l'onglet figé
            pendant quinze minutes sans jamais le relire ;
  16:16:38  « Récupérer » a relu ce même onglet SANS le recharger (même adresse),
            et la dernière vidéo qu'il montrait était celle de la scène 6 ;
  ensuite   la scène suivante aurait attendu derrière ce faux « travaille encore ».

Relire la page ne renvoie rien à Grok et ne coûte aucun crédit.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import config
from videroo.adapters import grok, navigateur


class PageReutilisee:
    def __init__(self, url):
        self.url = url
        self.rechargements = 0
        self.allers = []

    @staticmethod
    def is_closed():
        return False

    @staticmethod
    def evaluate(_):
        return 1

    def reload(self, **_):
        self.rechargements += 1

    def goto(self, url, **_):
        self.allers.append(url)
        self.url = url


class TestOngletReutiliseRelu(unittest.TestCase):
    CHAT = "https://grok.com/project/p?chat=c"

    def _session(self, page):
        session = navigateur.SessionNavigateur()
        session._contextes = {"grok-x": object()}
        session._pages = {("grok-x", "grok"): page}
        session._ouvrir = lambda *a, **k: self.fail("ne doit pas rouvrir")
        return session

    def test_un_onglet_deja_ouvert_sur_le_chat_est_recharge_quand_on_le_demande(self):
        page = PageReutilisee(self.CHAT)
        rendue = self._session(page)._page("grok", self.CHAT, "grok-x", recharger=True)
        self.assertIs(rendue, page)
        self.assertEqual(page.rechargements, 1, "l'onglet figé doit être relu")

    def test_sans_demande_rien_ne_change(self):
        page = PageReutilisee(self.CHAT)
        self._session(page)._page("grok", self.CHAT, "grok-x")
        self.assertEqual(page.rechargements, 0)

    def test_un_onglet_ailleurs_est_ramene_au_chat_sans_double_chargement(self):
        page = PageReutilisee("https://grok.com/autre")
        self._session(page)._page("grok", self.CHAT, "grok-x", recharger=True)
        self.assertEqual(page.allers, [self.CHAT])
        self.assertEqual(page.rechargements, 0)


class PageFigee:
    """L'onglet de Videroo : il ne montre la réponse de Grok qu'après rechargement."""

    def __init__(self):
        self.rechargements = 0

    @staticmethod
    def is_closed():
        return False

    def reload(self, **_):
        self.rechargements += 1


class TestAttenteQuiRelitLaPage(unittest.TestCase):
    MARQUEUR = "Série \"le_mariage_force\" — Épisode 11 — scène 7 :"
    AVANT = {"v19", "v20", "v21", "v22"}

    def _attendre(self, page, sources, reponse, delai=6):
        ad = grok.AdaptateurGrok()
        with mock.patch.object(grok.AdaptateurGrok, "_sources_videos",
                               lambda s, p, sel: set(sources(p))), \
             mock.patch.object(grok.AdaptateurGrok, "_videos_de_la_reponse",
                               lambda s, p, m: list(reponse(p))), \
             mock.patch.object(grok.AdaptateurGrok, "_videos_au_depart",
                               lambda s, p, sel, ctx, attente_max=30: set(sources(p))), \
             mock.patch.object(grok.AdaptateurGrok, "_refus_dans_la_reponse",
                               lambda *a, **k: ""), \
             mock.patch.object(grok.AdaptateurGrok, "_moderation_dans_la_reponse",
                               lambda *a, **k: ""), \
             mock.patch.object(grok.AdaptateurGrok, "RELECTURE_APRES", 1), \
             mock.patch.object(grok.AdaptateurGrok, "RELECTURE_TOUTES_LES", 2), \
             mock.patch.object(config, "DELAI_MINIMUM_VIDEO", 0):
            return ad._attendre_video(page, {}, set(self.AVANT), delai, None,
                                      marqueur=self.MARQUEUR)

    def test_la_video_prete_chez_grok_est_vue_apres_relecture(self):
        page = PageFigee()

        def sources(p):
            # Grok n'affiche que les 4 dernières vidéos de la conversation.
            return {"v20", "v21", "v22", "v23"} if p.rechargements else self.AVANT

        def reponse(p):
            return ["v23"] if p.rechargements else []

        self.assertEqual(self._attendre(page, sources, reponse), "video")
        self.assertGreaterEqual(page.rechargements, 1)

    def test_une_ancienne_video_reaffichee_par_la_relecture_n_est_pas_la_notre(self):
        """Après rechargement, la page peut remonter d'autres vieilles vidéos.

        Seule une vidéo posée SOUS notre message compte : un faux succès ne se
        signale pas, c'est le pire des résultats.
        """
        page = PageFigee()

        def sources(p):
            return {"v17", "v18"} | self.AVANT if p.rechargements else self.AVANT

        self.assertEqual(self._attendre(page, sources, lambda p: [], delai=5), "rien")

    def test_avant_le_delai_de_relecture_on_ne_touche_pas_a_la_page(self):
        page = PageFigee()
        ad = grok.AdaptateurGrok()
        suite = iter([self.AVANT] * 2 + [self.AVANT | {"v23"}] * 10)
        dernier = [self.AVANT]

        def sources(_s, _p, _sel):
            dernier[0] = next(suite, dernier[0])
            return set(dernier[0])

        with mock.patch.object(grok.AdaptateurGrok, "_sources_videos", sources), \
             mock.patch.object(grok.AdaptateurGrok, "RELECTURE_APRES", 60), \
             mock.patch.object(config, "DELAI_MINIMUM_VIDEO", 0):
            self.assertEqual(ad._attendre_video(page, {}, set(self.AVANT), 8), "video")
        self.assertEqual(page.rechargements, 0)


class TestRecupererEtEnvoyerRelisentLeChat(unittest.TestCase):
    """« Récupérer » et un nouvel envoi demandent un onglet relu, jamais figé."""

    def _appel_page(self, methode):
        demandes = []

        class Session:
            @staticmethod
            def page(cle, url, profil=None, recharger=False):
                demandes.append(recharger)
                raise RuntimeError("arrêt du test après l'ouverture")

        ctx = mock.Mock()
        ctx.chat_compte = "https://grok.com/project/p?chat=c"
        ctx.serie = "le_mariage_force"
        with mock.patch.object(navigateur, "session", return_value=Session()), \
             mock.patch.object(navigateur, "raison_navigateur", return_value=("x", "y")):
            getattr(grok.AdaptateurGrok(), methode)(ctx)
        return demandes

    def test_recuperer_relit_le_chat(self):
        self.assertEqual(self._appel_page("recuperer"), [True])

    def test_un_envoi_part_d_un_chat_relu(self):
        self.assertEqual(self._appel_page("generer"), [True])


if __name__ == "__main__":
    unittest.main()


class TestFilPasEncoreAffiche(unittest.TestCase):
    """Le 1er décembre 2026, « Récupérer » a lu le chat 9 s après l'avoir ouvert.

    Grok n'avait encore affiché aucun message : « 0 vidéo » est resté stable
    quatre secondes, et l'application a conclu « aucune vidéo dans cette
    conversation » — alors que la vidéo de la scène 7 s'affichait juste après.
    Un fil vide n'est pas un fil chargé.
    """

    def test_zero_video_stable_n_est_pas_un_fil_charge(self):
        lectures = iter([set()] * 5 + [{"v20", "v21", "v22", "v23"}] * 20)
        ctx = mock.Mock()
        with mock.patch.object(grok.AdaptateurGrok, "_sources_videos",
                               lambda s, p, sel: next(lectures)), \
             mock.patch.object(grok.time, "sleep", lambda _s: None):
            vues = grok.AdaptateurGrok()._videos_au_depart(None, {}, ctx, attente_max=30)
        self.assertEqual(vues, {"v20", "v21", "v22", "v23"})


class TestLaChaineRepartApresRecuperation(unittest.TestCase):
    """1er décembre 2026 : « Récupérer » a ramené la vidéo de la scène 7, mais la
    chaîne, pourtant allumée, n'est pas repartie sur la scène 8. Le message
    d'arrêt promettait pourtant qu'elle « repartira d'elle-même dès que cet
    élément sera réglé »."""

    def _projet(self):
        from videroo import db, services

        tests.reinitialiser()
        pid = services.creer_projet("Reprise après récupération")
        services.appliquer_pack(pid, services.analyser_pack(tests.pack_variantes()))
        scene = db.q1("SELECT id FROM scenes WHERE projet_id=? ORDER BY numero", (pid,))
        db.exec1("UPDATE projets SET pipeline=1 WHERE id=?", (pid,))
        return pid, scene["id"]

    def _recuperer(self, pid, scene_id, octets, **options):
        from tests.test_recuperation import AdaptateurQuiRend, SessionDirecte
        from videroo import runner

        with mock.patch.object(runner, "adaptateur", return_value=AdaptateurQuiRend(octets)), \
             mock.patch.object(navigateur, "session", return_value=SessionDirecte()), \
             mock.patch.object(runner, "planifier") as planifier:
            bilan = runner.recuperer_resultat(pid, "image", scene_id, **options)
        return bilan, planifier

    def test_un_recuperer_reussi_relance_la_chaine(self):
        pid, scene_id = self._projet()
        import tempfile

        with tempfile.TemporaryDirectory() as dossier:
            image = Path(dossier) / "s1.png"
            tests.fabriquer_image_test(image, texte="S1")
            octets = image.read_bytes()
        bilan, planifier = self._recuperer(pid, scene_id, octets)
        self.assertTrue(bilan["ok"], bilan["message"])
        planifier.assert_called_once_with(pid)

    def test_un_recuperer_rate_ne_relance_rien(self):
        pid, scene_id = self._projet()
        bilan, planifier = self._recuperer(pid, scene_id, b"")
        self.assertFalse(bilan["ok"])
        planifier.assert_not_called()
