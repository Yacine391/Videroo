"""Grok écrit « Limite de génération vidéo atteinte » : c'est un refus de quota.

19 novembre 2026, le mariage forcé épisode 6 (projet 48). Pour la scène 1 puis
la scène 2, l'agent Grok répond « Limite de génération vidéo atteinte pour le
moment — le moteur a refusé le one-shot de la scène 1 » ; aucun motif ne le
reconnaissait. Videroo attendait 900 s, puis « Récupérer » ramenait une vidéo
de l'épisode 5, la plus proche en image. Ces tests fixent la bonne lecture.
"""
import unittest
from unittest import mock

from tests.test_refus_moderation import Navigateur, contexte_grok
from videroo.adapters import base, grok, selecteurs
from videroo.adapters import navigateur as nav

LIGNE_2 = 'Série "le_mariage_force" — Épisode 9 — scène 5 :'
PROMPT = "Appliquer d’abord le BLOC COMMUN. Plan vertical photoréaliste, même visage."

REPONSE_1 = (
    "<p>Réflexion : 10s</p><p><b>Limite de génération vidéo atteinte</b> pour le "
    "moment — le moteur a refusé le one-shot de la scène 1 (Episode 6).</p>"
    "<p>Prêt côté préparation :</p><ul><li>Dossier créé</li></ul>"
)
REPONSE_2 = (
    "<p>Réflexion : 16s</p><p><b>Limite de génération vidéo toujours active</b> — le "
    "one-shot de la scène 2 (Épisode 6) a encore été refusé.</p><p>État actuel</p>"
    "<ul><li>Scène 1 (précédente) et scène 2 : non enregistrées (quota)</li></ul>"
    "<p><b>Quand le quota redevient dispo</b>, renvoie :</p>"
)


def fil(reponse: str, video: str = "") -> str:
    return f"""<!doctype html><html><body><main style="width:420px">
<div><p>Voici video4.</p><video src="https://assets.grok.com/episode5.mp4"></video></div>
<div><p>{LIGNE_2}</p><p>{PROMPT}</p></div>
<div>{reponse}{video}</div>
</main></body></html>"""


class TestGrokLitLaLimiteDeGeneration(Navigateur):
    def setUp(self):
        self.sel = selecteurs.charger()["grok"]
        self.ad = grok.AdaptateurGrok()
        self.ctx = contexte_grok(message_envoye=f"{LIGNE_2}\n\n{PROMPT}")

    def test_premiere_formulation(self):
        self.page.set_content(fil(REPONSE_1))
        refus = self.ad._refus_dans_la_reponse(self.page, self.sel, LIGNE_2, self.ctx)
        self.assertIn("Limite de génération vidéo atteinte", refus)

    def test_deuxieme_formulation(self):
        self.page.set_content(fil(REPONSE_2))
        refus = self.ad._refus_dans_la_reponse(self.page, self.sel, LIGNE_2, self.ctx)
        self.assertIn("Limite de génération vidéo toujours active", refus)

    def test_ce_n_est_pas_une_moderation(self):
        self.page.set_content(fil(REPONSE_2))
        self.assertEqual(self.ad._moderation_dans_la_reponse(self.page, self.sel, LIGNE_2, self.ctx), "")

    def test_une_video_dans_la_reponse_prime(self):
        self.page.set_content(fil(REPONSE_2, '<video src="https://assets.grok.com/s2.mp4"></video>'))
        self.assertEqual(self.ad._refus_dans_la_reponse(self.page, self.sel, LIGNE_2, self.ctx), "")

    def test_tant_que_grok_ecrit_on_ne_conclut_pas(self):
        self.page.set_content(fil("<p>Travaille depuis 12 s</p>" + REPONSE_1))
        self.assertEqual(self.ad._refus_dans_la_reponse(self.page, self.sel, LIGNE_2, self.ctx), "")

    def test_une_reponse_ordinaire_n_est_pas_un_refus(self):
        self.page.set_content(fil("<p>Je lance UNE SEULE génération pour la scène 2, 10 s.</p>"))
        self.assertEqual(self.ad._refus_dans_la_reponse(self.page, self.sel, LIGNE_2, self.ctx), "")

    def test_recuperer_dit_quota_et_ne_prend_pas_la_video_de_l_episode_5(self):
        self.page.set_content(fil(REPONSE_1))
        ctx = contexte_grok()
        ctx.serie, ctx.episode = "le_mariage_force", 9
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
        self.assertEqual(resultat.etat, base.QUOTA, resultat.message)
        self.assertIn("Limite de génération", resultat.message)
        self.assertFalse(ctx.chemin_sortie.exists())


if __name__ == "__main__":
    unittest.main()
