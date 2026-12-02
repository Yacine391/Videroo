"""Contrat commun aux adaptateurs d'automatisation."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


# Etats possibles a la sortie d'un adaptateur.
TERMINE = "termine"           # resultat reel telecharge et verifie
A_VERIFIER = "a_verifier"      # on ne sait pas : surtout ne pas relancer
ECHEC = "echec"                # echec explicite, relance manuelle seulement
INTERVENTION = "intervention"  # connexion, captcha : projet mis en pause
QUOTA = "quota"                # quota atteint AVANT tout envoi : on peut basculer
# Rien n'est parti ET ce n'est pas un raté : la place n'était pas libre chez le
# fournisseur, ou un arrêt a coupé l'attente. La tâche est rangée sans compter
# comme une tentative ; la chaîne remettra l'élément en file, à sa place.
REPORTE = "reporte"


@dataclass
class ContexteTache:
    projet_id: int
    tache_id: int
    cible_type: str                 # planche | image | video | miniature
    cible_id: int
    libelle: str
    prompt: str
    dossier_projet: Path
    chemin_sortie: Path
    fichiers_joints: list[Path] = field(default_factory=list)
    duree: int | None = None
    serie: str = ""
    episode: int = 1
    url_chat: str = ""
    chat_compte: str = ""          # chat dédié du compte en cours, s'il en a un
    profil: str = "principal"
    compte_id: int = 0
    compte_libelle: str = ""
    #: Passe a True A L'INSTANT OU le prompt part vraiment chez le fournisseur.
    #  C'est le seul fait qui distingue un echec sans aucun quota depense (la
    #  piece jointe n'a pas pu etre ajoutee, la zone de saisie ne s'est pas
    #  videe) d'un echec apres envoi. Le premier peut etre retente tout seul,
    #  le second jamais : il faudrait te le demander.
    envoye: bool = False
    extras: dict = field(default_factory=dict)
    journaliser: Callable[[str], None] = lambda message: None
    #: Appelé JUSTE AVANT le clic d'envoi : la base note « envoyé » avant que le
    #  prompt parte. Un arrêt après ce point laisse la tâche « à vérifier » ; un
    #  arrêt avant la remet simplement dans la file (rien n'était parti).
    sur_envoi: Callable[[], None] = lambda: None
    #: Rend le contexte de la PROCHAINE génération à faire chez ce fournisseur (ou
    #  None). Pendant qu'il attend la vidéo en cours, l'adaptateur s'en sert pour
    #  préparer la suivante dans la zone de saisie — sans jamais l'envoyer.
    suivante: Callable[[], "ContexteTache | None"] = lambda: None


@dataclass
class ResultatGeneration:
    etat: str
    message: str
    chemin: str = ""
    instruction: str = ""   # ce que l'utilisateur doit faire, en francais
    url: str = ""
    simulation: bool = False
    #: Le fournisseur a annonce la fin du quota APRES l'envoi. On met le compte
    #  de cote pour la suite, sans relancer quoi que ce soit sur cet element.
    compte_a_court: bool = False
    #: Le fournisseur a refusé le CONTENU (modération), écrit dans sa réponse :
    #  rien n'a été produit, il n'y a rien à récupérer.
    refus_contenu: bool = False
    #: Le fournisseur a écrit qu'il n'a RIEN lancé (ex. Dreamina : « une génération
    #  à la fois »). La tâche redevient « rien envoyé » : sa reprise ne coûte rien.
    rien_envoye: bool = False
    #: Relecture sans résultat parce qu'AUCUNE trace de l'envoi n'est visible
    #  chez le fournisseur (pas de carte à ce nom) — à ne pas confondre avec
    #  « pas encore prêt ». Au bout de quelques relectures, la décision te revient.
    introuvable: bool = False
    #: Relecture qui PROUVE que le fournisseur a fini sans rien produire : notre
    #  prompt est là, sa réponse est terminée, elle ne contient aucun média ni
    #  refus. Rien n'existe chez lui : un renvoi n'est pas une seconde génération.
    sans_resultat: bool = False


class Adaptateur:
    nom = "base"
    #: L'adaptateur appelle ctx.sur_envoi() juste avant chaque clic d'envoi.
    #  Sans cette garantie, la base suppose « envoyé » dès le lancement.
    MARQUE_ENVOI = False
    #: L'adaptateur passe ctx.envoye à True à l'instant où son prompt part. C'est
    #  ce qui rend « envoye = 0 » fiable sur une tâche « à vérifier » : sans cette
    #  garantie, une attente dépassée pourrait cacher un prompt bel et bien parti.
    SUIT_ENVOI = False

    def generer(self, ctx: ContexteTache) -> ResultatGeneration:  # pragma: no cover
        raise NotImplementedError

    def recuperer(self, ctx: ContexteTache) -> ResultatGeneration:
        """Va chercher un resultat DEJA produit, sans rien envoyer.

        « Apres un plantage, verifier si un resultat existe deja avant de
        relancer quoi que ce soit » : sans ce chemin, la seule facon de reparer
        une recolte ratee etait de relancer la generation, donc de payer deux
        fois une image que le fournisseur avait deja faite. Aucune saisie, aucun
        envoi, aucun clic sur Regenerer : on ouvre, on lit, on telecharge.
        """
        return ResultatGeneration(
            INTERVENTION,
            f"« {self.nom} » ne sait pas aller rechercher un résultat déjà produit.",
            instruction="Enregistre le fichier depuis la page du fournisseur, puis "
            "utilise « Importer le résultat ».",
        )


#: Où en est chaque génération CHEZ le fournisseur, relevé à chaque regard sur sa
#  page (toutes les 5 s) : {tache_id: {"phase": "file" | "calcul", "pct": 24, "vu": t}}.
#  En mémoire seulement : c'est un affichage, pas un état à reprendre après arrêt.
AVANCEMENT: dict[int, dict] = {}


def noter_avancement(tache_id: int | None, phase: str, pct: int | None) -> None:
    import time

    if tache_id:
        AVANCEMENT[int(tache_id)] = {"phase": phase, "pct": pct, "vu": time.time()}


def avancement(tache_id: int | None, fraicheur: float = 600) -> dict | None:
    """Le dernier relevé de cette tâche, s'il date de moins de `fraicheur` secondes."""
    import time

    releve = AVANCEMENT.get(int(tache_id or 0))
    if not releve or time.time() - releve["vu"] > fraicheur:
        return None
    return {"phase": releve["phase"], "pct": releve["pct"], "age": int(time.time() - releve["vu"])}
