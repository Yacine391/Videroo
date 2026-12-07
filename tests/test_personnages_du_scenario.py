"""Pack en deux passes : scénario puis prompts (Le mariage forcé, partie 15, 7 décembre 2026).

Le pack donne d'abord le SCÉNARIO DÉTAILLÉ (« CLIP 01 — ELLE ENTRE | DURÉE
CIBLE 10 s » avec « PERSONNAGES : Amine, Nesrine »), puis les PROMPTS de chaque
clip (« CLIP 01 — ELLE ENTRE », PROMPT IMAGE, PROMPT VIDÉO), sans ligne
« Références ». Le lecteur gardait la seconde suite (celle des prompts) et ne
voyait jamais les personnages : les 16 scènes étaient laissées de côté pour
« aucun personnage de référence », alors que les planches étaient connues.
"""
import unittest

import tests
from videroo import config, reglages, services

SCENARIO = """CLIP {n:02d} — TITRE {n} | DURÉE CIBLE 10 s
TEMPS : Mercredi 17 juin
LIEU : Salon de Thiais
PERSONNAGES : {qui}

DIALOGUE EXACT :
NESRINE — « Hein ? »
"""
PROMPTS = """----------------------------------------------------------------
CLIP {n:02d} — TITRE {n}
DURÉE VIDÉO CIBLE : 10 secondes (<16)

PROMPT IMAGE — IMAGE DE DÉPART :
Salon de Thiais, visage strictement identique aux planches fournies.

PROMPT VIDÉO GROK — MOUVEMENT, VOIX, DIALOGUES :
Plan stable, les personnages se regardent.

RÉPLIQUES À FAIRE PRONONCER, RIEN D'AUTRE :
NESRINE : Hein ?
"""
QUI = {1: "Amine, Nesrine", 2: "Nour, Samira", 3: "Nour, formatrice"}
PACK = (
    "LE MARIAGE FORCÉ — SAISON 2\nÉPISODE 06\n\nSCÉNARIO DÉTAILLÉ\n\n"
    + "\n".join(SCENARIO.format(n=n, qui=q) for n, q in QUI.items())
    + "\nPROMPTS DE PRODUCTION\n\n"
    + "\n".join(PROMPTS.format(n=n) for n in QUI)
)


class TestPersonnagesDuScenario(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        reglages.definir("durees_grok", ",".join(str(d) for d in range(4, 16)))
        self.pid = services.creer_projet("Le mariage forcé — Partie 15", type_histoire="serie")
        for i, nom in enumerate(("NOUR", "AMINE", "NESRINE", "SAMIRA"), 1):
            services.db.exec1(
                "INSERT INTO personnages (projet_id, code, surnom, etat, ordre)"
                " VALUES (?,?,?,?,?)", (self.pid, f"R{i}", nom, "UNIQUE", i),
            )
        self.r = services.analyser_pack(PACK, "serie", self.pid)

    def tearDown(self):
        reglages.definir("durees_grok", ",".join(str(d) for d in config.DUREES_GROK))

    def test_les_prompts_restent_ceux_de_la_seconde_passe(self):
        self.assertEqual(len(self.r.scenes), 3)
        self.assertTrue(all("Salon de Thiais" in s["prompt_image"] for s in self.r.scenes))

    def test_les_personnages_du_scenario_sont_les_references(self):
        self.assertEqual(
            [s["refs_codes"] for s in self.r.scenes],
            [["R2", "R3"], ["R1", "R4"], ["R1"]],
        )

    def test_aucun_personnage_invente(self):
        self.assertEqual(
            sorted(p["surnom"] for p in self.r.personnages),
            ["AMINE", "NESRINE", "NOUR", "SAMIRA"],
        )


if __name__ == "__main__":
    unittest.main()
