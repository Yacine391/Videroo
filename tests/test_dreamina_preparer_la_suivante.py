"""Pendant que Dreamina calcule une vidéo, la suivante est préparée — jamais envoyée.

27 novembre 2026 : en illimité, Dreamina fait attendre chaque vidéo près d'une
heure, une seule à la fois. La scène suivante est mise en place dans la zone de
saisie pendant cette attente (réglages, références, prompt) ; dès que la vidéo en
cours est rangée, il ne reste qu'à revérifier et cliquer. La préparation ne touche
aucun bouton d'envoi.
"""
import inspect
import unittest
from pathlib import Path
from unittest import mock

import tests
from videroo import db, runner, services
from videroo.adapters import base, dreamina

PROMPT = "RÈGLES : clip.\nINAYA — « C’est mon mug, ça. »\nFIN DU CLIP : sans silence."
NOMS = ["scene-05_image", "R1_inaya"]


class PageFactice:
    url = "https://dreamina.capcut.com/ai-tool/generate?workspace=1&type=video"

    def __init__(self, texte, references=2):
        self.texte = texte
        self.references = references

    def locator(self, selecteur):
        page = self

        class Zone:
            first = None

            def inner_text(self, timeout=0):
                return page.texte
        zone = Zone()
        zone.first = zone
        return zone

    def evaluate(self, script, *a):
        return {"vide": False, "references": self.references}


def contexte(cible_id=5, prompt=PROMPT, tmp=None):
    joints = []
    if tmp is not None:
        for nom in NOMS:
            f = Path(tmp) / f"{nom}.png"
            f.write_bytes(b"x")
            joints.append(f)
    return base.ContexteTache(
        projet_id=1, tache_id=None, cible_type="video", cible_id=cible_id,
        libelle=f"Video scene {cible_id}", prompt=prompt, dossier_projet=Path("."),
        chemin_sortie=Path("scene-05_video.mp4"), fichiers_joints=joints, duree=8)


class TestPreparation(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.outil = dreamina.AdaptateurDreamina()
        self.outil._preparations_ratees = {}
        self.ctx = contexte(tmp=self.tmp)
        self.saisi = "scene-05_image R1_inaya " + dreamina.prompt_complet(NOMS, PROMPT)

    def test_la_preparation_ne_touche_aucun_bouton_d_envoi(self):
        for fonction in (self.outil.preparer, self.outil._etapes, self.outil._saisie_intacte):
            source = inspect.getsource(fonction)
            self.assertNotIn("submit-button", source)
            self.assertNotIn("sur_envoi", source)

    def test_preparer_pose_tout_et_le_retient(self):
        page = PageFactice(self.saisi)
        faits = []
        etapes = [(n, lambda n=n: (faits.append(n) or True, "")) for n in ("a", "b", "c")]
        with mock.patch.object(self.outil, "_etapes", return_value=etapes):
            self.assertTrue(self.outil.preparer(page, self.ctx))
        self.assertEqual(faits, ["a", "b", "c"])
        self.assertTrue(self.outil._est_preparee(page, self.ctx, NOMS, PROMPT))

    def test_une_etape_ratee_rien_n_est_retenu_et_pas_de_boucle(self):
        page = PageFactice(self.saisi)
        etapes = [("réglage", lambda: (False, "liste absente"))]
        with mock.patch.object(self.outil, "_etapes", return_value=etapes) as e:
            for _ in range(4):
                self.assertFalse(self.outil.preparer(page, self.ctx))
        self.assertEqual(e.call_count, 2)  # deux essais, pas de boucle
        self.assertFalse(self.outil._est_preparee(page, self.ctx, NOMS, PROMPT))

    def test_une_autre_scene_n_est_pas_celle_preparee(self):
        page = PageFactice(self.saisi)
        with mock.patch.object(self.outil, "_etapes", return_value=[]):
            self.outil.preparer(page, self.ctx)
        autre = contexte(cible_id=7, tmp=self.tmp)
        self.assertFalse(self.outil._est_preparee(page, autre, NOMS, PROMPT))
        # même scène mais prompt corrigé entre-temps : on ne part pas avec l'ancien
        self.assertFalse(self.outil._est_preparee(page, self.ctx, NOMS, PROMPT + " Fin."))

    def test_zone_de_saisie_modifiee_la_preparation_ne_vaut_plus(self):
        with mock.patch.object(self.outil, "_etapes", return_value=[]):
            self.outil.preparer(PageFactice(self.saisi), self.ctx)
        self.assertFalse(self.outil._est_preparee(
            PageFactice("scene-05_image R1_inaya RÈGLES : clip."), self.ctx, NOMS, PROMPT))
        self.assertFalse(self.outil._est_preparee(
            PageFactice(self.saisi, references=0), self.ctx, NOMS, PROMPT))

    def test_deja_prete_on_reverifie_les_reglages_sans_rien_retaper(self):
        noms = [n for n, _ in self.outil._etapes(None, self.ctx, [], NOMS, PROMPT, True)]
        self.assertIn("modèle Seedance 2.0", noms)
        self.assertIn("format 9:16 en 720P", noms)
        self.assertIn("prompt préparé toujours en place", noms)
        for saute in ("zone vidée", "références jointes", "prompt saisi"):
            self.assertNotIn(saute, noms)

    def test_l_envoi_garde_ses_controles_meme_apres_preparation(self):
        source = inspect.getsource(self.outil.generer)
        apres = source[source.index("_est_preparee"):]
        for controle in ("_attendre_place_libre", "illimite", 'cout != "0"', "ctx.sur_envoi()"):
            self.assertIn(controle, apres)
        self.assertLess(apres.index('cout != "0"'), apres.index("submit-button"))


class TestQuelleEstLaSuivante(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        self.pid = services.creer_projet("Le pote de mon frère")
        db.exec1("UPDATE projets SET pipeline=1 WHERE id=?", (self.pid,))
        self.scenes = [
            db.exec1("INSERT INTO scenes (projet_id, numero, titre, duree, valide)"
                     " VALUES (?, ?, 'S', 8, 1)", (self.pid, n))
            for n in (1, 2, 3)]

    def suivante(self, cible, etats):
        with mock.patch.object(runner.reglages, "fournisseur_video", return_value="dreamina"), \
                mock.patch.object(runner, "etat_cible",
                                  side_effect=lambda p, g, c: (etats.get(c, runner.A_FAIRE), "")), \
                mock.patch.object(runner, "_libelle_de", return_value="Video"), \
                mock.patch.object(runner, "chemin_attendu", return_value=Path("x.mp4")), \
                mock.patch.object(runner, "construire_contexte",
                                  side_effect=lambda t, c: t["cible_id"]):
            return runner.contexte_de_la_suivante("dreamina", self.pid, cible)

    def test_la_scene_suivante_dans_l_ordre(self):
        a, b, c = self.scenes
        self.assertEqual(self.suivante(a, {a: runner.ATTENTE}), b)
        self.assertEqual(self.suivante(b, {a: runner.FAIT, b: runner.ATTENTE}), c)

    def test_une_regeneration_en_file_passe_d_abord(self):
        a, b, c = self.scenes
        db.exec1("INSERT INTO taches (projet_id, cible_type, cible_id, libelle, fournisseur, mode,"
                 " origine, statut, envoye, cree_le) VALUES (?, 'video', ?, 'V', 'dreamina',"
                 " 'auto', 'manuel', 'en_attente', 0, ?)", (self.pid, c, db.maintenant()))
        self.assertEqual(self.suivante(a, {a: runner.ATTENTE}), c)

    def test_rien_au_dela_d_un_element_bloque(self):
        a, b, c = self.scenes
        self.assertIsNone(self.suivante(a, {a: runner.ATTENTE, b: runner.BLOQUE}))

    def test_chaine_arretee_rien_a_preparer(self):
        db.exec1("UPDATE projets SET pipeline=0 WHERE id=?", (self.pid,))
        self.assertIsNone(self.suivante(self.scenes[0], {}))

    def test_un_autre_fournisseur_ne_prepare_rien(self):
        self.assertIsNone(runner.contexte_de_la_suivante("grok", self.pid, self.scenes[0]))


if __name__ == "__main__":
    unittest.main()
