"""Packs dont les fiches sont écrites en rubriques et en listes à puces.

28 novembre 2026, « Le pote de mon frère », épisodes 4 et 5. Le format avait
changé par rapport aux épisodes 2 et 3 :

- les planches en liste (« - Inaya : /chemin/planche.png ») sous un titre seul ;
- « DURÉE CIBLE : 8 secondes, tous gestes… » et « DÉCOR ET AXE : » DANS les
  prompts, lus comme des fins de champ : le prompt vidéo tombait à 685 caractères,
  sans action ni répliques ;
- un récapitulatif « CLIP 01 — TÉLÉPHONE(S) » après les fiches, pris pour les plans ;
- « PLANCHES À JOINDRE — PERSONNES VISIBLES UNIQUEMENT : » pris pour un titre de
  planche : 16 faux personnages.
"""
import unittest

import tests
from videroo import condense, parser_v6, services


def fiche(n: int, aere: bool = False) -> str:
    lignes = [
        f"CLIP {n:02d} — TITRE {n} | CIBLE 9 s | 00:00–00:09",
        "PLANCHES À JOINDRE — PERSONNES VISIBLES UNIQUEMENT :",
        "- Inaya : /workspace/planches/inaya.png",
        "- Rayan : /workspace/planches/rayan.png",
        "VOIX HORS CHAMP UNIQUEMENT : Mehdi. Aucune image de ces personnes à ajouter.",
        "RÉFÉRENCE DE CONTINUITÉ : Dernier photogramme du clip précédent.",
        "",
        "PROMPT IMAGE DE DÉPART",
        "Créer UNE image photoréaliste verticale 9:16, un seul instant fixe.",
        "DÉCOR ET AXE :",
        "Cuisine ouverte de l’appartement connu. Inaya à GAUCHE IMAGE, Rayan à DROITE IMAGE.",
        "ÉTAT INITIAL : Mains libres, verres posés.",
        "",
        "PROMPT VIDÉO GROK",
        "Créer UN seul clip photoréaliste vertical 9:16 depuis l’image de départ.",
        "DURÉE CIBLE : 9 secondes, tous gestes, paroles, rires et visuels compris. Cible "
        "indicative : préserver le débit naturel.",
        "DÉCOR ET AXE :",
        "Cuisine ouverte de l’appartement connu. Inaya à GAUCHE IMAGE, Rayan à DROITE IMAGE.",
        "ACTION, GESTES ET CAMÉRA : Inaya pose sa question. Rayan répond. Elle sourit.",
        "RÉPLIQUES EXACTES, DANS CET ORDRE :",
        f"INAYA — « Question numéro {n} ? »",
        "RAYAN — « Ouais. »",
        "VISUELS ET FIN DIRECTEMENT GÉNÉRÉS PAR GROK — MUETS : Aucun texte.",
        "RACCORD À CONSERVER : Aucun baiser.",
        "",
        "-" * 70,
    ]
    return ("\n\n" if aere else "\n").join(lignes)


def pack(aere: bool = False) -> str:
    recap = "\n".join(
        f"CLIP {n:02d} — TÉLÉPHONE(S)\nAucun téléphone.\nCLIP {n:02d} — VISUEL MUET\nAucun texte."
        for n in (1, 2, 3))
    return "\n".join([
        "MA SÉRIE", "ÉPISODE 04 — TITRE", "",
        "6. PROMPTS GROK COMPLETS — IMAGE PUIS VIDÉO", "",
        *(fiche(n, aere) for n in (1, 2, 3)),
        "8. INTERFACES ET TEXTES", recap, "", "FIN DU DOCUMENT",
    ])


class TestFichesEnRubriques(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()

    def lire(self, aere=False):
        return services.analyser_pack(pack(aere), "chronique")

    def test_les_plans_sont_les_fiches_pas_le_recapitulatif(self):
        for aere in (False, True):
            res = self.lire(aere)
            self.assertEqual([s["numero"] for s in res.scenes], [1, 2, 3])
            for s in res.scenes:
                self.assertIn("Créer UNE image", s["prompt_image"])
                self.assertIn("Créer UN seul clip", s["prompt_video"])

    def test_les_planches_en_liste_donnent_les_personnages(self):
        for aere in (False, True):
            res = self.lire(aere)
            self.assertEqual([p["surnom"] for p in res.personnages], ["INAYA", "RAYAN"])
            for s in res.scenes:
                self.assertEqual([r["nom"] for r in s["refs_noms"]], ["Inaya", "Rayan"])

    def test_la_consigne_de_duree_ne_coupe_pas_le_prompt_video(self):
        s = self.lire().scenes[0]
        self.assertIn(s["duree"], (9, 10))  # 10 : la durée du moteur juste au-dessus
        self.assertIn("DURÉE CIBLE : 9 secondes, tous gestes", s["prompt_video"])
        self.assertIn("ACTION, GESTES ET CAMÉRA", s["prompt_video"])
        self.assertEqual([d["texte"] for d in s["dialogues"]], ["Question numéro 1 ?", "Ouais."])

    def test_le_decor_reste_dans_les_deux_prompts(self):
        s = self.lire().scenes[0]
        self.assertIn("Inaya à GAUCHE IMAGE", s["prompt_image"])
        self.assertIn("ÉTAT INITIAL : Mains libres", s["prompt_image"])
        self.assertIn("Inaya à GAUCHE IMAGE", s["prompt_video"])

    def test_le_visuel_de_fin_suit_le_prompt_et_le_trait_n_y_est_pas(self):
        s = self.lire().scenes[0]
        self.assertIn("VISUELS ET FIN", s["prompt_video"])
        self.assertNotIn("-----", s["prompt_video"])
        self.assertNotIn("-----", s["prompt_image"])

    def test_la_liste_de_references_n_est_pas_un_titre_de_planche(self):
        self.assertIsNone(parser_v6.RE_PLANCHE_TITRE.match(
            "PLANCHES À JOINDRE — PERSONNES VISIBLES UNIQUEMENT :"))
        self.assertIsNotNone(parser_v6.RE_PLANCHE_TITRE.match("PLANCHE DE RÉFÉRENCE — ROX"))

    def test_references_en_liste_a_puces(self):
        refs = parser_v6._decouper_refs(
            "- Inaya : /w/exec-56a0.png\n- Rayan : /w/exec-91b3.png")
        self.assertEqual([r["nom"] for r in refs], ["Inaya", "Rayan"])


VIDEO = "\n".join([
    "Créer UN seul clip photoréaliste vertical 9:16 depuis l’image de départ. " + "Règle. " * 60,
    "DURÉE CIBLE : 8 secondes, tous gestes, paroles, rires et visuels compris.",
    "PERSONNES ET IDENTITÉS :",
    "INAYA — Identité de la planche de référence, à conserver : femme adulte. " + "Trait du visage. " * 40,
    "RAYAN — PLANCHE VALIDÉE, À CONSERVER STRICTEMENT : homme adulte. " + "Trait du visage. " * 40,
    "DÉCOR ET AXE :",
    "Cuisine ouverte. Inaya à GAUCHE IMAGE, Rayan à DROITE IMAGE. " + "Meuble du décor. " * 60,
    "TENUES À CONSERVER :",
    "INAYA — Top CHOCOLAT. " + "Détail de tenue. " * 40,
    "POINT DE DÉPART : Mains libres, verres posés.",
    "ACTION, GESTES ET CAMÉRA : Inaya pose sa question. Rayan répond directement. "
    "Elle enchaîne sa vérification. Caméra stable.",
    "PRIORITÉ ABSOLUE : VOIX FLUIDES ET NATURELLES à vitesse normale. " + "Consigne de voix. " * 40,
    "ATTRIBUTION DES VOIX :",
    "INAYA — VOIX DIRECTE DANS LA SCÈNE. Voix féminine médium. " + "Nuance de voix. " * 30,
    "RAYAN — VOIX DISTANTE DANS LE TÉLÉPHONE, aucun visage visible. " + "Nuance de voix. " * 30,
    "RÉPLIQUES EXACTES, DANS CET ORDRE :",
    "INAYA — « Si j’suis pas ta petite sœur, j’suis quoi ? »",
    "RAYAN [AU TÉLÉPHONE, HORS CHAMP] — « Une fille qui m’plaît. »",
    "TÉLÉPHONE ET INTERFACE :",
    "Aucun téléphone n’est utilisé dans ce clip. Tous restent rangés.",
    "TEXTES EXACTS D’ÉCRAN, MUETS :",
    "• « Elle est rentrée. »",
    "RACCORDS À CONSERVER : Pas de baiser. " + "Rappel de continuité. " * 30,
    "FIN DE FICHE : aucun mot ou geste de couple supplémentaire.",
    "-" * 60,
])


class TestCompacteurEnRubriques(unittest.TestCase):
    def setUp(self):
        self.court = condense.condenser(VIDEO, 8)

    def test_il_tient_sous_la_limite(self):
        self.assertTrue(self.court.tient)

    def test_l_action_et_le_depart_restent_entiers(self):
        self.assertIn("ACTION, GESTES ET CAMÉRA : Inaya pose sa question. Rayan répond "
                      "directement. Elle enchaîne sa vérification. Caméra stable.", self.court.texte)
        self.assertIn("POINT DE DÉPART : Mains libres, verres posés.", self.court.texte)

    def test_les_repliques_et_les_textes_d_ecran_restent_mot_pour_mot(self):
        for mots in ("INAYA — « Si j’suis pas ta petite sœur, j’suis quoi ? »",
                     "RAYAN [AU TÉLÉPHONE, HORS CHAMP] — « Une fille qui m’plaît. »",
                     "• « Elle est rentrée. »"):
            self.assertIn(mots, self.court.texte)

    def test_qui_parle_en_direct_et_qui_est_au_telephone(self):
        self.assertIn("INAYA — VOIX DIRECTE DANS LA SCÈNE.", self.court.texte)
        self.assertIn("RAYAN — VOIX DISTANTE DANS LE TÉLÉPHONE, aucun visage visible.",
                      self.court.texte)

    def test_qui_est_ou_dans_l_image(self):
        self.assertIn("Inaya à GAUCHE IMAGE, Rayan à DROITE IMAGE.", self.court.texte)

    def test_les_blocs_generaux_sont_remplaces(self):
        self.assertNotIn("PRIORITÉ ABSOLUE", self.court.texte)
        self.assertNotIn("Consigne de voix.", self.court.texte)
        self.assertEqual(self.court.texte.count("VOIX : français de France"), 1)

    def test_un_plan_sans_telephone_ne_recoit_pas_le_mode_d_emploi_des_ecrans(self):
        self.assertNotIn("ÉCRANS DE TÉLÉPHONE", self.court.texte)
        self.assertNotIn("Aucun téléphone n’est utilisé", self.court.texte)

    def test_ni_trait_de_fiche_ni_titre_de_rubrique_vide(self):
        self.assertNotIn("-----", self.court.texte)
        self.assertNotIn("FIN DE FICHE", self.court.texte)
        lignes = self.court.texte.split("\n")
        for i, ligne in enumerate(lignes[:-1]):
            if ligne.endswith(" :") and ligne.isupper():
                self.assertFalse(lignes[i + 1].endswith(" :") and lignes[i + 1].isupper(),
                                 f"rubrique vide : {ligne}")


if __name__ == "__main__":
    unittest.main()
