# Diffusique — Gestion des Publicités Radio

Application de gestion et de planification des publicités pour la diffusion radio.  
Interface graphique Python/PyQt6 + base de données MySQL/MariaDB.

---

## Prérequis système

- **Windows** (recommandé) — l'application utilise des chemins de fichiers Windows
- **Python 3.10, 3.11 ou 3.12** — ⚠️ ne pas utiliser Python 3.13 ou supérieur (incompatibilités connues avec PyQt6 et pygame)
- **MySQL 8.0+** ou **MariaDB 10.6+** installé et démarré

---

## 1. Installer Python

Téléchargez Python **3.12.x** (dernière version 3.12) depuis :  
👉 https://www.python.org/downloads/release/python-31210/

Durant l'installation, cochez impérativement **"Add Python to PATH"** avant de cliquer sur Install Now.

Pour vérifier que l'installation est correcte, ouvrez une invite de commande et tapez :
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
| `pygame` | Lecture audio MP3/WAV |
| `reportlab` | Génération des rapports PDF |

---

## 3. Configurer l'application

Toute la configuration se trouve dans le fichier **`config.ini`**, situé dans le même dossier que `main.py`.  
Ce fichier est créé automatiquement au premier lancement avec les valeurs par défaut.

```ini
[diffusique]
db_host = localhost         ; Adresse du serveur MySQL
db_port = 3306              ; Port MySQL (3306 par défaut)
db_user = root              ; Utilisateur MySQL
db_password =               ; Mot de passe MySQL
db_name = diffusique        ; Nom de la base de données Diffusique
max_pubs = 999              ; Nombre maximum de publicités dans le catalogue
max_exemplaires = 2         ; Nombre maximum d'exemplaires d'une même pub par écran
max_pubs_par_ecran = 4      ; Nombre maximum de publicités par écran

[radiodj]
db_name = radiodj           ; Nom de la base de données Radio DJ
categorie_pub = Pubs Normales ; Nom exact de la sous-catégorie dans Radio DJ
```

> **Note :** La base de données Diffusique est créée automatiquement au premier lancement si elle n'existe pas.

---

## 4. Lancer l'application

**Double-clic** sur `Diffusique.bat` (si vous avez créé le fichier batch), ou via un raccourci Windows, ou depuis une invite de commande :

```
python main.py
```

Pour lancer sans fenêtre de console noire en arrière-plan :
```
pythonw main.py
```

### Créer un raccourci Bureau

1. Clic droit sur le Bureau → **Nouveau → Raccourci**
2. Emplacement : `pythonw.exe "C:\Diffusique\main.py"`
3. Nom : `Diffusique`
4. Clic droit sur le raccourci → **Propriétés** → champ **"Démarrer dans"** : `C:\Diffusique`

> ⚠️ Le champ "Démarrer dans" est indispensable pour que `config.ini` soit trouvé.

---

## 5. Script de génération M3U

Le script `generate_m3u.py` génère automatiquement les fichiers de diffusion pour Radio DJ.

### Ce qu'il fait

Pour la date du jour, il crée un fichier `.m3u` par écran non vide dans `C:\m3u`.  
Chaque fichier est nommé au format `dd-MM-yyyy-H-m.m3u` (ex: `21-02-2026-6-45.m3u`).  
Au démarrage, tous les fichiers `.m3u` existants dans `C:\m3u` sont effacés.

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
├── main.py            ← Application principale
├── generate_m3u.py    ← Générateur de fichiers M3U pour Radio DJ
├── config.ini         ← Configuration (créé automatiquement au 1er lancement)
└── README.md          ← Ce fichier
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
| `client` | VARCHAR(255) | Nom du client |
| `date_debut` | DATETIME | Date/heure de début de campagne |
| `date_fin` | DATETIME | Date/heure de fin de campagne |

### Table `planning`
| Colonne | Type | Description |
|---|---|---|
| `heure` | VARCHAR(5) PK | Heure type (ex: `08:00`) |
| `lundi` … `dimanche` | VARCHAR(30) | Codes pubs de l'écran (concaténés par 3 chars) |

> Les marqueurs `DEC` et `EXT` représentent respectivement le décro pub et l'extro pub.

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
| `jour` | VARCHAR(10) | Jour de la semaine (ex: `lundi`) |

### Table `config`
| Colonne | Type | Description |
|---|---|---|
| `cle` | VARCHAR(50) PK | Clé de configuration |
| `valeur` | VARCHAR(512) | Valeur stockée |

> Clés utilisées : `decro_path`, `extro_path`

---

## Intégration Radio DJ

À chaque ajout d'une publicité dans Diffusique (si un fichier audio est renseigné), celle-ci est automatiquement insérée dans la table `songs` de la base Radio DJ avec les champs suivants :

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
| `publisher` | Numéro de la publicité Diffusique (ex: `001`) |

À la suppression d'une publicité, elle est également supprimée de Radio DJ via `publisher`.
