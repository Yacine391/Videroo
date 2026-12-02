"""Grok ne travaille que dans le chat du dossier « Video », et annonce la série
en tête du premier prompt (décisions de Yacine, 30 novembre 2026)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import adresses
from videroo.adapters import base, grok
from tests.test_refus_moderation import Navigateur

CHAT_VIDEO = (
    "https://grok.com/project/52d6ae23-f100-4184-9e8a-6c38d4a654e5"
    "?chat=6da34320-1ae1-4a80-9298-14ca0fad1476"
)


def contexte(**champs) -> base.ContexteTache:
    sortie = Path(tempfile.mkdtemp()) / "scene-01_video.mp4"
    valeurs = dict(
        projet_id=1, tache_id=1, cible_type="video", cible_id=1, libelle="Video scene 1",
        prompt="Créer UN clip photoréaliste vertical 9:16 depuis l’image de départ.",
        dossier_projet=sortie.parent, chemin_sortie=sortie,
        serie="le_mariage_force", episode=11, duree=8, compte_libelle="Yacine (site1euro)",
        extras={"scene_numero": 1},
    )
    valeurs.update(champs)
    return base.ContexteTache(**valeurs)


class TestAdresseDuChatDeProjet(unittest.TestCase):
    def test_le_chat_du_dossier_video_est_une_conversation(self):
        self.assertTrue(adresses.est_une_conversation(CHAT_VIDEO))

    def test_le_projet_sans_chat_n_en_est_pas_une(self):
        self.assertFalse(adresses.est_une_conversation(CHAT_VIDEO.split("?")[0]))

    def test_chat_hors_d_un_projet_ne_designe_rien(self):
        self.assertFalse(adresses.est_une_conversation("https://grok.com/?chat=abc"))

    def test_deux_chats_du_meme_projet_ne_sont_pas_le_meme(self):
        autre = CHAT_VIDEO.rsplit("=", 1)[0] + "=autre"
        self.assertFalse(adresses.meme_conversation(CHAT_VIDEO, autre))
        self.assertTrue(adresses.meme_conversation(CHAT_VIDEO, CHAT_VIDEO + "&rid=x1"))

    def test_le_compte_accepte_cette_adresse(self):
        from videroo import comptes

        self.assertEqual(comptes.verifier_adresse_chat(CHAT_VIDEO), CHAT_VIDEO)


class TestSeulementLeChatVideo(unittest.TestCase):
    def test_sans_adresse_de_chat_rien_ne_part(self):
        ctx = contexte(chat_compte="", url_chat="https://grok.com/c/ancien")
        with mock.patch.object(grok.navigateur, "session") as session:
            resultat = grok.AdaptateurGrok().generer(ctx)
        session.assert_not_called()
        self.assertEqual(resultat.etat, base.INTERVENTION)
        self.assertIn("dossier « Video »", resultat.message)
        self.assertFalse(ctx.envoye)


class TestAnnonceEnTeteDuPremierPrompt(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()

    def test_serie_jamais_vue_dans_ce_chat(self):
        """Partie 11 dans un chat vierge : c'est une nouvelle série pour lui."""
        ctx = contexte()
        ctx.extras["serie_inconnue_ici"] = True
        message = grok.message_scene(ctx, True)
        self.assertTrue(message.startswith(
            'Nouvelle série "le_mariage_force" - Épisode 11 :\n\nCréer UN clip'))

    def test_serie_deja_vue_dans_ce_chat(self):
        ctx = contexte()
        ctx.extras["serie_inconnue_ici"] = False
        message = grok.message_scene(ctx, True)
        self.assertTrue(message.startswith('"le_mariage_force" - Épisode 11 :'))

    def test_l_annonce_est_dans_le_prompt_pas_dans_un_message_a_part(self):
        ctx = contexte(episode=1)
        message = grok.message_scene(ctx, True)
        self.assertTrue(message.startswith('Nouvelle série "le_mariage_force" :'))
        self.assertIn(ctx.prompt, message)

    def test_le_chat_retient_les_series_qu_il_a_recues(self):
        self.assertEqual(grok.series_connues(CHAT_VIDEO), [])
        grok.retenir_serie(CHAT_VIDEO, "le_mariage_force")
        grok.retenir_serie(CHAT_VIDEO + "&rid=abc", "le_pote_de_mon_frere")
        grok.retenir_serie(CHAT_VIDEO, "le_mariage_force")
        self.assertEqual(
            grok.series_connues(CHAT_VIDEO), ["le_mariage_force", "le_pote_de_mon_frere"])
        self.assertEqual(grok.series_connues("https://grok.com/c/autre"), [])

    def test_les_deux_annonces_sont_retrouvees_a_la_recolte(self):
        self.assertEqual(grok.annonces_possibles(contexte()), [
            '"le_mariage_force" - Épisode 11 :',
            'Nouvelle série "le_mariage_force" - Épisode 11 :',
        ])
        self.assertEqual(
            grok.annonces_possibles(contexte(episode=1)),
            ['Nouvelle série "le_mariage_force" :'])

    def test_la_consigne_de_diction_part_avec_le_prompt(self):
        ctx = contexte()
        ctx.extras["consigne_diction"] = "DICTION RENFORCÉE : prononcer « emménagé »."
        self.assertIn("DICTION RENFORCÉE", grok.message_scene(ctx, False))
        self.assertNotIn("DICTION RENFORCÉE", grok.message_scene(contexte(), False))


FIL_DE_PROJET = """<html><body style="margin:0">
<div style="display:flex;width:1380px">
  <aside style="width:254px"><video src="https://x/galerie.mp4"></video></aside>
  <div data-testid="chat-transcript-scroller" style="width:1126px">
    <div style="width:1126px">
      <div style="width:584px" data-testid="user-message"><p>%s</p></div>
      <div style="width:730px"><p>Clip généré (one-shot) et rangé.</p>
        <span><video src="https://assets.grok.com/u/generated/abc/video1.mp4?x=1"></video></span></div>
    </div>
  </div>
  <div style="width:300px"><video src="https://x/panneau.mp4"></video></div>
</div></body></html>"""


class TestVideoDansUnFilPleineLargeur(Navigateur):
    """30 novembre 2026 : dans le chat du dossier « Video », le fil fait 1126 px
    sur 1380. La vidéo livrée sous notre message n'était pas reconnue, et
    l'outil attendait jusqu'au bout du délai sans passer à la scène suivante."""

    MARQUEUR = 'Nouvelle série "le_mariage_force" - Épisode 11 :'

    def test_la_video_sous_notre_message_est_trouvee(self):
        self.page.set_viewport_size({"width": 1380, "height": 900})
        self.page.set_content(FIL_DE_PROJET % self.MARQUEUR)
        self.assertEqual(
            grok.AdaptateurGrok()._videos_de_la_reponse(self.page, self.MARQUEUR),
            ["https://assets.grok.com/u/generated/abc/video1.mp4"])

    def test_sans_fil_nomme_la_regle_de_largeur_reste(self):
        self.page.set_viewport_size({"width": 1380, "height": 900})
        self.page.set_content(
            (FIL_DE_PROJET % self.MARQUEUR).replace('data-testid="chat-transcript-scroller" ', ""))
        self.assertEqual(
            grok.AdaptateurGrok()._videos_de_la_reponse(self.page, self.MARQUEUR), [])


if __name__ == "__main__":
    unittest.main()
