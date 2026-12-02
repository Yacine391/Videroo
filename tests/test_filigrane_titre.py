"""Un fond clair en haut de l'image n'est pas un titre.

27 novembre 2026 : la scène 6 (baie vitrée lumineuse, aucun titre) a été prise
pour un plan titré parce qu'on comptait les pixels clairs. Son badge a été flouté
au lieu d'être rogné : une vidéo en 720×1280 au milieu de clips en 694×1236.
Un texte se reconnaît à ses alternances clair/sombre le long d'une ligne.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

from videroo import media
from videroo.adapters import dreamina


def clip(chemin: Path, filtre: str) -> Path:
    subprocess.run(
        [media.chemin_outil("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "color=c=0x202020:s=720x1280:d=2:r=24",
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "2",
         "-vf", filtre, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(chemin)],
        capture_output=True, text=True, timeout=120, check=True)
    return chemin


class TestTitreOuFondClair(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())

    def taille(self, chemin):
        infos = media.analyser_media(chemin)
        return infos.largeur, infos.hauteur

    def test_un_fond_clair_est_rogne_comme_les_autres(self):
        # Mur blanc avec trois montants sombres : beaucoup de pixels clairs, pas de texte.
        video = clip(self.dossier / "scene-06_video.mp4",
                     "drawbox=x=0:y=0:w=720:h=200:color=white:t=fill,"
                     "drawbox=x=200:y=0:w=12:h=200:color=black:t=fill,"
                     "drawbox=x=400:y=0:w=12:h=200:color=black:t=fill,"
                     "drawbox=x=560:y=0:w=12:h=200:color=black:t=fill")
        compte = dreamina.retirer_filigrane(video, 43)
        self.assertIn("retiré", compte)
        self.assertEqual(self.taille(video), (694, 1236))

    def test_un_titre_en_haut_n_est_pas_coupe(self):
        video = clip(self.dossier / "scene-01_video.mp4",
                     "drawtext=text='LE POTE DE MON FRERE':fontcolor=white:fontsize=54:"
                     "x=(w-tw)/2:y=34")
        compte = dreamina.retirer_filigrane(video, 43)
        self.assertIn("flouté", compte)
        self.assertEqual(self.taille(video), (720, 1280))

    def test_une_video_regeneree_n_est_pas_remplacee_par_l_ancienne(self):
        video = clip(self.dossier / "scene-03_video.mp4", "null")
        dreamina.retirer_filigrane(video, 43, nouveau=True)
        ancien = (self.dossier / "originaux" / "scene-03_video.mp4").read_bytes()
        # nouvelle génération, téléchargée au même endroit : image différente
        clip(video, "drawbox=x=0:y=600:w=720:h=300:color=red:t=fill")
        neuf = video.read_bytes()
        dreamina.retirer_filigrane(video, 43, nouveau=True)
        originaux = self.dossier / "originaux"
        self.assertEqual((originaux / "scene-03_video.mp4").read_bytes(), neuf)
        gardes = [p for p in originaux.iterdir() if "_remplace_" in p.name]
        self.assertEqual(len(gardes), 1)
        self.assertEqual(gardes[0].read_bytes(), ancien)

    def test_alternances(self):
        self.assertEqual(dreamina._alternances(bytes([255] * 50)), 0)
        self.assertEqual(dreamina._alternances(bytes([255, 0] * 20)), 39)
        # les gris intermédiaires ne font pas de rebond
        self.assertEqual(dreamina._alternances(bytes([255, 170, 170, 255, 0, 170, 0])), 1)


if __name__ == "__main__":
    unittest.main()
