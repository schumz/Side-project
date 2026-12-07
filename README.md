# La Boussole data

Trouver la bonne méthode, test statistique ou modèle, selon la situation : avec le code type, les réglages, les pièges à éviter, et des exercices sur données réelles.

- **Le site** : `https://schumz.github.io/Side-project/`
- **Contenu actuel** : 84 fiches (modèles, tests, méthodes statistiques et LLM), un arbre de décision en 11 branches, 87 situations d'entraînement avec leur code complet.

## Avancement

- [x] Boussole v1 en ligne (7 déc.)
- [x] Données en JSON et 4 corrections (8 déc.)
- [ ] Boussole v2 : 3 nouvelles branches, 17 nouvelles fiches, recherche (14 déc.)
- [ ] 5 exercices Kaggle corrigés (24 déc.)
- [ ] Agent v0 évalué sur les situations (31 déc.)

## Organisation

```
docs/            le site, publié par GitHub Pages
  index.html
  data/          models.json, tree.json, scenarios.json, bonnes_pratiques.json, step_why.json
kaggle/          un dossier par exercice : notebook + README (question, choix, pourquoi, résultat)
agent/           l'agent qui parcourt l'arbre de décision
outils/          scripts de vérification (données, site)
JOURNAL.md       une ligne par séance
```

## Lancer le site en local

Le site lit ses données dans `docs/data/`, ce qu'un navigateur refuse sur un simple double-clic. Il faut un petit serveur :

```bash
cd docs
python -m http.server
# puis ouvrir http://localhost:8000
```

## Vérifier avant de publier

```bash
python outils/valider.py        # cohérence des données (arbre, fiches, situations)
python outils/tester_site.py    # le site dans un navigateur (pip install playwright)
```
