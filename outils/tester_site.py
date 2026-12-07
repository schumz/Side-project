"""Teste le site dans un vrai navigateur (Chrome sans fenêtre).

Usage, depuis n'importe quel dossier :
    python outils/tester_site.py                 lance les tests
    python outils/tester_site.py --captures DIR  enregistre aussi des captures d'écran

Prérequis : pip install playwright, et Google Chrome installé
(sinon : python -m playwright install chromium).

Vérifie : accueil, parcours d'une branche jusqu'à une fiche, liens entre fiches,
rendu de toutes les fiches et de tous les nœuds, bonnes pratiques selon le
type de fiche, mind maps, une session
d'entraînement jusqu'à la note, affichage mobile, console sans erreur.
"""

import functools
import http.server
import json
import sys
import threading
from collections import deque
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Playwright manque : pip install playwright")

DOCS = Path(__file__).resolve().parent.parent / "docs"
TREE = json.loads((DOCS / "data/tree.json").read_text(encoding="utf-8"))
MODELS = json.loads((DOCS / "data/models.json").read_text(encoding="utf-8"))
SCENARIOS = json.loads((DOCS / "data/scenarios.json").read_text(encoding="utf-8"))
BP = json.loads((DOCS / "data/bonnes_pratiques.json").read_text(encoding="utf-8"))
ATTENTE = 450  # ms : la transition entre deux écrans dure 230 ms

echecs, console = [], []


def verif(cond, msg):
    print(("  ok    " if cond else "  ÉCHEC ") + msg)
    if not cond:
        echecs.append(msg)


class Silencieux(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def chemin_vers(fiche):
    """Options à cliquer depuis root pour atteindre un résultat qui propose la fiche."""
    file, vus = deque([("root", [])]), set()
    while file:
        nid, chemin = file.popleft()
        if nid in vus:
            continue
        vus.add(nid)
        n = TREE[nid]
        if n["type"] == "r" and fiche in n["candidates"]:
            return chemin
        for i, o in enumerate(n.get("options", [])):
            file.append((o["next"], chemin + [i]))
    raise ValueError(f"fiche {fiche} introuvable dans l'arbre")


def ouvrir_fiche(page, fiche):
    page.goto(page.url.split("#")[0])
    page.wait_for_selector(".landing .chip")
    page.click("[data-action=start]")
    page.wait_for_timeout(ATTENTE)
    for i in chemin_vers(fiche):
        page.click(f".card[data-i='{i}']")
        page.wait_for_timeout(ATTENTE)
    page.click(f".mcard[data-m='{fiche}']")
    page.wait_for_timeout(ATTENTE)


def sections(page):
    titres = page.eval_on_selector_all(".sec>.st", "els=>els.map(e=>e.lastChild.textContent.trim())")
    nums = page.eval_on_selector_all(".sec>.st .num", "els=>els.map(e=>e.textContent)")
    return titres, nums


def tester_fiche(page, fiche):
    m = MODELS[fiche]
    titres, nums = sections(page)
    verif(page.inner_text(".dhero h2") == m["name"], f"[{fiche}] la fiche s'ouvre")
    verif(nums == [str(i) for i in range(1, len(nums) + 1)], f"[{fiche}] sections numérotées de 1 à {len(nums)}")
    attendus = {
        "Pourquoi pas les autres ?": bool(m.get("pourquoi_pas")),
        "Réglages clés": bool(m.get("reglages")),
        "Situations liées": any(s["answer"] == fiche or fiche in s["accept"] for s in SCENARIOS),
        "Exemple réel (Kaggle)": bool(m.get("kaggle")),
    }
    for bloc, present in attendus.items():
        verif((bloc in [t.replace("\xa0", " ") for t in titres]) == present,
              f"[{fiche}] bloc « {bloc} » {'présent' if present else 'absent'}")


def main():
    captures = Path(sys.argv[sys.argv.index("--captures") + 1]) if "--captures" in sys.argv else None
    if captures:
        captures.mkdir(parents=True, exist_ok=True)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Silencieux, directory=str(DOCS)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"

    with sync_playwright() as p:
        try:
            nav = p.chromium.launch(channel="chrome")
        except Exception:
            nav = p.chromium.launch()
        page = nav.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: console.append(f"erreur JS : {e}"))
        page.goto(url)
        page.wait_for_selector(".landing .chip")

        print("Accueil")
        verif(len(page.query_selector_all(".chip")) == len(TREE["root"]["options"]), "une puce par branche")

        print("Rendu de toutes les fiches et de tous les nœuds")
        ko = page.evaluate("""() => {
            const ko = [];
            for (const id of Object.keys(MODELS)) { try { detailTrail = [id]; detailScreen(id); } catch (e) { ko.push(id + " : " + e.message); } }
            for (const id of Object.keys(TREE)) { try { renderNode(id); } catch (e) { ko.push(id + " : " + e.message); } }
            return ko; }""")
        verif(not ko, f"{len(MODELS)} fiches et {len(TREE)} nœuds rendus sans erreur {ko[:3] if ko else ''}")

        print("Bonnes pratiques selon le type de fiche")
        par_type = {None: ("Bonnes pratiques de préparation", "ml"), "test": ("Bonnes pratiques statistiques", "stats"),
                    "methode": ("Bonnes pratiques statistiques", "stats"), "llm": ("Bonnes pratiques avec un LLM", "llm")}
        for kind, (titre, groupe) in par_type.items():
            fiche = next((k for k, m in MODELS.items() if m.get("kind") == kind), None)
            if fiche is None:
                continue
            rendu = page.evaluate("""id => { const d = document.createElement("div");
                detailTrail = [id]; d.innerHTML = detailScreen(id);
                return { titres: [...d.querySelectorAll(".sec>.st")].map(e => e.lastChild.textContent.trim()),
                         groupes: d.querySelectorAll("details.bp").length }; }""", fiche)
            verif(any(t.startswith(titre) for t in rendu["titres"]) and rendu["groupes"] == len(BP[groupe]),
                  f"[{fiche}] « {titre} » ({len(BP[groupe])} groupes)")

        print("Parcours d'une branche jusqu'à une fiche, puis liens entre fiches")
        enrichies = [k for k, m in MODELS.items() if m.get("pourquoi_pas")]
        depart = enrichies[0] if enrichies else next(iter(MODELS))
        ouvrir_fiche(page, depart)
        tester_fiche(page, depart)
        if captures:
            page.screenshot(path=str(captures / f"fiche_{depart}.png"), full_page=True)
        if enrichies:
            alt = MODELS[depart]["pourquoi_pas"][0]["alt"]
            page.click(f".altname[data-m='{alt}']")
            page.wait_for_timeout(ATTENTE)
            tester_fiche(page, alt)
            verif(MODELS[depart]["name"] in page.inner_text("[data-action=dback]"), "le bouton Retour annonce la fiche d'avant")
            page.click("[data-action=dback]")
            page.wait_for_timeout(ATTENTE)
            verif(page.inner_text(".dhero h2") == MODELS[depart]["name"], "Retour ramène à la fiche d'avant")
            page.click("[data-action=dback]")
            page.wait_for_timeout(ATTENTE)
            verif(page.query_selector(f".mcard[data-m='{depart}']") is not None, "puis aux candidats")

        print("Mind maps")
        page.click("[data-action=home]")
        page.wait_for_timeout(ATTENTE)
        for i in range(len(TREE["root"]["options"])):
            page.click(f".chip[data-i='{i}']")
            page.wait_for_selector("#overlay:not([hidden]) .mind")
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
        verif(page.is_hidden("#overlay"), f"les {len(TREE['root']['options'])} mind maps s'ouvrent et se ferment")

        print("Entraînement : 3 situations jusqu'à la note")
        page.click("[data-action=practice]")
        page.wait_for_timeout(ATTENTE)
        page.fill("#nInput", "3")
        page.click("[data-action=practiceGo]")
        page.wait_for_timeout(ATTENTE)
        for k in range(3):
            page.click(".sug >> nth=0")
            page.click("#ansBtn")
            page.wait_for_timeout(ATTENTE)
            verif(page.query_selector(".verdict") is not None, f"situation {k + 1} : verdict affiché")
            page.click("[data-action=toSteps]")
            page.wait_for_timeout(ATTENTE)
            page.click("[data-action=stepsValidate]")
            page.wait_for_timeout(ATTENTE)
            page.click("[data-action=nextSc]")
            page.wait_for_timeout(ATTENTE)
        note = page.query_selector(".notebig")
        verif(note is not None, f"note finale affichée ({note.inner_text().replace(chr(10), '') if note else '?'})")

        print("Mobile")
        mobile = nav.new_page(viewport={"width": 390, "height": 844})
        mobile.on("pageerror", lambda e: console.append(f"erreur JS (mobile) : {e}"))
        mobile.goto(url)
        ouvrir_fiche(mobile, depart)
        largeur = mobile.evaluate("document.documentElement.scrollWidth")
        verif(largeur <= 390, f"pas de défilement horizontal (largeur {largeur} px)")
        if captures:
            mobile.screenshot(path=str(captures / f"fiche_{depart}_mobile.png"), full_page=True)
        nav.close()
    srv.shutdown()

    erreurs = [c for c in console if "fonts.g" not in c]  # les polices Google peuvent échouer hors ligne
    print("Console")
    verif(not erreurs, "aucune erreur" if not erreurs else "erreurs : " + " | ".join(erreurs[:5]))
    print(f"\n{'✓ Tout passe.' if not echecs else f'✗ {len(echecs)} échec(s).'}")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
