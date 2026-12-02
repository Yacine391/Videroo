"""Un scénario seul, sans aucun prompt, est refusé à l'import avec la raison.

20 novembre 2026, épisode 7 d'une série en plans : le texte collé était le
scénario de relecture (titres de scène, dialogues, notes), sans le prompt image
ni le prompt vidéo d'aucun plan. L'import l'a pris quand même : 4 scènes vides,
« 0 point à corriger », puis « Prêt à lancer » dans l'atelier, et chaque scène
refusée au lancement avec la liste de tout ce qui manquait.
"""
import unittest

import tests
from videroo import db, services


def scene(numero: int, titre: str, extra: str = "") -> str:
    return f"""SCÈNE {numero} — « {titre} » | 00:00–00:40 (plans 1 à 4)

Même soir, dans le salon. Lina rentre, Sam l'attend.
{extra}
LINA — « Tu étais où ? »

SAM — « Dehors. »

Lina pose ses clés et s'assoit.
"""


SCENARIO = (
    "LA SÉRIE\n\nÉPISODE 7 — LE RETOUR\n\n"
    "Scénario de relecture — version réécrite\n\n"
    "FORMAT\n\nFiction verticale 9:16. 16 unités de montage réparties en quatre scènes.\n\n"
    + scene(1, "Tu étais où")
    + scene(2, "Le message")
    + scene(3, "Demain", "Nouvelle journée : Lina porte sa tenue crème.\n")
    + scene(4, "La capture")
    + "\nNOTES POUR LE MONTAGE\n\n- Épisode 6 inchangé : rien ne bouge.\n\nFIN DU SCÉNARIO\n"
)


class TestScenarioSansPrompts(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("La série 7", type_histoire="serie")

    def test_le_scenario_seul_est_refuse_avec_la_raison(self):
        resultat = services.analyser_pack(SCENARIO, "serie", self.pid)
        with self.assertRaises(services.ErreurMetier) as refus:
            services.appliquer_pack(self.pid, resultat)
        message = str(refus.exception)
        self.assertIn("aucune des 4 scènes", message)
        self.assertIn("prompt image", message)
        self.assertIn("Rien n'a été enregistré", message)

    def test_rien_n_est_ecrit_dans_le_projet(self):
        resultat = services.analyser_pack(SCENARIO, "serie", self.pid)
        with self.assertRaises(services.ErreurMetier):
            services.appliquer_pack(self.pid, resultat)
        self.assertEqual(db.q("SELECT id FROM scenes WHERE projet_id=?", (self.pid,)), [])
        self.assertFalse(services.projet(self.pid).get("pack_brut"))

    def test_un_pack_complet_deja_importe_n_est_pas_ecrase(self):
        complet = tests.pack_exemple()
        services.appliquer_pack(self.pid, services.analyser_pack(complet, "fruits", self.pid))
        avant = [dict(s) for s in db.q(
            "SELECT numero, prompt_image FROM scenes WHERE projet_id=? ORDER BY numero",
            (self.pid,),
        )]
        self.assertTrue(avant)
        with self.assertRaises(services.ErreurMetier):
            services.appliquer_pack(self.pid, services.analyser_pack(SCENARIO, "serie", self.pid))
        apres = [dict(s) for s in db.q(
            "SELECT numero, prompt_image FROM scenes WHERE projet_id=? ORDER BY numero",
            (self.pid,),
        )]
        self.assertEqual(avant, apres)

    def test_des_etiquettes_inconnues_repetees_restent_a_apprendre(self):
        # Un vrai pack dans un format nouveau : ses prompts sont sous des
        # étiquettes que l'application ne connaît pas encore, une par plan.
        # L'import doit passer pour que l'onglet Histoire propose de les apprendre.
        pack = "".join(
            scene(n, f"Plan {n}", "VISUEL FIXE : Lina debout dans le salon, lumière du soir.\n")
            for n in (1, 2, 3)
        )
        resultat = services.analyser_pack(pack, "serie", self.pid)
        self.assertTrue(any(
            e["etiquette"].upper() == "VISUEL FIXE" for e in resultat.etiquettes_inconnues
        ))
        bilan = services.appliquer_pack(self.pid, resultat)
        self.assertEqual(bilan["scenes"], 3)

    def test_la_derniere_scene_d_un_nouveau_format_garde_ses_rubriques(self):
        # « ⌛ Timing » inconnu, à emoji : dans la dernière scène, il était pris
        # pour la queue du pack (tableau, checklist) et la scène restait vide.
        pack = (
            "📍 PLAN 1 — Le marché · 00:00–00:06\n⌛ Timing : 6 s\n"
            "🖌️ VISUEL CHATGPT\nUne image du marché.\n\n"
            "📍 PLAN 2 — Le salon · 00:06–00:16\n⌛ Timing : 10 s\n"
            "🖌️ VISUEL CHATGPT\nUne image du salon.\n\n"
            "📊 Script complet · 16 secondes\nTableau hors scène.\n"
        )
        resultat = services.analyser_pack(pack, "serie", self.pid)
        par_etiquette = {e["etiquette"]: e["scenes"] for e in resultat.etiquettes_inconnues}
        self.assertEqual(par_etiquette["VISUEL CHATGPT"], [1, 2])
        self.assertEqual(par_etiquette["Timing"], [1, 2])
        self.assertNotIn("Script complet", " ".join(par_etiquette))
        self.assertEqual(services.appliquer_pack(self.pid, resultat)["scenes"], 2)


if __name__ == "__main__":
    unittest.main()
