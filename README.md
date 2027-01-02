# tpnote — correction assistée des TP notés Pascal

**Site (sans installation, Chrome ou Edge) : https://alexis-imbert.github.io/tp_note_correction/**
— version stable (dernière version publiée) ; préproduction (branche `main`) sous
[`/preprod/`](https://alexis-imbert.github.io/tp_note_correction/preprod/).

Deux façons de s'en servir, sur le **même dossier** (les copies contiennent des données personnelles et ne quittent jamais l'ordinateur) :

- le **site** : tout tourne dans le navigateur (Python via Pyodide, Free Pascal compilé en WebAssembly), aucun serveur ;
- la **CLI** `tpnote` (facultative) : fpc natif, interface web locale, serveur MCP pour un LLM.

Fonctions : compilation `fpc`,
tests génériques par sujet, indicateurs de qualité, notes et commentaires, interface web,
CLI et serveur MCP pour faire une passe de commentaires avec un LLM.

## Installation

```bash
git clone https://github.com/Alexis-IMBERT/tp_note_correction && cd tp_note_correction
python3 -m pip install -e '.[mcp]'      # Python ≥ 3.10 ; « mcp » seulement pour le serveur MCP
fpc -iV                                 # FreePascal doit être dans le PATH (sinon TPNOTE_FPC=/chemin/fpc)
```

Aucune autre dépendance (interface web = bibliothèque standard).

## Dossier de travail (« atelier »)

```
atelier/
  sujets/<id>/sujet.toml   tests.toml   tests.py   solutions/   ← un dossier par sujet
  depots/<sujet>/<groupe>/…                           ← copies importées (créé par tpnote)
  tpnote.db                                           ← résultats, notes, commentaires, historique
```

`--racine atelier` ou `export TPNOTE_RACINE=atelier` (défaut : dossier courant).
Le dossier `exemple/` contient un sujet de démonstration fictif, **demo** (factorielle, voyelles).

## Déroulé

```bash
export TPNOTE_RACINE=~/…/TP_notés/atelier
cp -r exemple/sujets/demo $TPNOTE_RACINE/sujets/                # ou : tpnote sujet nouveau mon-sujet
tpnote sujet verifier demo                                   # les tests doivent tous passer sur les corrigés
tpnote groupe importer demo C "~/Downloads/STPI - I1-Dépôt groupe C"   # dossier Moodle ou .zip
tpnote groupe corriger demo C                                # compile + teste (en parallèle)
tpnote web                                                        # http://127.0.0.1:8765
tpnote groupe exporter demo C -o notes_C.csv                 # CSV ; (Excel)
```

Reprendre des notes déjà saisies (ex. `notes_indicatives_groupe_C.csv`) :
`tpnote groupe importer-notes demo C notes_indicatives_groupe_C.csv`
(colonnes `nom;prenom`, `<exo>_compil_…`, `<exo>_qualite_…`, `<exo>_commentaire`, `penalite…`, `remarques`).

## Site statique (navigateur)

1. Ouvrir le site dans **Chrome ou Edge** (version 137 ou plus, sur ordinateur). Firefox et Safari ne permettent pas
   à une page de modifier un dossier de l'ordinateur : le site le détecte et l'indique.
2. « Ouvrir un dossier… » :
   - **un dépôt Moodle** (un sous-dossier « Prénom NOM_1234567_assignsubmission_file » par étudiant), même sans sujet
     ni tests : le site propose un sujet minimal (titre, nombre d'exercices, mots-clés facultatifs), demande un
     **dossier de travail** séparé, y importe les copies et les compile toutes. Rien n'est écrit dans le dépôt ;
   - **un atelier** (le dossier de la CLI : `sujets/`, `depots/`, `tpnote.db`) ;
   - **un dossier vide** pour commencer un atelier (le site propose le sujet de démonstration).

   Sans tests, chaque fichier est rattaché à un exercice par son nom (« exo1 », « ex2 », « Exercice 1 »…), sinon par un
   mot-clé de son code, sinon par élimination ; les `.o` et exécutables sont ignorés. Des tests s'ajoutent ensuite
   au fil de la correction (voir « Ajuster les tests pendant la correction »).
   **Plusieurs groupes** : pour un autre dépôt du même TP (autre groupe), ouvrez ce dépôt et choisissez le même dossier
   de travail, ou utilisez « + Ajouter un groupe ». Le site propose d'ajouter le dépôt au sujet existant et de nommer
   à ce moment-là le nouveau groupe et ceux déjà importés (renommage : notes et commentaires suivent, le dossier
   `depots/<sujet>/<groupe>/` est renommé). Un nom déjà pris est refusé, sauf « mettre à jour ce groupe ».
   Les groupes d'un sujet partagent ses exercices et ses tests.
3. Les dossiers ouverts sont retenus (IndexedDB du navigateur) : « Récents » les rouvre en un clic
   (le navigateur redemande l'autorisation d'accès).

Même interface et mêmes fonctions que `tpnote web` : import d'un dépôt Moodle (dossier ou .zip), compilation et
tests, notes, commentaires, export CSV, création et vérification de sujets. La première ouverture télécharge
Python et Free Pascal (~25 Mo, gardés en cache).

**Compilateur** : Free Pascal 3.3.1 compilé en WebAssembly (cible `wasm32-wasip1`). Mêmes messages que fpc, mais
cible 32 bits : voir [les différences avec fpc natif](site/differences.html) (page « Différences compilateur » du site).
Un sujet qui lit ou écrit des fichiers doit être corrigé avec la CLI.

**Site et CLI sur le même dossier** : les deux lisent et écrivent `tpnote.db` (SQLite, journal classique) et les
fichiers de l'atelier. Le site surveille le dossier (toutes les 4 s et avant chaque action) et recharge ce que
la CLI a modifié ; la CLI relit la base à chaque commande. Éviter d'écrire des deux côtés dans la même seconde :
la dernière écriture du fichier l'emporte.

## Interface web locale (`tpnote web`)

- Tableau du groupe : par exercice, compile / ne compile pas, tests réussis, compilation + qualité,
  commentaire, auteur (badge **LLM** = proposition non validée), pénalité, note, remarques automatiques
  (nom de fichier non conforme, plusieurs fichiers, exercice absent, variantes acceptées).
- Filtres : à évaluer, à valider, ne compile pas ; recherche ; statistiques (moyenne, médiane, σ).
- Détail d'une copie : saisie compilation (automatique ou partielle) / qualité / commentaire,
  « Enregistrer et valider » (Ctrl+Entrée), tests OK/KO avec la sortie, journal fpc, source coloré
  (lignes mal indentées surlignées), grille qualité. Onglet Étudiant : pénalité (bouton retard), remarques.
- `j` / `k` : étudiant suivant / précédent. Boutons : importer un groupe, recompiler, exporter, sujets (créer, vérifier).

Note d'un exercice = compilation + qualité. Compilation automatique = barème si le programme compile,
0 sinon (à ajuster à la main : 1,5 / 1 / 0,5). Note finale = Σ exercices − pénalité, bornée à [0, note max].
Tant qu'une qualité n'est pas saisie, la note est affichée entre parenthèses (partielle).
Chaque modification est tracée (table `historique`).

## Ajouter un sujet

```bash
tpnote sujet nouveau paques-2027 --titre "TP noté Pâques 2027" --exercices 2
```

crée `sujets/paques-2027/` à partir d'un modèle commenté. Les tests se déclarent dans `sujet.toml` :

| Type | Ce qu'il vérifie | Exemple |
|---|---|---|
| `[[exercices.statique]]` | regex dans le source sans commentaires ; `portee = "principal"` ou `"fonction:NOM"` ; `attendu = false` pour interdire | boucle dans `nbCadeaux`, pas d'`array` |
| `[[exercices.execution]]` | boîte noire : `entree` sur stdin, `attendus` dans l'ordre dans la sortie (nombre isolé, texte sans casse/accents, ou `re:regex`), `absents` | `entree = ["0","31","7"]`, `attendus = [140, 2]` |
| `[[exercices.unitaire]]` | programme principal remplacé par `writeln(expression)` pour chaque valeur ; comparaison à `attendus` ou `attendu_py` | `expression = "nbCadeaux({v})"`, `plage = [1,30]`, `attendu_py = "v*(v+1)*(2*v+1)//6"` |

Pour le reste (sorties libres complexes, variantes tolérées…), `tests.py` peut définir
`tests_<exo>(ctx)` qui renvoie une liste de `Test` (voir le modèle et `exemple/sujets/demo/tests.py`).
`consignes_qualite` (grille /8) est affichée dans l'interface et transmise au LLM.

### Ajuster les tests pendant la correction

Dans l'interface (site ou `tpnote web`), « ✎ Tests de l'exercice » (fiche d'un étudiant) ou « Sujets… → ✎ Tests… »
permet d'ajouter, de modifier ou de supprimer un test statique, d'exécution ou unitaire. Le test concerné est relancé
**seul** sur toutes les copies du sujet, tous groupes compris (les autres résultats sont repris tels quels ; une copie
n'est recompilée que pour un test d'exécution). Le fichier retenu par exercice et les remarques automatiques sont
recalculés ; les notes, commentaires, validations et remarques saisis à la main ne sont pas touchés.

Les tests ajustés sont écrits dans `sujets/<id>/tests.toml` : pour chaque exercice et chaque type qui y figure, la
liste **remplace** celle de `sujet.toml`, qui n'est jamais réécrit (ses commentaires restent). La CLI lit ce fichier
aussi ; le supprimer revient aux tests de `sujet.toml`. Une modification faite hors de l'interface (éditeur, CLI)
n'est prise en compte qu'à la correction suivante (« Compiler et tester »).

**Toujours lancer `tpnote sujet verifier <id>`** : un test qui échoue sur un corrigé est faux ou trop strict.
Conseil : ajouter aussi des mutants (corrigé modifié) dans `tests/` (programmes corrigés légèrement modifiés).

## Passe de commentaires avec un LLM

Les évaluations écrites par le LLM portent l'auteur `llm` et restent **non validées** (badge violet)
jusqu'à relecture dans l'interface (« Enregistrer et valider »).

**CLI (Claude Code ou tout agent en terminal)** — zéro configuration. Copier `exemple/CLAUDE.md` dans l'atelier
(il décrit la démarche et les règles), ouvrir Claude Code dans l'atelier puis demander « fais la passe de commentaires du groupe C » :

```bash
tpnote --json a-evaluer demo C            # copies sans note de qualité
tpnote copie 12 exo1                            # source numéroté + tests + indicateurs + grille
tpnote evaluer 12 exo1 --qualite 6.5 --commentaire "…" --auteur llm
```

**MCP (Claude Desktop ou autre client MCP)** — `claude_desktop_config.json` :

```json
{ "mcpServers": { "tpnote": { "command": "tpnote", "args": ["--racine", "/chemin/atelier", "mcp"] } } }
```

Claude Code : `claude mcp add tpnote -- tpnote --racine /chemin/atelier mcp`.
Outils : `lister_sujets`, `voir_sujet`, `verifier_sujet`, `tableau_groupe`, `corriger_groupe`,
`copies_a_evaluer`, `voir_copie`, `evaluer`, `chercher_etudiant`.

Les deux passent par les mêmes fonctions (`tpnote/service.py`) : même résultat.

## Tests

```bash
python3 -m pytest -q        # fpc requis : import Moodle, correction, notes, CSV, API web

# site : construire Free Pascal WebAssembly (~15 min la 1re fois), le site, puis le test de bout en bout (Chrome)
fpc-wasm/build.sh                                  # -> site/fpc/
npm ci && python3 scripts/build_site.py --fpc site/fpc --sortie _site
node tests/site/e2e.mjs _site                      # CHROME=/chemin/vers/chrome si besoin
python3 -m http.server -d _site 8000               # essai local : http://localhost:8000
```

## Limites connues

- Les sorties étant libres, un test KO se relit (sortie affichée) avant de pénaliser.
- Test unitaire : sortie de `writeln` comparée en texte (pour un réel, écrire l'expression avec un format, ex. `f({v}):0:2`).
- CLI : les tests exécutent le code des étudiants sans bac à sable (timeout seulement) : à lancer sur sa machine, pas sur un serveur partagé.
  Sur le site, le code tourne dans le bac à sable WebAssembly du navigateur, sans accès aux fichiers.

## Versions et déploiement

- Commits au format conventionnel (`feat:`, `fix:`, `docs:`…). release-please ouvre une PR de version ; la fusionner
  crée le tag `vX.Y.Z`, qui devient la version stable du site.
- Chaque push sur `main` met à jour la préproduction (`/preprod/`). Dependabot met à jour les actions, Pyodide et le shim WASI.
- Aucune copie, note ou solution réelle d'un TP dans ce dépôt public : seul le sujet fictif `demo` y figure.
