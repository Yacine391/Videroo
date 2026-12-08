"""Automatisation de Grok (Imagine Vidéo) selon la methode de l'utilisateur.

Methode appliquee :
  1. un seul chat : celui du dossier « Video » de Grok, ou tu as pose tes
     regles toi-meme. Son adresse est celle du compte (Admin > Mes comptes) ;
     sans elle, rien ne part (decision du 30 novembre 2026) ;
  2. a chaque nouvelle serie : « Nouvelle serie "<nom>" : <prompt vidéo> »
     accompagne de l'image de départ de la scène — en tete du premier prompt,
     jamais dans un message a part ; pour une serie que ce chat connait deja :
     « "<nom>" - Épisode N : » a la place ;
  3. ensuite, serie + episode + scène sont rappeles a chaque message ;
  4. une seule génération par scène, jamais de clic sur Régénérer.
"""
from __future__ import annotations

import dataclasses
import json
import re
import time
from pathlib import Path

from .. import config, db, media, reglages
from ..adresses import _cle as _cle_adresse, est_une_conversation, meme_conversation
from . import base, navigateur, selecteurs


def annonce_de_partie(ctx: base.ContexteTache) -> str:
    """Le premier message d'une partie dans une conversation.

    La partie 1 cree la serie. Les suivantes la continuent : dire « Nouvelle
    serie » ferait repartir Grok sur Episode 1, a cote des videos deja faites.

    Sauf si CE chat n'a jamais recu la serie (compte Grok neuf en cours de
    route, le 30 novembre 2026 : partie 11 dans un chat vierge). La, c'est bien
    une nouvelle serie pour lui, et on lui donne aussi le numero d'episode.
    """
    serie = ctx.serie or "serie_sans_nom"
    if (ctx.episode or 1) > 1:
        if ctx.extras.get("serie_inconnue_ici"):
            return f'Nouvelle série "{serie}" - Épisode {ctx.episode} :'
        return f'"{serie}" - Épisode {ctx.episode} :'
    return f'Nouvelle série "{serie}" :'


def annonces_possibles(ctx: base.ContexteTache) -> list[str]:
    """Les deux formes que l'annonce de cette partie a pu prendre, pour la retrouver."""
    connue = dataclasses.replace(ctx, extras={**ctx.extras, "serie_inconnue_ici": False})
    neuve = dataclasses.replace(ctx, extras={**ctx.extras, "serie_inconnue_ici": True})
    return list(dict.fromkeys([annonce_de_partie(connue), annonce_de_partie(neuve)]))


def _page_fermee(page) -> bool:
    try:
        return bool(page.is_closed())
    except Exception:
        return False


def _page_en_erreur(page) -> bool:
    """Vrai si Grok a remplacé la conversation par sa page « erreur, réessayez »."""
    for texte in ("n'a pas pu se charger", "Une erreur est survenue", "Something went wrong"):
        try:
            if page.get_by_text(texte, exact=False).first.is_visible(timeout=1500):
                return True
        except Exception:
            continue
    return False


def _cle_serie_du_chat(adresse: str) -> str:
    """Clé de réglage : quelle série ce chat Grok a reçue en dernier."""
    hote, chemin, parametres = _cle_adresse(adresse)
    return "grok_derniere_serie:" + hote + chemin + "?" + "&".join(f"{n}={v}" for n, v in parametres)


def _cle_series_du_chat(adresse: str) -> str:
    """Clé de réglage : toutes les séries que ce chat Grok a déjà reçues."""
    return _cle_serie_du_chat(adresse).replace(
        "grok_derniere_serie:", "grok_series_connues:", 1)


def series_connues(adresse: str) -> list[str]:
    try:
        connues = json.loads(db.reglage(_cle_series_du_chat(adresse)) or "[]")
    except ValueError:
        return []
    return [str(c) for c in connues] if isinstance(connues, list) else []


def retenir_serie(adresse: str, serie: str) -> None:
    connues = series_connues(adresse)
    if serie and serie not in connues:
        db.definir_reglage(
            _cle_series_du_chat(adresse), json.dumps(connues + [serie], ensure_ascii=False))


def message_scene(ctx: base.ContexteTache, premiere_de_serie: bool, reprise: bool = False) -> str:
    serie = ctx.serie or "serie_sans_nom"
    numero = ctx.extras.get("scene_numero")
    if premiere_de_serie:
        entete = annonce_de_partie(ctx)
    elif reprise:
        # Le même chat a servi à une autre série entre-temps : sans ce rappel,
        # Grok continuerait l'autre (mauvais dossier, mauvaise numérotation).
        entete = (
            f'Reprenons la série "{serie}" — Épisode {ctx.episode} : il me manque la '
            f"scène {numero}."
        )
    else:
        entete = f'Série "{serie}" — Épisode {ctx.episode} — scène {numero} :'
    rappel = (
        f"Durée : {ctx.duree} s. UNE SEULE génération (one-shot, voix + lèvres "
        f"ensemble, Choix A). Enregistre dans Video/{serie}/Episode {ctx.episode}/ "
        f"au prochain numéro videoN, sans écraser un plan précédent."
    )
    # Le 16 novembre 2026, la scène 1 du « Mariage forcé » est sortie en anglais :
    # le mode agent réécrit le prompt pour la génération et a traduit la
    # réplique. La langue des voix ne doit dépendre ni du pack ni de l'agent.
    rappel += (
        "\nLANGUE : les répliques entre « » sont dites EN FRANÇAIS, mot pour mot, "
        "sans aucune traduction ni reformulation — même si tu réécris le reste du "
        "prompt en anglais pour la génération. Voix françaises, aucun mot anglais "
        "prononcé."
    )
    # Reprise après une diction ratée : la consigne renforcée part avec le prompt.
    consigne = (ctx.extras.get("consigne_diction") or "").strip()
    if consigne:
        rappel += f"\n{consigne}"
    return f"{entete}\n\n{ctx.prompt}\n\n{rappel}"


def regles_presentes(projet, profil: str) -> bool:
    """Les règles sont-elles vraiment dans le chat qu'on va ouvrir ?

    Trois conditions, et il les faut toutes : la case est cochée, on connaît
    l'adresse de la conversation (sans elle on atterrit sur un chat neuf), et
    cette conversation appartient au profil Chrome qu'on utilise maintenant
    (un chat d'un autre compte Grok n'existe pas dans cette session).
    """
    chat_connu = est_une_conversation(projet["grok_chat_url"] or "")
    profil_pose = projet["grok_profil_regles"] or ""
    return (
        bool(projet["grok_regles_installees"])
        and chat_connu
        and (not profil_pose or profil_pose == profil)
    )


def adresse_du_chat(page, secondes: float = 15) -> str:
    """L'adresse de la conversation, une fois que Grok l'a réellement posée.

    Juste après l'envoi, page.url vaut encore « grok.com/ » : la retenir telle
    quelle ferait croire à un chat dédié qui n'existe pas. Les règles seraient
    comptées comme installées dans une conversation impossible à retrouver, et
    toutes les scènes suivantes partiraient dans un chat sans règles. Mieux
    vaut ne rien retenir que retenir une adresse fausse.
    """
    fin = time.time() + secondes
    while time.time() < fin:
        adresse = page.url or ""
        if est_une_conversation(adresse):
            return adresse
        time.sleep(0.5)
    return ""



#: « Resets mar. 8 déc. at 15:05. » : la phrase qui donne l'heure de retour.
RE_PHRASE_RETOUR = r"(resets?|reinitialis\w*)\b[^\n]{0,60}?\d{1,2}[:h]\d{2}(\s*[ap]m)?"


def citer_refus_quota(texte: str, motifs: list[str]) -> str:
    """Le refus cité, suivi de l'heure de retour annoncée si elle est ailleurs.

    8 décembre 2026 : la bannière de Grok dit « Resets mar. 8 déc. at 15:05.
    Increase usage to keep going. » La citation ne gardait que la seconde
    phrase : l'heure se perdait, et la chaîne restait arrêtée sans raison.
    """
    cite = navigateur.citer_refus(texte, motifs)
    if not cite:
        return ""
    plat, index = navigateur.aplatir(texte)
    trouve = re.search(RE_PHRASE_RETOUR, plat)
    if trouve:
        retour = " ".join(texte[index[trouve.start()]:index[trouve.end() - 1] + 1].split())
        if retour not in cite:
            cite = f"{cite} {retour}"
    return cite

class AdaptateurGrok(base.Adaptateur):
    nom = "grok-auto"
    SUIT_ENVOI = True

    def generer(self, ctx: base.ContexteTache) -> base.ResultatGeneration:
        sel = selecteurs.charger()["grok"]
        # Le chat dédié du compte d'abord : chez toi, c'est la conversation du
        # projet « Video » de Grok, la seule qui sache animer une image.
        chat_dedie = (ctx.chat_compte or "").strip()
        url = chat_dedie

        if not chat_dedie:
            return base.ResultatGeneration(
                base.INTERVENTION,
                f"Le compte Grok « {ctx.compte_libelle} » n'a pas l'adresse de son chat "
                "du dossier « Video ». Rien n'a été envoyé : l'outil ne travaille que "
                "dans ce chat-là, jamais dans un chat neuf.",
                instruction="Ouvre ce chat dans Grok, copie son adresse et colle-la dans "
                "Admin > Mes comptes (« adresse du chat dédié de ce compte »), puis "
                "clique sur Reprendre.",
            )

        if not ctx.serie:
            return base.ResultatGeneration(
                base.ECHEC,
                "Aucun nom de serie Grok defini pour ce projet. Rien n'a été envoyé.",
                instruction="Renseigne « Série Grok » et « Épisode » dans l'onglet "
                "Générations du projet.",
            )

        try:
            # Onglet relu avant tout : un onglet resté ouvert a pu perdre le fil
            # en direct et afficher pour toujours « Travaille depuis… » (projet
            # 62, 1er décembre 2026). Lire ne renvoie rien à Grok.
            page = navigateur.session().page("grok", url, ctx.profil, recharger=True)
        except Exception as exc:
            quoi, action = navigateur.raison_navigateur(exc)
            return base.ResultatGeneration(
                base.INTERVENTION,
                f"Navigateur dédié indisponible : {quoi}. Rien n'a été envoyé.",
                instruction=action,
            )

        # Grok répond parfois « Une erreur est survenue — Cette page n'a pas pu se
        # charger » sur la conversation pourtant valide (constaté le 9 novembre
        # 2026, conversation de 250+ vidéos). Page vide : ni pièce jointe ni
        # saisie. On recharge, sans rien envoyer, avant de conclure.
        for essai in range(3):
            if not _page_en_erreur(page):
                break
            if essai == 2:
                return base.ResultatGeneration(
                    base.ECHEC,
                    "Grok affiche « Une erreur est survenue » sur ton chat, même après "
                    "deux rechargements. Rien n'a été envoyé, aucun quota consommé.",
                    instruction="Ouvre ce chat dans ton navigateur pour vérifier qu'il "
                    "charge, puis clique « Réessayer ».",
                    url=page.url,
                )
            ctx.journaliser("Grok affiche sa page d'erreur : rechargement, rien n'a été envoyé.")
            page.reload(wait_until="domcontentloaded")
            time.sleep(8)

        if navigateur.present(page, sel.get("signes_connexion", []), timeout=2500):
            return base.ResultatGeneration(
                base.INTERVENTION,
                "Grok demande une connexion.",
                instruction="Connecte-toi a ton compte Grok dans le navigateur dédié, "
                "puis clique sur Reprendre.",
                url=url,
            )

        # Aucune lecture de « limite » dans la page avant l'envoi : le chat dédié
        # garde pour toujours ses vieilles cartes « limite atteinte ». Lues ici,
        # elles bloqueraient le compte à vie une fois ses crédits revenus. C'est
        # l'état du compte qui décide si on part ; un refus de Grok se lit dans
        # SA réponse à notre message, et ne coûte rien.

        if chat_dedie and not meme_conversation(chat_dedie, page.url):
            return base.ResultatGeneration(
                base.INTERVENTION,
                f"Le chat dédié de « {ctx.compte_libelle} » ne s'est pas ouvert : "
                f"attendu {chat_dedie}, obtenu {page.url}. Rien n'a été envoyé.",
                instruction="Vérifie que ce compte est bien connecté et que l'adresse "
                "du chat lui appartient (Admin > Mes comptes). Envoyer le prompt "
                "ailleurs produirait une vidéo hors de ta série.",
                url=page.url,
            )

        projet = db.q1("SELECT * FROM projets WHERE id=?", (ctx.projet_id,))
        if projet is None:
            return base.ResultatGeneration(base.ECHEC, "Projet introuvable.")

        # Les règles ne sont jamais renvoyées : elles sont dans ce chat, posées
        # de ta main, et l'outil ne travaille nulle part ailleurs.
        ctx.journaliser(
            f"Chat du dossier « Video » de « {ctx.compte_libelle} » : les règles y "
            "sont déjà, posées de ta main. Aucun prompt de règles renvoyé."
        )

        # « Nouvelle série "<nom>" : » doit être dit dans CHAQUE conversation qui
        # ignore encore cette série : un chat ne sait rien de ce qui a été annoncé
        # dans un autre, et un compte de secours ouvre forcément un autre chat.
        premiere = not meme_conversation(projet["grok_serie_annoncee_url"] or "", page.url)
        ctx.extras["serie_inconnue_ici"] = ctx.serie not in series_connues(page.url)
        if premiere:
            ctx.journaliser(
                "Cette conversation n'a pas encore reçu cette partie : le message "
                f"commencera par « {annonce_de_partie(ctx)} »."
            )
        self._attendre_que_grok_ait_fini(page, sel, ctx)
        videos_avant = self._videos_au_depart(page, sel, ctx)
        ctx.journaliser(
            f"Repère posé : {len(videos_avant)} vidéo(s) déjà dans cette "
            "conversation. Seule une vidéo apparue après l'envoi sera retenue."
        )

        # @image1 = image de depart, @image2... = planches des personnages,
        # dans l'ordre fourni par le runner, celui du prompt.
        a_joindre = [Path(c) for c in ctx.fichiers_joints]
        image = a_joindre[0] if a_joindre else None
        if image is None or not image.exists():
            return base.ResultatGeneration(
                base.ECHEC,
                "Image de départ absente : rien n'a été envoyé a Grok.",
                instruction="Génère ou importe l'image de la scène avant d'animer.",
            )
        absentes = [str(c) for c in a_joindre[1:] if not c.exists()]
        if absentes:
            return base.ResultatGeneration(
                base.ECHEC,
                "Planches de référence introuvables sur le disque : "
                + ", ".join(absentes)
                + ". Rien n'a été envoyé à Grok, aucun quota consommé.",
                instruction="Produis ou importe ces planches avant d'animer.",
            )
        # Coller les images (Ctrl+V), comme tu le fais : c'est ce qui passe chez
        # Grok. Le bouton « + » puis le champ caché ne servent qu'en secours.
        joint, detail = navigateur.coller_images(page, sel.get("zone_saisie", []), a_joindre)
        if not joint:
            ctx.journaliser(f"Collage impossible ({detail}) : essai par le bouton « + ».")
            joint, detail = navigateur.joindre_fichiers(
                page, sel.get("champ_fichier", []), a_joindre, sel.get("bouton_joindre", []),
                bouton_d_abord=True,
            )
        if not joint:
            return base.ResultatGeneration(
                base.ECHEC,
                "Impossible de joindre l'image de départ. Aucun prompt envoyé, aucun "
                f"quota consommé. Motif : {detail}",
                instruction="Répare le sélecteur « champ_fichier » dans Admin > "
                "Sélecteurs, ou passe en mode assisté.",
            )
        ctx.journaliser(
            f"{len(a_joindre)} fichier(s) joint(s) ({detail}), @image1 d'abord : "
            + ", ".join(c.name for c in a_joindre)
        )
        time.sleep(4)
        # Repères pour le moment de l'envoi : la conversation où l'on est, et les
        # miniatures déposées. Si l'une ou l'autre a bougé d'ici là, rien ne part.
        adresse_de_depart = page.url
        miniatures_jointes = navigateur.nombre_miniatures(page, sel.get("zone_saisie", []))

        # Régler la durée DANS l'interface, pas seulement dans le texte du prompt.
        duree_reglee, detail_duree = self._regler_duree(page, sel, ctx.duree)
        if duree_reglee:
            ctx.journaliser(f"Durée réglée sur {ctx.duree} s dans Grok ({detail_duree}).")
        else:
            note = (
                f"Le contrôle de durée de Grok est introuvable : {ctx.duree} s est "
                "demandé dans le texte du prompt, mais pas réglé dans l'interface. "
                "Vérifie la durée obtenue, ou répare « reglage_duree » / "
                "« options_duree » dans Admin > Sélecteurs."
            )
            if reglages.lire_bool("exiger_reglage_duree"):
                return base.ResultatGeneration(
                    base.ECHEC,
                    "Durée non réglable dans l'interface Grok : rien n'a été envoyé, "
                    "aucun quota consommé.",
                    instruction=note,
                    url=page.url,
                )
            ctx.journaliser(note)
        self._regler_format(page, sel)

        # Chercher la durée peut laisser un menu ouvert, et un menu ouvert coupe
        # les clics de toute la page : la zone de saisie reste visible mais
        # n'accepte plus rien. On referme avant d'écrire.
        referme = navigateur.fermer_surcouches(page)
        if referme:
            ctx.journaliser(
                f"{referme.capitalize()} restait ouvert après le réglage : refermé avant "
                "la saisie (Échap ne valide ni n'envoie rien)."
            )

        # Grok peut planter juste après le dépôt des fichiers (page « Une erreur est
        # survenue », constaté le 9 novembre 2026) : plus de zone de saisie. Rien
        # n'est encore parti : on recharge et on redépose, deux fois au plus.
        for essai in range(3):
            if not _page_en_erreur(page):
                break
            if essai == 2:
                return base.ResultatGeneration(
                    base.ECHEC,
                    f"Grok plante après le dépôt des {len(a_joindre)} fichier(s), même "
                    "après deux rechargements. Rien n'a été envoyé, aucun quota consommé.",
                    instruction="Ouvre le chat dans ton navigateur, vérifie qu'il charge, "
                    "puis clique « Réessayer » (ou passe cette scène en mode assisté).",
                    url=page.url,
                )
            ctx.journaliser(
                "Grok a affiché sa page d'erreur après le dépôt des fichiers : "
                "rechargement et nouveau dépôt, rien n'a été envoyé."
            )
            page.reload(wait_until="domcontentloaded")
            time.sleep(8)
            if _page_en_erreur(page):
                continue
            joint, detail = navigateur.joindre_fichiers(
                page, sel.get("champ_fichier", []), a_joindre, sel.get("bouton_joindre", []),
            bouton_d_abord=True,
            )
            if not joint:
                return base.ResultatGeneration(
                    base.ECHEC,
                    "Après rechargement, impossible de rejoindre l'image de départ. "
                    f"Aucun prompt envoyé, aucun quota consommé. Motif : {detail}",
                    url=page.url,
                )
            time.sleep(6)

        cle_chat = _cle_serie_du_chat(page.url)
        serie_ici = f"{ctx.serie}|{ctx.episode}"
        reprise = not premiere and (db.reglage(cle_chat) or "") != serie_ici
        if reprise:
            ctx.journaliser(
                "Ce chat Grok a servi à une autre série depuis : le message commencera "
                f"par « Reprenons la série \"{ctx.serie}\" … il me manque la scène "
                f"{ctx.extras.get('scene_numero')} »."
            )
        texte = message_scene(ctx, premiere, reprise)
        # Même garde que chez ChatGPT : une scène renvoyée répète la même 1re
        # ligne. Un refus n'est lu que sous un exemplaire NOUVEAU de ce message.
        ctx.extras["occurrences_avant"] = self._occurrences(page, texte.split("\n", 1)[0])
        ailleurs = self._chat_change(page, adresse_de_depart)
        if ailleurs:
            return ailleurs
        saisi, pourquoi = navigateur.saisir(page, sel.get("zone_saisie", []), texte)
        if not saisi:
            return base.ResultatGeneration(
                base.ECHEC,
                f"Prompt vidéo non saisi dans Grok, rien n'a été envoyé et aucun "
                f"quota consommé : {pourquoi}.",
                instruction="Si la zone est bien là mais recouverte, ferme ce qui est "
                "ouvert dans la page puis clique « Réessayer ». Si elle est vraiment "
                "absente, répare « zone_saisie » dans Admin > Sélecteurs.",
                url=page.url,
            )
        ailleurs = self._chat_change(page, adresse_de_depart)
        if ailleurs:
            return ailleurs
        if miniatures_jointes > 0 and (
            navigateur.nombre_miniatures(page, sel.get("zone_saisie", [])) < miniatures_jointes
        ):
            return base.ResultatGeneration(
                base.ECHEC,
                "Les images jointes ont disparu de la zone de saisie avant l'envoi : "
                "rien n'a été envoyé à Grok, aucun quota consommé.",
                instruction="Clique « Réessayer » : l'application rouvrira le chat et "
                "redéposera l'image de départ et les planches.",
                url=page.url,
            )
        envoye, comment = navigateur.envoyer(
            page, sel.get("zone_saisie", []), sel.get("bouton_envoyer", [])
        )
        if not envoye:
            return base.ResultatGeneration(
                base.ECHEC,
                "Le prompt est saisi dans Grok mais il n'est pas parti : la zone de "
                "saisie ne s'est pas vidée. Rien n'a été consommé.",
                instruction="La page est ouverte avec le prompt prêt : envoie-le "
                "toi-même, puis clique « Importer le résultat ».",
                url=page.url,
            )
        # Point de non-retour : le quota video peut avoir ete depense.
        ctx.envoye = True
        ctx.extras["envoye_le"] = db.maintenant()
        ctx.extras["message_envoye"] = texte
        db.definir_reglage(cle_chat, serie_ici)
        retenir_serie(adresse_de_depart, ctx.serie)
        ctx.journaliser(f"Prompt vidéo envoyé à Grok ({comment}).")
        if premiere:
            db.exec1(
                "UPDATE projets SET grok_serie_annoncee=1, grok_serie_annoncee_url=?"
                " WHERE id=?",
                (page.url, ctx.projet_id),
            )
            # Le chat appartient au compte, pas au projet : rien n'est écrit
            # dans le projet, sinon ce chat suivrait une autre histoire.
        ctx.journaliser(
            f"Prompt vidéo envoyé a Grok ({annonce_de_partie(ctx) if premiere else 'série en cours'}). "
            "UNE SEULE génération demandée, aucun clic sur Régénérer."
        )

        # Une vidéo qui démarre sur l'image d'une AUTRE scène n'est pas la nôtre :
        # le 12 novembre 2026, une seconde prise de la scène 5 arrivée en retard
        # a été prise pour la scène 6, et tout le projet 38 s'est décalé d'une
        # scène. Elle est mise de côté et l'attente continue, dans le même délai.
        ecartees: set[str] = set()
        fin_attente = time.time() + reglages.lire_int("delai_video")
        while True:
            attente = self._attendre_video(
                page, sel, videos_avant | ecartees,
                max(0, int(fin_attente - time.time())), ctx,
                marqueur=texte.split("\n", 1)[0],
            )
            if attente != "video":
                break
            nombre = len(self._sources_videos(page, sel) - videos_avant - ecartees)
            # La vidéo à garder est celle que l'agent met dans SA RÉPONSE à ce
            # message — pas une prise brute apparue ailleurs dans la page.
            reponse = self._attendre_video_de_la_reponse(
                page, texte.split("\n", 1)[0], videos_avant | ecartees, fin_attente, ctx
            )
            resultat = self._telecharger(
                page, sel, ctx, videos_avant | ecartees, ecartees, reponse=reponse
            )
            if resultat is not None:
                break
        if attente == "moderation":
            # Refus de contenu : changer de compte pour le contourner serait
            # tricher, et renvoyer le même prompt risque le même refus. Rien
            # n'est relancé : c'est à toi de décider (prompt, image, ou passer).
            return base.ResultatGeneration(
                base.ECHEC,
                f"Grok a refusé cette scène (modération) : « {ctx.extras.get('moderation')} » "
                "Aucune vidéo n'a été produite, il n'y a rien à récupérer, et rien "
                "n'a été relancé.",
                instruction="Renvoyer le même prompt risque fort le même refus. Adapte "
                "le prompt vidéo (ou l'image de départ) de cette scène dans l'onglet Scènes, puis "
                "clique « Réessayer » — ou importe une vidéo faite à la main.",
                refus_contenu=True,
                url=page.url,
            )
        if attente != "video" and ctx.extras.get("doute"):
            chemin, autre = ctx.extras["doute"]
            return base.ResultatGeneration(
                base.A_VERIFIER,
                f"La seule vidéo apparue démarre sur l'image de la scène {autre}, pas "
                "sur celle de cette scène : c'est sans doute une prise de la scène "
                f"{autre} arrivée en retard. Elle est gardée à part ({Path(chemin).name}) "
                "et n'a pas été rattachée. Rien n'a été relancé.",
                instruction="Regarde la conversation Grok. Si la vidéo de cette scène "
                "y est, clique « Récupérer le résultat » : l'application choisira celle "
                "qui démarre sur la bonne image.",
                url=page.url,
            )
        if attente == "arret":
            return base.ResultatGeneration(
                base.A_VERIFIER,
                "Videroo s'est arrêté pendant l'attente de la vidéo. Le prompt était "
                "parti : la vidéo est peut-être prête chez Grok. Rien n'a été relancé.",
                instruction="Clique « Récupérer le résultat » : l'application prendra la "
                "vidéo de la réponse, sans rien renvoyer.",
            )
        if attente == "ferme":
            return base.ResultatGeneration(
                base.A_VERIFIER,
                "Le Chrome de Grok a été fermé pendant l'attente de la vidéo. Le prompt "
                "était parti : la vidéo est peut-être prête chez Grok. Rien n'a été relancé.",
                instruction="Clique « Récupérer le résultat » : l'application rouvrira le "
                "chat et prendra la vidéo de la réponse, sans rien renvoyer.",
            )
        if attente == "refus":
            # Grok a refusé sans rien produire (limite atteinte), ou tu as déclaré
            # ce compte à court pendant qu'il attendait : rien n'a été généré.
            # QUOTA fait basculer la production sur le compte suivant, qui reçoit
            # le prompt aussitôt — c'est la première génération, pas une relance.
            return base.ResultatGeneration(
                base.QUOTA,
                f"{ctx.extras.get('refus')} Aucune vidéo n'a été produite sur "
                f"« {ctx.compte_libelle} ».",
                url=page.url,
            )
        if attente != "video":
            return base.ResultatGeneration(
                base.A_VERIFIER,
                f"Aucune vidéo détectée après {reglages.lire_int("delai_video")} s. "
                "L'application ne relance RIEN.",
                instruction="Regarde la page ouverte. Si la vidéo est prête, télécharge-la "
                "et clique « Importer le résultat ».",
                url=page.url,
            )

        if resultat.etat == base.TERMINE and nombre > 1:
            resultat.message += (
                f" Grok a produit {nombre} prises pour cette scène : celle qui démarre le "
                "plus près de l'image de départ a été enregistrée. Si ce n'est pas la "
                "bonne, utilise « Importer le résultat » pour choisir l'autre — aucune "
                "nouvelle génération ne sera lancée."
            )
        return resultat

    ATTENTE_FIN_DE_TRAVAIL = 360

    @staticmethod
    def _occurrences(page, marqueur: str) -> int:
        """Combien de fois cette ligne est affichée dans la conversation."""
        if not (marqueur or "").strip():
            return 0
        try:
            return int(page.evaluate(
                "(m) => (document.body.innerText || '').split(m).length - 1", marqueur.strip()
            ))
        except Exception:
            return 0

    def _texte_apres_notre_message(self, page, marqueur: str) -> str | None:
        try:
            return page.evaluate(
                """(m) => { const t = document.body.innerText || '';
                            const i = t.lastIndexOf(m);
                            return i < 0 ? null : t.slice(i + m.length); }""",
                marqueur.strip(),
            )
        except Exception:
            return None

    def _refus_dans_la_reponse(self, page, sel, marqueur: str, ctx) -> str:
        """Pourquoi abandonner cette attente (texte), ou "" pour continuer.

        Le 16 novembre 2026, Grok a répondu « Vous avez atteint votre limite
        hebdomadaire » : l'application l'ignorait et attendait quinze minutes ;
        même ton clic « à court → Dariya » n'y changeait rien. Une vidéo déjà
        dans la réponse prime toujours sur tout refus.
        """
        import re as _re

        apres = self._reponse_sans_video(page, marqueur, ctx)
        if apres is None:
            return ""  # notre message pas encore affiché, ou une vidéo est là
        if apres and not navigateur.present(page, sel.get("signes_travail", []), timeout=500):
            # Grok a fini d'écrire : une phrase à moitié rédigée ne décide de
            # rien (une bascule de compte sur un faux refus ferait payer deux
            # fois la scène).
            # Les motifs de refus, puis les anciens signes « page entière » —
            # qui ne valent plus que dans la réponse à NOTRE message.
            motifs = list(sel.get("refus_quota", [])) + [
                _re.escape(navigateur.aplatir(signe.removeprefix("text="))[0])
                for signe in sel.get("signes_quota", []) if signe.removeprefix("text=")
            ]
            cite = citer_refus_quota(apres, motifs)
            if cite:
                return f"Grok a refusé dans sa réponse : « {cite} »."
        if ctx is not None and ctx.compte_id:
            ligne = db.q1("SELECT quota_epuise_le FROM comptes_ia WHERE id=?", (ctx.compte_id,))
            declare = ligne and ligne["quota_epuise_le"] and (
                ligne["quota_epuise_le"] >= ctx.extras.get("envoye_le", "9")
            )
            travaille = navigateur.present(page, sel.get("signes_travail", []), timeout=500)
            if declare and not travaille:
                return "Tu as déclaré ce compte à court pendant l'attente, et Grok ne travaille pas."
        return ""

    def _reponse_sans_video(self, page, marqueur: str, ctx) -> str | None:
        """Le texte de la réponse de Grok à NOTRE message, privé de ce message —
        ou None si ce message n'est pas encore affiché, ou si la réponse contient
        déjà une vidéo (une vidéo prime toujours sur tout refus)."""
        avant = ctx.extras.get("occurrences_avant") if ctx is not None else None
        if avant is not None and self._occurrences(page, marqueur) <= avant:
            return None  # notre message n'est pas encore affiché
        if self._videos_de_la_reponse(page, marqueur):
            return None
        apres = self._texte_apres_notre_message(page, marqueur)
        if apres and ctx is not None:
            # Ce qui suit la 1re ligne de notre message contient encore la SUITE
            # de ce message : une réplique de la scène n'est pas un refus.
            apres = navigateur.sans_notre_message(apres, ctx.extras.get("message_envoye", ""))
        return apres or ""

    def _moderation_dans_la_reponse(self, page, sel, marqueur: str, ctx) -> str:
        """Le refus de modération écrit par Grok sous NOTRE message, cité, ou "".

        Le 19 novembre 2026, la scène 5 de l'épisode 9 a reçu « Blocage
        modération — […] refusée par le filtre de contenu » : aucune vidéo ne
        viendrait, et Videroo a attendu 900 s avant de dire « regarde la page ».
        On ne conclut que si Grok a fini de travailler : tant qu'il réfléchit,
        sa réponse n'est pas écrite.
        """
        if navigateur.present(page, sel.get("signes_travail", []), timeout=500):
            return ""
        apres = self._reponse_sans_video(page, marqueur, ctx)
        if not apres:
            return ""
        return navigateur.citer_refus(apres, sel.get("refus_moderation", []))

    def _attendre_que_grok_ait_fini(self, page, sel, ctx) -> None:
        """Attend que Grok ne travaille plus avant de relever les vidéos présentes.

        Grok sort parfois DEUX prises pour un prompt, la seconde une minute après
        la première. Si la scène suivante relève son repère avant, cette prise en
        retard passe pour sa vidéo : le 12 novembre 2026, tout le projet 38
        s'est décalé d'une scène. Attendre ne renvoie rien et ne coûte rien.
        """
        signes = sel.get("signes_travail", [])
        if not signes or not navigateur.present(page, signes, timeout=1500):
            return
        ctx.journaliser(
            "Grok travaille encore sur la demande précédente (une seconde prise peut "
            "arriver) : attente avant de préparer cette scène, rien n'est envoyé."
        )
        fin = time.time() + self.ATTENTE_FIN_DE_TRAVAIL
        while time.time() < fin:
            time.sleep(5)
            if not navigateur.present(page, signes, timeout=800):
                time.sleep(5)  # laisser la dernière prise s'afficher
                return
        ctx.journaliser(
            f"Grok travaille toujours au bout de {self.ATTENTE_FIN_DE_TRAVAIL // 60} min : "
            "on continue ; le contrôle par l'image de départ écartera une prise "
            "d'une autre scène."
        )

    @staticmethod
    def _chat_change(page, adresse_de_depart: str) -> base.ResultatGeneration | None:
        """ÉCHEC si la page n'est plus la conversation où les images ont été déposées."""
        if meme_conversation(adresse_de_depart, page.url):
            return None
        return base.ResultatGeneration(
            base.ECHEC,
            f"Le chat Grok a changé pendant la préparation (de {adresse_de_depart} "
            f"à {page.url}) : rien n'a été envoyé, aucun quota consommé.",
            instruction="Clique « Réessayer » : l'application rouvrira le bon chat. "
            "Si ça se répète, signale-le : un clic de réglage a dû ouvrir une autre "
            "discussion.",
            url=page.url,
        )

    def _regler_duree(self, page, sel, duree: int | None) -> tuple[bool, str]:
        """Règle la durée dans l'interface Grok. Ne lance aucune génération."""
        if not duree:
            return False, ""

        def essayer_menu() -> str:
            for s in sel.get("reglage_duree", []):
                try:
                    element = page.locator(s).first
                    element.wait_for(state="visible", timeout=2500)
                except Exception:
                    continue
                for etiquette in (f"{duree}s", f"{duree} s", f"{duree} secondes"):
                    try:
                        element.select_option(label=etiquette, timeout=4000)
                        return f"menu « {etiquette} »"
                    except Exception:
                        pass
                try:
                    element.select_option(value=str(duree), timeout=4000)
                    return f"menu valeur {duree}"
                except Exception:
                    continue
            return ""

        def essayer_boutons() -> str:
            for modele in sel.get("options_duree", []):
                cible = modele.replace("{duree}", str(duree))
                element = navigateur.petit_bouton(page, [cible], timeout=2000)
                if element is None:
                    continue
                try:
                    element.click(timeout=4000)
                    return f"bouton « {cible} »"
                except Exception:
                    continue
            return ""

        detail = essayer_menu() or essayer_boutons()
        if detail:
            return True, detail

        # La commande est peut-être derrière un panneau de réglages.
        for s in sel.get("ouvrir_reglages", []):
            try:
                panneau = page.locator(s).first
                panneau.wait_for(state="visible", timeout=1500)
                panneau.click()
                time.sleep(1.5)
            except Exception:
                continue
            detail = essayer_menu() or essayer_boutons()
            if detail:
                navigateur.fermer_surcouches(page)
                return True, f"{detail} (panneau de réglages)"
        navigateur.fermer_surcouches(page)
        return False, ""

    def _regler_format(self, page, sel) -> bool:
        """Choisit le format vertical 9:16 s'il est proposé."""
        for s in sel.get("reglage_format", []):
            try:
                if s.lstrip().startswith("select"):
                    element = page.locator(s).first
                    element.wait_for(state="visible", timeout=1500)
                    element.select_option(label="9:16", timeout=4000)
                    return True
                # Un bouton : seulement un vrai petit bouton « 9:16 », jamais un
                # titre de discussion de la barre latérale qui contiendrait 9:16.
                element = navigateur.petit_bouton(page, [s], timeout=1500)
                if element is None:
                    continue
                element.click(timeout=4000)
                return True
            except Exception:
                continue
        return False

    @staticmethod
    def _sources_videos(page, sel) -> set[str]:
        trouvees: set[str] = set()
        for s in sel.get("videos_reponse", []):
            try:
                for element in page.locator(s).all():
                    src = element.get_attribute("src") or element.get_attribute("href")
                    if src:
                        trouvees.add(src)
            except Exception:
                continue
        return trouvees

    def recuperer(self, ctx: base.ContexteTache) -> base.ResultatGeneration:
        """Récupère la dernière vidéo de la conversation, sans rien envoyer.

        Même raison que côté ChatGPT : quand la récolte rate alors que Grok a
        bien produit le plan, relancer la génération le ferait payer deux fois.
        On ouvre la conversation, on lit, on télécharge. Aucune saisie, aucun
        clic sur Régénérer.
        """
        sel = selecteurs.charger()["grok"]
        chat = (ctx.chat_compte or "").strip() or ctx.url_chat
        if not chat:
            return base.ResultatGeneration(
                base.INTERVENTION,
                "Aucune conversation Grok connue pour ce compte : impossible de savoir "
                "où regarder.",
                instruction="Colle l'adresse du chat dédié dans Admin > Mes comptes.",
            )
        try:
            # Relire, jamais lire l'onglet tel qu'il est resté : le 1er décembre
            # 2026, « Récupérer » a pris la vidéo de la scène 6 sur un onglet
            # figé, alors que celle de la scène 7 était prête chez Grok.
            page = navigateur.session().page("grok", chat, ctx.profil, recharger=True)
        except Exception as exc:
            quoi, action = navigateur.raison_navigateur(exc)
            return base.ResultatGeneration(
                base.INTERVENTION,
                f"Navigateur dédié indisponible : {quoi}. Rien n'a été envoyé.",
                instruction=action,
            )
        if not meme_conversation(chat, page.url):
            return base.ResultatGeneration(
                base.INTERVENTION,
                f"La conversation attendue ne s'est pas ouverte : attendu {chat}, "
                f"obtenu {page.url}. Rien n'a été lu.",
                instruction="Vérifie que ce compte est bien connecté dans le "
                "navigateur dédié.",
                url=page.url,
            )

        self._videos_au_depart(page, sel, ctx, attente_max=45)
        ordonnees = self._videos_ordonnees(page, sel)
        directes = [a for a in ordonnees if not a.startswith(("blob:", "data:"))]
        if not directes:
            return base.ResultatGeneration(
                base.A_VERIFIER,
                "Aucune vidéo téléchargeable trouvée dans cette conversation. Rien "
                "n'a été envoyé, aucun quota consommé.",
                instruction="Télécharge le plan depuis la page, puis utilise "
                "« Importer le résultat ».",
                url=page.url,
            )
        rang = max(1, int(ctx.extras.get("rang", 1)))
        if rang > len(directes):
            return base.ResultatGeneration(
                base.A_VERIFIER,
                f"Cette conversation ne contient que {len(directes)} vidéo(s) "
                f"téléchargeable(s) : impossible de remonter à la {rang}ᵉ.",
                url=page.url,
            )
        de_la_reponse = False
        if rang == 1:
            # D'abord la vidéo que l'agent a mise dans sa réponse au message de
            # cette scène : c'est celle que tu vois dans le chat.
            numero = ctx.extras.get("scene_numero")
            sans_video: list[str] = []
            for marqueur in (
                f"Épisode {ctx.episode} — scène {numero} :",
                f"il me manque la scène {numero}.",
                *(annonces_possibles(ctx) if numero == 1 else []),
            ):
                reponse = self._videos_de_la_reponse(page, marqueur) if marqueur else None
                if reponse:
                    trouvees = [a for a in reponse if not a.startswith(("blob:", "data:"))]
                    if trouvees:
                        directes, de_la_reponse = trouvees, True
                    break
                if reponse is not None:
                    sans_video.append(marqueur)
            if not de_la_reponse and sans_video:
                # Notre message est là, sans vidéo dessous. Le 19 novembre 2026,
                # la réponse à la scène 5 était un refus de modération, et
                # « Récupérer » a ramené la vidéo de la scène 4 — la plus proche
                # en image. Quand Grok a refusé, il n'y a rien à prendre ailleurs.
                refus = self._refus_lu_a_la_recuperation(page, sel, sans_video[0], ctx)
                if refus is not None:
                    return refus
        # Une seule vidéo dans la réponse à ce message : c'est elle, sans débat.
        unique = de_la_reponse and len(directes) == 1
        choisie = (
            self._choisir_par_image(page, ctx, directes) if rang == 1 and not unique else None
        )
        if choisie is not None:
            return choisie
        adresse = directes[-rang]
        try:
            reponse = page.request.get(adresse)
            if not reponse.ok:
                raise RuntimeError(f"réponse {reponse.status}")
            ctx.chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
            ctx.chemin_sortie.write_bytes(reponse.body())
        except Exception as exc:
            return base.ResultatGeneration(
                base.A_VERIFIER,
                f"Dernière vidéo repérée mais téléchargement impossible ({exc}).",
                instruction="Télécharge-la manuellement, puis clique « Importer le "
                "résultat ».",
                url=page.url,
            )
        taille = ctx.chemin_sortie.stat().st_size
        if taille == 0:
            ctx.chemin_sortie.unlink(missing_ok=True)
            return base.ResultatGeneration(
                base.A_VERIFIER,
                "Le fichier récupéré était vide : rien n'a été enregistré.",
                url=page.url,
            )
        return base.ResultatGeneration(
            base.TERMINE,
            f"Vidéo récupérée sans aucune génération ({taille // (1024 * 1024)} Mo) : la "
            + ("dernière" if rang == 1 else f"{rang}ᵉ en partant de la fin")
            + f" des {len(directes)} vidéos téléchargeables de la conversation. "
            "Regarde-la : rien ne garantit que ce soit celle de cette scène.",
            chemin=str(ctx.chemin_sortie),
            url=page.url,
        )

    def _refus_lu_a_la_recuperation(
        self, page, sel, marqueur: str, ctx: base.ContexteTache
    ) -> base.ResultatGeneration | None:
        """Le refus écrit par Grok sous notre message (limite ou modération), ou None."""
        extras = {
            **ctx.extras,
            # Pour retirer de la lecture la suite de NOTRE message : une
            # réplique de la scène n'est pas un refus.
            "message_envoye": "\n".join(
                message_scene(ctx, premiere, reprise)
                for premiere, reprise in ((False, False), (False, True), (True, False))
            ),
        }
        extras.pop("occurrences_avant", None)
        lecture = dataclasses.replace(ctx, extras=extras)
        quota = self._refus_dans_la_reponse(page, sel, marqueur, lecture)
        if quota and not quota.startswith("Tu as déclaré"):
            return base.ResultatGeneration(
                base.QUOTA,
                f"{quota} Aucune vidéo n'a été produite : il n'y a rien à récupérer.",
                url=page.url,
            )
        moderation = self._moderation_dans_la_reponse(page, sel, marqueur, lecture)
        if moderation:
            return base.ResultatGeneration(
                base.ECHEC,
                f"Grok a refusé cette scène (modération) : « {moderation} » Aucune "
                "vidéo n'a été produite : il n'y a rien à récupérer, et la vidéo d'une "
                "autre scène n'a pas été prise à sa place.",
                instruction="Adapte le prompt vidéo (ou l'image de départ) de cette "
                "scène dans l'onglet Scènes, puis clique « Réessayer » — ou importe "
                "une vidéo faite à la main.",
                refus_contenu=True,
                url=page.url,
            )
        return None

    #: Combien de vidéos récentes on examine pour trouver celle de la scène.
    CANDIDATES_RECUPERATION = 8

    def _choisir_par_image(self, page, ctx, directes: list[str]):
        """La vidéo récente qui démarre le plus près de l'image de cette scène.

        « La dernière vidéo du chat » n'est pas forcément la nôtre : une prise
        en retard ou la scène suivante peuvent être passées devant. On lit les
        plus récentes (lire ne renvoie rien à Grok), on écarte celles qui
        démarrent sur l'image d'une autre scène, et on garde la plus proche de
        notre image de départ. Rend None si on ne peut pas trancher.
        """
        if not ctx.fichiers_joints or not Path(ctx.fichiers_joints[0]).exists():
            return None
        image = ctx.fichiers_joints[0]
        dossier = ctx.chemin_sortie.parent
        dossier.mkdir(parents=True, exist_ok=True)
        meilleure: tuple[float, bytes, int] | None = None
        candidates = directes[-self.CANDIDATES_RECUPERATION:][::-1]
        essai = dossier / f".{ctx.chemin_sortie.stem}_essai{ctx.chemin_sortie.suffix}"
        try:
            for rang, adresse in enumerate(candidates, start=1):
                try:
                    reponse = page.request.get(adresse)
                    if not reponse.ok:
                        continue
                    octets = reponse.body()
                except Exception:
                    continue
                essai.write_bytes(octets)
                if self._autre_scene(ctx, essai) is not None:
                    continue
                ecart = media.ecart_debut(essai, image)
                if ecart is not None and (meilleure is None or ecart < meilleure[0]):
                    meilleure = (ecart, octets, rang)
        finally:
            essai.unlink(missing_ok=True)
        if meilleure is None:
            return None
        ecart, octets, rang = meilleure
        ctx.chemin_sortie.write_bytes(octets)
        return base.ResultatGeneration(
            base.TERMINE,
            f"Vidéo récupérée sans aucune génération : parmi les {len(candidates)} "
            "dernières vidéos de la conversation, c'est celle qui démarre sur l'image "
            f"de cette scène ({'la dernière' if rang == 1 else f'{rang}ᵉ en partant de la fin'}, "
            f"écart {ecart:.0f}). Regarde-la avant de valider.",
            chemin=str(ctx.chemin_sortie),
            url=page.url,
        )

    @staticmethod
    def _videos_ordonnees(page, sel) -> list[str]:
        """Les adresses des vidéos DANS L'ORDRE de la page.

        « La dernière » n'a de sens que dans un ordre : un ensemble n'en a pas.
        """
        vues: list[str] = []
        for s in sel.get("videos_reponse", []):
            try:
                for element in page.locator(s).all():
                    src = element.get_attribute("src") or element.get_attribute("href")
                    if src and src not in vues:
                        vues.append(src)
            except Exception:
                continue
        return vues

    def _videos_au_depart(self, page, sel, ctx, attente_max: float = 30) -> set[str]:
        """Les vidéos déjà là, une fois la conversation vraiment chargée.

        Tes conversations du projet « Video » en contenaient 226 et 177 le
        7 novembre 2026, et elles n'arrivent pas toutes dans la même seconde.
        Poser le repère trop tôt ferait passer pour neuve une vidéo ancienne
        arrivée juste après : l'attente s'arrêterait aussitôt et un plan d'une
        autre scène serait enregistré comme réussi. Un faux succès est le pire
        des résultats, parce qu'il ne se signale pas. On attend donc que le
        compte cesse de bouger avant de fixer le repère.
        """
        vues = self._sources_videos(page, sel)
        fin = time.time() + attente_max
        stables = 0
        while time.time() < fin and stables < 3:
            time.sleep(1.5)
            maintenant = self._sources_videos(page, sel)
            # Un fil VIDE n'est pas un fil chargé : le 1er décembre 2026, « 0
            # vidéo » est resté stable quatre secondes avant que Grok n'affiche
            # les messages, et « Récupérer » a conclu qu'il n'y avait rien.
            stables = stables + 1 if maintenant == vues and maintenant else 0
            vues = maintenant
        if stables < 3:
            ctx.journaliser(
                f"La conversation chargeait encore au bout de {attente_max:.0f} s "
                f"({len(vues)} vidéos vues) : le repère est posé maintenant. Une vidéo "
                "ancienne arrivée après pourrait être prise pour la nouvelle — regarde "
                "le plan rendu avant de le valider."
            )
        return vues

    def _attendre_video(
        self, page, sel, avant: set[str], delai: int, ctx=None, marqueur: str = ""
    ) -> str:
        """« video », « refus » (limite), « moderation », « arret », « ferme » ou « rien ».

        Grok annonce souvent la fin de son quota APRES l'envoi, dans sa
        reponse. Sans ce controle on attendait quinze minutes dans le vide,
        puis on repartait sur le meme compte a court : le compte suivant
        n'etait jamais utilise.
        """
        # Regarder souvent ne coûte rien et fait gagner jusqu'à cinq secondes par
        # scène : c'est l'attente de Grok qui domine, pas notre boucle.
        fin = time.time() + delai
        prochain_controle = time.time() + 20
        # Le 7 novembre 2026, la video de la scene 10 a ete « trouvee » sept
        # secondes apres l'envoi : c'etait celle de la scene 9, que la page
        # venait d'afficher en descendant dans une conversation de 184 videos.
        # Grok ne produit rien en sept secondes. Une source qui apparait avant
        # ce plancher rejoint donc le repere, et on continue d'attendre.
        plancher = time.time() + config.DELAI_MINIMUM_VIDEO
        # Le relevé d'AVANT l'envoi : les vidéos écartées comme « trop tôt » ne
        # doivent pas masquer la nôtre si elle passe ensuite dans la réponse.
        avant_envoi = {a.split("?")[0] for a in avant}
        vu_moderation = ""
        # L'onglet peut perdre le fil en direct : le 1er décembre 2026, la vidéo
        # de la scène 7 était prête chez Grok en 3 min 51 s, et l'onglet affichait
        # encore « Creating video » deux heures plus tard. Passé le temps normal
        # d'une vidéo, on RELIT la page de temps en temps (rien n'est renvoyé).
        prochaine_relecture = time.time() + self.RELECTURE_APRES
        relue = False
        while time.time() < fin:
            if navigateur.ARRET.is_set():
                return "arret"
            if _page_fermee(page):
                # Attendre quinze minutes contre une page morte ne sert à rien :
                # la vidéo, elle, continue peut-être chez Grok.
                return "ferme"
            if marqueur and time.time() >= prochaine_relecture:
                prochaine_relecture = time.time() + self.RELECTURE_TOUTES_LES
                vue = self._relire_la_page(page, sel, avant, avant_envoi, marqueur, ctx)
                if vue == "video":
                    return "video"
                if vue is not None:
                    relue = True
                    avant = vue
            nouvelles = self._sources_videos(page, sel) - avant
            if nouvelles and relue and marqueur:
                # Page relue : elle a pu réafficher de VIEILLES vidéos de la
                # conversation. Seule une vidéo posée sous notre message compte.
                dans_la_reponse = self._videos_de_la_reponse(page, marqueur) or []
                if any(a.split("?")[0] not in avant_envoi for a in dans_la_reponse):
                    time.sleep(3)
                    return "video"
                avant |= nouvelles
                nouvelles = set()
            if nouvelles and time.time() < plancher and marqueur:
                # Le 16 novembre 2026, Grok a rendu une vidéo de 6 s en 25 s : le
                # plancher l'a prise pour une ancienne vidéo et l'attente a couru
                # jusqu'au bout. Une vidéo placée dans la RÉPONSE à notre message
                # est forcément neuve, quelle que soit sa vitesse.
                dans_la_reponse = self._videos_de_la_reponse(page, marqueur) or []
                if any(a not in avant_envoi for a in dans_la_reponse):
                    time.sleep(3)
                    return "video"
            if nouvelles:
                if time.time() < plancher:
                    avant |= nouvelles
                    if ctx is not None:
                        ctx.journaliser(
                            f"{len(nouvelles)} vidéo(s) apparue(s) trop tôt pour "
                            "être la nôtre : la page a chargé d'anciennes vidéos "
                            "de la conversation. Repère élargi, attente "
                            "poursuivie, rien n'a été relancé."
                        )
                else:
                    time.sleep(3)  # laisser la lecture se stabiliser
                    return "video"
            if time.time() >= prochain_controle and marqueur:
                # Toutes les 10 s : Grok a-t-il REFUSÉ dans sa réponse (limite
                # atteinte), ou as-tu déclaré ce compte à court entre-temps ?
                refus = self._refus_dans_la_reponse(page, sel, marqueur, ctx)
                if refus:
                    if ctx is not None:
                        ctx.extras["refus"] = refus
                    return "refus"
                # Refus de modération : lu deux contrôles de suite (10 s d'écart),
                # Grok à l'arrêt, et toujours aucune vidéo sous notre message.
                moderation = self._moderation_dans_la_reponse(page, sel, marqueur, ctx)
                if moderation and moderation == vu_moderation:
                    if ctx is not None:
                        ctx.extras["moderation"] = moderation
                    return "moderation"
                vu_moderation = moderation
            if time.time() >= prochain_controle:
                prochain_controle = time.time() + 10
            time.sleep(1.5)
        return "rien"

    #: Temps normal d'une vidéo Grok (3 à 4 min) : avant, l'onglet n'est pas relu.
    RELECTURE_APRES = 240
    #: Ensuite, l'onglet est relu à cet intervalle jusqu'à la fin de l'attente.
    RELECTURE_TOUTES_LES = 180

    def _relire_la_page(
        self, page, sel, avant: set[str], avant_envoi: set[str], marqueur: str, ctx
    ) -> str | set[str] | None:
        """Recharge l'onglet sans rien envoyer.

        Rend « video » si la réponse à notre message contient une vidéo neuve,
        sinon le nouveau repère (vidéos affichées après relecture), ou None si
        le rechargement a échoué (l'attente continue sur l'onglet tel quel).
        """
        try:
            page.reload(wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:
            if ctx is not None:
                ctx.journaliser(
                    f"Relecture de l'onglet Grok impossible ({navigateur.premiere_ligne(exc)}) : "
                    "l'attente continue. Rien n'a été renvoyé."
                )
            return None
        if ctx is not None:
            ctx.journaliser(
                "Toujours aucune vidéo affichée : l'onglet Grok est relu (il a pu perdre "
                "le fil en direct). Rien n'a été renvoyé, aucun crédit consommé."
            )
        affichees = self._videos_au_depart(page, sel, ctx, attente_max=30)
        dans_la_reponse = self._videos_de_la_reponse(page, marqueur) or []
        if any(a.split("?")[0] not in avant_envoi for a in dans_la_reponse):
            return "video"
        return avant | affichees

    def _prises_par_ressemblance(self, page, ctx, adresses: list[str]) -> list[str]:
        """Les prises, la plus proche de l'image de départ de la scène d'abord.

        Grok sort parfois deux prises ; « la première » dans l'ordre des adresses
        ne veut rien dire. Lire une prise ne coûte rien.
        """
        image = Path(ctx.fichiers_joints[0])
        if not image.exists():
            return adresses
        essai = ctx.chemin_sortie.with_name(f".{ctx.chemin_sortie.stem}_prise{ctx.chemin_sortie.suffix}")
        notes: list[tuple[float, int, str]] = []
        try:
            for rang, src in enumerate(adresses):
                ecart = None
                try:
                    reponse = page.request.get(src)
                    if reponse.ok:
                        essai.write_bytes(reponse.body())
                        ecart = media.ecart_debut(essai, image)
                except Exception:
                    ecart = None
                notes.append((ecart if ecart is not None else float("inf"), rang, src))
        finally:
            essai.unlink(missing_ok=True)
        notes.sort()
        if notes and notes[0][0] != float("inf"):
            ctx.journaliser(
                f"Grok a produit {len(adresses)} prises : celle qui démarre le plus près "
                f"de l'image de la scène est retenue (écart {notes[0][0]:.0f})."
            )
        return [src for _, _, src in notes]

    def _autre_scene(self, ctx: base.ContexteTache, video: Path) -> tuple | None:
        autres = ctx.extras.get("images_scenes") or {}
        if not autres or not ctx.fichiers_joints:
            return None
        return media.scene_plus_proche(video, ctx.fichiers_joints[0], autres)

    def _mettre_de_cote_si_autre(self, ctx: base.ContexteTache, src: str) -> bool:
        """Si la vidéo enregistrée démarre sur une autre scène : à part, et True."""
        autre = self._autre_scene(ctx, ctx.chemin_sortie)
        if autre is None:
            return False
        numero, ecart_autre, ecart_notre = autre
        cote = ctx.chemin_sortie.with_name(
            f"{ctx.chemin_sortie.stem}_scene{numero}-probable_"
            f"{time.strftime('%Y%m%d-%H%M%S')}{ctx.chemin_sortie.suffix}"
        )
        ctx.chemin_sortie.replace(cote)
        ctx.extras["doute"] = (str(cote), numero)
        ctx.journaliser(
            f"Vidéo écartée : elle démarre sur l'image de la scène {numero} (écart "
            f"{ecart_autre:.0f} contre {ecart_notre:.0f} avec la nôtre). C'est sans "
            f"doute une prise de la scène {numero} arrivée en retard. Gardée à part "
            f"sous {cote.name} ; attente de la bonne vidéo, rien n'a été relancé."
        )
        return True

    _JS_VIDEOS_DE_LA_REPONSE = """(marqueur) => {
        const sans = s => (s || '').split('?')[0];
        const feuilles = [...document.querySelectorAll('body *')].filter(
            e => e.children.length === 0 && (e.textContent || '').includes(marqueur));
        if (!feuilles.length) return null;
        const message = feuilles[feuilles.length - 1];
        const largeurMax = window.innerWidth * 0.6;
        // Dans un chat de projet (dossier « Video »), le fil occupe toute la
        // largeur : 1126 px sur 1380 le 30 novembre 2026. La règle des 60 % y
        // rendait « aucune vidéo » alors qu'elle était sous notre message, et
        // l'attente courait jusqu'au délai. Quand la page nomme son fil, c'est
        // lui la limite ; la largeur ne sert que là où il n'est pas nommé.
        const fil = message.closest('[data-testid="chat-transcript-scroller"]');
        let bloc = message.parentElement;
        while (bloc && bloc !== document.body) {
            // On reste dans le fil de discussion : un bloc plus large que 60 %
            // de la fenêtre déborde sur la galerie et les panneaux voisins.
            if (fil ? !fil.contains(bloc)
                    : bloc.getBoundingClientRect().width > largeurMax) return [];
            const suivantes = [...bloc.querySelectorAll('video')].filter(
                v => message.compareDocumentPosition(v) & Node.DOCUMENT_POSITION_FOLLOWING);
            if (suivantes.length) {
                return [...new Set(suivantes.map(v => sans(v.currentSrc || v.src)).filter(Boolean))];
            }
            bloc = bloc.parentElement;
        }
        return [];
    }"""

    def _videos_de_la_reponse(self, page, marqueur: str) -> list[str] | None:
        """Adresses des vidéos placées APRÈS notre message dans le fil (None = message introuvable).

        Le 16 novembre 2026, Grok Imagine a sorti plusieurs prises : l'agent a
        mis la bonne (en français) dans sa réponse, et Videroo a pris une prise
        brute apparue dans la galerie (en anglais). Seule la vidéo de la réponse
        à NOTRE message est la nôtre.
        """
        if not marqueur.strip():
            return None
        try:
            return page.evaluate(self._JS_VIDEOS_DE_LA_REPONSE, marqueur.strip())
        except Exception:
            return None

    def _attendre_video_de_la_reponse(
        self, page, marqueur: str, avant: set[str], fin: float, ctx
    ) -> list[str] | None:
        """La vidéo de la réponse, dès qu'elle y est (None si le fil est illisible)."""
        connues = {a.split("?")[0] for a in avant}
        premier_passage = True
        while True:
            trouvees = self._videos_de_la_reponse(page, marqueur)
            if trouvees is None:
                if premier_passage:
                    ctx.journaliser(
                        "Message introuvable dans le fil Grok : la vidéo sera choisie "
                        "parmi les nouvelles, et contrôlée par son image de départ."
                    )
                return None
            neuves = [a for a in trouvees if a not in connues]
            if neuves:
                return neuves
            if time.time() >= fin:
                return []
            if premier_passage:
                ctx.journaliser(
                    "Une vidéo est apparue dans la page, mais pas encore sous notre "
                    "message : on attend qu'elle soit dans la réponse de Grok."
                )
            premier_passage = False
            time.sleep(3)

    def _telecharger(
        self, page, sel, ctx: base.ContexteTache, avant: set[str] | None = None,
        ecartees: set[str] | None = None, reponse: list[str] | None = None,
    ) -> base.ResultatGeneration | None:
        """Enregistre LA vidéo de cette scène, et pas une voisine.

        Ta conversation du projet « Video » garde les plans des scènes déjà
        faites : cinq vidéos y étaient déjà le 7 novembre 2026. « Prendre une
        vidéo de la page » y rendrait un ancien plan, enregistré sous le nom de
        la scène en cours et annoncé comme réussi — le pire des résultats, parce
        qu'il a l'air juste. On ne descend donc que ce qui est apparu APRÈS
        l'envoi, et son adresse directe passe en premier : elle désigne une
        vidéo précise, alors que le bouton de téléchargement n'est rattaché à
        aucune. Le bouton ne sert plus que pour les pages où la vidéo n'a pas
        d'adresse utilisable (« blob: »).
        """
        ctx.chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
        apparues = self._sources_videos(page, sel) - (avant or set())
        adresses_directes = sorted(
            src for src in apparues if not src.startswith(("blob:", "data:"))
        )
        if reponse is not None:
            # Le fil est lisible : seule la vidéo de la réponse compte. Liste vide
            # = l'agent n'a encore rien mis dans sa réponse : on attend encore.
            adresses_directes = [
                a for a in reponse
                if not a.startswith(("blob:", "data:")) and a not in (ecartees or set())
            ]
            if not adresses_directes:
                return None

        if len(adresses_directes) > 1 and ctx.fichiers_joints:
            adresses_directes = self._prises_par_ressemblance(page, ctx, adresses_directes)
        dans_la_reponse = reponse is not None
        for src in adresses_directes:
            try:
                http = page.request.get(src)
                if not http.ok:
                    continue
                ctx.chemin_sortie.write_bytes(http.body())
                if ctx.chemin_sortie.stat().st_size > 0:
                    # Une vidéo de la RÉPONSE à notre message est la nôtre : la
                    # comparaison d'images ne sert qu'en secours. Le 16 novembre
                    # 2026, elle a écarté la bonne vidéo de la scène 5 (deux plans
                    # de Nesrine, et ce format ne démarre pas pile sur l'image).
                    if (
                        not dans_la_reponse and ecartees is not None
                        and self._mettre_de_cote_si_autre(ctx, src)
                    ):
                        ecartees.add(src)
                        continue
                    return base.ResultatGeneration(
                        base.TERMINE,
                        "Vidéo téléchargée depuis son adresse directe.",
                        chemin=str(ctx.chemin_sortie),
                        url=page.url,
                    )
            except Exception:
                continue

        if adresses_directes and ecartees is not None and set(adresses_directes) <= ecartees:
            return None  # toutes écartées : on attend la bonne

        if not adresses_directes:
            bouton = navigateur.premier_visible(
                page, sel.get("bouton_telecharger", []), timeout=8000
            )
            if bouton is not None:
                try:
                    with page.expect_download(timeout=180000) as attente:
                        bouton.click()
                    attente.value.save_as(str(ctx.chemin_sortie))
                    if ecartees is not None and self._mettre_de_cote_si_autre(ctx, "bouton"):
                        return base.ResultatGeneration(
                            base.A_VERIFIER,
                            "La vidéo téléchargée démarre sur l'image d'une autre scène : "
                            "gardée à part, pas rattachée. Rien n'a été relancé.",
                            instruction="Regarde la conversation Grok, puis clique "
                            "« Récupérer le résultat ».",
                            url=page.url,
                        )
                    return base.ResultatGeneration(
                        base.TERMINE,
                        "Vidéo téléchargée via le bouton de téléchargement.",
                        chemin=str(ctx.chemin_sortie),
                        url=page.url,
                    )
                except Exception as exc:
                    ctx.journaliser(f"Téléchargement par bouton impossible : {exc}")

        return base.ResultatGeneration(
            base.A_VERIFIER,
            "Vidéo visible mais impossible a télécharger automatiquement.",
            instruction="Téléchargé-la manuellement depuis la page, puis clique "
            "« Importer le résultat ».",
            url=page.url,
        )
