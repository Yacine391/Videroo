"""La conversation ChatGPT d'une histoire est propre à chaque compte.

26 novembre 2026 : Laura devient le secours de Jules quand le quota d'images
de Jules est atteint. Le chat mémorisé du projet a été ouvert dans le compte de
Jules : dans le navigateur de Laura, il n'existe pas, et les planches qu'il
contient non plus.
"""
import unittest

import tests
from videroo import comptes, db, runner, services

CHAT_JULES = "https://chatgpt.com/c/chat-de-jules"
CHAT_LAURA = "https://chatgpt.com/c/chat-de-laura"


class TestChatParCompte(unittest.TestCase):
    def setUp(self):
        tests.reinitialiser()
        db.exec1("DELETE FROM comptes_ia")
        self.jules = comptes.ajouter("chatgpt", "Jules")
        self.laura = comptes.ajouter("chatgpt", "Laura")
        self.pid = services.creer_projet("Histoire")
        db.exec1("UPDATE projets SET chatgpt_chat_url=?, refs_dans_chat=1 WHERE id=?",
                 (CHAT_JULES, self.pid))

    def projet(self):
        return db.q1("SELECT * FROM projets WHERE id=?", (self.pid,))

    def test_l_ancien_chat_reste_celui_du_compte_de_tete(self):
        self.assertEqual(runner.conversation_chatgpt(self.projet(), self.jules), CHAT_JULES)
        self.assertEqual(runner.conversation_chatgpt(self.projet(), self.laura), "")

    def test_le_compte_de_secours_garde_son_propre_chat(self):
        runner.memoriser_conversation(self.pid, "chatgpt", CHAT_LAURA, self.laura)
        self.assertEqual(runner.conversation_chatgpt(self.projet(), self.laura), CHAT_LAURA)
        self.assertEqual(runner.conversation_chatgpt(self.projet(), self.jules), CHAT_JULES)

    def test_un_chat_ouvert_par_le_secours_n_est_pas_donne_a_jules(self):
        db.exec1("UPDATE projets SET chatgpt_chat_url=NULL WHERE id=?", (self.pid,))
        runner.memoriser_conversation(self.pid, "chatgpt", CHAT_LAURA, self.laura)
        self.assertEqual(self.projet()["chatgpt_chat_url"], CHAT_LAURA)
        self.assertEqual(runner.conversation_chatgpt(self.projet(), self.jules), "")

    def test_les_planches_du_chat_ne_valent_que_pour_son_compte(self):
        self.assertTrue(runner.planches_dans_le_chat(self.pid))
        comptes.marquer_quota_epuise(self.jules, "Limite d'images atteinte.")
        self.assertFalse(runner.planches_dans_le_chat(self.pid))


if __name__ == "__main__":
    unittest.main()
