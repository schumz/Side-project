"""Vérifie la cohérence des données de la Boussole (docs/data/*.json).

Usage, depuis n'importe quel dossier :
    python outils/valider.py            vérifie, code de sortie 1 en cas d'erreur
    python outils/valider.py --formater réécrit les JSON au format du dépôt, puis vérifie

Erreur = à corriger avant le commit. Avertissement = à regarder, ne bloque pas.
Bibliothèque standard uniquement.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "docs" / "data"
INDEX = RACINE / "docs" / "index.html"
FICHIERS = ["models", "tree", "scenarios", "bonnes_pratiques", "step_why"]

# une clé d'API écrite en dur dans un code de fiche ou de situation
CLE_EN_DUR = re.compile(r"""(api_key|token|secret)\s*=\s*["'][^"']+["']|\bsk-[A-Za-z0-9_-]{16,}""", re.I)

CHAMPS_FICHE = ["name", "fam", "prefer", "code", "steps", "watch"]
CHAMPS_FICHE_OPTION = ["kind", "pourquoi_pas", "reglages", "kaggle"]
KINDS = {"test", "methode", "llm"}
CHAMPS_SITUATION = ["cat", "color", "title", "context", "data", "answer", "accept", "why", "steps", "code"]
CTX = {"s", "m", "l", "imb"}

erreurs, avertissements = [], []


def erreur(msg):
    erreurs.append(msg)


def avert(msg):
    avertissements.append(msg)


def texte_ok(v):
    return isinstance(v, str) and v.strip() != ""


def format_depot(obj):
    """Le format du dépôt : indentation de 2, accents tels quels, saut de ligne final."""
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def charger(formater):
    donnees = {}
    for nom in FICHIERS:
        chemin = DATA / f"{nom}.json"
        try:
            brut = chemin.read_text(encoding="utf-8")
            obj = json.loads(brut)
        except FileNotFoundError:
            erreur(f"{nom}.json : fichier introuvable ({chemin})")
            continue
        except json.JSONDecodeError as e:
            erreur(f"{nom}.json : JSON invalide, ligne {e.lineno} colonne {e.colno} : {e.msg}")
            continue
        if brut != format_depot(obj):
            if formater:
                chemin.write_text(format_depot(obj), encoding="utf-8")
                print(f"  reformaté : {nom}.json")
            else:
                erreur(f"{nom}.json : format différent du dépôt (indentation 2, accents sans \\u). "
                       f"Corrigez avec : python outils/valider.py --formater")
        donnees[nom] = obj
    return donnees


def lire_short():
    """Extrait le tableau SHORT de docs/index.html."""
    try:
        html = INDEX.read_text(encoding="utf-8")
    except FileNotFoundError:
        erreur(f"index.html introuvable ({INDEX})")
        return None
    m = re.search(r"const SHORT\s*=\s*(\[.*?\]);", html, re.S)
    if not m:
        erreur("index.html : tableau « const SHORT = [...] » introuvable")
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        erreur("index.html : SHORT n'est pas une liste de chaînes entre guillemets doubles")
        return None


def verifier_arbre(tree, models):
    if "root" not in tree:
        erreur("tree.json : pas de nœud « root »")
        return set()
    for nid, n in tree.items():
        t = n.get("type")
        if t == "q":
            if not texte_ok(n.get("prompt")):
                erreur(f"tree.json [{nid}] : « prompt » manquant")
            options = n.get("options") or []
            if not options:
                erreur(f"tree.json [{nid}] : question sans options")
            for i, o in enumerate(options):
                ou = f"tree.json [{nid}] option {i} ({o.get('label', '?')})"
                if not texte_ok(o.get("label")):
                    erreur(f"{ou} : « label » manquant")
                if o.get("next") not in tree:
                    erreur(f"{ou} : « next » = {o.get('next')!r} n'existe pas dans tree.json")
                if nid == "root" and not texte_ok(o.get("color")):
                    erreur(f"{ou} : « color » obligatoire à la racine")
                ctx = (o.get("meta") or {}).get("ctx")
                if ctx is not None and ctx not in CTX:
                    erreur(f"{ou} : meta.ctx = {ctx!r}, attendu l'un de {sorted(CTX)}")
        elif t == "r":
            if not texte_ok(n.get("prompt")) or not texte_ok(n.get("intro")):
                erreur(f"tree.json [{nid}] : « prompt » ou « intro » manquant")
            cands = n.get("candidates") or []
            if not cands:
                erreur(f"tree.json [{nid}] : résultat sans candidats")
            for c in cands:
                if c not in models:
                    erreur(f"tree.json [{nid}] : candidat {c!r} absent de models.json")
            for c, k in Counter(cands).items():
                if k > 1:
                    erreur(f"tree.json [{nid}] : candidat {c!r} en double")
        else:
            erreur(f"tree.json [{nid}] : type {t!r}, attendu « q » ou « r »")

    # atteignabilité depuis root
    vus, pile = set(), ["root"]
    while pile:
        nid = pile.pop()
        if nid in vus or nid not in tree:
            continue
        vus.add(nid)
        for o in tree[nid].get("options") or []:
            pile.append(o.get("next"))
    for nid in tree:
        if nid not in vus:
            erreur(f"tree.json [{nid}] : nœud inatteignable depuis root")

    # fiches visibles dans l'arbre
    dans_arbre = {c for nid in vus if tree[nid].get("type") == "r" for c in tree[nid].get("candidates") or []}
    for mid in models:
        if mid not in dans_arbre:
            erreur(f"models.json [{mid}] : fiche absente de l'arbre (aucun nœud résultat ne la propose)")
    return vus


def verifier_fiches(models):
    connus = set(CHAMPS_FICHE) | set(CHAMPS_FICHE_OPTION)
    for mid, m in models.items():
        ou = f"models.json [{mid}]"
        for champ in CHAMPS_FICHE:
            v = m.get(champ)
            if isinstance(v, list):
                if not v or not all(texte_ok(x) for x in v):
                    erreur(f"{ou} : « {champ} » vide ou contient un élément vide")
            elif not texte_ok(v):
                erreur(f"{ou} : « {champ} » manquant ou vide")
        for champ in m:
            if champ not in connus:
                erreur(f"{ou} : champ inconnu « {champ} » (faute de frappe ?)")
        if "kind" in m and m["kind"] not in KINDS:
            erreur(f"{ou} : kind = {m['kind']!r}, attendu l'un de {sorted(KINDS)}")
        if CLE_EN_DUR.search(m.get("code", "")):
            erreur(f"{ou} : clé d'API écrite dans le code, lisez-la dans l'environnement (os.environ)")
        if "mean_squared_error(" in m.get("code", "") and "squared=False" in m.get("code", ""):
            erreur(f"{ou} : utilisez root_mean_squared_error, pas squared=False")

        if "pourquoi_pas" in m:
            pp = m["pourquoi_pas"]
            if not isinstance(pp, list) or not pp:
                erreur(f"{ou} : « pourquoi_pas » doit être une liste non vide")
            else:
                alts = []
                for i, p in enumerate(pp):
                    alt = p.get("alt") if isinstance(p, dict) else None
                    if alt not in models:
                        erreur(f"{ou} pourquoi_pas[{i}] : alt = {alt!r} absent de models.json")
                    if alt == mid:
                        erreur(f"{ou} pourquoi_pas[{i}] : une fiche ne peut pas s'écarter elle-même")
                    if not isinstance(p, dict) or not texte_ok(p.get("raison")):
                        erreur(f"{ou} pourquoi_pas[{i}] : « raison » manquante")
                    elif set(p) - {"alt", "raison"}:
                        erreur(f"{ou} pourquoi_pas[{i}] : champs attendus « alt » et « raison » seulement")
                    alts.append(alt)
                for a, k in Counter(alts).items():
                    if k > 1:
                        erreur(f"{ou} : alternative {a!r} en double dans pourquoi_pas")

        if "reglages" in m:
            rg = m["reglages"]
            if not isinstance(rg, list) or not rg:
                erreur(f"{ou} : « reglages » doit être une liste non vide")
            else:
                for i, r in enumerate(rg):
                    if not isinstance(r, dict) or not all(texte_ok(r.get(k)) for k in ("param", "depart", "effet")):
                        erreur(f"{ou} reglages[{i}] : « param », « depart » et « effet » sont obligatoires")
                    elif set(r) - {"param", "depart", "effet"}:
                        erreur(f"{ou} reglages[{i}] : champs attendus « param », « depart », « effet » seulement")

        if "kaggle" in m:
            kg = m["kaggle"]
            if not isinstance(kg, list) or not kg:
                erreur(f"{ou} : « kaggle » doit être une liste non vide")
            else:
                for i, k in enumerate(kg):
                    if not isinstance(k, dict) or not texte_ok(k.get("titre")):
                        erreur(f"{ou} kaggle[{i}] : « titre » manquant")
                    url = k.get("url") if isinstance(k, dict) else None
                    if not (isinstance(url, str) and url.startswith("https://")):
                        erreur(f"{ou} kaggle[{i}] : « url » doit commencer par https://")


def verifier_situations(scenarios, models, root_options, short):
    if not isinstance(scenarios, list):
        erreur("scenarios.json : la racine doit être une liste")
        return
    couleurs = {}
    if short is not None and len(short) == len(root_options):
        couleurs = {short[i]: o.get("color") for i, o in enumerate(root_options)}

    titres = Counter(s.get("title") for s in scenarios)
    for t, k in titres.items():
        if k > 1:
            erreur(f"scenarios.json : titre {t!r} présent {k} fois (les titres doivent être uniques)")

    for i, s in enumerate(scenarios):
        ou = f"scenarios.json [{i}] « {s.get('title', '?')} »"
        for champ in CHAMPS_SITUATION:
            if champ not in s:
                erreur(f"{ou} : champ « {champ} » manquant")
        for champ in s:
            if champ not in CHAMPS_SITUATION:
                erreur(f"{ou} : champ inconnu « {champ} »")
        for champ in ("title", "context", "why", "code"):
            if champ in s and not texte_ok(s[champ]):
                erreur(f"{ou} : « {champ} » vide")
        if s.get("answer") not in models:
            erreur(f"{ou} : answer = {s.get('answer')!r} absent de models.json")
        acc = s.get("accept")
        if not isinstance(acc, list):
            erreur(f"{ou} : « accept » doit être une liste (éventuellement vide)")
        else:
            for a in acc:
                if a not in models:
                    erreur(f"{ou} : accept contient {a!r}, absent de models.json")
            if s.get("answer") in acc:
                erreur(f"{ou} : la réponse attendue est aussi dans accept")
        steps = s.get("steps")
        if not isinstance(steps, list) or len(steps) < 2 or not all(texte_ok(x) for x in steps):
            erreur(f"{ou} : « steps » doit contenir au moins 2 étapes non vides")
        d = s.get("data") or {}
        cols, rows = d.get("cols") or [], d.get("rows") or []
        if not cols or not rows:
            erreur(f"{ou} : data.cols et data.rows sont obligatoires")
        for j, r in enumerate(rows):
            if len(r) != len(cols):
                erreur(f"{ou} : data.rows[{j}] a {len(r)} valeurs pour {len(cols)} colonnes")
        if couleurs:
            if s.get("cat") not in couleurs:
                erreur(f"{ou} : cat = {s.get('cat')!r}, attendu un libellé de SHORT")
            elif s.get("color") != couleurs[s["cat"]]:
                erreur(f"{ou} : color = {s.get('color')!r}, attendu {couleurs[s['cat']]!r} (couleur de la branche)")
        if CLE_EN_DUR.search(s.get("code", "")):
            erreur(f"{ou} : clé d'API écrite dans le code, lisez-la dans l'environnement (os.environ)")
        if "squared=False" in s.get("code", ""):
            erreur(f"{ou} : utilisez root_mean_squared_error, pas squared=False")

    attendues = {s.get("answer") for s in scenarios}
    for mid in models:
        if mid not in attendues:
            avert(f"models.json [{mid}] : aucune situation où cette fiche est la réponse attendue")


def verifier_divers(bp, step_why):
    for groupe in ("ml", "stats", "llm"):
        if groupe not in bp:
            erreur(f"bonnes_pratiques.json : groupe « {groupe} » manquant")
    for groupe, liste in bp.items():
        for i, g in enumerate(liste):
            if not texte_ok(g.get("ic")) or not texte_ok(g.get("t")) or not g.get("items"):
                erreur(f"bonnes_pratiques.json [{groupe}][{i}] : « ic », « t » et « items » sont obligatoires")
    if not isinstance(step_why, list):
        erreur("step_why.json : la racine doit être une liste de paires")
        return
    for i, p in enumerate(step_why):
        if not (isinstance(p, list) and len(p) == 2 and texte_ok(p[0]) and texte_ok(p[1])):
            erreur(f"step_why.json [{i}] : attendu [mot-clé, explication]")
    cles = Counter(p[0] for p in step_why if isinstance(p, list) and p)
    for k, n in cles.items():
        if n > 1:
            avert(f"step_why.json : mot-clé {k!r} présent {n} fois (seul le premier sert)")


def main():
    formater = "--formater" in sys.argv[1:]
    d = charger(formater)
    if len(d) < len(FICHIERS):
        return fin()
    models, tree, scenarios = d["models"], d["tree"], d["scenarios"]

    short = lire_short()
    root_options = tree.get("root", {}).get("options") or []
    if short is not None and len(short) != len(root_options):
        erreur(f"index.html : SHORT a {len(short)} libellés pour {len(root_options)} options à la racine "
               f"(ajoutez le libellé court au même index que la nouvelle branche)")

    verifier_fiches(models)
    noeuds = verifier_arbre(tree, models)
    verifier_situations(scenarios, models, root_options, short)
    verifier_divers(d["bonnes_pratiques"], d["step_why"])

    nb_tests = sum(1 for m in models.values() if m.get("kind") == "test")
    nb_pp = sum(1 for m in models.values() if "pourquoi_pas" in m)
    print(f"{len(models)} fiches (dont {nb_tests} tests, {nb_pp} avec « pourquoi pas »), "
          f"{len(noeuds)} nœuds atteignables, {len(scenarios)} situations, {len(root_options)} branches.")
    return fin()


def fin():
    for a in avertissements:
        print(f"  avertissement · {a}")
    for e in erreurs:
        print(f"  ERREUR · {e}")
    if erreurs:
        print(f"✗ {len(erreurs)} erreur(s), {len(avertissements)} avertissement(s).")
        return 1
    print(f"✓ Données valides ({len(avertissements)} avertissement(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
