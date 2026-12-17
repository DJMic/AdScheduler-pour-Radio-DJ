# Diffusique — Gestion des Publicités Radio

Application de gestion et de planification des publicités pour la diffusion radio, liée à Radio DJ.
Interface graphique Python/PyQt6 + base de données MySQL/MariaDB.

---

## Prérequis système

- **Windows** (recommandé) — l'application utilise des chemins de fichiers Windows
- **Python 3.10, 3.11 ou 3.12** — ⚠️ ne pas utiliser Python 3.13 ou supérieur (incompatibilités connues avec PyQt6 et pygame)
- **MySQL 8.0+** ou **MariaDB 10.6+** installé et démarré

---

## 1. Installer Python

Téléchargez Python **3.12.x** (dernière version 3.12) depuis :
👉 https://www.python.org/downloads/

Durant l'installation, cochez impérativement **"Add Python to PATH"** avant de cliquer sur Install Now.

Pour vérifier l'installation, ouvrez une invite de commande et tapez :
```
python --version
```
Vous devez voir `Python 3.12.x`.

---

## 2. Installer les dépendances

Ouvrez une invite de commande dans le dossier de l'application et exécutez :

```
pip install PyQt6 pymysql pygame reportlab
```

| Bibliothèque | Usage |
|---|---|
| `PyQt6` | Interface graphique |
| `pymysql` | Connexion à MySQL / MariaDB |
| `pygame` | Lecture audio MP3/WAV, détection de la durée |
| `reportlab` | Génération des rapports PDF |

---

## 3. Configurer l'application

Toute la configuration se trouve dans le fichier **`config.ini`**, situé dans le même dossier que `pubs.py`.
Ce fichier est créé automatiquement au premier lancement avec les valeurs par défaut.

```ini
[diffusique]
; Serveur MySQL / MariaDB
db_host = localhost
db_port = 3306
db_user = root
db_password =
; Nom de la base de données Diffusique
db_name = diffusique
; Nombre maximum de publicités dans le catalogue
max_pubs = 999
; Nombre maximum d'exemplaires d'une même pub par écran
max_exemplaires = 2
; Nombre maximum de publicités par écran (décro/extro non compris)
max_pubs_par_ecran = 4

[radiodj]
; Nom de la base de données Radio DJ (même serveur, mêmes identifiants)
db_name = radiodj
; Nom exact de la sous-catégorie des pubs dans Radio DJ
categorie_pub = Pubs Normales
```

> ⚠️ Les commentaires doivent être sur leur propre ligne (commençant par `;`), jamais à la suite d'une valeur.

Si la connexion échoue au démarrage, une fenêtre demande les paramètres de connexion. Ceux-ci sont alors **enregistrés dans `config.ini`** (mot de passe compris, en clair).

> **Note :** la base de données est créée automatiquement si elle n'existe pas. Les tables manquantes et les mises à jour de structure sont appliquées automatiquement à chaque lancement.

---

## 4. Lancer l'application

Depuis une invite de commande dans le dossier de l'application :

```
python pubs.py
```

Pour lancer sans fenêtre de console noire en arrière-plan :
```
pythonw pubs.py
```

### Créer un raccourci Bureau

1. Clic droit sur le Bureau → **Nouveau → Raccourci**
2. Emplacement : `pythonw.exe "C:\Diffusique\pubs.py"`
3. Nom : `Diffusique`
4. Clic droit sur le raccourci → **Propriétés** → champ **"Démarrer dans"** : `C:\Diffusique`

---

## 5. Utilisation

### Publicités et campagnes

Une **publicité** correspond à un spot : fichier audio, description, client (Type Client) et durée.
Si le spot change, on crée une nouvelle publicité.

Chaque publicité peut avoir **plusieurs campagnes**. Une campagne comporte :
- un **libellé** (ex. « Soldes janvier ») ;
- une **date/heure de début** et une **date/heure de fin** ;
- un **nombre de diffusions par jour**.

Règles :
- les campagnes d'une même publicité **ne peuvent pas se chevaucher** ;
- une publicité n'est diffusée à une date et une heure données que si **une de ses campagnes couvre ce moment**
  (le premier jour à partir de l'heure de début, le dernier jour jusqu'à l'heure de fin incluse) ;
- une publicité sans campagne n'est jamais diffusée.

Les campagnes se gèrent dans la fiche de la publicité (**Ajouter** ou **Modifier / campagnes**, ou double-clic dans le catalogue).
Les changements sont appliqués en cliquant sur **OK** :
- supprimer une campagne retire ses diffusions du planning ;
- raccourcir une campagne retire les diffusions qui sortent de la nouvelle période ;
- allonger une campagne sans la reprogrammer ne programme pas les jours ajoutés.

### Programmation d'une campagne

À l'ajout ou à la modification d'une campagne, on peut choisir :
- **Programmation automatique** : le nombre de diffusions par jour de la campagne est réparti sur chaque journée, en privilégiant les écrans les moins chargés, avec un écart minimum (en nombre d'écrans) entre deux diffusions du même jour. L'écart est ignoré s'il ne peut pas être respecté. Un seul spot par client et par écran.
- **Programmation par preset** : la grille hebdomadaire du preset est appliquée sur toute la période de la campagne.

Dans les deux cas, la programmation existante de la campagne est remplacée.

### Catalogue

Le catalogue affiche, pour chaque publicité, sa campagne en cours (sinon la prochaine, sinon la dernière). `(+n)` indique le nombre d'autres campagnes ; le détail apparaît en survolant la ligne.

| Couleur | Signification |
|---|---|
| Bleu | Aucune campagne n'a encore commencé |
| Rouge barré | Toutes les campagnes sont terminées |
| Gris | Aucune campagne |
| Normal | Une campagne est en cours |

### Planning

- Une cellule affiche le nombre de pubs **diffusables** à cette date et cette heure.
- `⚠` signale un écran qui contient aussi une pub hors campagne ; « hors camp. » un écran dont aucune pub n'est diffusable. Ces pubs restent visibles dans le contenu de l'écran (en gris), mais ne sont pas diffusées.
- **Copier / coller un écran** : les pubs hors campagne à la date/heure cible sont ignorées.
- **Décro / extro, mélange, vérification à la fermeture** : appliqués aux écrans d'aujourd'hui et des jours suivants ; l'historique n'est pas modifié.

### Rapport PDF

Clic droit sur une publicité → **Générer rapport de diffusion d'une campagne (PDF)**. Si la publicité a plusieurs campagnes, on choisit laquelle. Le rapport indique les diffusions programmées, le nombre prévu (diffusions par jour × jours de campagne) et l'écart entre les deux.

---

## 6. Script de génération M3U

Le script `generate_m3u.py` génère les fichiers de diffusion pour Radio DJ.

### Ce qu'il fait

Pour la date du jour, il crée un fichier `.m3u` par écran contenant au moins une publicité diffusable, dans `Z:\Pubs\m3u`.
Chaque fichier est nommé au format `dd-MM-yyyy-H-m.m3u` (ex : `21-02-2026-6-45.m3u`).

- Les publicités hors campagne à cette date/heure sont ignorées.
- Un écran qui ne contiendrait que le décro/extro n'est pas généré.
- Les anciens fichiers `.m3u` sont effacés **après** la lecture réussie de la base : si la base est injoignable, rien n'est modifié.
- Le déroulement est noté dans **`generate_m3u.log`** (même dossier que le script, 1 Mo maximum, 3 fichiers d'archive).

### Lancer le script manuellement

```
python generate_m3u.py
```

### Planifier l'exécution automatique (chaque jour à minuit)

1. Appuyez sur `Windows + R`, tapez `taskschd.msc` et validez
2. Cliquez sur **"Créer une tâche de base…"**
3. Remplissez les champs :
   - **Nom** : `Diffusique - Génération M3U`
   - **Déclencheur** : Tous les jours à `00:00`
   - **Action** : Démarrer un programme
     - **Programme/script** : `C:\Python312\python.exe`
     - **Ajouter des arguments** : `generate_m3u.py`
     - **Démarrer dans** : `C:\Diffusique`
4. Dans l'onglet **"Général"**, cochez **"Exécuter même si l'utilisateur n'est pas connecté"**

---

## Structure du projet

```
diffusique/
├── pubs.py              ← Application principale
├── generate_m3u.py      ← Générateur de fichiers M3U pour Radio DJ
├── config.ini           ← Configuration (créé automatiquement au 1er lancement)
├── generate_m3u.log     ← Journal du générateur M3U (créé automatiquement)
└── README.md            ← Ce fichier
```

---

## Structure de la base de données

### Table `publicites`
| Colonne | Type | Description |
|---|---|---|
| `numero` | VARCHAR(3) PK | Code sur 3 chiffres (001–999) |
| `description` | VARCHAR(255) | Nom de la publicité |
| `duree` | DECIMAL(6,2) | Durée en secondes |
| `fichier` | VARCHAR(512) | Chemin vers le fichier MP3/WAV |
| `client` | VARCHAR(255) | Nom du client (Type Client) |
| `date_debut`, `date_fin` | DATETIME | **Plus utilisées** depuis l'ajout des campagnes (conservées pour pouvoir revenir à l'ancienne version) |

### Table `campagnes`
| Colonne | Type | Description |
|---|---|---|
| `id` | INT PK AUTO | Identifiant de la campagne |
| `numero` | VARCHAR(3) FK | Référence vers `publicites.numero` (suppression en cascade) |
| `libelle` | VARCHAR(255) | Libellé de la campagne |
| `date_debut` | DATETIME | Date/heure de début |
| `date_fin` | DATETIME | Date/heure de fin |
| `nbr_diff` | INT | Diffusions prévues par jour (0 = non renseigné) |

> Au premier lancement de cette version, les dates de chaque publicité deviennent sa première campagne, nommée « Campagne initiale » (diffusions par jour : non renseigné).

### Table `planning`
| Colonne | Type | Description |
|---|---|---|
| `heure` | VARCHAR(5) PK | Heure type (ex : `08:00`) |
| `date` | DATE PK | Date de l'écran |
| `ecran` | VARCHAR(255) | Codes des pubs de l'écran, concaténés par blocs de 3 caractères |

> Les marqueurs `DEC` et `EXT` représentent respectivement le décro pub et l'extro pub (ex : `DEC012045EXT`).
> Un écran sans aucune publicité n'est pas conservé.

### Table `presets`
| Colonne | Type | Description |
|---|---|---|
| `id` | INT PK AUTO | Identifiant du preset |
| `nom` | VARCHAR(100) | Nom du preset |

### Table `preset_slots`
| Colonne | Type | Description |
|---|---|---|
| `preset_id` | INT FK | Référence vers `presets.id` |
| `heure` | VARCHAR(5) | Heure type concernée |
| `jour` | VARCHAR(10) | Jour de la semaine (ex : `lundi`) |

### Table `config`
| Colonne | Type | Description |
|---|---|---|
| `cle` | VARCHAR(50) PK | Clé de configuration |
| `valeur` | VARCHAR(2048) | Valeur stockée |

> Clés utilisées : `decro_path`, `extro_path`, `heures_types` (liste des heures types séparées par des virgules), `migration_campagnes` (migration vers les campagnes effectuée).

---

## Intégration Radio DJ

À chaque ajout d'une publicité dans Diffusique (si un fichier audio est renseigné), celle-ci est insérée dans la table `songs` de la base Radio DJ avec les champs suivants :

| Champ Radio DJ | Valeur insérée |
|---|---|
| `path` | Chemin du fichier (antislashes Windows) |
| `enabled` | `1` |
| `song_type` | `4` |
| `id_subcat` | ID de la sous-catégorie définie dans `config.ini` |
| `duration` / `original_duration` | Durée en secondes |
| `cue_times` | `&sta=0&xta={durée}&end={durée}&fin=0&fou=0` |
| `artist` | `Publicité` |
| `title` | Nom du fichier audio (sans extension) |
| `publisher` | Numéro de la publicité Diffusique (ex : `001`) |

- **Modification** : si le fichier ou la durée change, la piste Radio DJ est mise à jour (ou créée si elle n'existait pas).
- **Suppression** : la piste est supprimée via `publisher`, **uniquement dans la sous-catégorie des pubs** (les autres pistes ne sont jamais touchées).
- Les campagnes n'ont aucun effet dans Radio DJ : une seule piste par publicité.

---

## Sauvegarde et restauration

Menu **Fichier → Sauvegarder la base de données…** : crée un fichier `.sql` complet (campagnes comprises).
Menu **Fichier → Restaurer une sauvegarde…** : remplace toutes les données. Les éventuelles erreurs sont regroupées dans un seul message final.
Une sauvegarde faite avant l'ajout des campagnes peut être restaurée : les campagnes sont alors recréées à partir des dates des publicités.
