"""Les « Références visuelles à joindre » écrites en phrase, pas en liste de noms.

20 novembre 2026, épisode 7 d'une série en plans : « Nour seule », « Nesrine
puis Nour », « Nour (principalement), Nesrine en contrechamp optionnel ». Seul
un nom nu était reconnu : 9 clips sur 16 restaient sans personnage. Et « Nesrine
visible uniquement comme expéditrice sur capture » ne doit PAS joindre sa
planche : elle n'est pas dans l'image, seulement son nom sur un écran.
"""
import unittest

import tests
from videroo import parser_v6, services


def clip(numero: int, refs: str) -> str:
    return f"""CLIP GROK {numero:02d}/03 — TITRE {numero}
Durée maximale et cible : 10 secondes, soit 00:00–00:10 du montage brut.
Références visuelles à joindre : {refs}
PROMPT IMAGE DE DÉPART :
Créer une photo verticale 9:16 dans le salon, lumière du soir.
PROMPT VIDÉO GROK :
Animer l'image de départ sans altérer les visages.
NOUR : « On y va. »
"""


def lier(refs: str, surnoms=("NOUR", "AMINE", "NESRINE", "L'EX D'AMINE")) -> tuple[list, list]:
    res = parser_v6.ResultatImport(brut="")
    res.personnages = [
        {"code": f"R{i}", "surnom": s, "etat": "UNIQUE"} for i, s in enumerate(surnoms, 1)
    ]
    res.scenes = [{"numero": 1, "refs_noms": parser_v6._decouper_refs(refs)}]
    parser_v6._lier_refs(res)
    return res.scenes[0]["refs_codes"], [a.message for a in res.avertissements]


class TestReferencesEnMots(unittest.TestCase):
    def test_un_nom_suivi_d_une_precision(self):
        self.assertEqual(lier("Nour seule.")[0], ["R1"])
        self.assertEqual(lier("Nour (principalement), Nesrine en contrechamp optionnel.")[0],
                         ["R1", "R3"])

    def test_puis_et_ou_separent_les_personnages(self):
        self.assertEqual(lier("Nesrine puis Nour.")[0], ["R3", "R1"])
        self.assertEqual(lier("Nour et/ou Nesrine en contrechamp.")[0], ["R1", "R3"])

    def test_un_personnage_seulement_ecrit_n_est_pas_dans_l_image(self):
        codes, avertis = lier(
            "Nour seule; Nesrine visible uniquement comme expéditrice sur capture."
        )
        self.assertEqual(codes, ["R1"])
        self.assertEqual(avertis, [])
        codes, avertis = lier("Nour seule; ex uniquement par messages écrits.")
        self.assertEqual(codes, ["R1"])
        self.assertEqual(avertis, [])
        codes, avertis = lier("Nour seule; ex par messages écrits.")
        self.assertEqual(codes, ["R1"])
        self.assertEqual(avertis, [])

    def test_une_remarque_sans_nom_n_est_pas_un_personnage_manquant(self):
        codes, avertis = lier("Nour et Nesrine, l’une en contrechamp de l’autre.")
        self.assertEqual(codes, ["R1", "R3"])
        self.assertEqual(avertis, [])

    def test_un_nom_inconnu_reste_signale(self):
        codes, avertis = lier("Nour et Karim.")
        self.assertEqual(codes, ["R1"])
        self.assertTrue(any("Karim" in m for m in avertis))

    def test_un_nom_plus_long_n_est_pas_pris_pour_un_autre(self):
        # « Amine » ne doit pas désigner « L'ex d'Amine », ni l'inverse.
        self.assertEqual(lier("Amine.")[0], ["R2"])
        self.assertEqual(lier("L'ex d'Amine.")[0], ["R4"])


class TestTitreDesClipsNumerotes(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()

    def test_le_titre_ne_garde_pas_le_total_des_clips(self):
        pid = services.creer_projet("Série", type_histoire="serie")
        pack = clip(1, "Nour.") + "\n" + clip(2, "Nour.") + "\n" + clip(3, "Nour.")
        r = services.analyser_pack(pack, "serie", pid)
        self.assertEqual([s["titre"] for s in r.scenes], ["TITRE 1", "TITRE 2", "TITRE 3"])


if __name__ == "__main__":
    unittest.main()
