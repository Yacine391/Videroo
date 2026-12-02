"""Contrôle de diction : ce qu'on ENTEND dans une vidéo, comparé à ses répliques.

27 novembre 2026 : dans les vidéos Seedance des scènes 1 et 3, « C'est mon mug »
s'entendait « C'est mon moque », « suffisait » devenait « suisse », et une
réplique se terminait par des mots inventés. Rien ne le signalait : il fallait
tout écouter.

Ici, après chaque vidéo obtenue, Whisper (installé sur la machine, aucun
service en ligne) la transcrit ; le texte entendu est comparé aux répliques de
la scène. Si l'écart est trop grand, la scène est marquée « diction à revoir »,
avec les mots concernés. C'est un AVIS : le contrôle ne relance jamais rien,
ne modifie ni la vidéo ni le scénario. Régénérer reste ton geste.

Le contrôle est éteint par défaut (réglage « diction_controle ») : Whisper est
un outil à part, que l'application n'installe pas.
"""
from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unicodedata
from pathlib import Path

from . import db, fichiers, media, reglages

#: Une transcription à la fois : Whisper occupe plusieurs cœurs et 1 Go de mémoire.
_verrou = threading.Lock()

#: Petits mots que la langue parlée ajoute, élide ou avale sans que ce soit une
#  faute (« y a » / « il y a », « j'pensais » / « je pensais ») et que Whisper
#  restitue au hasard. Le contrôle porte sur les mots qui portent le sens.
PETITS_MOTS = frozenset(
    "a au aux c ce d de des du en et il j je l la le les m me n ne on qu que s se t te tu "
    "un une y ah eh euh ben bah hein oh".split()
)

_UNITES = ("zero un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze "
           "quinze seize").split()
_DIZAINES = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}


def _nombre(n: int) -> list[str]:
    """Un nombre de 0 à 99 en mots, comme Whisper l'aurait écrit en lettres."""
    if n < 17:
        return [_UNITES[n]]
    if n < 20:
        return ["dix", _UNITES[n - 10]]
    if n < 70:
        d, u = n // 10 * 10, n % 10
        return [_DIZAINES[d]] + (["et", "un"] if u == 1 else [_UNITES[u]] if u else [])
    if n < 80:
        return ["soixante"] + (["et", "onze"] if n == 71 else _nombre(n - 60))
    return ["quatre", "vingt"] + (_nombre(n - 80) if n > 80 else [])


def mots(texte: str) -> list[str]:
    """Les mots d'un texte, comparables : minuscules, sans accents, nombres en lettres."""
    t = unicodedata.normalize("NFD", (texte or "").lower().replace("œ", "oe").replace("æ", "ae"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    sortie: list[str] = []
    for brut in re.findall(r"[a-z]+|\d+", t):
        if brut.isdigit():
            sortie += _nombre(int(brut)) if int(brut) < 100 else [brut]
        elif brut == "h" and sortie and sortie[-1] in _UNITES + list(_DIZAINES.values()) + ["vingt"]:
            sortie.append("heures")  # « 19h » → « dix neuf heures »
        else:
            sortie.append(brut)
    return sortie


def mots_de_sens(texte: str) -> list[str]:
    return [m for m in mots(texte) if m not in PETITS_MOTS]


def _son(mot: str) -> str:
    """Clé grossière de prononciation : deux graphies du même son se rejoignent.

    « capté » / « capter », « Mehdi » / « Médi », « ouais » / « ouai ». Whisper
    choisit l'orthographe ; seule compte la différence qu'on ENTEND.
    """
    m = mot.replace("ph", "f").replace("h", "").replace("y", "i")
    # Finales qui se prononcent « é / è » : gardées (majuscule = son protégé).
    m, sonore = re.subn(r"(?<=.)(er|ez|ees|ee|es|aient|ait|ais|ai|et)$", "E", m)
    if not sonore:
        m = re.sub(r"(?<=.{2})[stxde]$", "", m)  # une lettre finale muette
    m = re.sub(r"(.)\1+", r"\1", m)
    return m or mot


def _meme_mot(a: str, b: str) -> bool:
    if a == b:
        return True
    sa, sb = _son(a), _son(b)
    return sa == sb or difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.85


def comparer(repliques: list[str], entendu: str) -> dict:
    """Écart entre les répliques voulues et le texte entendu.

    Rend le score (part des mots de sens retrouvés, de 0 à 1), les mots voulus
    qu'on n'entend pas tels quels (avec ce qui a été entendu à la place) et les
    mots entendus en trop.
    """
    voulus = mots_de_sens(" ".join(repliques))
    entendus = mots_de_sens(entendu)
    if not voulus:
        return {"score": 1.0, "deformes": [], "en_trop": entendus, "voulus": 0}
    # Alignement sur les clés de prononciation, puis rattrapage des mots proches.
    appariement = difflib.SequenceMatcher(
        None, [_son(m) for m in voulus], [_son(m) for m in entendus], autojunk=False)
    bons = 0
    deformes: list[dict] = []
    en_trop: list[str] = []
    for genre, i1, i2, j1, j2 in appariement.get_opcodes():
        if genre == "equal":
            bons += i2 - i1
            continue
        attendus, obtenus = voulus[i1:i2], entendus[j1:j2]
        restants = list(obtenus)
        for mot in attendus:
            proche = next((o for o in restants if _meme_mot(mot, o)), None)
            if proche is not None:
                restants.remove(proche)
                bons += 1
            else:
                deformes.append({"voulu": mot})
        # Ce qui a été entendu à la place des mots manquants de ce passage.
        fautifs = [d for d in deformes if "entendu" not in d][-len(attendus):] if attendus else []
        if fautifs and restants:
            fautifs[0]["entendu"] = " ".join(restants)
            restants = []
        for d in deformes:
            d.setdefault("entendu", "")
        en_trop += restants
    score = bons / max(len(voulus), bons + len(en_trop) + len(deformes))
    return {"score": round(score, 3), "deformes": deformes, "en_trop": en_trop,
            "voulus": len(voulus)}


def chemin_whisper() -> str:
    """L'exécutable Whisper, ou "" s'il n'est pas installé."""
    for candidat in (str(reglages.lire("diction_whisper") or "").strip(),
                     shutil.which("whisper") or "",
                     str(Path.home() / ".local/bin/whisper")):
        if candidat and Path(candidat).exists():
            return candidat
    return ""


def transcrire(video: Path) -> str:
    """Le texte entendu dans la vidéo. Lève RuntimeError avec un motif lisible."""
    whisper = chemin_whisper()
    if not whisper:
        raise RuntimeError("Whisper n'est pas installé sur cette machine")
    with tempfile.TemporaryDirectory(prefix="videroo_diction_") as tmp:
        son = Path(tmp) / "piste.wav"
        extraction = subprocess.run(
            [media.chemin_outil("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
             "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(son)],
            capture_output=True, text=True, timeout=120)
        if extraction.returncode != 0 or not son.exists():
            raise RuntimeError("piste audio illisible : "
                               + (extraction.stderr or "").strip()[:120])
        sortie = subprocess.run(
            [whisper, str(son), "--model", str(reglages.lire("diction_modele") or "small"),
             "--language", "fr", "--device", "cpu", "--compute_type", "int8", "--threads", "4",
             "--output_format", "txt", "--output_dir", tmp, "--verbose", "False"],
            capture_output=True, text=True, timeout=600)
        texte = Path(tmp) / "piste.txt"
        if sortie.returncode != 0 or not texte.exists():
            raise RuntimeError("Whisper a échoué : "
                               + ((sortie.stderr or sortie.stdout or "").strip()[-160:]))
        return " ".join(texte.read_text(encoding="utf-8").split())


def _signature(chemin: Path) -> str:
    etat = chemin.stat()
    return f"{etat.st_size}:{etat.st_mtime_ns}"


def phrase(detail: dict, entendu: str, score: float) -> str:
    """Le constat, rédigé pour être affiché tel quel sous la vidéo."""
    morceaux = []
    for d in detail.get("deformes") or []:
        morceaux.append(f"« {d['voulu']} »" + (f" entendu « {d['entendu']} »" if d.get("entendu")
                                               else " non entendu"))
    if detail.get("en_trop"):
        morceaux.append("mots en trop : « " + " ".join(detail["en_trop"]) + " »")
    return (f"Diction à revoir ({round(score * 100)} % des mots retrouvés) : "
            + " ; ".join(morceaux) + f". Entendu : « {entendu} ». Écoute la vidéo, puis "
            "régénère-la toi-même si besoin.")


def controler(projet_id: int, scene_id: int, force: bool = False) -> dict:
    """Transcrit la vidéo de la scène et enregistre le constat. Ne relance rien."""
    s = db.q1("SELECT * FROM scenes WHERE id=? AND projet_id=?", (scene_id, projet_id))
    if not s or not fichiers.fichier_utilisable(s["video_path"]):
        return {"etat": "", "message": "pas de vidéo"}
    video = Path(s["video_path"])
    signature = _signature(video)
    if not force and s["diction_signature"] == signature and s["diction_etat"]:
        return {"etat": s["diction_etat"], "message": "déjà contrôlée"}
    repliques = [d.get("texte") or "" for d in db.charger_json(s["dialogues"], [])]
    repliques = [r for r in repliques if r.strip()]

    def noter(etat: str, score, entendu: str, detail: dict) -> dict:
        db.exec1(
            "UPDATE scenes SET diction_etat=?, diction_score=?, diction_entendu=?,"
            " diction_detail=?, diction_signature=? WHERE id=?",
            (etat, score, entendu, json.dumps(detail, ensure_ascii=False), signature, scene_id))
        return {"etat": etat, "score": score, "entendu": entendu, **detail}

    if not repliques:
        return noter("sans_replique", None, "", {})
    try:
        with _verrou:
            entendu = transcrire(video)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        db.journaliser(f"Contrôle de diction impossible (scène {s['numero']}) : {exc}.",
                       projet_id, "alerte")
        return noter("indisponible", None, "", {"erreur": str(exc)})
    detail = comparer(repliques, entendu)
    retenir(repliques, detail)
    seuil = reglages.lire_int("diction_seuil") / 100
    etat = "ok" if detail["score"] >= seuil else "a_revoir"
    if etat == "a_revoir":
        db.journaliser(f"Scène {s['numero']} — {phrase(detail, entendu, detail['score'])}",
                       projet_id, "alerte")
    else:
        db.journaliser(
            f"Scène {s['numero']} — diction contrôlée : {round(detail['score'] * 100)} % des "
            f"mots retrouvés. Entendu : « {entendu} ».", projet_id)
    return noter(etat, detail["score"], entendu, detail)


def controler_plus_tard(projet_id: int, scene_id: int) -> None:
    """Lance le contrôle dans un fil à part, si le réglage l'autorise.

    Appelé chaque fois qu'une vidéo est rattachée à sa scène : la chaîne ne
    l'attend pas, et une vidéo déjà contrôlée (même fichier) ne l'est pas deux fois.
    """
    if not reglages.lire_bool("diction_controle"):
        return

    def travail() -> None:
        try:
            constat = controler(projet_id, scene_id)
            from . import runner  # import tardif : runner importe ce module
            runner.apres_diction(projet_id, scene_id, constat)
        except Exception as exc:  # un avis ne doit jamais casser la chaîne
            db.journaliser(f"Contrôle de diction interrompu : {exc}", projet_id, "alerte")

    threading.Thread(target=travail, name=f"videroo-diction-{scene_id}", daemon=True).start()


def mots_a_soigner(repliques: list[str], detail: dict, maximum: int = 8) -> list[str]:
    """Les mots mal dits, tels qu'ils sont ÉCRITS dans les répliques (accents compris)."""
    voulus = [d.get("voulu") or "" for d in detail.get("deformes") or []]
    ecrits: list[str] = []
    for voulu in voulus:
        for brut in re.findall(r"[^\W\d_]+(?:[’'-][^\W\d_]+)*", " ".join(repliques)):
            morceaux = [brut] + re.split(r"[’'-]", brut)
            trouve = next((m for m in morceaux if m and mots(m) == [voulu]), None)
            if trouve:
                if trouve != brut and len(trouve) < 4:
                    trouve = brut  # « as » seul ne dit rien : on cite « T’as »
                if trouve not in ecrits:
                    ecrits.append(trouve)
                break
    return ecrits[:maximum]


def consigne_renforcee(repliques: list[str], detail: dict) -> str:
    """La ligne ajoutée au prompt de la reprise : plus dure sur la prononciation."""
    soignes = mots_a_soigner(repliques, detail)
    texte = "DICTION RENFORCÉE (la prise précédente a déformé des mots) : "
    if soignes:
        texte += ("prononcer très distinctement, en entier, sans les avaler ni les remplacer : "
                  + ", ".join(f"« {m} »" for m in soignes) + ". ")
    if detail.get("en_trop"):
        texte += "N'ajouter aucun mot hors des guillemets. "
    return texte + "Articulation appuyée et débit posé sur toutes les répliques."


def constat(scene) -> str:
    """Le texte à afficher sous une vidéo dont la diction est à revoir, sinon ""."""
    try:
        if scene["diction_etat"] != "a_revoir":
            return ""
        detail = db.charger_json(scene["diction_detail"], {})
        return phrase(detail, scene["diction_entendu"] or "", scene["diction_score"] or 0)
    except (IndexError, KeyError):
        return ""


# --------------------------------------------------------------------------
# Apprendre des vidéos obtenues : les mots que le moteur dit mal
# --------------------------------------------------------------------------

#: À partir de combien d'échecs un mot est signalé AVANT l'envoi d'une scène.
RATES_MIN = 2


def retenir(repliques: list[str], detail: dict) -> None:
    """Note, pour chaque mot demandé, s'il a été entendu tel quel dans cette vidéo.

    27 novembre 2026 : la scène 3 a été refaite trois fois, une heure d'attente à
    chaque fois, pour buter trois fois sur les mêmes mots (« traîner », « potes »,
    « Mehdi »). Ce que les vidéos ont appris doit servir avant l'envoi suivant.
    """
    rates = {d["voulu"]: d.get("entendu", "") for d in detail.get("deformes") or []}
    for mot in sorted(set(mots_de_sens(" ".join(repliques)))):
        db.exec1(
            "INSERT INTO diction_mots (mot, dits, rates, entendu) VALUES (?, 1, ?, ?)"
            " ON CONFLICT(mot) DO UPDATE SET dits = dits + 1, rates = rates + excluded.rates,"
            " entendu = CASE WHEN excluded.rates THEN excluded.entendu ELSE entendu END",
            (mot, 1 if mot in rates else 0, rates.get(mot) or None),
        )


def risques(repliques: list[str]) -> list[str]:
    """Les mots de ces répliques que le moteur a déjà mal dits, plusieurs fois.

    Rend des phrases prêtes à afficher. Vide si rien n'est connu : l'absence
    d'alerte ne garantit pas une bonne diction, elle dit seulement qu'aucun de
    ces mots n'a encore échoué deux fois.
    """
    voulus = set(mots_de_sens(" ".join(repliques)))
    if not voulus:
        return []
    sortie = []
    for l in db.q(
        "SELECT * FROM diction_mots WHERE rates >= ? AND rates * 2 >= dits ORDER BY rates DESC, mot",
        (RATES_MIN,),
    ):
        if l["mot"] in voulus:
            sortie.append(
                f"« {l['mot']} » : mal dit {l['rates']} fois sur {l['dits']}"
                + (f" (entendu « {l['entendu']} »)" if l["entendu"] else ""))
    return sortie


def alerte(scene) -> str:
    """La phrase d'avertissement d'une scène avant son envoi, ou ""."""
    repliques = [d.get("texte") or "" for d in db.charger_json(scene["dialogues"], [])]
    trouves = risques([r for r in repliques if r.strip()])
    if not trouves:
        return ""
    return ("Risque de diction avant envoi — " + " ; ".join(trouves) + ". Le moteur a déjà buté "
            "sur ces mots : reformule la réplique dans l'onglet Scènes pour éviter une "
            "génération perdue (c'est ton texte, l'application n'y touche pas).")
