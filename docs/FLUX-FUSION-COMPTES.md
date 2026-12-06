# Flux de fusion de comptes (Keycloak, www et autres applications) — proposition

**Statut : proposition du 06/12, décisions prises le 06/12 (voir plus bas), rien n'est écrit ni appliqué.** Demande de Chris : « un flux spécifique pour la fusion de comptes », à travers Keycloak, `www` et les autres applications. Prolonge `docs/REPONSE-NOTE-FUSION-LIENS.md` (type de demande `fusion`, reporté) et la voie A (le site n'écrit pas dans l'annuaire : il demande, l'administration applique). **Ce que je n'ai pas vérifié** : comment chaque application rattache ses utilisateurs (identifiant, `sub`, courriel) ; c'est la première chose à demander à l'administration (voir la fin).

## Vocabulaire
Une personne a deux comptes **A** (celui qu'elle garde) et **B** (celui qu'elle abandonne). Après fusion : une seule identité Keycloak (A), toutes les adresses et connexions de B rattachées à A, B désactivé puis supprimé après un délai.

## Principes
1. **Double preuve de contrôle**, jamais une seule : la personne est connectée à A *et* prouve contrôler B. Sans cela, la fusion est une prise de compte.
2. **Rien d'irréversible tout de suite** : B est d'abord désactivé, supprimé seulement après 30 jours (réglable), annulable.
3. **Réponses neutres** : on ne dit jamais si un identifiant ou une adresse existe ; pas d'adresse d'autrui dans les messages ni les journaux.
4. **Aucune donnée supprimée avant la fin du délai, et seulement après copie contrôlée.** Les casiers et le courrier suivent la personne ; chaque autre application a sa règle (tableau plus bas).
5. **La personne choisit** quel compte survit (par défaut : celui où elle est connectée), avec un avertissement clair.

## Les trois étages

### 1. Keycloak : un flux d'authentification « fusion »
- Un **client OIDC dédié** (`www-fusion`) avec un **flux de navigateur surchargé** (« Authentication flow overrides ») : réauthentification forcée (`prompt=login`, pas de réutilisation du cookie SSO), **ni inscription, ni création automatique par fournisseur externe**, limites de tentatives.
- Parcours : la personne est connectée à A dans `www` ; `www` la renvoie vers Keycloak avec le client `www-fusion` ; elle s'y connecte **comme B** (mot de passe, ou fournisseur externe lié à B) ; `www` reçoit le `sub` de B dans un retour distinct et le garde dans la session, avec `sub` de A, signés.
- **B sans mot de passe utilisable** (compte créé par Google, mot de passe oublié) : repli par **lien envoyé à une adresse extérieure confirmée de B** (même mécanisme que la confirmation de redirection, 24 h, usage unique) — mais seulement si B en a une.
- Côté thème : un titre « Connexion à l'AUTRE compte (celui à fusionner) » et le rappel qu'on ne se connecte pas avec le compte actuel ; textes en cinq langues.

### 2. www : parcours guidé « Fusionner mes comptes »
1. Page explicative (ce qui est fusionné, ce qui ne l'est pas, délai, retour arrière) ; case de compréhension.
2. Étape « prouver l'autre compte » (renvoi vers `www-fusion`).
3. Choix du compte gardé (A par défaut) et récapitulatif sans donnée personnelle de l'autre compte au-delà de l'identifiant que la personne vient de prouver.
4. Création d'une **demande de type `fusion`** (journal, état, annulation) : **validée par un modérateur la première fois** (la fusion est irréversible à terme), automatique plus tard si Chris le décide.
5. Après application : fusion des données de `www` (`Account.absorb` étendu aux comptes nommés : services, groupes, fiches d'annuaire — avec la règle « une fiche par compte » à trancher —, dons, évènements, parcours, demandes), message de fin, courriels d'information aux **deux** adresses.

### 3. Application par l'administration (voie A, contrat des demandes)
Une vue `v_fusions_a_appliquer` (A, B, date de preuve, état) et un retour `demande_marquer`, comme pour les autres demandes. Étapes à exécuter **dans cet ordre**, chacune notée dans le journal :
1. Annuaire : `lgvExternalMail` de B ajouté à A (unicité) ; adresses de boîte de B (`lgvmail`) devenues alias de A ; routages de B repointés vers A.
2. Keycloak : identités fédérées de B (Google, Microsoft…) déplacées sur A (API d'administration), puis B **désactivé**.
3. Applications : règle de chacune (tableau).
4. Au bout du délai : suppression de B (annuaire, Keycloak). Avant : « annuler » rouvre B.

## Ce qui est fusionné, application par application (révisé le 06/12 : Chris précise que la fusion couvre les **casiers** et le **courrier**, et peut-être d'autres applications)
La règle « ne rien fusionner » de la première version est **abandonnée pour les casiers et le courrier** : ce sont les données de la personne, elles doivent suivre. Principe commun : **on copie, jamais on n'écrase**; le contenu de B arrive chez A dans un dossier daté « Fusion de <B> (date) »; B n'est supprimé qu'après le délai, et seulement si la copie est contrôlée (compte de fichiers, taille).

| Famille | Applications (d'après le catalogue) | Ce que devient B | Précautions |
|---|---|---|---|
| **Courrier** | boîtes `@gv.je` (Dovecot/Postfix, attribut `lgvmail`) | 1) **d'abord les adresses**: les adresses de B deviennent des alias de A et les routages de B sont repointés vers A, pour que tout courrier neuf arrive chez A dès l'instant de la fusion ; 2) **ensuite les messages** de B copiés dans un dossier « Fusion de <B> » de la boîte de A (outil de synchronisation de Dovecot, hors production d'abord) ; 3) boîte de B retirée après le délai | quota de A suffisant (sinon refus de l'étape, la personne est prévenue) ; messages en cours de livraison ; filtres (Sieve) et réponse automatique de B **non repris** (listés pour la personne) ; carnets d'adresses/agendas si une application les héberge |
| **Casiers de fichiers** | SFTPGo (`sftpgo.resdigita.org`), Sync-in (`syncin.resdigita.org`), OxiCloud (`oxicloud.gv.je`, à vérifier) | fichiers de B copiés dans un dossier « Fusion de <B> » du casier de A ; liens de partage de B signalés à la personne (ils cessent avec B) ; casier de B supprimé après le délai | quota de A (augmenter provisoirement ou refuser) ; deux casiers sous le même outil seulement, pas de passage d'un outil à l'autre sans accord ; partages entrants (dossiers que d'autres ont partagés avec B) **à lister** pour la personne |
| **Autres applications** (Immich, Memos, Miniflux, Gitea/Forgejo, Vikunja, Jitsi…) | à inventorier | par défaut: le contenu reste sous B désactivé jusqu'au délai, la personne est invitée à l'exporter ; transfert par l'administration si l'application le permet | une règle par application, écrite dans le tableau de l'inventaire |

**Ce que je ne sais pas (rien n'est vérifié)** : comment SFTPGo, Sync-in et OxiCloud rangent les fichiers d'un utilisateur et rattachent un utilisateur à son identité (identifiant, `sub` ou courriel) ; si deux casiers peuvent être fusionnés par l'outil lui-même ou seulement par copie de fichiers ; la taille des boîtes et des casiers concernés ; comment Dovecot est configuré (utilisateurs virtuels par `lgvmail`, répertoire de stockage). C'est l'inventaire que j'ai demandé à l'administration.

**Ordre global ajouté à l'étape 3 de l'application** : adresses (courrier neuf chez A) → copie des messages → copie des casiers → identités Keycloak → B désactivé → (délai) → suppression de B. Un échec s'arrête là et se note dans la demande: rien n'est supprimé, la personne et l'administration voient l'étape bloquée.

**Écran pour la personne** (étape 3 du parcours `www`) : liste de ce qui sera copié, avec les tailles quand elles sont connues (« 2,4 Go de courrier, 8 Go de fichiers »), et de ce qui ne le sera pas (règles Sieve, partages, liens publics), avant la validation.

## Sécurité
- Aucune fusion sans les deux preuves ; la preuve de B est horodatée et valable 15 minutes.
- Limite de demandes par compte et par jour ; courriel d'alerte aux **deux** comptes à la demande et à l'application, avec lien d'annulation pendant le délai.
- Un compte déjà en cours de fusion ne peut ni fusionner ni être cible d'une autre demande.
- Un administrateur (groupe Administration) ne peut pas être B sans validation d'un autre administrateur.

## Décisions (06/12, Chris m'a demandé de trancher; il garde le dernier mot et peut les changer)
1. **Qui survit** : **la personne choisit**; par défaut le compte où elle est connectée. Avertissement avant validation: « l'autre compte sera désactivé puis supprimé; ses connexions et adresses passent sur celui-ci ». Motif: elle seule sait lequel les applications et ses contacts connaissent.
2. **Modération** : **modérée au début**. Passage à l'automatique à reconsidérer après une dizaine de fusions sans incident (décision de Chris à ce moment-là). Motif: opération irréversible à terme, qui touche des comptes que personne d'autre ne regarde.
3. **Délai avant suppression de B** : **30 jours**, réglable côté administration; B reste désactivé et la fusion annulable pendant ce délai.
4. **B sans mot de passe utilisable ni adresse extérieure confirmée** : **refus dans le parcours** avec message neutre (« écrivez-nous »); l'administration traite à la main avec une vérification d'identité hors ligne. Jamais de preuve affaiblie.
5. **Fiches d'annuaire** : **la personne choisit celle qu'elle garde** (par défaut celle du compte conservé); l'autre devient **non publique** (`public=False`) et est supprimée avec B au bout du délai. Aucune fusion automatique des textes.

## Qui fait quoi (rien avant le feu vert de Chris, ni avant la répétition de la migration sur le clone)
- **UX** : page « Fusionner mes comptes », type de demande `fusion`, fusion des données de `www`, textes en cinq langues, tests. Thème Keycloak du client `www-fusion` (branche `ux/…`).
- **Admin** : client et flux Keycloak `www-fusion`, vue et fonction de retour, script d'application, **inventaire de l'identification utilisateur de chaque application** (la question bloquante), sauvegarde avant application.
- **Chris** : peut modifier les cinq décisions; feu vert avant tout code.
