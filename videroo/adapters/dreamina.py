"""Dreamina (CapCut) — vidéos Seedance 2.0, en illimité seulement.

Relevé sur dreamina.capcut.com le 26 novembre 2026 (Chrome « yacine ») :

* onglet « Vidéo IA » ; modèle « Dreamina Seedance 2.0 » (ou « Dreamina
  Seedance 2.0 rapide ») ; mode « Références de tout type » ;
* format et résolution dans un même bouton (« 9:16 · 720P ») : SEULE la
  résolution 720P porte la mention « En illimité » ; 1080P et 4K coûtent ;
* durée libre de 4 à 15 s (curseur + champ numérique) ;
* interrupteur « En illimité » (.lv-switch, coché = lv-switch-checked) et coût
  affiché à côté : « 0 » suivi du prix barré quand la génération est gratuite ;
* les références se déposent sur la zone « Référence » ; on les cite dans le
  prompt par « @ » + leur nom de fichier (sans extension) ;
* prompt limité à 4 000 caractères (« Impossible d'utiliser une invite
  contenant plus de 4000 caractères » : bouton d'envoi grisé) ;
* une confirmation d'usage peut s'afficher au premier envoi (acceptée par
  Yacine le 26 novembre 2026) ;
* le résultat est une carte « video-record » dont le texte commence par le
  prompt, donc par la mention de l'image de départ : « scene-07_image » désigne
  à coup sûr la vidéo de la scène 7.

Relevé le 27 novembre 2026 : en illimité, Dreamina ne calcule qu'UNE génération
à la fois. Un envoi pendant qu'une autre attend sa file est refusé (« Tu peux
lancer jusqu'à 1 génération à la fois avec les générations illimitées ») : sa
carte apparaît, mais rien n'est calculé. L'application attend donc que la place
se libère avant d'envoyer, et lit ce refus sur la carte s'il survient quand même.

Règles de Yacine : uniquement Seedance 2.0 (ou 2.0 rapide), case « En illimité »
cochée et coût nul, sinon RIEN ne part.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .. import reglages
from . import base, navigateur

URL_VIDEO = "https://dreamina.capcut.com/ai-tool/home?type=video"
LIMITE_PROMPT = 4000
MODELES = {"normal": "Dreamina Seedance 2.0", "rapide": "Dreamina Seedance 2.0 rapide"}

SIGNES_CONNEXION = [
    "button:has-text('Se connecter')",
    "button:has-text('Connexion')",
    "button:has-text('Sign in')",
    "button:has-text('Log in')",
]


def _norm(texte: str | None) -> str:
    """Texte comparable : NFC, espaces insécables et invisibles ramenés à un espace.

    Le 27 novembre 2026, « lu « Vidéo IA » » était jugé différent de « Vidéo IA ».
    """
    import unicodedata

    t = unicodedata.normalize("NFC", texte or "").replace("\u200b", "").replace("\ufeff", "")
    return " ".join(t.split())


def legende(noms: list[str]) -> str:
    """Le rôle de chaque référence citée, dans l'ordre des mentions."""
    visages = ", ".join(n.split("_", 1)[-1].upper() for n in noms[1:])
    texte = "Dans l’ordre : image de départ exacte (premier photogramme du clip)"
    return texte + (f", puis visages : {visages}." if visages else ".")


def prompt_complet(noms: list[str], prompt: str) -> str:
    return f"{legende(noms)}\n{prompt}"


def longueur_envoyee(noms: list[str], prompt: str) -> int:
    """Ce que Dreamina compte : les mentions (leur nom) plus le texte."""
    return sum(len(n) + 1 for n in noms) + len(prompt_complet(noms, prompt))


_JS_ETAT = r"""() => {
  const vis = e => e && e.offsetParent !== null;
  const zone = [...document.querySelectorAll('.tiptap.ProseMirror')].find(vis);
  const sw = [...document.querySelectorAll('[role=switch][aria-label="En illimité"]')].find(vis)
      || [...document.querySelectorAll('.lv-switch')].find(vis);
  const envoi = [...document.querySelectorAll('button[class*=submit-button], button[aria-label="Générer"]')]
      .filter(vis).pop();
  // Le coût affiché à côté de l'envoi : « 0 » puis le prix barré (original-credits).
  // Le bandeau du haut dit aussi « En illimité 1.6K » : ce n'est pas un coût.
  const prix = [...document.querySelectorAll('[class*=credit-price-display]')].find(vis);
  let cout = null;
  if (prix) {
    const copie = prix.cloneNode(true);
    copie.querySelectorAll('[class*=original-credits]').forEach(e => e.remove());
    const m = (copie.textContent || '').match(/\d+/);
    cout = m ? m[0] : null;
  }
  return {
    prompt: zone ? zone.innerText : null,
    illimite: !!(sw && (sw.classList.contains('lv-switch-checked') || sw.getAttribute('aria-checked') === 'true')),
    envoi_actif: !!(envoi && !envoi.disabled),
    cout,
  };
}"""

_JS_COMPOSITEUR = r"""(quoi) => {
  const vis = e => e && e.offsetParent !== null;
  const zone = [...document.querySelectorAll('.tiptap.ProseMirror')].find(vis);
  if (!zone) return quoi === 'etat' ? {vide: false, references: -1} : false;
  let boite = zone;
  while (boite && !boite.querySelector('[class*=reference-upload]')) boite = boite.parentElement;
  boite = boite || zone.parentElement;
  const refs = [...boite.querySelectorAll('[class*=reference-item]')].filter(r => r.querySelector('img, video'));
  const vide = !!zone.querySelector('[data-document-placeholder]') || !(zone.textContent || '').trim();
  if (quoi === 'vide') return vide;
  if (quoi === 'etat') return {vide, references: refs.length};
  // retirer : le bouton de suppression de CHAQUE référence du compositeur
  let n = 0;
  for (const r of refs) {
    const b = [...r.querySelectorAll('*')].find(x => /supprimer|remove|delete/i.test(
        (x.getAttribute('aria-label') || '') + ' ' + (x.children.length ? '' : x.textContent || '')));
    if (b) { b.click(); n++; }
  }
  return n;
}"""

# Les cartes s'empilent de la plus ancienne (en haut) à la plus récente (en bas) :
# c'est la DERNIÈRE carte au nom de la scène qui dit où en est le dernier envoi.
_JS_VIDEO_DE = r"""(nom) => {
  const cartes = [...document.querySelectorAll('[class*=video-record-]')]
      .filter(c => (c.innerText || '').trim().startsWith(nom));
  if (!cartes.length) return {trouve: false};
  const c = cartes[cartes.length - 1];
  const v = c.querySelector('video');
  const pct = (c.innerText.match(/(\d{1,3})%/) || [])[1];
  const echec = /échec|echoué|failed|non conforme|violation|réessaie/i.test(c.innerText);
  // Refus d'un envoi pendant qu'une autre génération illimitée occupe la place.
  const une_a_la_fois = /génération[s]? à la fois|generations? at a time/i.test(c.innerText);
  // Ce que Dreamina dit de l'attente, tel qu'il l'écrit sur la carte.
  const en_file = /En attente dans la file|file d.attente risque/i.test(c.innerText);
  const forte_demande = /Forte demande/i.test(c.innerText);
  return {trouve: true, cartes: cartes.length, src: v ? (v.currentSrc || v.src || '') : '',
          pct: pct ? Number(pct) : null, echec, une_a_la_fois, en_file, forte_demande,
          texte: c.innerText.slice(0, 300)};
}"""

#: Les cartes encore en calcul : file d'attente, bouton d'annulation ou animation
#  d'attente. (Pas de « NN % » lu dans le texte : un prompt peut en contenir.)
_JS_EN_COURS = r"""() => {
  // Les cartes entières seulement (le sélecteur attrape aussi leurs sous-blocs).
  const cartes = [...document.querySelectorAll('[class*=video-record-]')]
      .filter(c => !c.parentElement || !c.parentElement.closest('[class*=video-record-]'));
  return cartes.filter(c => {
    const t = c.innerText || '';
    const v = c.querySelector('video');
    const src = v ? (v.currentSrc || v.src || '') : '';
    return /file d.attente|Annuler la génération|Génération en cours/i.test(t)
        || /capcutstatic\.com|record-load/.test(src);
  }).map(c => ((c.innerText || '').trim().split(/\s+/)[0] || '?').slice(0, 40));
}"""


def retirer_filigrane(chemin: Path, lignes_pour_1280: int, nouveau: bool = False) -> str:
    """Rogne le haut de la vidéo pour ôter le badge « AI » de Dreamina, en gardant le 9:16.

    Mesuré le 27 novembre 2026 sur une vidéo 720×1280 : badge sur les lignes 13 à
    41, coin haut gauche. On retire `lignes_pour_1280` lignes en haut (au prorata
    de la hauteur réelle) et la même proportion de largeur, moitié de chaque côté.
    L'original est gardé dans scenes/originaux/. Rend un compte rendu lisible.

    `nouveau` : `chemin` vient d'être téléchargé. C'est LUI l'original à garder ;
    celui d'une génération précédente est mis de côté sous un nom daté. Sans
    cela, une vidéo régénérée était « rognée » à partir de l'ancien original :
    on retrouvait l'ancienne vidéo à la place de la nouvelle.
    """
    import shutil
    import subprocess

    from .. import media

    if lignes_pour_1280 <= 0:
        return "aucun rognage demandé"
    infos = media.analyser_media(chemin)
    if not infos.lisible or not infos.hauteur:
        return "vidéo illisible : non rognée"
    f = lignes_pour_1280 / 1280
    h = int(infos.hauteur * (1 - f)) // 2 * 2
    w = int(infos.largeur * (1 - f)) // 2 * 2
    x = (infos.largeur - w) // 2
    y = infos.hauteur - h
    originaux = chemin.parent / "originaux"
    originaux.mkdir(exist_ok=True)
    original = originaux / chemin.name
    if nouveau and original.exists():
        original.replace(original.with_name(
            f"{original.stem}_remplace_{time.strftime('%Y%m%d-%H%M%S')}{original.suffix}"))
    if not original.exists():
        shutil.copy2(chemin, original)
    # Un titre qui touche le haut (plan 1 : « LE POTE DE MON FRÈRE » dès la ligne
    # 39) serait coupé : on floute alors le seul rectangle du badge.
    texte_en_haut = _texte_pres_du_bord(original, infos.largeur, infos.hauteur, y)
    if texte_en_haut:
        k = infos.hauteur / 1280
        filtre = (f"delogo=x={int(8 * k)}:y={int(10 * k)}:w={int(52 * k)}:"
                  f"h={int(36 * k)}")
        compte = "badge « AI » flouté sur place (un texte touche le haut : rogner l'aurait coupé)"
    else:
        filtre = f"crop={w}:{h}:{x}:{y}"
        compte = (f"badge « AI » retiré : {y} lignes en haut, {infos.largeur - w} px de large "
                  f"({w}×{h})")
    tmp = chemin.with_name(chemin.stem + "_rognage.mp4")
    sortie = subprocess.run(
        [media.chemin_outil("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
         "-i", str(original), "-vf", filtre,
         "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p",
         "-c:a", "copy", "-movflags", "+faststart", str(tmp)],
        capture_output=True, text=True, timeout=600,
    )
    if sortie.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        return f"rognage impossible ({(sortie.stderr or '').strip()[:120]}) : vidéo gardée telle quelle"
    tmp.replace(chemin)
    return f"{compte}, original dans originaux/"


#: Un titre, sur une ligne de pixels, alterne clair et sombre à chaque jambage :
#  « LE POTE DE MON FRÈRE » en fait 36. Un mur clair, une baie vitrée ou un ciel
#  en font moins de 10 (scène 6 du 27/11/2026 : 6, et pourtant 900 pixels clairs).
ALTERNANCES_D_UN_TEXTE = 16


def _alternances(ligne: bytes) -> int:
    """Passages clair ↔ sombre le long d'une ligne (seuils 200 / 150, sans rebond)."""
    etat = None
    n = 0
    for v in ligne:
        nouveau = True if v > 200 else False if v < 150 else etat
        if etat is not None and nouveau != etat:
            n += 1
        etat = nouveau
    return n


def _texte_pres_du_bord(chemin: Path, largeur: int, hauteur: int, coupe: int) -> bool:
    """Du texte clair dans la bande que le rognage enlèverait, hors du coin du badge ?

    Compter les pixels clairs ne suffit pas : le 27 novembre 2026, le fond
    lumineux de la scène 6 a été pris pour un titre, et la vidéo est sortie en
    720×1280 (badge flouté) au milieu de clips en 694×1236 (rognés).
    """
    import subprocess

    from .. import media

    for instant in (0.2, 1.0, 2.0):
        brut = subprocess.run(
            [media.chemin_outil("ffmpeg"), "-v", "error", "-ss", str(instant), "-i", str(chemin),
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            capture_output=True, timeout=60,
        ).stdout
        if len(brut) < largeur * hauteur:
            continue
        x0, x1 = int(largeur * 0.12), int(largeur * 0.88)
        if any(
            _alternances(brut[ligne * largeur + x0: ligne * largeur + x1])
            >= ALTERNANCES_D_UN_TEXTE
            for ligne in range(max(0, coupe - 12), coupe)
        ):
            return True
    return False


class AdaptateurDreamina(base.Adaptateur):
    nom = "dreamina-auto"
    MARQUE_ENVOI = True
    SUIT_ENVOI = True

    def generer(self, ctx: base.ContexteTache) -> base.ResultatGeneration:
        prompt = (ctx.extras.get("prompt_court") or ctx.prompt or "").strip()
        joints = [Path(c) for c in ctx.fichiers_joints]
        noms = [c.stem for c in joints]
        if not joints:
            return base.ResultatGeneration(
                base.ECHEC, "Aucune image de départ à joindre : rien n'a été envoyé.")
        manquants = [str(c) for c in joints if not c.exists()]
        if manquants:
            return base.ResultatGeneration(
                base.ECHEC, f"Fichiers absents : {manquants}. Rien n'a été envoyé.")
        if longueur_envoyee(noms, prompt) > LIMITE_PROMPT:
            return base.ResultatGeneration(
                base.ECHEC,
                f"Prompt de {longueur_envoyee(noms, prompt)} caractères : Dreamina en accepte "
                f"{LIMITE_PROMPT} au plus. Rien n'a été envoyé.",
                instruction="Raccourcis le prompt vidéo condensé de cette scène, puis clique "
                "« Réessayer ».",
            )
        try:
            page = navigateur.session().page("dreamina", ctx.url_chat or URL_VIDEO, ctx.profil)
        except Exception as exc:
            quoi, action = navigateur.raison_navigateur(exc)
            return base.ResultatGeneration(
                base.INTERVENTION, f"Navigateur dédié indisponible : {quoi}. Rien n'a été envoyé.",
                instruction=action)
        cible = ctx.url_chat or URL_VIDEO
        if ctx.url_chat and "type=video" not in cible:
            cible += "&type=video"
        # Cette scène a peut-être été préparée pendant le calcul de la précédente :
        # si la zone de saisie contient exactement ce qu'on allait y mettre, on ne
        # recharge pas la page et on ne retape rien — il reste à vérifier et envoyer.
        deja_prete = self._est_preparee(page, ctx, noms, prompt)
        if deja_prete:
            ctx.journaliser("Dreamina : scène déjà préparée pendant le calcul de la précédente "
                            "(références et prompt en place), il ne reste qu'à envoyer.")
        else:
            self._preparee = None
            # Recharger : un compositeur rechargé est vide (prompt et références
            # de l'envoi précédent ne restent pas).
            page.goto(cible, wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
        self._fermer_publicites(page)
        if navigateur.present(page, SIGNES_CONNEXION, timeout=2000):
            return base.ResultatGeneration(
                base.INTERVENTION, "Dreamina demande une connexion. Rien n'a été envoyé.",
                instruction="Connecte-toi à Dreamina dans la fenêtre de l'application, puis "
                "clique « Reprendre ».", url=page.url)

        libre, occupee = self._attendre_place_libre(page, ctx)
        if not libre:
            # Ni un échec ni une tentative ratée : la place n'était pas libre.
            # 27/11/2026 : comptées comme des échecs, ces attentes faisaient
            # sauter les scènes 7 et 8 et bloquaient la chaîne au bout de trois.
            return base.ResultatGeneration(
                base.REPORTE,
                f"Dreamina calcule encore une autre vidéo ({occupee}) : en illimité, une seule "
                "génération à la fois. Rien n'a été envoyé pour cette scène, elle garde sa "
                "place dans l'ordre.", url=page.url, rien_envoye=True)

        etapes = self._etapes(page, ctx, joints, noms, prompt, deja_prete)
        self._preparee = None  # quoi qu'il arrive ensuite, cette préparation est consommée
        for libelle, etape in etapes:
            ok, detail = etape()
            if not ok:
                return base.ResultatGeneration(
                    base.ECHEC,
                    f"Dreamina : {libelle} impossible ({detail}). Rien n'a été envoyé, aucun "
                    "crédit dépensé.", url=page.url,
                    instruction="Regarde la fenêtre Dreamina de l'application, puis clique "
                    "« Réessayer ».")
            ctx.journaliser(f"Dreamina : {libelle}" + (f" — {detail}" if detail else "") + ".")

        etat = page.evaluate(_JS_ETAT)
        if not etat.get("illimite"):
            # La case se décoche d'une session à l'autre : on la coche, puis on relit.
            try:
                page.locator("[role=switch][aria-label='En illimité']:visible").first.click(timeout=4000)
                page.wait_for_timeout(1200)
            except Exception:
                pass
            etat = page.evaluate(_JS_ETAT)
            if etat.get("illimite"):
                ctx.journaliser("Dreamina : case « En illimité » cochée par l'application.")
        if not etat.get("illimite"):
            return base.ResultatGeneration(
                base.ECHEC, "La case « En illimité » n'est pas cochée : rien n'a été envoyé "
                "(règle : jamais de crédits dépensés).", url=page.url,
                instruction="Vérifie ton abonnement illimité Dreamina, puis clique « Réessayer ».")
        cout = etat.get("cout")
        if cout != "0":
            return base.ResultatGeneration(
                base.ECHEC, f"Dreamina affiche un coût de {cout or 'inconnu'} crédit(s) : rien "
                "n'a été envoyé (règle : seulement en illimité, coût 0).", url=page.url,
                instruction="Vérifie le modèle (Seedance 2.0), la résolution (720P) et la case "
                "« En illimité », puis clique « Réessayer ».")
        if not etat.get("envoi_actif"):
            return base.ResultatGeneration(
                base.ECHEC, "Le bouton d'envoi de Dreamina est grisé : rien n'a été envoyé.",
                url=page.url, instruction="Survole le bouton d'envoi pour lire la raison, puis "
                "clique « Réessayer ».")

        deja = page.evaluate(_JS_VIDEO_DE, noms[0])
        ctx.sur_envoi()  # noté « envoyé » AVANT le clic : un arrêt ici ne renverra rien
        try:
            page.locator("button[class*=submit-button]:visible").first.click(timeout=8000)
        except Exception as exc:
            ctx.envoye = False  # le clic n'a pas eu lieu : rien n'est parti
            return base.ResultatGeneration(
                base.ECHEC, f"Clic d'envoi impossible ({navigateur.premiere_ligne(exc)}). Rien "
                "n'a été envoyé.", url=page.url, rien_envoye=True)
        self._confirmer(page)
        issue = self._issue_envoi(page, noms[0], deja.get("cartes", 0))
        if issue == "aucune_carte":
            return base.ResultatGeneration(
                base.A_VERIFIER, "Envoi cliqué, mais aucune carte de génération n'est apparue : "
                "regarde la page Dreamina avant toute relance.", url=page.url,
                instruction="Si la génération tourne, clique « Récupérer le résultat » quand "
                "elle est finie.")
        if issue == "une_a_la_fois":
            return self._refus_une_a_la_fois(ctx, page)
        ctx.envoye = True
        ctx.journaliser(
            f"Vidéo envoyée à Dreamina ({MODELES[self._variante()]}, 9:16, 720P, {ctx.duree} s, "
            "en illimité, coût 0). UNE SEULE génération demandée.")
        return self._attendre(page, ctx, noms[0])

    # --------------------------------------------------- préparer la suivante

    #: Ce qui est en place dans la zone de saisie, prêt à partir : (adresse de la
    #  page, signature de la scène). Jamais envoyé par la préparation elle-même.
    _preparee: tuple[str, str] | None = None
    #: Préparations qui ont échoué, par signature : deux essais, pas davantage.
    _preparations_ratees: dict = {}

    @staticmethod
    def _signature(ctx: base.ContexteTache, noms: list[str], prompt: str) -> str:
        import hashlib

        brut = f"{ctx.projet_id}|{ctx.cible_id}|{ctx.duree}|{'|'.join(noms)}|{prompt}"
        return hashlib.sha1(brut.encode("utf-8")).hexdigest()

    def _etapes(self, page, ctx, joints, noms, prompt, deja_prete: bool = False) -> list:
        """Les gestes à faire avant l'envoi. Les réglages sont toujours revérifiés ;
        vider, joindre et saisir sont sautés si la scène est déjà en place."""
        etapes = [
            ("onglet Vidéo IA", lambda: self._onglet_video(page)),
            ("modèle Seedance 2.0", lambda: self._modele(page)),
            ("format 9:16 en 720P", lambda: self._format(page)),
            (f"durée {ctx.duree} s", lambda: self._duree(page, ctx.duree)),
        ]
        if deja_prete:
            return etapes + [
                ("prompt préparé toujours en place", lambda: self._saisie_intacte(page, noms, prompt)),
            ]
        return etapes + [
            ("zone vidée", lambda: self._vider(page)),
            ("références jointes", lambda: self._joindre(page, joints)),
            ("prompt saisi", lambda: self._saisir(page, noms, prompt)),
        ]

    @staticmethod
    def _saisie_intacte(page, noms: list[str], prompt: str) -> tuple[bool, str]:
        """La zone de saisie contient-elle, en entier et dans l'ordre, ce qu'on y a mis ?"""
        try:
            lu = _norm(page.locator(".tiptap.ProseMirror:visible").first.inner_text(timeout=3000))
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)
        positions = [lu.find(n) for n in noms]
        if -1 in positions or positions != sorted(positions) or not lu.startswith(noms[0]):
            return False, "les mentions ne sont plus en place"
        manquantes = [l for l in prompt_complet(noms, prompt).splitlines()
                      if l.strip() and _norm(l) not in lu]
        if manquantes:
            return False, f"{len(manquantes)} ligne(s) du prompt ne sont plus dans la zone"
        references = page.evaluate(_JS_COMPOSITEUR, "etat").get("references", 0)
        return (references >= 1), (f"{len(lu)} caractères" if references >= 1
                                   else "les références ne sont plus jointes")

    def _est_preparee(self, page, ctx, noms: list[str], prompt: str) -> bool:
        if not self._preparee or self._preparee[1] != self._signature(ctx, noms, prompt):
            return False
        try:
            if self._preparee[0] != page.url:
                return False
            return self._saisie_intacte(page, noms, prompt)[0]
        except Exception:
            return False

    def preparer(self, page, ctx: base.ContexteTache) -> bool:
        """Met la PROCHAINE scène en place dans la zone de saisie, sans l'envoyer.

        27 novembre 2026 : Dreamina fait attendre chaque vidéo près d'une heure, une
        seule à la fois. Autant que la suivante parte à la seconde où la place se
        libère : réglages, références et prompt sont posés pendant l'attente. Le
        clic d'envoi, lui, n'a lieu que dans generer(), après toutes ses
        vérifications (illimité coché, coût 0). Aucun bouton d'envoi n'est touché ici.
        """
        prompt = (ctx.extras.get("prompt_court") or ctx.prompt or "").strip()
        joints = [Path(c) for c in ctx.fichiers_joints]
        noms = [c.stem for c in joints]
        signature = self._signature(ctx, noms, prompt)
        if self._preparee and self._preparee[1] == signature and self._preparee[0] == page.url:
            return True  # déjà en place
        if self._preparations_ratees.get(signature, 0) >= 2:
            return False
        if (not joints or any(not c.exists() for c in joints)
                or longueur_envoyee(noms, prompt) > LIMITE_PROMPT):
            self._preparations_ratees[signature] = 2
            return False  # generer() dira pourquoi, le moment venu
        self._preparee = None
        for libelle, etape in self._etapes(page, ctx, joints, noms, prompt):
            ok, detail = etape()
            if not ok:
                self._preparations_ratees[signature] = self._preparations_ratees.get(signature, 0) + 1
                ctx.journaliser(
                    f"Dreamina : préparation de {ctx.libelle} interrompue ({libelle} : {detail}). "
                    "Sans conséquence : elle sera préparée normalement à son tour.")
                return False
        self._preparee = (page.url, signature)
        ctx.journaliser(
            f"Dreamina : {ctx.libelle} est prête dans la zone de saisie (références et prompt "
            "en place, rien d'envoyé). Elle partira dès que la vidéo en cours sera rangée.")
        return True

    def recuperer(self, ctx: base.ContexteTache) -> base.ResultatGeneration:
        joints = [Path(c) for c in ctx.fichiers_joints]
        if not ctx.url_chat:
            return base.ResultatGeneration(
                base.A_VERIFIER, "Espace de travail Dreamina de cette histoire inconnu : rien à "
                "relire automatiquement.", introuvable=True, instruction="Télécharge la vidéo depuis Dreamina, puis "
                "clique « Importer le résultat ».")
        try:
            page = navigateur.session().page("dreamina", ctx.url_chat, ctx.profil)
            if ctx.url_chat not in page.url:
                page.goto(ctx.url_chat, wait_until="domcontentloaded")
        except Exception as exc:
            quoi, action = navigateur.raison_navigateur(exc)
            return base.ResultatGeneration(base.INTERVENTION, f"Navigateur indisponible : {quoi}.",
                                           instruction=action)
        page.wait_for_timeout(3000)
        if navigateur.present(page, SIGNES_CONNEXION, timeout=2000):
            return base.ResultatGeneration(
                base.INTERVENTION, "Dreamina demande une connexion : rien n'a été relu.",
                instruction="Connecte-toi à Dreamina dans la fenêtre de l'application.", url=page.url)
        self._fermer_publicites(page)
        return self._attendre(page, ctx, joints[0].stem if joints else "", attente=60)

    # ------------------------------------------------------------------ étapes

    @staticmethod
    def _variante() -> str:
        v = str(reglages.lire("dreamina_modele") or "normal")
        return v if v in MODELES else "normal"

    @staticmethod
    def _fermer_publicites(page) -> None:
        for _ in range(3):
            fermer = page.locator(
                ".lv-modal-close-icon:visible, [class*=close-button]:visible, "
                "[aria-label='Fermer']:visible, [aria-label='Close']:visible").first
            try:
                if fermer.count() and fermer.is_visible(timeout=800):
                    fermer.click(timeout=2000)
                    page.wait_for_timeout(500)
                    continue
            except Exception:
                pass
            break

    @staticmethod
    def _onglet_video(page) -> tuple[bool, str]:
        """Mode « Vidéo IA » du compositeur.

        Dans un espace de travail, le compositeur se rouvre en « Agent IA » : le
        mode se choisit dans le sélecteur « Crée ». Le bouton « Vidéo IA » de la
        barre latérale, lui, quitte l'espace de travail : on n'y touche pas.
        """
        try:
            mode = page.get_by_role("combobox", name="Crée").first
            if mode.count() and mode.is_visible(timeout=2000):
                if _norm(mode.inner_text(timeout=2000)) != "Vidéo IA":
                    mode.click(timeout=4000)
                    page.wait_for_timeout(500)
                    page.get_by_role("option", name="Vidéo IA", exact=True).first.click(timeout=4000)
                    page.wait_for_timeout(1200)
                lu = _norm(mode.inner_text(timeout=2000))
                return lu == "Vidéo IA", (f"lu « {lu!r} »" if lu != "Vidéo IA" else "")
            # Page d'accueil ouverte en ?type=video : l'onglet est déjà le bon.
            modele = page.get_by_role("combobox", name="Modèle").first
            return modele.is_visible(timeout=3000), "accueil"
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    @staticmethod
    def _est_le_modele(lu: str, voulu: str) -> bool:
        """« Dreamina Seedance 2.0 ✦ » est bien 2.0 ; « … 2.0 rapide » ou « … Mini » non."""
        lu = _norm(lu)
        if not lu.startswith(voulu):
            return False
        reste = lu[len(voulu):]
        autres = [m.split(voulu, 1)[1].strip() for m in MODELES.values() if m != voulu and m.startswith(voulu)]
        return not any(a and a.lower() in reste.lower() for a in autres + ["mini"])

    def _modele(self, page) -> tuple[bool, str]:
        voulu = MODELES[self._variante()]
        try:
            boite = page.get_by_role("combobox", name="Modèle").first
            if self._est_le_modele(boite.inner_text(timeout=3000), voulu):
                return True, "déjà choisi"
            boite.click(timeout=4000)
            page.wait_for_timeout(800)
            choisi = page.evaluate(
                r"""(voulu) => {
                  const norm = s => (s || '').normalize('NFC').replace(/[\u200b\ufeff]/g, '').replace(/\s+/g, ' ').trim();
                  const vis = e => e.offsetParent !== null;
                  const cands = [...document.querySelectorAll('body *')].filter(e => vis(e)
                      && !e.closest('[role=combobox]') && norm(e.innerText) === voulu
                      && ![...e.children].some(c => norm(c.innerText) === voulu));
                  const vus = [...new Set([...document.querySelectorAll('body *')].filter(e => vis(e)
                      && /Seedance/.test(e.innerText || '') && e.children.length === 0)
                      .map(e => norm(e.innerText)))].slice(0, 12);
                  if (!cands.length) return {ok: false, vus};
                  cands[cands.length - 1].click();
                  return {ok: true, vus};
                }""",
                voulu,
            )
            if not choisi.get("ok"):
                page.keyboard.press("Escape")
                lu = _norm(boite.inner_text(timeout=3000))
                return False, (f"« {voulu} » introuvable dans la liste ; champ : « {lu} » ; vus : "
                               + ", ".join(choisi.get("vus") or []))
            page.wait_for_timeout(600)
            lu = _norm(boite.inner_text(timeout=3000))
            return self._est_le_modele(lu, voulu), (f"lu « {lu!r} »" if not self._est_le_modele(lu, voulu) else "")
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    @staticmethod
    def _format(page) -> tuple[bool, str]:
        try:
            bouton = page.locator("button:visible").filter(has_text=re.compile(r"\d+:\d+")).filter(
                has_text=re.compile(r"\d+P|4K")).first
            texte = " ".join((bouton.inner_text(timeout=3000) or "").split())
            if "9:16" in texte and "720P" in texte:
                return True, "déjà réglé"
            bouton.click(timeout=4000)
            page.wait_for_timeout(500)
            page.get_by_text("9:16", exact=True).last.click(timeout=4000)
            page.get_by_text("720P", exact=True).last.click(timeout=4000)
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            texte = " ".join((bouton.inner_text(timeout=3000) or "").split())
            return ("9:16" in texte and "720P" in texte), texte
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    @staticmethod
    def _duree(page, duree: int | None) -> tuple[bool, str]:
        if not duree or not 4 <= int(duree) <= 15:
            return False, f"durée {duree} hors de 4 à 15 s"
        try:
            bouton = page.locator("button:visible").filter(has_text=re.compile(r"^\s*\d{1,2}s\s*$")).first
            if _norm(bouton.inner_text(timeout=3000)) == f"{duree}s":
                return True, "déjà réglée"
            bouton.click(timeout=4000)
            page.wait_for_timeout(500)
            champ = page.locator("input[type=number]:visible, .lv-input-number input:visible").last
            champ.fill(str(duree), timeout=4000)
            champ.press("Enter")
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            lu = _norm(bouton.inner_text(timeout=3000))
            return lu == f"{duree}s", (f"lu « {lu!r} »" if lu != f"{duree}s" else "")
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    @staticmethod
    def _vider(page) -> tuple[bool, str]:
        """Le prompt et les références de l'envoi précédent restent dans la zone.

        Tout se fait DANS le compositeur : la carte de la vidéo précédente, juste
        au-dessus, montre aussi des vignettes de références et un menu
        « Supprimer » qui effacerait une génération.
        """
        try:
            for _ in range(12):
                retirees = page.evaluate(_JS_COMPOSITEUR, "retirer")
                if not retirees:
                    break
                page.wait_for_timeout(500)
            # Juste après un envoi, Dreamina remet parfois le texte en place une
            # fraction de seconde plus tard (27/11/2026 : « prompt non vide » en
            # préparant la scène suivante) : on efface, on relit, on recommence.
            for _ in range(4):
                if page.evaluate(_JS_COMPOSITEUR, "vide"):
                    break
                zone = page.locator(".tiptap.ProseMirror:visible").first
                zone.click(timeout=4000)
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                page.wait_for_timeout(1200)
            etat = page.evaluate(_JS_COMPOSITEUR, "etat")
            if not etat.get("vide") or etat.get("references"):
                return False, (f"prompt {'vide' if etat.get('vide') else 'non vide'}, "
                               f"{etat.get('references')} référence(s) restante(s)")
            return True, ""
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    @staticmethod
    def _joindre(page, joints: list[Path]) -> tuple[bool, str]:
        """Dépose les fichiers sur la zone « Référence » du compositeur.

        Le clic sur « Référence » n'ouvre pas de sélecteur de fichiers que
        Playwright puisse saisir (27 novembre 2026). Le dépôt, lui, marche : un
        champ de fichier créé dans la page reçoit les fichiers, puis on les dépose
        sur la zone, dans l'ordre — c'est l'ordre des mentions @.
        """
        try:
            page.evaluate("""() => {
              let i = document.getElementById('videroo-ref');
              if (!i) { i = document.createElement('input'); i.type = 'file'; i.multiple = true;
                        i.id = 'videroo-ref'; i.style.cssText = 'position:fixed;left:-9999px';
                        document.body.appendChild(i); }
            }""")
            page.set_input_files("#videroo-ref", [str(c) for c in joints])
            depose = page.evaluate("""() => {
              const vis = e => e && e.offsetParent !== null;
              const zone = [...document.querySelectorAll('.tiptap.ProseMirror')].find(vis);
              let boite = zone;
              while (boite && !boite.querySelector('[class*=reference-upload]')) boite = boite.parentElement;
              const cible = boite && boite.querySelector('[class*=reference-upload]');
              if (!cible) return 0;
              const dt = new DataTransfer();
              for (const f of document.getElementById('videroo-ref').files) dt.items.add(f);
              for (const t of ['dragenter', 'dragover', 'drop'])
                cible.dispatchEvent(new DragEvent(t, {dataTransfer: dt, bubbles: true, cancelable: true}));
              return dt.files.length;
            }""")
            if depose != len(joints):
                return False, f"{depose} fichier(s) déposé(s) sur {len(joints)}"
            # Les vignettes s'empilent : le DOM n'en montre que deux ou trois. Le
            # vrai contrôle se fait aux mentions @ : chaque nom doit y figurer.
            for _ in range(30):
                page.wait_for_timeout(1000)
                if page.evaluate(_JS_COMPOSITEUR, "etat").get("references", 0) >= 1:
                    page.wait_for_timeout(3000)
                    return True, ", ".join(c.name for c in joints)
            return False, f"aucune référence visible après 30 s ({len(joints)} déposées)"
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    #: Sens constaté la dernière fois : True si Dreamina place chaque nouvelle
    #  mention AVANT les précédentes (il faut alors les taper à l'envers). Les deux
    #  sens ont été vus (27 puis 28/11/2026) : on ne le suppose jamais, on le relit.
    _mentions_a_l_envers: bool = True

    @staticmethod
    def _ordre_lu(lu: str, noms: list[str]) -> list[str] | None:
        """Les mentions dans l'ordre où la zone les montre ; None s'il en manque."""
        positions = {n: lu.find(n) for n in noms}
        if -1 in positions.values():
            return None
        return sorted(noms, key=lambda n: positions[n])

    @classmethod
    def _poser_mentions(cls, page, zone, noms: list[str], a_l_envers: bool) -> str:
        for nom in (reversed(noms) if a_l_envers else noms):
            # Le curseur est remis au même endroit avant chaque mention : sans cela
            # il reste tantôt devant, tantôt derrière la mention qu'on vient de
            # poser (page d'accueil du 28/11/2026), et l'ordre dépend de la page.
            page.keyboard.press("Control+Home" if a_l_envers else "Control+End")
            page.keyboard.type("@")
            page.wait_for_timeout(800)
            page.get_by_text(nom, exact=True).last.click(timeout=4000)
            page.wait_for_timeout(600)
        return zone.inner_text(timeout=3000) or ""

    @classmethod
    def _saisir(cls, page, noms: list[str], prompt: str) -> tuple[bool, str]:
        try:
            zone = page.locator(".tiptap.ProseMirror:visible").first
            zone.click(timeout=4000)
            # Selon les jours, Dreamina place chaque nouvelle mention avant ou après
            # les précédentes. On tape dans le sens constaté la dernière fois, on
            # relit, et si l'ordre lu est l'inverse exact on efface le TEXTE (les
            # fichiers joints restent) pour retaper dans l'autre sens. Un seul
            # nouvel essai ; le contrôle final refuse tout ordre qui n'est pas le bon.
            a_l_envers = cls._mentions_a_l_envers
            lu = cls._poser_mentions(page, zone, noms, a_l_envers)
            if len(noms) > 1 and cls._ordre_lu(lu, noms) == list(reversed(noms)):
                # Une seule frappe ne suffit pas toujours (28/11/2026 : texte
                # sélectionné mais resté en place) : on efface, on relit, on recommence.
                for touche in ("Delete", "Backspace", "Delete", "Backspace"):
                    zone.click(timeout=4000)
                    page.keyboard.press("Control+A")
                    page.keyboard.press(touche)
                    page.wait_for_timeout(1200)
                    if page.evaluate(_JS_COMPOSITEUR, "vide"):
                        break
                etat = page.evaluate(_JS_COMPOSITEUR, "etat")
                if not etat.get("vide") or etat.get("references", 0) < 1:
                    return False, ("mentions posées à l'envers, et la zone ne se laisse pas "
                                   f"corriger (texte {'effacé' if etat.get('vide') else 'resté'}, "
                                   f"{etat.get('references')} référence(s) jointe(s))")
                a_l_envers = not a_l_envers
                lu = cls._poser_mentions(page, zone, noms, a_l_envers)
            if cls._ordre_lu(lu, noms) == noms:
                cls._mentions_a_l_envers = a_l_envers
            page.keyboard.press("Control+End")
            page.keyboard.insert_text("\n" + prompt_complet(noms, prompt))
            page.wait_for_timeout(800)
            lu = zone.inner_text(timeout=3000) or ""
            derniere = [l for l in prompt.splitlines() if l.strip()][-1].strip()[-60:]
            positions = [lu.find(n) for n in noms]
            if (-1 in positions or positions != sorted(positions) or not lu.startswith(noms[0])
                    or derniere not in lu):
                return False, ("mentions ou texte incomplets ; positions "
                               f"{dict(zip(noms, positions))} ; début lu « {_norm(lu[:140])} » ; "
                               f"fin lue « {_norm(lu[-80:])} »")
            return True, f"{len(lu)} caractères"
        except Exception as exc:
            return False, navigateur.premiere_ligne(exc)

    @staticmethod
    def _confirmer(page) -> None:
        """Confirmation d'usage du premier envoi, acceptée par Yacine le 26/11/2026."""
        try:
            bouton = page.get_by_role("button", name="Accepter").first
            if bouton.is_visible(timeout=3000):
                bouton.click(timeout=3000)
        except Exception:
            pass

    #: Dernière phase écrite au journal pour chaque tâche.
    _phases_dites: dict = {}

    #: Durée maximale passée à suivre un calcul en cours pendant une relecture.
    SUIVI_CALCUL_MAX = 1500

    #: Pause entre deux regards sur une place illimitée occupée.
    PAUSE_PLACE = 15

    def _attendre_place_libre(self, page, ctx) -> tuple[bool, str]:
        """N'envoie rien tant qu'une autre génération occupe la place illimitée.

        Rend (libre, cartes encore en calcul). Attend au plus « delai_video » ;
        un arrêt demandé interrompt l'attente sans rien envoyer.
        """
        fin = time.time() + max(60, reglages.lire_int("delai_video"))
        annonce = False
        while True:
            occupees = page.evaluate(_JS_EN_COURS) or []
            if not occupees:
                if annonce:
                    ctx.journaliser("Dreamina : la place illimitée est libre, envoi de cette scène.")
                return True, ""
            noms = ", ".join(occupees)
            if not annonce:
                ctx.journaliser(
                    f"Dreamina calcule encore {noms} : en illimité, une seule génération à la "
                    "fois. Attente avant d'envoyer cette scène (rien n'est envoyé).")
                annonce = True
            if navigateur.ARRET.is_set() or time.time() >= fin:
                return False, noms
            page.wait_for_timeout(self.PAUSE_PLACE * 1000)

    @staticmethod
    def _issue_envoi(page, nom: str, cartes_avant: int, delai: float = 30) -> str:
        """Ce que l'envoi a produit : « lancee », « une_a_la_fois » ou « aucune_carte ».

        Une NOUVELLE carte au nom de la scène doit apparaître ; elle porte, le cas
        échéant, le refus « une génération à la fois », écrit quelques secondes après.
        """
        fin = time.time() + delai
        while time.time() < fin:
            apres = page.evaluate(_JS_VIDEO_DE, nom)
            if apres.get("trouve") and apres.get("cartes", 0) > cartes_avant:
                break
            page.wait_for_timeout(1000)
        else:
            return "aucune_carte"
        for _ in range(8):
            if apres.get("une_a_la_fois"):
                return "une_a_la_fois"
            page.wait_for_timeout(1000)
            apres = page.evaluate(_JS_VIDEO_DE, nom)
        return "une_a_la_fois" if apres.get("une_a_la_fois") else "lancee"

    @staticmethod
    def _refus_une_a_la_fois(ctx, page) -> base.ResultatGeneration:
        # Dreamina a refusé l'envoi : rien n'est calculé, rien n'est dépensé.
        # La tâche redevient « rien envoyé » : la chaîne la reprendra, et
        # l'envoi suivant attendra que la place se libère.
        ctx.envoye = False
        ctx.journaliser("Dreamina a refusé l'envoi : une seule génération illimitée à la fois. "
                        "Rien n'a été calculé pour cette scène.")
        return base.ResultatGeneration(
            base.ECHEC,
            "Dreamina a refusé l'envoi (« une génération à la fois » en illimité) : rien n'a été "
            "généré pour cette scène.", url=page.url, rien_envoye=True,
            instruction="Quand la vidéo en cours est finie, clique « Réessayer ».")

    @staticmethod
    def _phase(etat: dict) -> str:
        if etat.get("pct") is not None:
            return "calcul"
        return "file" if etat.get("en_file") else ""

    @staticmethod
    def _dire_phase(etat: dict) -> str:
        """Où en est la vidéo CHEZ Dreamina, avec ses mots."""
        if etat.get("pct") is not None:
            return f"Dreamina la calcule ({etat['pct']} %)."
        if etat.get("en_file"):
            return ("elle est dans la file d'attente de Dreamina"
                    + (" (« Forte demande » : leur file est longue en ce moment)"
                       if etat.get("forte_demande") else "")
                    + ". Le délai vient de Dreamina, pas de l'application.")
        return "Dreamina ne l'a pas encore affichée."

    def _attendre(self, page, ctx, nom: str, attente: float | None = None) -> base.ResultatGeneration:
        delai = attente if attente is not None else reglages.lire_int("delai_video")
        debut = time.time()
        fin = debut + max(60, delai)
        dernier = None
        tours = 0
        phase = ""   # ce que Dreamina dit de l'attente : « file » puis « calcul »
        etat: dict = {}
        vue = False  # une carte au nom de la scène a-t-elle été vue au moins une fois ?
        while time.time() < fin:
            if navigateur.ARRET.is_set():
                break
            etat = page.evaluate(_JS_VIDEO_DE, nom)
            vue = vue or bool(etat.get("trouve"))
            if etat.get("une_a_la_fois"):
                return self._refus_une_a_la_fois(ctx, page)
            if etat.get("echec"):
                return base.ResultatGeneration(
                    base.ECHEC, f"Dreamina signale un échec : {etat.get('texte', '')[:200]}",
                    url=page.url, refus_contenu=True)
            src = etat.get("src") or ""
            # Pendant le calcul, la carte joue une animation d'attente servie par
            # capcutstatic.com (« record-loading ») : ce n'est pas le résultat.
            attente_anim = "capcutstatic.com" in src or "record-load" in src
            if (src and not attente_anim and not src.startswith(("blob:", "data:"))
                    and etat.get("pct") is None):
                ctx.chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
                http = page.request.get(src)
                if http.ok and http.body():
                    ctx.chemin_sortie.write_bytes(http.body())
                    rognage = retirer_filigrane(
                        ctx.chemin_sortie, reglages.lire_int("dreamina_rogner_haut"),
                        nouveau=True)
                    ctx.journaliser(f"Dreamina : {rognage}.")
                    return base.ResultatGeneration(
                        base.TERMINE, "Vidéo Dreamina téléchargée depuis sa carte.",
                        chemin=str(ctx.chemin_sortie), url=page.url)
            if etat.get("pct") != dernier and etat.get("pct") is not None:
                dernier = etat.get("pct")
            # L'attente vue de l'utilisateur : dire ce que Dreamina dit, pas
            # « génération en cours » pendant une heure (27/11/2026).
            nouvelle = self._phase(etat)
            # Le pourcentage que Dreamina affiche, pour l'atelier, en temps réel.
            base.noter_avancement(ctx.tache_id, nouvelle, etat.get("pct"))
            tours += 1
            if nouvelle and tours in (4, 20):
                # La vidéo en cours est bien chez Dreamina (file ou calcul) : on
                # prépare la suivante pendant ce temps — après une vingtaine de
                # secondes (la page finit de digérer l'envoi), puis une seconde
                # fois si la première n'a pas abouti. preparer() ne refait rien
                # quand la scène est déjà en place.
                try:
                    suivante = ctx.suivante()
                    if suivante is not None:
                        self.preparer(page, suivante)
                except Exception as exc:
                    self._preparee = None
                    ctx.journaliser("Dreamina : préparation de la scène suivante impossible ("
                                    f"{navigateur.premiere_ligne(exc)}). Sans conséquence.")
            if (attente is not None and nouvelle == "calcul"
                    and fin - time.time() < 10 and time.time() < debut + self.SUIVI_CALCUL_MAX):
                # Relecture d'une vidéo que Dreamina est EN TRAIN de calculer : on
                # reste sur la page jusqu'au bout (quelques minutes) au lieu de
                # revenir dans 3 minutes — le % reste vivant, la vidéo est rangée
                # dès qu'elle sort.
                fin = time.time() + 60
            if nouvelle and nouvelle != phase:
                phase = nouvelle
                # Une ligne au journal par CHANGEMENT (file → calcul), pas par
                # relecture : sinon le journal ne contient plus que ça.
                if self._phases_dites.get(ctx.tache_id) != nouvelle:
                    self._phases_dites[ctx.tache_id] = nouvelle
                    ctx.journaliser(f"Dreamina — {nom} : {self._dire_phase(etat)}")
            page.wait_for_timeout(5000)
        if not vue and not navigateur.ARRET.is_set():
            # « Pas encore prête » serait faux : rien à ce nom n'est sur la page.
            return base.ResultatGeneration(
                base.A_VERIFIER,
                f"Aucune carte « {nom} » sur la page Dreamina de cette histoire : rien n'y "
                "tourne à ce nom. Rien n'a été relancé.", url=page.url, introuvable=True,
                instruction="Regarde la page Dreamina : si la génération n'y est pas, clique "
                "« Réessayer » ; si la vidéo y est, télécharge-la puis « Importer le résultat ».")
        ou = self._dire_phase(etat) if vue else "Vidéo Dreamina pas encore prête."
        return base.ResultatGeneration(
            base.A_VERIFIER,
            f"Vidéo Dreamina pas encore prête — {ou} Rien n'a été relancé.", url=page.url,
            instruction="Quand la carte affiche la vidéo, clique « Récupérer le résultat ».")
