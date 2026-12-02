"""Photos de décor (moodboard) jointes à l'image d'une scène.

20 novembre 2026, épisode 8 du Mariage forcé : trois photos d'inspiration pour
la terrasse de l'anniversaire (plans 10 à 13). L'application ne savait joindre
que les planches des personnages ; et la ligne « RÉFÉRENCES DE STYLE : joindre
aussi les trois photos … ne pas copier une chambre d'hôtel » était lue comme les
références des personnages : elle fermait le prompt image et disparaissait.
"""
import json
import unittest
from pathlib import Path

import tests
from videroo import db, runner, services

PLAN = """PLAN {n:02d} — TITRE {n}
Montage avant accélération : 00:00–00:10, 10 secondes.
RÉFÉRENCES À JOINDRE : Nour

PROMPT IMAGE DE DÉPART — À COPIER AVEC LES RÉFÉRENCES PERSONNAGES
Image fixe verticale 9:16 sur la terrasse, plan {n}.
COMPOSITION DU PREMIER PHOTOGRAMME : Nour près de la table.
{style}
PROMPT VIDÉO GROK — À COPIER AVEC LE BLOC AUDIO COMMUN
Animer l'image sans altérer les visages.
Nour — « On y va. »
"""
STYLE = ("RÉFÉRENCES DE STYLE : joindre aussi les trois photos IMG_5028.jpeg, "
         "IMG_5029.jpeg et IMG_5030.jpeg comme moodboard ; ne pas copier une chambre d'hôtel.")


def pack(style_aux=(2,)) -> str:
    return "".join(PLAN.format(n=n, style=STYLE if n in style_aux else "") for n in (1, 2, 3))


class TestReferencesDeStyle(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Série", type_histoire="serie")

    def test_la_ligne_de_style_reste_dans_le_prompt_image(self):
        r = services.analyser_pack(pack(), "serie", self.pid)
        scene = next(s for s in r.scenes if s["numero"] == 2)
        self.assertIn("ne pas copier une chambre d'hôtel", scene["prompt_image"])
        self.assertIn("COMPOSITION DU PREMIER PHOTOGRAMME", scene["prompt_image"])
        self.assertEqual(scene["refs_brut"], "Nour")
        self.assertNotIn("chambre", scene["prompt_video"])
        self.assertFalse([e for e in r.etiquettes_inconnues
                          if "style" in e["etiquette"].lower()])


class TestPhotosDeDecor(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Série", type_histoire="serie")
        services.appliquer_pack(self.pid, services.analyser_pack(pack(), "serie", self.pid))
        dossier = Path(services.projet(self.pid)["dossier"])
        nour = db.q1("SELECT id FROM personnages WHERE projet_id=? AND surnom='NOUR'", (self.pid,))
        self.planche = tests.fabriquer_image_test(dossier / "references" / "R1_nour.png")
        db.exec1("UPDATE personnages SET ref_path=? WHERE id=?", (self.planche, nour["id"]))
        db.exec1("UPDATE scenes SET valide=1 WHERE projet_id=?", (self.pid,))
        tmp = dossier.parent / "_photos_test"
        self.photos = [
            (nom, Path(tests.fabriquer_image_test(tmp / nom, couleur, nom[:8])).read_bytes())
            for nom, couleur in (("IMG_5028.jpeg", "navy"), ("IMG_5029.jpeg", "darkred"))
        ]

    def scene(self, n):
        return db.q1("SELECT * FROM scenes WHERE projet_id=? AND numero=?", (self.pid, n))

    def contexte(self, cible_type, n):
        tid = runner.demander(self.pid, cible_type, self.scene(n)["id"],
                              fournisseur="chatgpt", mode="chaine")
        t = db.q1("SELECT * FROM taches WHERE id=?", (tid,))
        return runner.construire_contexte(t, runner.chemin_attendu(self.pid, cible_type, t["cible_id"]))

    def test_les_photos_sont_rangees_sous_leur_nom_et_jointes(self):
        chemins = services.joindre_decors(self.pid, [2, 3], self.photos)
        self.assertEqual([Path(c).name for c in chemins], ["IMG_5028.jpeg", "IMG_5029.jpeg"])
        self.assertEqual(json.loads(self.scene(2)["decors"]), chemins)
        self.assertFalse(self.scene(1)["decors"])
        # Joindre deux fois ne double rien.
        services.joindre_decors(self.pid, [2], self.photos)
        self.assertEqual(json.loads(self.scene(2)["decors"]), chemins)

    def test_l_image_part_avec_les_planches_puis_les_decors(self):
        chemins = services.joindre_decors(self.pid, [2], self.photos)
        ctx = self.contexte("image", 2)
        self.assertEqual([str(p) for p in ctx.fichiers_joints], [self.planche] + chemins)
        self.assertEqual([str(p) for p in self.contexte("image", 1).fichiers_joints],
                         [self.planche])

    def test_une_photo_disparue_bloque_avant_tout_envoi(self):
        chemins = services.joindre_decors(self.pid, [2], self.photos)
        Path(chemins[0]).unlink()
        with self.assertRaises(runner.GenerationRefusee) as refus:
            runner.controles_avant_lancement(self.pid, "image", self.scene(2)["id"])
        self.assertIn("IMG_5028.jpeg", str(refus.exception))

    def test_un_homonyme_different_est_refuse(self):
        services.joindre_decors(self.pid, [2], self.photos[:1])
        with self.assertRaises(services.ErreurMetier):
            services.joindre_decors(self.pid, [3], [("IMG_5028.jpeg", self.photos[1][1])])

    def test_une_photo_de_decor_n_est_jamais_prise_pour_le_resultat(self):
        chemins = services.joindre_decors(self.pid, [2], self.photos)
        connus = runner.medias_deja_rattaches(self.pid)
        self.assertIn(runner.empreinte_fichier(chemins[0]), connus)

    def test_le_reimport_garde_les_decors_d_un_plan_inchange(self):
        services.joindre_decors(self.pid, [2], self.photos)
        services.appliquer_pack(self.pid, services.analyser_pack(pack(), "serie", self.pid))
        self.assertEqual(len(json.loads(self.scene(2)["decors"])), 2)
        # Plan 2 réécrit (sans la ligne de style) : ce n'est plus le même plan.
        services.appliquer_pack(self.pid, services.analyser_pack(pack(()), "serie", self.pid))
        self.assertFalse(self.scene(2)["decors"])


if __name__ == "__main__":
    unittest.main()
