"""Refus de modération : le lire, le dire, ne rien prendre à sa place.

19 novembre 2026, Secret Pets épisode 9 (projet 46), vidéo de la scène 5.
Grok répond « Blocage modération — […] La génération de scène 5 (Kiki / Juan)
a été refusée par le filtre de contenu. » Videroo attend 900 s une vidéo qui
ne pouvait pas venir, affiche « à vérifier », puis « Récupérer » ramène la
vidéo de la scène 4. Ces tests fixent ce qui doit se passer à la place.
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import db, runner, services
from videroo.adapters import base, chatgpt, grok, selecteurs
from videroo.adapters import navigateur as nav

LIGNE_4 = 'Série "secret_pets" — Épisode 9 — scène 4 :'
LIGNE_5 = 'Série "secret_pets" — Épisode 9 — scène 5 :'
PROMPT_5 = "Animer l’image jointe en 3D verticale 9:16. Kiki parle en premier, médium brillant."
REFUS_GROK = (
    "La génération de scène 5 (Kiki / Juan) a été refusée par le filtre de "
    "contenu. Règles du pipeline : pas de retry pour contourner la modération."
)


def fil_grok(reponse_5: str, video_5: str = "") -> str:
    """Le fil de l'agent Grok, colonne étroite comme sur grok.com."""
    return f"""<!doctype html><html><body><main style="width:420px">
<div><p>{LIGNE_4}</p><p>Animer l’image jointe. Juan parle.</p></div>
<div><p>Voici video4.</p><video src="https://assets.grok.com/scene-4.mp4"></video></div>
<div><p>{LIGNE_5}</p><p>{PROMPT_5}</p><p>Durée : 6 s. UNE SEULE génération.</p></div>
<div>{reponse_5}{video_5}</div>
</main></body></html>"""


REPONSE_REFUS = (
    "<p>Réflexion : 54s</p><h2>Blocage modération — Episode 9 scène 5</h2>"
    f"<p>{REFUS_GROK}</p><ul><li>Durée 6 s · video5 non créé</li></ul>"
)


class Navigateur(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
            cls._pw = sync_playwright().start()
            try:
                cls._navigateur = cls._pw.chromium.launch(channel="chrome", headless=True)
            except Exception:
                cls._navigateur = cls._pw.chromium.launch(headless=True)
        except Exception as exc:  # pas de navigateur sur cette machine
            raise unittest.SkipTest(f"navigateur indisponible : {exc}")
        cls.page = cls._navigateur.new_page()

    @classmethod
    def tearDownClass(cls):
        cls._navigateur.close()
        cls._pw.stop()


def contexte_grok(**extras) -> base.ContexteTache:
    sortie = Path(tempfile.mkdtemp()) / "scene-05_video.mp4"
    return base.ContexteTache(
        projet_id=1, tache_id=1, cible_type="video", cible_id=5, libelle="Video scene 5",
        prompt=PROMPT_5, dossier_projet=sortie.parent, chemin_sortie=sortie,
        serie="secret_pets", episode=9, duree=6, chat_compte="https://grok.com/c/abc",
        extras={"scene_numero": 5, **extras},
    )


class TestGrokLitLeRefusDeModeration(Navigateur):
    def setUp(self):
        self.sel = selecteurs.charger()["grok"]
        self.ad = grok.AdaptateurGrok()
        self.ctx = contexte_grok(message_envoye=f"{LIGNE_5}\n\n{PROMPT_5}\n\nDurée : 6 s. UNE SEULE génération.")

    def test_le_refus_du_19_novembre_est_lu_et_cite(self):
        self.page.set_content(fil_grok(REPONSE_REFUS))
        cite = self.ad._moderation_dans_la_reponse(self.page, self.sel, LIGNE_5, self.ctx)
        self.assertIn("refusée par le filtre de contenu", cite)
        self.assertNotIn("Animer", cite, "notre prompt n'est pas cité")

    def test_ce_n_est_pas_un_refus_de_quota(self):
        """Pas de bascule de compte pour contourner une modération."""
        self.page.set_content(fil_grok(REPONSE_REFUS))
        self.assertEqual(self.ad._refus_dans_la_reponse(self.page, self.sel, LIGNE_5, self.ctx), "")

    def test_une_video_dans_la_reponse_prime(self):
        self.page.set_content(fil_grok(REPONSE_REFUS, '<video src="https://assets.grok.com/scene-5.mp4"></video>'))
        self.assertEqual(self.ad._moderation_dans_la_reponse(self.page, self.sel, LIGNE_5, self.ctx), "")

    def test_tant_que_grok_travaille_on_ne_conclut_pas(self):
        self.page.set_content(fil_grok("<p>Travaille depuis 30 s</p>" + REPONSE_REFUS))
        self.assertEqual(self.ad._moderation_dans_la_reponse(self.page, self.sel, LIGNE_5, self.ctx), "")

    def test_une_replique_de_notre_prompt_n_est_pas_un_refus(self):
        prompt = "Kiki crie : « Ta vidéo a été refusée par le filtre de contenu ! »"
        ctx = contexte_grok(message_envoye=f"{LIGNE_5}\n\n{prompt}")
        self.page.set_content(fil_grok("<p>Je lance video5.</p>").replace(PROMPT_5, prompt))
        self.assertEqual(self.ad._moderation_dans_la_reponse(self.page, self.sel, LIGNE_5, ctx), "")

    def test_un_vieux_refus_sous_l_ancien_message_ne_compte_pas(self):
        """Renvoi explicite de la scène 5 : tant que le NOUVEAU message n'est pas
        affiché, le refus d'avant n'est pas la réponse."""
        self.page.set_content(fil_grok(REPONSE_REFUS))
        self.ctx.extras["occurrences_avant"] = self.ad._occurrences(self.page, LIGNE_5)
        self.assertEqual(self.ad._moderation_dans_la_reponse(self.page, self.sel, LIGNE_5, self.ctx), "")

    def test_recuperer_ne_ramene_pas_la_video_de_la_scene_4(self):
        self.page.set_content(fil_grok(REPONSE_REFUS))
        ctx = contexte_grok()
        page = self.page

        class Session:
            @staticmethod
            def page(*_a, **_k):
                return page

        with mock.patch.object(nav, "session", return_value=Session()), \
             mock.patch.object(grok, "meme_conversation", return_value=True), \
             mock.patch.object(grok.AdaptateurGrok, "_videos_au_depart", return_value=set()), \
             mock.patch.object(grok.AdaptateurGrok, "_choisir_par_image",
                               side_effect=AssertionError("aucune vidéo ne doit être choisie")):
            resultat = self.ad.recuperer(ctx)
        self.assertEqual(resultat.etat, base.ECHEC)
        self.assertIn("refusée par le filtre de contenu", resultat.message)
        self.assertIn("rien à récupérer", resultat.message)
        self.assertTrue(resultat.refus_contenu)
        self.assertFalse(ctx.chemin_sortie.exists(), "la vidéo de la scène 4 n'est pas prise")

    def test_recuperer_prend_toujours_la_video_de_la_reponse(self):
        self.page.set_content(fil_grok("<p>Voici video5.</p>", '<video src="https://assets.grok.com/scene-5.mp4"></video>'))
        ctx = contexte_grok()
        page = self.page

        class Reponse:
            ok, status = True, 200

            @staticmethod
            def body():
                return b"video-5"

        class Session:
            @staticmethod
            def page(*_a, **_k):
                return page

        with mock.patch.object(nav, "session", return_value=Session()), \
             mock.patch.object(grok, "meme_conversation", return_value=True), \
             mock.patch.object(grok.AdaptateurGrok, "_videos_au_depart", return_value=set()), \
             mock.patch.object(type(page.request), "get", lambda _s, adresse: Reponse()
                               if adresse.endswith("scene-5.mp4") else None):
            resultat = self.ad.recuperer(ctx)
        self.assertEqual(resultat.etat, base.TERMINE, resultat.message)
        self.assertEqual(ctx.chemin_sortie.read_bytes(), b"video-5")


class Horloge:
    """Le temps de l'attente, avancé à chaque sommeil : pas de vraie minute perdue."""

    def __init__(self):
        self.t = 1_000_000.0

    def time(self):
        return self.t

    def sleep(self, secondes):
        self.t += secondes


class TestLAttenteSArreteSurLeRefus(unittest.TestCase):
    def _attendre(self, lectures):
        ad = grok.AdaptateurGrok()
        ctx = contexte_grok()
        lues = iter(lectures)
        horloge = Horloge()
        with mock.patch.object(grok, "time", horloge), \
             mock.patch.object(grok, "_page_fermee", return_value=False), \
             mock.patch.object(grok.AdaptateurGrok, "_sources_videos", return_value=set()), \
             mock.patch.object(grok.AdaptateurGrok, "_refus_dans_la_reponse", return_value=""), \
             mock.patch.object(grok.AdaptateurGrok, "_moderation_dans_la_reponse",
                               side_effect=lambda *a, **k: next(lues, "")):
            depart = horloge.time()
            etat = ad._attendre_video(object(), {}, set(), 900, ctx, marqueur=LIGNE_5)
        return etat, ctx, horloge.time() - depart

    def test_refus_lu_deux_fois_de_suite_l_attente_s_arrete_vite(self):
        etat, ctx, duree = self._attendre([REFUS_GROK, REFUS_GROK])
        self.assertEqual(etat, "moderation")
        self.assertEqual(ctx.extras["moderation"], REFUS_GROK)
        self.assertLess(duree, 60, "pas 900 s dans le vide")

    def test_une_lecture_isolee_ne_suffit_pas(self):
        etat, _, _ = self._attendre([REFUS_GROK, "", "", ""])
        self.assertEqual(etat, "rien")


class TestLeRunnerDitVrai(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Épisode 9", "fruits")
        self.scene = db.exec1(
            "INSERT INTO scenes (projet_id, numero, titre, prompt_video, valide)"
            " VALUES (?,?,?,?,1)",
            (self.pid, 5, "Chacun pour soi", PROMPT_5),
        )
        from videroo import fichiers
        image = fichiers.chemin_image_scene(services.projet(self.pid)["dossier"], 5)
        tests.fabriquer_image_test(image)
        db.exec1("UPDATE scenes SET image_path=? WHERE id=?", (str(image), self.scene))
        self.tache = db.exec1(
            "INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur,"
            " mode, origine, statut, envoye, cree_le, message) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (self.pid, "video", self.scene, "Video scene 5", "grok", "auto", "auto",
             "a_verifier", 1, db.maintenant(), "Aucune vidéo détectée après 900 s."),
        )

    def test_recuperer_un_refus_passe_la_tache_en_echec_avec_la_citation(self):
        class LitUnRefus(base.Adaptateur):
            def recuperer(self, ctx):
                return base.ResultatGeneration(
                    base.ECHEC,
                    f"Grok a refusé cette scène (modération) : « {REFUS_GROK} » Aucune "
                    "vidéo n'a été produite : il n'y a rien à récupérer.",
                    instruction="Adapte le prompt vidéo, puis clique « Réessayer ».",
                    refus_contenu=True,
                )

        class SessionDirecte:
            @staticmethod
            def executer(fonction, *args, **kwargs):
                return fonction(*args, **kwargs)

        with mock.patch.object(runner, "adaptateur", return_value=LitUnRefus()), \
             mock.patch.object(nav, "session", return_value=SessionDirecte()):
            bilan = runner.recuperer_resultat(self.pid, "video", self.scene)
        self.assertFalse(bilan["ok"])
        self.assertEqual(bilan["etat"], base.ECHEC)
        ligne = db.q1("SELECT statut, message, envoye FROM taches WHERE id=?", (self.tache,))
        self.assertEqual(ligne["statut"], "echec")
        self.assertEqual(ligne["envoye"], 1, "le prompt était bien parti")
        self.assertIn("refusée par le filtre de contenu", ligne["message"])
        self.assertIn("Réessayer", ligne["message"])
        self.assertEqual(db.q1("SELECT refus_contenu FROM taches WHERE id=?", (self.tache,))["refus_contenu"], 1)
        carte = next(s for s in services.fil_production(self.pid)["scenes"] if s["numero"] == 5)["video"]
        self.assertEqual(carte["etat"], "echec")
        self.assertTrue(carte["refus_contenu"], "la carte ne proposera pas « Récupérer »")
        etat, pourquoi = runner.etat_cible(self.pid, "video", self.scene)
        self.assertEqual(etat, runner.BLOQUE, "aucune relance automatique")
        self.assertIn("modération", pourquoi)


class TestChatGPTLitAussiLaModeration(unittest.TestCase):
    def setUp(self):
        self.sel = selecteurs.charger()["chatgpt"]

    def test_formulations_de_refus(self):
        for refus in (
            "Je ne peux pas créer cette image, car la demande ne respecte pas nos politiques de contenu.",
            "I can't create that image because it violates our content policies.",
            "Cette demande enfreint nos règles d’utilisation.",
        ):
            with self.subTest(refus=refus):
                self.assertTrue(chatgpt.AdaptateurChatGPT._moderation_dans(refus, self.sel))

    def test_une_reponse_ordinaire_n_est_pas_un_refus(self):
        for texte in ("Voici l'image.", "Image créée. Kiki est à gauche, Juan à droite.", ""):
            with self.subTest(texte=texte):
                self.assertEqual(chatgpt.AdaptateurChatGPT._moderation_dans(texte, self.sel), "")

    def test_recuperer_un_refus_de_contenu_ne_prend_rien(self):
        from tests.test_quota_honnete import PageRecuperation
        sortie = Path(tempfile.mkdtemp()) / "scene-05_image.png"
        ctx = base.ContexteTache(
            projet_id=1, tache_id=1, cible_type="image", cible_id=1, libelle="", prompt="",
            dossier_projet=sortie.parent, chemin_sortie=sortie,
            extras={"marqueur": "Kiki et Juan", "autres_marqueurs": []},
        )
        page = PageRecuperation(["blob:scene-4"])

        class Session:
            @staticmethod
            def page(*_a, **_k):
                return page

        reponse = {"texte": "Je ne peux pas créer cette image, car elle ne respecte pas nos politiques de contenu.",
                   "images": []}
        with mock.patch.object(nav, "session", return_value=Session()), \
             mock.patch.object(nav, "present", return_value=None), \
             mock.patch.object(nav, "apres_notre_message", return_value=reponse), \
             mock.patch.object(nav, "octets_de_image", lambda _p, src: src.encode()), \
             mock.patch.object(chatgpt.time, "sleep", lambda _s: None):
            resultat = chatgpt.AdaptateurChatGPT().recuperer(ctx)
        self.assertEqual(resultat.etat, base.ECHEC)
        self.assertIn("politiques de contenu", resultat.message)
        self.assertTrue(resultat.refus_contenu)
        self.assertFalse(sortie.exists())



# ---------------------------------------------------------------------------
# Même jour, même épisode : les images décalées d'une scène.
# La scène 4 a produit deux prises ; la seconde est arrivée pendant que Videroo
# attendait que ChatGPT ait fini, APRÈS le relevé des images présentes. Elle a
# été prise pour la scène 5, 3 s après l'envoi — et tout a glissé d'un cran.
# ---------------------------------------------------------------------------

PROMPT_4 = "Créer une image verticale 9:16 dans le salon de Secret Pets. Kiki est assise au centre."
PROMPT_IMG_5 = "Créer une image verticale 9:16 dans un coin du salon ouvert sur la terrasse."


def fil_chatgpt(reponse_5: str = "") -> str:
    return f"""<!doctype html><html><body><main>
<div><div style="white-space:pre-wrap">{PROMPT_4}</div></div>
<div><div data-testid="generated-image-gallery"><img alt="Image générée" src="blob:scene-4-prise-1"></div></div>
<div><div data-testid="generated-image-gallery"><img alt="Image générée" src="blob:scene-4-prise-2"></div></div>
<div><div style="white-space:pre-wrap">{PROMPT_IMG_5}</div></div>
{reponse_5}
</main></body></html>"""


class TestChatGPTNePrendQueLaReponseANotreMessage(Navigateur):
    MARQUEUR = "dans un coin du salon ouvert sur la terrasse"

    def setUp(self):
        self.sel = selecteurs.charger()["chatgpt"]
        self.ad = chatgpt.AdaptateurChatGPT()

    def test_la_prise_en_retard_de_la_scene_4_est_hors_de_la_reponse(self):
        self.page.set_content(fil_chatgpt())
        self.assertTrue(self.ad._hors_de_notre_reponse(
            self.page, self.sel, "blob:scene-4-prise-2", self.MARQUEUR, [PROMPT_4], PROMPT_IMG_5, 1))

    def test_l_image_sous_notre_message_est_la_bonne(self):
        self.page.set_content(fil_chatgpt(
            '<div><div data-testid="generated-image-gallery">'
            '<img alt="Image générée" src="blob:scene-5"></div></div>'))
        self.assertFalse(self.ad._hors_de_notre_reponse(
            self.page, self.sel, "blob:scene-5", self.MARQUEUR, [PROMPT_4], PROMPT_IMG_5, 1))

    def test_notre_message_pas_encore_affiche_rien_n_est_a_nous(self):
        """Un renvoi : le prompt est déjà là une fois, le nouvel exemplaire pas encore."""
        self.page.set_content(fil_chatgpt(
            '<div><div data-testid="generated-image-gallery">'
            '<img alt="Image générée" src="blob:scene-5-hier"></div></div>'))
        self.assertTrue(self.ad._hors_de_notre_reponse(
            self.page, self.sel, "blob:scene-5-hier", self.MARQUEUR, [PROMPT_4], PROMPT_IMG_5, 2))

    def test_sans_marqueur_on_garde_l_ancien_garde_fou(self):
        self.page.set_content(fil_chatgpt())
        self.assertFalse(self.ad._hors_de_notre_reponse(
            self.page, self.sel, "blob:scene-4-prise-2", "", [], "", 0))


class TestLAttenteDeLImageEcarteLaPriseEnRetard(unittest.TestCase):
    def test_la_prise_en_retard_est_ecartee_et_la_bonne_retenue(self):
        ad = chatgpt.AdaptateurChatGPT()
        horloge = Horloge()
        arrivees = iter(["blob:scene-4-prise-2", None, "blob:scene-5"])
        journal = []

        def contenu_neuf(_page, _sel, deja_vues, _candidate):
            return next(arrivees, None), None

        with mock.patch.object(chatgpt, "time", horloge), \
             mock.patch.object(chatgpt.AdaptateurChatGPT, "_image_au_contenu_neuf",
                               side_effect=contenu_neuf), \
             mock.patch.object(chatgpt.AdaptateurChatGPT, "_hors_de_notre_reponse",
                               side_effect=lambda _p, _s, adresse, *a: adresse != "blob:scene-5"), \
             mock.patch.object(chatgpt.AdaptateurChatGPT, "_empreinte", return_value="e-prise-2"), \
             mock.patch.object(chatgpt.AdaptateurChatGPT, "_refus_dans_la_reponse", return_value=""), \
             mock.patch.object(chatgpt.AdaptateurChatGPT, "_moderation_dans_la_reponse", return_value=""), \
             mock.patch.object(chatgpt.AdaptateurChatGPT, "_repond_encore", return_value=False):
            trouvee, souci = ad._attendre_image(
                object(), {}, ["blob:scene-4-prise-1"], 300, {"e-prise-1"},
                "terrasse", [], "", 1, journal=journal.append,
            )
        self.assertEqual((trouvee, souci), ("blob:scene-5", ""))
        self.assertTrue(any("pas dans la réponse à ce prompt" in m for m in journal))


if __name__ == "__main__":
    unittest.main()
