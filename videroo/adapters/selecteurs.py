"""Selecteurs des interfaces web, isoles pour pouvoir être repares seuls.

Les sites changent. Ce fichier (ou données/selecteurs.json, qui le surcharge)
est le SEUL endroit a modifier quand ChatGPT ou Grok bougent leur interface.
Aucune API privee n'est utilisee : uniquement l'interface normale.
"""
from __future__ import annotations

import json
from copy import deepcopy

from .. import config

DEFAUT: dict = {
    "chatgpt": {
        "url": "https://chatgpt.com/",
        "zone_saisie": [
            # Vérifié sur chatgpt.com : c'est celui-ci qui répond aujourd'hui.
            "div.ProseMirror[contenteditable='true']",
            "#prompt-textarea",
            "div[contenteditable='true'][id='prompt-textarea']",
            "div[contenteditable='true']",
            "textarea[data-id='root']",
        ],
        "bouton_envoyer": [
            # Vérifié : le bouton porte aria-label « Envoyer », sans data-testid.
            "button[aria-label*='Envoyer']",
            "button[aria-label*='Send']",
            "button[data-testid='send-button']",
        ],
        "bouton_stop": [
            "button[data-testid='stop-button']",
            "button[aria-label*='Arrêter']",
            "button[aria-label*='Stop']",
        ],
        # Deux champs cachés coexistent : celui qui accepte les images d'abord.
        "champ_fichier": [
            "input[type='file'][accept*='image']",
            "input[type='file']",
        ],
        "bouton_joindre": [
            "button[aria-label*='Joindre']",
            "button[aria-label*='Attach']",
            "button[data-testid='composer-plus-btn']",
        ],
        # Relevés sur chatgpt.com le 6 novembre 2026 : l'image générée vit dans une
        # galerie dédiée, porte l'alt « Image générée N », et son src est un blob:
        # propre à l'onglet. L'ancien conteneur data-message-author-role a disparu.
        "images_reponse": [
            "[data-testid='generated-image-gallery'] img",
            "[data-testid='generated-image-preview'] img",
            "img[alt^='Image générée']",
            "img[alt^='Generated image']",
            "div[data-message-author-role='assistant'] img[src*='oaiusercontent']",
            "main img[src^='blob:']",
        ],
        "signes_connexion": [
            "button[data-testid='login-button']",
            "a[href*='auth/login']",
            "button:has-text('Se connecter')",
            "button:has-text('Log in')",
        ],
        # Des phrases entières, jamais un mot seul : « text=limite » tombait sur
        # TON prompt affiché dans la conversation (16 novembre 2026, Le mariage
        # forcé partie 4 : « … Tous … limite … »). L'attente de l'image 1 a été
        # coupée, l'image 2 refusée, et le compte Jules mis de côté à tort.
        "signes_quota": [
            "text=atteint la limite",
            "text=atteint votre limite",
            "text=limite d'utilisation",
            "text=limit reached",
            "text=reached your limit",
            "text=You've reached",
            "text=réessayez plus tard",
            "text=try again later",
        ],
        # Refus écrit par ChatGPT dans SA réponse à notre message (texte mis en
        # minuscules, sans accents). Relevé le 16 novembre 2026 : « Vous avez
        # atteint la limite de demandes de génération d'images de l'offre Plus.
        # Vous pourrez créer d'autres images après la réinitialisation de la
        # limite, dans 1 heure. »
        "refus_quota": [
            r"atteint (la|votre|ta) limite",
            r"limite de (demandes|generation|creation)",
            r"reinitialisation de la limite",
            r"(reached|hit) (your|the) .{0,40}limit",
            r"limit (resets|will reset)",
            r"image (generation|creation) limit",
            # Relevé le 17 novembre 2026 sur la même conversation : « Vous avez
            # épuisé votre quota d… » — une autre formulation du même refus.
            r"epuise (votre|ton|ta|vos) (quota|limite|credits?)",
            r"quota d'(images|utilisation|generation)",
            r"(used up|run out of|exhausted) (your|the) .{0,40}(quota|limit|credits)",
        ],
        # Refus de MODÉRATION écrit par ChatGPT dans sa réponse à notre message
        # (même lecture que pour Grok : sans accents, en minuscules, seulement
        # si aucune image n'est venue et que ChatGPT a fini de répondre).
        "refus_moderation": [
            r"(enfrein\w*|viol\w*|ne respecte pas|contrevien\w*) .{0,40}(politiques?|regles|conditions|lignes directrices)",
            r"(politiques?|regles) (de contenu|d'utilisation|de moderation)",
            r"content polic(y|ies)",
            r"violat\w* .{0,40}(polic|guideline)",
            r"(je ne peux pas|je ne suis pas en mesure de|i can't|i cannot|i'm unable to|i am unable to) "
            r"(generer|creer|produire|create|generate|make) (cette|cet|ce|this|that) (image|visuel|video)",
        ],
    },
    # Relevés le 26 novembre 2026 ; le reste du pilotage est dans adapters/dreamina.py.
    "dreamina": {
        "url": "https://dreamina.capcut.com/ai-tool/home?type=video",
        "signes_connexion": [
            "button:has-text('Se connecter')",
            "button:has-text('Connexion')",
            "button:has-text('Sign in')",
        ],
    },
    "grok": {
        "url": "https://grok.com/",
        "zone_saisie": [
            "textarea[aria-label*='Ask']",
            "textarea[placeholder*='Grok']",
            "textarea[placeholder*='Saisir']",
            "textarea[placeholder*='commandes slash']",
            "div[contenteditable='true']",
            "textarea",
        ],
        "bouton_envoyer": [
            "button[type='submit']",
            "button[aria-label*='Submit']",
            "button[aria-label*='Envoyer']",
        ],
        # Deux champs caches coexistent sur la page « Imagine » : celui de la barre
        # de saisie (« Joindre des fichiers ») et celui du panneau lateral
        # (« Importer une image »). Prendre le second poserait l'image de depart
        # sur le plan de travail au lieu de l'attacher au message : la scene
        # s'animerait sans sa reference, et rien ne s'en plaindrait. L'ordre du DOM
        # les separe aujourd'hui, mais rien ne le garantit : on ecarte donc le
        # panneau explicitement, et le selecteur large ne reste qu'en secours.
        "champ_fichier": [
            "input[type='file']:not(aside *)",
            "input[type='file']",
        ],
        "bouton_joindre": [
            "button[aria-label*='Attach' i]",
            "button[aria-label*='Joindre' i]",
            "button[aria-label*='Ajouter' i]",
            "button[aria-label*='Upload' i]",
            "input[type='file']",
        ],
        # Volontairement limites a la barre de saisie. Un « Options » clique au
        # hasard dans la barre laterale ouvre un menu qui coupe les clics de TOUTE
        # la page : la scene echoue alors 45 s plus tard sur une zone de saisie
        # pourtant bien presente (constate le 7 novembre 2026).
        "ouvrir_reglages": [
            "form:has(textarea) button[aria-label*='Settings']",
            "form:has(textarea) button[aria-label*='Réglages']",
            "form:has(textarea) button[aria-label*='Options']",
            "form:has(textarea) button[aria-label*='Paramètres']",
            "form:has([contenteditable='true']) button[aria-label*='Settings']",
            "form:has([contenteditable='true']) button[aria-label*='Options']",
        ],
        "reglage_duree": [
            "select[aria-label*='Duration']",
            "select[aria-label*='Durée']",
            "select[name*='duration']",
            "[data-testid='duration-select']",
        ],
        "options_duree": [
            "button:has-text('{duree}s')",
            "button:has-text('{duree} s')",
            "[role='option']:has-text('{duree}s')",
            "[role='radio']:has-text('{duree}s')",
            "label:has-text('{duree}s')",
        ],
        "reglage_format": [
            "select[aria-label*='Aspect']",
            "button:has-text('9:16')",
            "[role='option']:has-text('9:16')",
        ],
        "videos_reponse": ["video", "a[href$='.mp4']", "source[src$='.mp4']"],
        # Refus de Grok DANS SA RÉPONSE à notre message (expressions régulières,
        # sans accents ni majuscules) : limite atteinte, aucune vidéo produite.
        # Lu seulement après notre message : un vieux refus plus haut dans le
        # chat ne compte pas.
        "refus_quota": [
            r"atteint votre limite",
            r"limite (hebdomadaire|quotidienne|d.utilisation)",
            r"increase usage",
            r"(weekly|daily|usage) limit",
            r"reached your .{0,20}limit",
            r"de nouveau des credits",
            r"plus de credits?",
            r"out of credits",
            # 8 décembre 2026 : « The user is out of media generation credits.
            # Nothing was generated. » et « You've used all your credits ».
            r"out of .{0,30}credits",
            r"used (all|up) (your|the) .{0,20}credits",
            r"quota (est )?(atteint|epuise)",
            # Relevé le 19 novembre 2026 (le mariage forcé, épisode 6, scènes 1
            # et 2) : « Limite de génération vidéo atteinte pour le moment — le
            # moteur a refusé le one-shot », puis « Limite de génération vidéo
            # toujours active », « non enregistrées (quota) ». Aucun motif ne
            # les reconnaissait : 900 s d'attente pour rien, deux fois.
            r"limite de generation( video)? (atteinte|toujours active|active)",
            r"limite .{0,30}(atteinte|toujours active) .{0,60}(refuse|one-shot)",
            r"non (enregistree|generee|creee|produite)s? \(quota\)",
            r"quand le quota redevient",
        ],
        # Refus de MODÉRATION écrit par Grok dans sa réponse à notre message.
        # Relevé le 19 novembre 2026 (Secret Pets, épisode 9, scène 5) : « Blocage
        # modération — […] La génération de scène 5 (Kiki / Juan) a été refusée
        # par le filtre de contenu. » Videroo attendait 900 s une vidéo qui ne
        # pouvait pas venir. Le motif le plus parlant d'abord : c'est lui qui
        # est cité.
        "refus_moderation": [
            r"(refusee?|rejetee?|bloquee?)s? par (le |la |les )?(filtre|moderation|systeme de moderation)",
            r"filtres? de (contenu|moderation|securite)",
            r"blocage (de )?moderation",
            r"(blocked|rejected|refused|flagged) by (the )?(content|safety|moderation)",
            r"content (filter|moderation)",
            r"(was|been|got) moderated",
            r"violat\w* .{0,40}(polic|guideline)",
        ],
        # Grok travaille encore (une seconde prise peut encore arriver).
        "signes_travail": [
            "text=/Travaille depuis/i",
            "text=/Working for/i",
            "text=/Thinking for/i",
        ],
        "bouton_telecharger": [
            "button[aria-label*='Download']",
            "button[aria-label*='Télécharger']",
            "a[download]",
        ],
        "signes_connexion": [
            "a[href*='sign-in']",
            "a[href*='signin']",
            "button:has-text('Sign in with')",
            "button:has-text('Se connecter avec')",
        ],
        # « text=... » cherche une SOUS-chaine : « text=limit » trouvait
        # « Unlimited », et « text=upgrade » n'importe quel bouton d'abonnement.
        # Un compte declare epuise par erreur est mis de cote pour des jours,
        # alors qu'une detection ratee ne coute qu'un essai : on prefere donc
        # des phrases entieres, et on cite ce qu'on a vu dans le message.
        "signes_quota": [
            "text=out of credits",
            "text=run out of",
            "text=rate limit",
            "text=usage limit",
            "text=limite d'utilisation",
            "text=réessayez plus tard",
            "text=try again later",
        ],
    },
}


def _fichier_surcharge():
    return config.DOSSIER_DONNEES / "selecteurs.json"


def charger() -> dict:
    valeurs = deepcopy(DEFAUT)
    fichier = _fichier_surcharge()
    if fichier.exists():
        try:
            surcharge = json.loads(fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return valeurs
        for site, groupes in (surcharge or {}).items():
            if not isinstance(groupes, dict):
                continue
            valeurs.setdefault(site, {})
            for cle, liste in groupes.items():
                valeurs[site][cle] = liste
    return valeurs


def enregistrer_surcharge(donnees: dict) -> str:
    config.preparer_dossiers()
    fichier = _fichier_surcharge()
    fichier.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(fichier)


def modele_surcharge() -> str:
    return json.dumps(DEFAUT, ensure_ascii=False, indent=2)
