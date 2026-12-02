"""Le pack d'une autre série collé dans une partie déjà produite.

2 décembre 2026 : « Le pote de mon frère — épisode 04 » (Inaya, Rayan, Mehdi,
Imen) a été collé dans le projet 63, partie 12 du « Mariage forcé », terminée
(16 images, 16 vidéos). Deux fautes :

  - le pack ne donne pas de codes R1/R2 : l'import a repris d'office les
    personnages de la partie (Nour, Amine…), qu'aucun plan ne cite. Les 16
    scènes ont été refusées : « aucun personnage de référence » ;
  - rien n'a arrêté l'import : les 32 médias de la partie 12 ont été détachés.
"""
import tempfile
import unittest
from pathlib import Path

import tests
from videroo import db, services


def clip(numero: int, titre: str, visibles: list[str]) -> str:
    lignes = "\n".join(f"- {nom} : /workspace/scratch/x/{nom.lower()}.png" for nom in visibles)
    return f"""
------------------------------------------------------------------------------
CLIP {numero:02d} — {titre}
DURÉE CIBLE : 8 secondes | REPÈRE : 00:00–00:08
PERSONNES VISIBLES / PLANCHES À JOINDRE :
{lignes}
RÉFÉRENCE DE RACCORDEMENT : Dernier photogramme utile du clip précédent.

PROMPT IMAGE DE DÉPART
Créer UNE image photographique photoréaliste verticale 9:16 dans la cuisine.

PROMPT VIDÉO GROK
Animer cette image, plan fixe.
{visibles[0]} : « On en parle demain. »
"""


PACK_POTE = (
    "LE POTE DE MON FRÈRE\nÉPISODE 04 — PAS COMME UN FRÈRE\n\n"
    + clip(1, "UNE FILLE QUI M’PLAÎT", ["Inaya", "Rayan"])
    + clip(2, "LE RETOUR DE MEHDI", ["Mehdi", "Rayan"])
    + clip(3, "IL ME L’A DIT", ["Inaya", "Imen"])
)


def ajouter(projet_id: int, code: str, surnom: str, ref_path: str | None = None) -> None:
    db.exec1(
        "INSERT INTO personnages (projet_id, code, surnom, etat, ref_path, ordre)"
        " VALUES (?,?,?,?,?,?)",
        (projet_id, code, surnom, "UNIQUE", ref_path, int(code[1:])),
    )


class TestPackDUneAutreSerie(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.partie11 = services.creer_projet("Le mariage forcé — Partie 11", "serie")
        for i, nom in enumerate(("NOUR", "AMINE", "NESRINE"), start=1):
            ajouter(self.partie11, f"R{i}", nom)
        self.partie12 = services.creer_projet("Le mariage forcé — Partie 12", "serie")
        db.exec1("UPDATE projets SET partie_de=? WHERE id=?", (self.partie11, self.partie12))
        for i, nom in enumerate(("NOUR", "AMINE", "NESRINE"), start=1):
            ajouter(self.partie12, f"R{i}", nom)

    def test_les_personnages_nommes_par_le_pack_ne_sont_pas_remplaces(self):
        resultat = services.analyser_pack(PACK_POTE, "serie", self.partie12)
        noms = [p["surnom"] for p in resultat.personnages]
        self.assertEqual(noms, ["INAYA", "RAYAN", "MEHDI", "IMEN"])
        self.assertTrue(all(s["refs_codes"] for s in resultat.scenes),
                        [s["refs_codes"] for s in resultat.scenes])
        self.assertFalse(any("ne correspond à aucune planche" in a.message
                             for a in resultat.avertissements))

    def test_une_partie_deja_produite_n_est_pas_ecrasee_par_une_autre_histoire(self):
        with tempfile.TemporaryDirectory() as dossier:
            image = Path(dossier) / "s1.png"
            tests.fabriquer_image_test(image, texte="S1")
            db.exec1(
                "INSERT INTO scenes (projet_id, numero, titre, prompt_image, image_path)"
                " VALUES (?,?,?,?,?)",
                (self.partie12, 1, "ELLE EST AVEC MOI", "ancien plan", str(image)),
            )
            resultat = services.analyser_pack(PACK_POTE, "serie", self.partie12)
            with self.assertRaises(services.ErreurMetier) as refus:
                services.appliquer_pack(self.partie12, resultat)
            self.assertIn("INAYA", str(refus.exception))
            self.assertIn("NOUR", str(refus.exception))
            scene = db.q1("SELECT image_path, prompt_image FROM scenes WHERE projet_id=?",
                          (self.partie12,))
            self.assertEqual(scene["image_path"], str(image), "rien ne doit être détaché")
            self.assertTrue(image.exists())
            self.assertEqual(
                [p["surnom"] for p in db.q(
                    "SELECT surnom FROM personnages WHERE projet_id=? ORDER BY ordre",
                    (self.partie12,))],
                ["NOUR", "AMINE", "NESRINE"],
            )

    def test_la_suite_de_la_meme_serie_passe(self):
        """Un pack de la même série, même sans codes, s'importe comme avant."""
        pack = (
            "LE MARIAGE FORCÉ\nÉPISODE 12\n\n"
            + clip(1, "ELLE GAGNE", ["Nour", "Amine"])
            + clip(2, "LA SUITE", ["Nesrine"])
        )
        with tempfile.TemporaryDirectory() as dossier:
            image = Path(dossier) / "s1.png"
            tests.fabriquer_image_test(image, texte="S1")
            db.exec1(
                "INSERT INTO scenes (projet_id, numero, titre, prompt_image, image_path)"
                " VALUES (?,?,?,?,?)",
                (self.partie12, 1, "ANCIEN", "ancien plan", str(image)),
            )
            resultat = services.analyser_pack(pack, "serie", self.partie12)
            services.appliquer_pack(self.partie12, resultat)
        codes = [s["refs_codes"] for s in db.q(
            "SELECT refs_codes FROM scenes WHERE projet_id=? ORDER BY numero",
            (self.partie12,))]
        self.assertEqual(codes, ['["R1", "R2"]', '["R3"]'])


if __name__ == "__main__":
    unittest.main()


class TestLeRefusMontreLeBonProjet(unittest.TestCase):
    """2 décembre 2026, 11:44 : le même pack recollé dans la partie 13 du
    « Mariage forcé ». Le refus ne disait pas où aller ; puis « Lancer » a
    répondu « Valider toutes les scènes » sur un projet sans aucune scène."""

    def setUp(self):
        tests.reinitialiser()
        self.mariage = services.creer_projet("Le mariage forcé — Partie 12", "serie")
        for i, nom in enumerate(("NOUR", "AMINE"), start=1):
            ajouter(self.mariage, f"R{i}", nom)
        self.suite = services.creer_projet("Le mariage forcé — Partie 13", "serie")
        db.exec1("UPDATE projets SET partie_de=? WHERE id=?", (self.mariage, self.suite))
        for i, nom in enumerate(("NOUR", "AMINE"), start=1):
            ajouter(self.suite, f"R{i}", nom)
        self.pote = services.creer_projet("Le pote de mon frère — Partie 4", "serie")
        services.appliquer_pack(self.pote, services.analyser_pack(PACK_POTE, "serie", self.pote))

    def test_le_refus_nomme_le_projet_ou_le_pack_est_deja(self):
        resultat = services.analyser_pack(PACK_POTE, "serie", self.suite)
        with self.assertRaises(services.ErreurMetier) as refus:
            services.appliquer_pack(self.suite, resultat)
        self.assertIn(f"#{self.pote}", str(refus.exception))
        self.assertIn("Le pote de mon frère — Partie 4", str(refus.exception))
        self.assertIn("déjà", str(refus.exception))

    def test_lancer_un_projet_sans_scene_dit_qu_aucun_pack_n_est_importe(self):
        from videroo import runner

        with self.assertRaises(runner.GenerationRefusee) as refus:
            runner.demarrer_production(self.suite, "auto")
        self.assertIn("aucune scène", str(refus.exception).lower())
        self.assertNotIn("Valider toutes", str(refus.exception))
