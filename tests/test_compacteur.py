"""Le prompt vidéo d'un pack est compacté tout seul sous la limite de Dreamina.

27 novembre 2026 : les prompts vidéo d'un pack font 5 500 à 9 500 caractères,
Dreamina en accepte 4 000. Ceux du premier épisode avaient été réécrits à la
main ; pour l'épisode suivant, rien ne partait. Le compacteur garde mot pour
mot les répliques, l'état initial, l'action et les écrans, remplace les blocs
généraux par leur version courte et retire des phrases entières, les moins
utiles d'abord.
"""
import unittest

import tests
from videroo import condense, db, parser_v6, services
from videroo.adapters import dreamina

GENERAL = ("Créer UN clip photoréaliste vertical 9:16 depuis l’image de départ, avec exactement "
           "les mêmes personnages, visages, vêtements, objets et lieu. Tous les gestes, rires, "
           "voix, interfaces de téléphone, textes et changements de cadrage décrits doivent être "
           "générés directement PAR GROK dans ce clip. Les textes à l’écran restent muets. "
           "Caméra sobre. Aucun ralenti, regard figé ou immobilité pour remplir le temps.")
VOIX = ("VOIX FLUIDES ET NATURELLES OBLIGATOIRES. Français familier de France, voix adultes "
        "humaines, mots liés, contractions naturelles et intonations vivantes. " * 6)
TELEPHONE = ("Grok génère l’interface demandée DANS la face de l’écran, nette et lisible, en "
             "français, avec le propriétaire, le contact et les états indiqués ci-dessous. "
             "Perspective réaliste, texte non inversé, aucun écran sur le dos de la coque. " * 3)
TENUE = ("25 ans. Même ensemble technique NOIR que dans le pilote : veste zippée largement "
         "fermée, col de tee-shirt BLANC visible, pantalon noir fuselé, baskets NOIRES. Même "
         "CASQUETTE NOIRE portée À L’ENVERS, moustache fine et petit bouc nets. Montre à bracelet "
         "NOIR au poignet GAUCHE, aucune sacoche. Son visage approuvé ne change pas. Aucune "
         "modification de la fermeture de veste, de la casquette ou des accessoires.")
LIEU = ("Même soirée, berline compacte GRIS FONCÉ garée devant le parvis. Moteur ÉTEINT, "
        "portières fermées, sièges noirs, conduite à gauche. Vue NON MIROIR depuis le tableau de "
        "bord : Rayan à DROITE DE L’IMAGE, Inaya à GAUCHE DE L’IMAGE. Deux ceintures attachées. "
        "Lumière de fin de journée identique à la dernière scène du pilote. Rue immobile. " * 2)


def fiche(repliques, cible=9):
    return "\n".join([
        GENERAL,
        f"CIBLE : {cible} secondes à vitesse naturelle, paroles et gestes compris.",
        "VISIBLES : Inaya et Rayan. VOIX À DISTANCE : Mehdi, uniquement ses mots.",
        f"LIEU : {LIEU}",
        f"TENUE INAYA : {TENUE}",
        f"TENUE RAYAN : {TENUE}",
        "ÉTAT INITIAL : Rayan tient son iPhone noir main droite, appel avec Mehdi connecté. "
        "Clés dans le vide-poche ; sac d’Inaya au plancher passager.",
        "ACTION ET CAMÉRA À GÉNÉRER : Rayan reprend la parole. Grok montre brièvement la face de "
        "l’iPhone, puis revient au plan à deux. Grok termine le clip sur ce mouvement.",
        VOIX,
        "TÉLÉPHONE — VISUEL À GÉNÉRER PAR GROK",
        TELEPHONE,
        "PROPRIÉTAIRE : Rayan. APPLICATION : Téléphone d’iPhone — appel EN COURS. CONTACT : Mehdi.",
        "ÉVOLUTION EXACTE DE L’ÉCRAN : Bulle grise : « T’es rentrée ? ». Inaya envoie « Non, je "
        "mange avec Rayan. Mehdi sait. » : bulle bleue à droite.",
        "SON : Mehdi seul est légèrement filtré par le haut-parleur. Pas de sonnerie.",
        "INTENTION DE JEU : Rayan annonce le détour, d’un ton quotidien. Mehdi reste bref. "
        "Inaya reprend sa place dans la décision.",
        "RÉPLIQUES EXACTES — LES NOMS ET INDICATIONS ENTRE CROCHETS NE SONT PAS PRONONCÉS",
        *repliques,
        "CONTINUITÉ À CONSERVER : Mehdi connaît le restaurant AVANT tout trajet. Ne pas répéter "
        "« Avec toi, j’suis tranquille ».",
        "VISUEL ET FIN DE CLIP DIRECTEMENT GÉNÉRÉS PAR GROK : Grok affiche en haut « ÉPISODE 2 », "
        "texte blanc muet ; il disparaît ensuite.",
    ])


REPLIQUES = [
    "RAYAN — « Elle a pas mangé. On passe au Tasty Crusty, après j’la ramène. »",
    "MEHDI [AU TÉLÉPHONE, HORS CHAMP] — « Fais pas traîner. »",
    "INAYA — « Vous avez fini d’organiser ma soirée ? »",
]


class TestCompacteur(unittest.TestCase):
    def setUp(self):
        self.prompt = fiche(REPLIQUES)
        self.c = condense.condenser(self.prompt, 9, budget=2600)
        self.lignes = self.c.texte.split("\n")

    def test_le_prompt_d_origine_depasse_et_le_condense_tient(self):
        self.assertGreater(len(self.prompt), 4000)
        self.assertTrue(self.c.tient)
        self.assertLessEqual(len(self.c.texte), 2600)

    def test_les_repliques_sont_gardees_mot_pour_mot(self):
        for r in REPLIQUES:
            self.assertIn(r, self.lignes)

    def test_etat_initial_action_et_ecrans_sont_intacts(self):
        self.assertIn("ÉTAT INITIAL : Rayan tient son iPhone noir main droite, appel avec Mehdi "
                      "connecté. Clés dans le vide-poche ; sac d’Inaya au plancher passager.",
                      self.lignes)
        self.assertIn("« Non, je mange avec Rayan. Mehdi sait. »", self.c.texte)
        self.assertIn("PROPRIÉTAIRE : Rayan.", self.c.texte)

    def test_les_blocs_generaux_sont_remplaces_par_leur_version_courte(self):
        self.assertEqual(self.lignes[0], condense.CONSIGNE_REGLES_V2)
        self.assertEqual(self.lignes[1], condense.CONSIGNE_VOIX)
        self.assertIn(condense.CONSIGNE_TELEPHONE, self.lignes)
        self.assertNotIn("mots liés", self.c.texte)
        self.assertEqual(self.c.texte.count("VOIX :"), 1)

    def test_plus_un_mot_grok(self):
        self.assertNotIn("grok", self.c.texte.lower())
        self.assertIn("Le clip montre brièvement la face", self.c.texte)
        self.assertIn("Le clip se termine sur ce mouvement", self.c.texte)

    def test_la_duree_de_la_scene_est_dite(self):
        self.assertIn("DURÉE : 9 s, paroles et gestes compris, sans attente ajoutée.", self.lignes)

    def test_qui_est_ou_survit_au_reste_du_lieu(self):
        self.assertIn("Rayan à DROITE DE L’IMAGE, Inaya à GAUCHE DE L’IMAGE", self.c.texte)
        self.assertNotIn("Rue immobile", self.c.texte)

    def test_la_continuite_part_en_premier_et_c_est_dit(self):
        self.assertNotIn("CONTINUITÉ", self.c.texte)
        self.assertTrue(any(r.startswith("CONTINUITÉ") for r in self.c.retire))

    def test_un_prompt_court_garde_toutes_ses_phrases(self):
        court = "LIEU : Cuisine claire.\nÉTAT INITIAL : Inaya tient un mug.\nINAYA — « C’est mon mug, ça. »"
        c = condense.condenser(court, 8)
        self.assertEqual(c.retire, [])
        for ligne in court.split("\n"):
            self.assertIn(ligne, c.texte.split("\n"))

    def test_trop_long_meme_compacte_c_est_dit_et_les_repliques_restent(self):
        c = condense.condenser(self.prompt, 9, budget=900)
        self.assertFalse(c.tient)
        for r in REPLIQUES:
            self.assertIn(r, c.texte)

    def test_une_phrase_ne_coupe_jamais_une_citation(self):
        self.assertEqual(
            condense.phrases("Elle envoie « Non. Mehdi sait. » puis pose le téléphone. Fin."),
            ["Elle envoie « Non. Mehdi sait. » puis pose le téléphone.", "Fin."])

    def test_le_budget_laisse_la_place_des_mentions(self):
        noms = ["scene-16_image", "R1_inaya", "R2_rayan", "R3_mehdi", "R4_imen"]
        self.assertLessEqual(dreamina.longueur_envoyee(noms, "x" * condense.BUDGET),
                             dreamina.LIMITE_PROMPT)


class TestLectureDuPack(unittest.TestCase):
    def test_la_voix_au_telephone_est_une_replique(self):
        d = parser_v6._extraire_dialogues("\n".join(REPLIQUES))
        self.assertEqual([x["etiquette"] for x in d], ["RAYAN", "MEHDI", "INAYA"])
        self.assertEqual(d[1]["indice"], "AU TÉLÉPHONE, HORS CHAMP")
        self.assertEqual(d[1]["texte"], "Fais pas traîner.")

    def test_une_consigne_n_est_pas_un_personnage(self):
        noms = [r["nom"] for r in parser_v6._decouper_refs(
            "Inaya et Rayan, une seule occurrence de chacun.")]
        self.assertEqual(noms, ["Inaya", "Rayan"])

    def test_scenario_et_prompt_video_qui_divergent(self):
        pack = "\n".join([
            "CLIP 01 — ÇA TE VA ? | 00:00–00:07 | 7 s",
            "RAYAN — « Vas-y, salem. »",
            "INAYA — « Ouais, j’ai la dalle. »",
            "CLIP 02 — APRÈS TOI | 00:07–00:14 | 7 s",
            "RAYAN — « Vas-y, après toi. »",
            "========",
            "CLIP 01 — ÇA TE VA ? | CIBLE 7 s | 00:00–00:07",
            "PROMPT VIDÉO GROK",
            "RAYAN — « Vas-y, j’te laisse. »",
            "INAYA — « Ouais, j’ai la dalle. »",
            "CLIP 02 — APRÈS TOI | CIBLE 7 s | 00:07–00:14",
            "RAYAN — « Vas-y, après toi. »",
        ])
        ecarts = condense.repliques_divergentes(pack)
        self.assertEqual([e["numero"] for e in ecarts], [1])
        self.assertEqual(ecarts[0]["ecarts"], [("Vas-y, salem.", "Vas-y, j’te laisse.")])


class TestScenesCorrigeesALaMain(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Le pote de mon frère")
        self.prompt = fiche(REPLIQUES)
        self.sid = db.exec1(
            "INSERT INTO scenes (projet_id, numero, titre, duree, prompt_video, dialogues,"
            " prompt_video_court) VALUES (?, 1, 'CLIP', 9, ?, '[]', ?)",
            (self.pid, self.prompt, condense.condenser(self.prompt, 9).texte))

    def scene(self):
        return db.q1("SELECT * FROM scenes WHERE id=?", (self.sid,))

    def test_corriger_une_replique_met_a_jour_le_condense_et_les_repliques(self):
        neuf = self.prompt.replace("« Fais pas traîner. »", "« Trainez pas. »")
        services.maj_scene(self.sid, {"prompt_video": neuf.replace("\n", "\r\n"),
                                       "prompt_video_court": self.scene()["prompt_video_court"]})
        s = self.scene()
        self.assertIn("MEHDI [AU TÉLÉPHONE, HORS CHAMP] — « Trainez pas. »", s["prompt_video_court"])
        self.assertNotIn("Fais pas traîner", s["prompt_video_court"])
        self.assertIn("Trainez pas.", s["dialogues"])
        self.assertEqual(s["nb_repliques"], 3)
        self.assertNotIn("\r", s["prompt_video"])

    def test_un_condense_retouche_a_la_main_est_respecte(self):
        services.maj_scene(self.sid, {"prompt_video": self.prompt,
                                       "prompt_video_court": "MON TEXTE"})
        self.assertEqual(self.scene()["prompt_video_court"], "MON TEXTE")


if __name__ == "__main__":
    unittest.main()
