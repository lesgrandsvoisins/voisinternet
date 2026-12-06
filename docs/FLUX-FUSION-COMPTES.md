# Flux de fusion de comptes (Keycloak, www et autres applications) — proposition

**Statut : proposition du 06/12, décisions prises le 06/12 (voir plus bas), rien n'est écrit ni appliqué.** Demande de Chris : « un flux spécifique pour la fusion de comptes », à travers Keycloak, `www` et les autres applications. Prolonge `docs/REPONSE-NOTE-FUSION-LIENS.md` (type de demande `fusion`, reporté) et la voie A (le site n'écrit pas dans l'annuaire : il demande, l'administration applique). **Ce que je n'ai pas vérifié** : comment chaque application rattache ses utilisateurs (identifiant, `sub`, courriel) ; c'est la première chose à demander à l'administration (voir la fin).

## Vocabulaire
Une personne a deux comptes **A** (celui qu'elle garde) et **B** (celui qu'elle abandonne). Après fusion : une seule identité Keycloak (A), toutes les adresses et connexions de B rattachées à A, B désactivé puis supprimé après un délai.

## Principes
1. **Double preuve de contrôle**, jamais une seule : la personne est connectée à A *et* prouve contrôler B. Sans cela, la fusion est une prise de compte.
2. **Rien d'irréversible tout de suite** : B est d'abord désactivé, supprimé seulement après 30 jours (réglable), annulable.
3. **Réponses neutres** : on ne dit jamais si un identifiant ou une adresse existe ; pas d'adresse d'autrui dans les messages ni les journaux.
4. **Aucune donnée d'application supprimée automatiquement.** Chaque application a sa règle (tableau plus bas).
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

## Autres applications — règle par défaut à valider
| Cas | Règle |
|---|---|
| Application qui lit l'identité à chaque connexion (SSO, aucun contenu propre) | rien à faire : A se connecte, B n'a plus de compte |
| Application avec contenu lié à l'identifiant ou au `sub` (photos, notes, dépôts, flux…) | **ne rien fusionner**; A garde son contenu; le contenu de B reste sous B désactivé jusqu'au délai, la personne est invitée à l'**exporter / le déplacer elle-même** ; l'administration peut transférer là où l'application le permet (ex. propriétaire d'un dépôt) |
| Application dont le compte est lié à B par une valeur qui va disparaître | renommage ou rattachement manuel par l'administration, noté dans la demande |
Le **tableau application par application** reste à remplir par l'administration (Immich, Memos, Miniflux, Gitea/Forgejo, OxiCloud, Jitsi, SFTPGo, Vikunja…), faute de quoi la règle par défaut est « ne rien fusionner ».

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
