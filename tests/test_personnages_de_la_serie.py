"""Un pack sans liste de personnages : chaque plan retrouve quand même les siens.

20 novembre 2026, Secret Pets épisode 13 collé dans le projet de l'épisode 12.
Le pack ne décrit aucun personnage : l'import a repris ceux du projet (Kiki,
Juan, Pablo, Rox), mais APRÈS avoir rapproché les « Références à charger » des
plans. Les 10 scènes sont restées sans personnage, Rox et Kiki compris. Et
Pixel, Splash et Mochi, revenus après plusieurs épisodes, n'étaient connus que
des parties plus anciennes de la série.
"""
import unittest

import tests
from videroo import db, services


def scene(numero: int, titre: str, refs: str) -> str:
    return f"""SCÈNE {numero} — « {titre} » · 00:00–00:06

Ce qui change : il se passe quelque chose.

🎭 Références à charger : {refs}

⏱️ Durée Grok : 6 secondes.

🖼️ PROMPT IMAGE

Créer une image verticale 9:16 dans le salon de la villa, avec exactement les personnages des références.

🎬 PROMPT GROK — Version normale · 6 s

Animer cette image en conservant exactement les personnages.

Rox : « On reprend. »
"""


PACK = (
    "SECRET PETS — ÉPISODE 13 : « LA TACHE BLEUE »\n\n"
    "Durée : 18 s · 3 scènes · Vertical 9:16\n\n"
    "Kiki reste dans le jeu, et Rox reprend les épreuves.\n"
    + scene(1, "Alors on joue", "Rox et Kiki.")
    + scene(2, "Huit mots", "Rox, Pixel et Splash.")
    + scene(3, "Le nom choisi", "Mochi et Shadow.")
)


def ajouter(projet_id: int, code: str, surnom: str, prompt_planche: str = "") -> None:
    db.exec1(
        "INSERT INTO personnages (projet_id, code, surnom, etat, espece, role, age,"
        " genre, voix, etiquette_grok, lien, prompt_planche, ordre)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (projet_id, code, surnom, "UNIQUE", "renard" if surnom == "ROX" else "", "",
         "", "", "", "", "", prompt_planche, int(code[1:])),
    )


class TestPersonnagesDeLaSerie(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        # Épisode 4 : Mochi, Pixel, Splash. Épisode 12 : Kiki, Juan, Pablo, Rox.
        self.ep4 = services.creer_projet("Secret Pets 4")
        ajouter(self.ep4, "R1", "MOCHI", prompt_planche="Planche de Mochi, hamster…")
        ajouter(self.ep4, "R2", "ROX")
        ajouter(self.ep4, "R3", "PIXEL")
        ajouter(self.ep4, "R4", "SPLASH")
        self.ep9 = services.creer_projet("Secret Pets 9")
        db.exec1("UPDATE projets SET partie_de=? WHERE id=?", (self.ep4, self.ep9))
        ajouter(self.ep9, "R1", "PIXEL")
        self.ep12 = services.creer_projet("Secret Pets 12")
        db.exec1("UPDATE projets SET partie_de=? WHERE id=?", (self.ep9, self.ep12))
        for code, nom in (("R1", "KIKI"), ("R2", "JUAN"), ("R3", "PABLO"), ("R4", "ROX")):
            ajouter(self.ep12, code, nom)

    def analyser(self):
        return services.analyser_pack(PACK, "fruits", self.ep12)

    def codes(self, resultat) -> dict[int, list[str]]:
        return {s["numero"]: s["refs_codes"] for s in resultat.scenes}

    def test_les_personnages_repris_sont_relies_aux_plans(self):
        r = self.analyser()
        self.assertEqual(self.codes(r)[1], ["R4", "R1"])  # Rox, Kiki

    def test_un_personnage_absent_revient_d_une_partie_plus_ancienne(self):
        r = self.analyser()
        par_nom = {p["surnom"]: p["code"] for p in r.personnages}
        self.assertEqual(par_nom["PIXEL"], "R5")
        self.assertEqual(par_nom["SPLASH"], "R6")
        self.assertEqual(par_nom["MOCHI"], "R7")
        self.assertEqual(self.codes(r)[2], ["R4", "R5", "R6"])
        message = next(a.message for a in r.avertissements if a.cible == "personnages repris")
        self.assertIn("R5 PIXEL, R6 SPLASH, R7 MOCHI", message)

    def test_les_personnages_du_projet_restent_tous(self):
        r = self.analyser()
        self.assertEqual(
            [p["surnom"] for p in r.personnages][:4], ["KIKI", "JUAN", "PABLO", "ROX"]
        )

    def test_la_planche_d_un_personnage_repris_n_est_pas_a_refaire(self):
        r = self.analyser()
        mochi = next(p for p in r.personnages if p["surnom"] == "MOCHI")
        self.assertEqual(mochi["prompt_planche"], "")

    def test_un_nom_inconnu_de_toute_la_serie_reste_signale(self):
        r = self.analyser()
        self.assertEqual(self.codes(r)[3], ["R7"])  # Mochi seul : Shadow n'existe nulle part
        self.assertNotIn("SHADOW", [p["surnom"] for p in r.personnages])
        self.assertTrue(any(
            "Shadow" in a.message and "ne correspond à aucune planche" in a.message
            for a in r.avertissements
        ))

    def test_a_l_import_seule_la_scene_avec_un_inconnu_reste_bloquee(self):
        services.appliquer_pack(self.ep12, self.analyser())
        codes = {p["code"] for p in db.q("SELECT code FROM personnages WHERE projet_id=?", (self.ep12,))}
        soucis = {
            s["numero"]: services.problemes_scene(dict(s), codes)
            for s in db.q("SELECT * FROM scenes WHERE projet_id=?", (self.ep12,))
        }
        self.assertFalse(any(services.SANS_REFERENCE in x for x in soucis[1]), soucis[1])
        self.assertFalse(any(services.SANS_REFERENCE in x for x in soucis[2]), soucis[2])
        # La scène 3 a Mochi : elle passe, mais Shadow reste signalé à l'import.
        self.assertFalse(any(services.SANS_REFERENCE in x for x in soucis[3]), soucis[3])

    def test_le_titre_de_l_episode_est_lu_malgre_le_deux_points(self):
        r = self.analyser()
        self.assertEqual(r.titre, "SECRET PETS — ÉPISODE 13 : « LA TACHE BLEUE »")

    def test_une_etiquette_en_premiere_ligne_n_est_pas_un_titre(self):
        from videroo import parser_v6
        self.assertEqual(parser_v6._titre_par_defaut("Durée : 1 min 17\nLa tache bleue"),
                         "La tache bleue")

    def test_une_boucle_dans_les_parties_ne_bloque_pas(self):
        db.exec1("UPDATE projets SET partie_de=? WHERE id=?", (self.ep12, self.ep4))
        r = self.analyser()
        self.assertEqual(self.codes(r)[2], ["R4", "R5", "R6"])


if __name__ == "__main__":
    unittest.main()
