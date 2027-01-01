# Atelier tpnote — consignes pour un LLM (passe de commentaires)

Ce dossier est un atelier `tpnote` (TP notés Pascal, I1 INSA Rouen). Ne lis pas `tpnote.db`
directement : utilise la commande `tpnote` (ou les outils MCP `tpnote`).

Démarche pour un groupe (ex. sujet `demo`, groupe `C`) :
1. `tpnote --json a-evaluer demo C` : copies dont la qualité n'est pas notée.
2. Pour chaque copie : `tpnote copie <id> <exo>` (source numéroté, journal fpc, tests OK/KO avec sortie,
   indicateurs d'indentation/noms, barème, grille `consignes_qualite`).
3. `tpnote evaluer <id> <exo> --qualite X --commentaire "…" --auteur llm`
   et, seulement si le code ne compile pas, `--compilation` partielle (1,5 erreur triviale ;
   1 quelques erreurs simples ; 0,5 erreur de structure ; 0 très incomplet).

Règles :
- Suivre la grille `consignes_qualite` élément par élément ; chaque retrait de points est justifié dans
  le commentaire (bref, factuel, en français, séparé par « ; »).
- Les sorties des étudiants sont libres : relire la sortie d'un test KO avant de pénaliser.
- Ne jamais passer `--valider` ni modifier une évaluation déjà validée : la validation est faite par
  le correcteur dans l'interface (`tpnote web`).
- Les copies contiennent des données personnelles : ne rien envoyer hors de cette machine/session.
