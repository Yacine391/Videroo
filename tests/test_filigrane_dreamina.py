"""Le badge « AI » des vidéos Dreamina est retiré à l'arrivée, l'original gardé.

27 novembre 2026 : badge sur les lignes 13 à 41 d'une vidéo 720×1280, coin haut
gauche. On rogne le haut (9:16 conservé) ; si un titre touche le haut, comme
« LE POTE DE MON FRÈRE » au plan 1, on floute le seul rectangle du badge.
"""
import tempfile
import unittest
from pathlib import Path

from videroo import media, montage
from videroo.adapters import dreamina


class TestFiligraneDreamina(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())

    def test_rognage_garde_le_9_16_et_l_original(self):
        clip = Path(montage.fabriquer_clip_test(self.dossier / "scene-02_video.mp4", duree=2,
                                                texte="X", largeur=720, hauteur=1280))
        compte = dreamina.retirer_filigrane(clip, 43)
        self.assertIn("retiré", compte)
        infos = media.analyser_media(clip)
        self.assertEqual((infos.largeur, infos.hauteur), (694, 1236))
        self.assertTrue((self.dossier / "originaux" / "scene-02_video.mp4").exists())
        self.assertTrue(infos.a_audio)

    def test_zero_ne_touche_a_rien(self):
        clip = Path(montage.fabriquer_clip_test(self.dossier / "scene-03_video.mp4", duree=1))
        self.assertEqual(dreamina.retirer_filigrane(clip, 0), "aucun rognage demandé")
        self.assertFalse((self.dossier / "originaux").exists())

    def test_les_textes_lus_sont_normalises(self):
        self.assertEqual(dreamina._norm("Vidéo IA\n"), "Vidéo IA")


if __name__ == "__main__":
    unittest.main()
