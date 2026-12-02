"""Consignes fixes des prompts vidéo condensés (Dreamina : 4 000 caractères).

Le prompt vidéo d'un pack dépasse souvent la limite de Dreamina. Sa version
condensée (`scenes.prompt_video_court`) garde mot pour mot ce qui est propre au
plan — lieu, tenues, action, jeu, répliques — et remplace les longs blocs
généraux par les deux lignes ci-dessous. Le prompt d'origine n'est jamais modifié.

27 novembre 2026 — diction. La première consigne VOIX demandait « débit vivant,
mots liés, contractions (j’, t’, qu’), ni syllabé » : Seedance 2.0 l'appliquait
trop et avalait des syllabes (« suffisait » entendu « suisse », « traîner »
entendu « traver »), ou meublait la fin du clip avec des mots inventés. La
consigne actuelle demande des mots entiers et distincts, dits une seule fois, et
le silence après la dernière réplique.
"""
from __future__ import annotations

import re

CONSIGNE_REGLES = (
    "RÈGLES : clip photoréaliste vertical 9:16 qui démarre exactement sur l’image de départ "
    "(mêmes personnes, visages, coiffures, vêtements, objets, lieu) ; aucun personnage ajouté. "
    "Caméra sobre, ni zoom dramatique ni ralenti. Gestes, contacts brefs, rires et réactions "
    "décrits, joués naturellement. Textes et écrans seulement s’ils sont demandés, lisibles et "
    "muets ; aucun sous-titre."
)

CONSIGNE_VOIX = (
    "VOIX : français de France, débit normal sans précipitation. "
    "Diction nette : chaque mot dit en entier, toutes ses syllabes audibles, rien d’avalé ni "
    "de déformé. Répliques enchaînées sans chevauchement. Seul le locuteur articule, les "
    "autres lèvres au repos. Dire une seule fois, mot pour mot, uniquement le texte entre "
    "guillemets, jamais les noms ni les consignes ; aucun mot ajouté : après la dernière "
    "réplique, plus personne ne parle. Pas de musique dominante."
)

_RE_VOIX = re.compile(r"^VOIX :[^\n]*$", re.MULTILINE)


def avec_consigne_voix(prompt_court: str) -> str:
    """Le même prompt condensé, avec la consigne VOIX en vigueur.

    Ne touche qu'à la ligne « VOIX : … » ; tout le reste (répliques comprises)
    est rendu à l'identique. Sans ligne VOIX, le texte est rendu tel quel.
    """
    return _RE_VOIX.sub(lambda _: CONSIGNE_VOIX, prompt_court or "", count=1)


# ==========================================================================
# Compacteur : le prompt vidéo d'un pack, ramené sous la limite du moteur
# ==========================================================================
#
# Principe : AUCUN mot du pack n'est réécrit. On garde les lignes du plan telles
# quelles, on remplace les trois longs blocs généraux (règles du clip, direction
# des voix, mode d'emploi des écrans de téléphone) par leur version courte fixe,
# puis, seulement si ça dépasse encore, on retire des PHRASES ENTIÈRES — les
# moins utiles d'abord — jusqu'à tenir. Les répliques, l'état initial, l'action,
# les écrans et les messages ne sont retirés qu'en tout dernier recours, et les
# répliques jamais.

#: Ce que Dreamina accepte (4 000) moins les mentions @ et la légende que
#  l'adaptateur ajoute (jusqu'à 5 références), moins une marge.
BUDGET = 3800

CONSIGNE_REGLES_V2 = (
    "RÈGLES : clip photoréaliste vertical 9:16 qui démarre exactement sur l’image de départ "
    "(mêmes personnes, visages, coiffures, vêtements, objets, lieu) ; une seule occurrence de "
    "chaque personnage, aucun personnage ajouté. Caméra sobre, ni zoom dramatique ni ralenti ; "
    "insert seulement s’il est demandé. Gestes, rires et réactions décrits, joués "
    "naturellement, sans regard figé. Textes et écrans seulement s’ils sont demandés, "
    "lisibles et muets ; aucun sous-titre."
)

CONSIGNE_TELEPHONE = (
    "ÉCRANS DE TÉLÉPHONE : vraie interface de l’application demandée, dans la face de "
    "l’écran, en français, nette, non inversée ; aucun historique, notification, numéro, "
    "photo ni statut inventés ; textes muets."
)

_RE_ETIQUETTE = re.compile(r"^([A-ZÀ-Ý][A-ZÀ-Ý0-9 ,’'/&—–-]{2,80}?)\s*:\s+(\S.*)$")
#: « DÉCOR ET AXE : », seule sur sa ligne : une rubrique dont le contenu suit,
#  ligne par ligne (« INAYA — … », « RAYAN — … »), jusqu'à la rubrique suivante.
_RE_RUBRIQUE = re.compile(r"^([A-ZÀ-Ý][A-ZÀ-Ý0-9 ,’'/&—–-]{2,80}?)\s*:$")
#: « INAYA — Identité de la planche… » : la ligne d'un personnage dans une rubrique.
_RE_LIGNE_DE = re.compile(r"^([A-ZÀ-Ý][A-ZÀ-Ý'’ -]{1,24}?)\s+[—–]\s+(\S.*)$")
#: Un plan sans téléphone le dit : inutile de lui joindre le mode d'emploi des écrans.
_RE_SANS_TELEPHONE = re.compile(
    r"^Aucun(?:e nouvelle utilisation de)? t[ée]l[ée]phone\b", re.IGNORECASE)
_RE_REPLIQUE = re.compile(r"^[A-ZÀ-Ý][A-ZÀ-Ý'’ .-]{1,30}?\s*(?:\[[^\]]*\])?\s*[—–-]\s*«.+»\s*\.?$")
_RE_MESSAGE = re.compile(r"^.{1,40}→.{1,40}[—–-]\s*«.+»")
#: Phrases qui parlent d'un AUTRE plan, d'un autre épisode ou du travail de
#  préparation : inutiles au moteur qui ne voit que ce clip-ci.
_RE_META = re.compile(
    r"pilote|[ée]pisode|\bclips?\s+\d|\bplans?\s+\d|\bau\s+\d+\b|planche|ne change pas|"
    r"aucun changement|aucune modification|d[ée]crites?\s+dans|r[ée]f[ée]rences?\b|"
    r"\b\d{2}\s+ans\b|valid[ée]e?\b|approuv[ée]|proposition|sans revenir|h[ée]rit[ée]",
    re.IGNORECASE,
)

#: Qui est où dans l'image : ces phrases-là se gardent le plus longtemps.
#  (En majuscules dans les packs : « Rayan à DROITE DE L’IMAGE ». En minuscules,
#  « conduite à gauche » ou « poche droite » ne placent personne dans le cadre.)
_RE_PLACES = re.compile(
    r"\bGAUCHE\b|\bDROITE\b|DE L[’']IMAGE|DU CADRE|[Pp]laces attribuées|face à face|NON MIROIR")

# Ordre de retrait quand il faut gagner de la place (du moins utile au plus utile).
_CONTINUITE, _TENUE, _JEU, _LIEU, _AUTRE, _VITAL, _FIXE, _ENTETE = range(8)


def _sans_accents(texte: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", texte)
                   if unicodedata.category(c) != "Mn")


def _genre(etiquette: str) -> int:
    e = _sans_accents(etiquette).upper()
    if e.startswith(("CONTINUITE", "RACCORD", "FIN DE FICHE")):
        return _CONTINUITE
    if e.startswith(("TENUE", "IDENTITE", "PERSONNES ET IDENTITE")):
        return _TENUE
    if e.startswith(("JEU", "INTENTION", "ATTRIBUTION DES VOIX")):
        return _JEU
    if e.startswith("LIEU") or e.startswith("DECOR"):
        return _LIEU
    if e.startswith(("ETAT INITIAL", "POINT DE DEPART", "ACTION", "GESTES", "VISUEL",
                     "FIN DU CLIP", "FIN DE CLIP")):
        return _VITAL
    if e.startswith("TEXTES EXACTS"):
        return _FIXE  # les mots affichés à l'écran : jamais retirés, comme les répliques
    return _AUTRE


def phrases(texte: str) -> list[str]:
    """Découpe en phrases, sans jamais couper à l'intérieur de « … » ou de ( … )."""
    sortie: list[str] = []
    debut = 0
    dans = 0
    for i, c in enumerate(texte):
        if c in "«(":
            dans += 1
        elif c in "»)":
            dans = max(0, dans - 1)
        elif c in ".!?" and not dans:
            suite = texte[i + 1:i + 3]
            if suite[:1] == " " and (suite[1:2].isupper() or suite[1:2] in "«"):
                sortie.append(texte[debut:i + 1].strip())
                debut = i + 1
    reste = texte[debut:].strip()
    if reste:
        sortie.append(reste)
    return sortie


def sans_grok(texte: str) -> str:
    """Le pack parle à « Grok » ; un autre moteur lirait ce mot comme un élément du clip."""
    t = re.sub(r"\s*(?:DIRECTEMENT\s+)?(?:À\s+)?G[ÉE]N[ÉE]R[ÉE]S?\s+PAR\s+GROK", "", texte)
    t = re.sub(r"\s*(?:DIRECTEMENT\s+)?PRODUITS?\s+PAR\s+GROK", "", t)
    t = re.sub(r"\s+PAR\s+GROK\b", "", t)
    t = re.sub(r"\bGrok termine le clip\b", "Le clip se termine", t)
    t = re.sub(r"(^|[.!?:]\s+|\n)Grok\b", lambda m: m.group(1) + "Le clip", t)
    t = re.sub(r"\bGrok\b", "le clip", t)
    return re.sub(r"\bGROK\b", "LE CLIP", t)


class Condense:
    """Le résultat : le texte, sa longueur, et ce qui a dû être retiré."""

    def __init__(self, texte: str, retire: list[str], budget: int):
        self.texte = texte
        self.retire = retire
        self.budget = budget

    @property
    def tient(self) -> bool:
        return len(self.texte) <= self.budget


def condenser(prompt_video: str, duree: int | None = None, budget: int = BUDGET) -> Condense:
    """Le prompt vidéo d'un pack, compacté pour un moteur limité en longueur.

    Garde mot pour mot les répliques, l'état initial, l'action, les écrans et les
    messages. Rend aussi la liste des phrases retirées, pour qu'on puisse les voir.
    """
    lignes = [l.strip() for l in (prompt_video or "").split("\n") if l.strip()]
    if not lignes:
        return Condense("", [], budget)

    # Chaque bloc : [genre, entête, [phrases]] ; les blocs fixes n'ont pas de phrases.
    blocs: list[list] = []
    rubrique: list | None = None  # l'entête ouverte : [_ENTETE, titre, [], genre de son contenu]
    sans_telephone = any(_RE_SANS_TELEPHONE.match(l) for l in lignes)
    apres_telephone = False
    regles_posees = False
    telephone_pose = False
    vus: set[str] = set()
    for i, ligne in enumerate(lignes):
        nue = _sans_accents(ligne).upper()
        if _RE_REPLIQUE.match(ligne) or _RE_MESSAGE.match(ligne):
            blocs.append([_FIXE, ligne, []])
            continue
        m = _RE_ETIQUETTE.match(ligne)
        etiquette = m.group(1).strip() if m else ""
        if len(ligne) > 250 and (nue.startswith("VOIX") or "VOIX FLUIDES" in nue[:60]):
            continue  # direction des voix : remplacée par CONSIGNE_VOIX
        if re.fullmatch(r"[-=_*\s]{3,}", ligne):
            continue  # le trait qui sépare deux fiches
        if nue.startswith(("TELEPHONE", "REPLIQUES")):
            rubrique = None  # ces deux titres ont leur traitement propre, plus bas
        titre = _RE_RUBRIQUE.match(ligne) if not nue.startswith(("TELEPHONE", "REPLIQUES")) else None
        if titre:
            rubrique = [_ENTETE, sans_grok(titre.group(1)) + " :", [], _genre(titre.group(1))]
            blocs.append(rubrique)
            apres_telephone = False
            continue
        if rubrique is not None and not (apres_telephone and len(ligne) > 250):
            # Le contenu d'une rubrique : une ligne par personnage, ou un paragraphe.
            de = _RE_LIGNE_DE.match(ligne)
            if de or not m:
                tete, texte = (de.group(1).strip(), de.group(2)) if de else ("", ligne)
                if rubrique[3] == _FIXE:
                    blocs.append([_FIXE, sans_grok(ligne), []])
                    rubrique[2].append([_FIXE, "", [ligne]])  # le titre garde du contenu
                else:
                    corps = [p for p in phrases(sans_grok(texte))
                             if not (len(p) > 40 and p in vus)]
                    vus.update(corps)
                    if corps:
                        blocs.append([rubrique[3], tete, corps, " — "])
                        rubrique[2].append(blocs[-1])
                continue
            rubrique = None  # une étiquette « TITRE : valeur » ferme la rubrique
        if not m and len(ligne) > 250:
            # Long paragraphe sans étiquette : un bloc général du pack.
            if apres_telephone or "interface" in ligne.lower()[:160]:
                if not telephone_pose:
                    blocs.append([_FIXE, CONSIGNE_TELEPHONE, []])
                    telephone_pose = True
                continue
            if not regles_posees and i <= 1:
                regles_posees = True
                continue  # règles générales : remplacées par CONSIGNE_REGLES_V2
            blocs.append([_AUTRE, "", phrases(sans_grok(ligne))])
            continue
        apres_telephone = False
        if not m:
            # Titre de rubrique (« TÉLÉPHONE — … », « RÉPLIQUES EXACTES — … »).
            if nue.startswith("TELEPHONE"):
                apres_telephone = True
                continue  # la consigne courte des écrans porte déjà ce titre
            if _RE_SANS_TELEPHONE.match(ligne):
                continue  # « Aucun téléphone n'est utilisé dans ce clip » : rien à dire
            if nue.startswith("REPLIQUES"):
                blocs.append([_FIXE, "RÉPLIQUES EXACTES (noms et crochets non prononcés) :", []])
                continue
            blocs.append([_FIXE, sans_grok(ligne), []])
            continue
        tete = _sans_accents(etiquette).upper()
        if tete.startswith(("CIBLE", "DUREE")):
            n = duree or next(iter(re.findall(r"\d{1,2}", m.group(2))), "")
            blocs.append([_FIXE, f"DURÉE : {n} s, paroles et gestes compris, sans attente ajoutée.", []])
            continue
        corps = []
        for p in phrases(sans_grok(m.group(2))):
            # La même phrase répétée dans deux rubriques (état initial du téléphone
            # recopié, par exemple) n'est gardée qu'une fois.
            if len(p) > 40 and p in vus:
                continue
            vus.add(p)
            corps.append(p)
        if corps:
            blocs.append([_genre(etiquette), sans_grok(etiquette), corps])
    if (telephone_pose is False and not sans_telephone
            and any("TELEPHONE" in _sans_accents(l).upper()[:12] for l in lignes)):
        blocs.append([_FIXE, CONSIGNE_TELEPHONE, []])

    def rendu() -> str:
        sortie = [CONSIGNE_REGLES_V2, CONSIGNE_VOIX]
        for bloc in blocs:
            genre, tete, corps = bloc[:3]
            if genre == _FIXE:
                sortie.append(tete)
            elif genre == _ENTETE:
                # Le titre d'une rubrique ne reste que s'il lui reste du contenu.
                if any(b[2] for b in corps):
                    sortie.append(tete)
            elif corps:
                lien = bloc[3] if len(bloc) > 3 else " : "
                sortie.append((f"{tete}{lien}" if tete else "") + " ".join(corps))
        return "\n".join(sortie)

    retire: list[str] = []

    def prix(genre: int, rang: int, phrase: str) -> int | None:
        """Ce que coûte la perte de cette phrase : on retire d'abord les moins chères.

        Jamais la première phrase d'un bloc vital (état initial, action, visuel).
        Une phrase qui dit QUI EST OÙ dans l'image vaut plus que le reste du lieu :
        c'est elle qui empêche le moteur d'attribuer une réplique au mauvais visage.
        """
        if genre == _CONTINUITE:
            return 0
        if genre in (_TENUE, _LIEU, _JEU) and len(phrase) < 90 and _RE_META.search(phrase):
            return 1
        if genre == _TENUE:
            return 2 if rang else 5
        if genre == _LIEU:
            if _RE_PLACES.search(phrase):
                return 8
            return 3 if rang else 6
        if genre == _JEU:
            return 4 if rang else 7
        if genre == _AUTRE:
            return 9 if rang else 10
        return 11 if rang else None

    while len(rendu()) > budget:
        candidats = []
        for bloc in blocs:
            if bloc[0] == _ENTETE:
                continue
            for rang, phrase in enumerate(bloc[2]):
                cout = prix(bloc[0], rang, phrase)
                if cout is not None:
                    # À prix égal : la fin d'un bloc avant son début, le bloc le
                    # plus fourni avant les autres (les rubriques maigrissent ensemble).
                    candidats.append((cout, -sum(map(len, bloc[2])), -rang, id(bloc), bloc, rang))
        if not candidats:
            break
        *_, bloc, rang = min(candidats, key=lambda c: c[:4])
        retire.append((f"{bloc[1]} : " if bloc[1] else "") + bloc[2].pop(rang))
    return Condense(rendu(), retire, budget)


# ==========================================================================
# Le scénario et le prompt vidéo disent-ils la même chose ?
# ==========================================================================

_RE_DEBUT_CLIP = re.compile(r"^\W*(?:CLIP|PLAN|SC[ÈE]NE)\s+0*(\d{1,3})\b", re.IGNORECASE)
_RE_PAROLE = re.compile(r"^[A-ZÀ-Ý][A-ZÀ-Ý'’ .-]{1,30}?\s*(?:\[[^\]]*\])?\s*[—–-]\s*«\s*(.+?)\s*»\s*\.?$")


def repliques_divergentes(texte_pack: str) -> list[dict]:
    """Les clips dont le scénario et la fiche vidéo n'ont pas les mêmes répliques.

    Un pack décrit souvent chaque clip deux fois : dans le scénario à relire, puis
    dans sa fiche (prompt image + prompt vidéo). Si tu corriges une réplique dans
    l'un sans la corriger dans l'autre, c'est le prompt vidéo qui est joué — et
    rien ne le signalait. Rend, par clip, les répliques qui diffèrent.
    """
    blocs: dict[int, list[list[str]]] = {}
    courant: list[str] | None = None
    for ligne in (texte_pack or "").split("\n"):
        nue = ligne.strip()
        m = _RE_DEBUT_CLIP.match(nue)
        if m and len(nue) < 160:
            courant = []
            blocs.setdefault(int(m.group(1)), []).append(courant)
            continue
        if nue.startswith(("====", "----")):
            courant = None
            continue
        p = _RE_PAROLE.match(nue)
        if p and courant is not None:
            courant.append(p.group(1).strip())
    sortie = []
    for numero in sorted(blocs):
        versions = [b for b in blocs[numero] if b]
        if len(versions) < 2 or versions[0] == versions[-1]:
            continue
        scenario, video = versions[0], versions[-1]
        ecarts = [(a, b) for a, b in zip(scenario, video) if a != b]
        if len(scenario) != len(video):
            ecarts.append((f"{len(scenario)} réplique(s)", f"{len(video)} réplique(s)"))
        sortie.append({"numero": numero, "ecarts": ecarts})
    return sortie
