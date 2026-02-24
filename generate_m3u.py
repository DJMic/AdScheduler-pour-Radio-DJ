"""
generate_m3u.py — Générateur de fichiers M3U pour Diffusique
=============================================================
Pour la date du jour, génère un fichier .m3u par écran non vide.

Nom du fichier : dd-MM-yyyy-H-m.m3u
  Exemple : 21-02-2026-6-45.m3u  (écran de 06h45)

Contenu :
  - Première ligne : #EXTM3U
  - Une ligne par fichier audio (chemin complet)
  - Les marqueurs DEC / EXT sont remplacés par le chemin
    du décro / extro défini dans la config Diffusique.

Répertoire de sortie : C:\\m3u  (tous les .m3u existants sont effacés au démarrage)

Configuration : lue depuis config.ini dans le même dossier que ce script.
"""

import sys
import os
import configparser
import glob
from datetime import datetime

import pymysql
import pymysql.cursors

# ─────────────────────────────────────────────
#  RÉPERTOIRE DE SORTIE
# ─────────────────────────────────────────────
M3U_DIR = r"C:\m3u"

# ─────────────────────────────────────────────
#  CHARGEMENT DE LA CONFIGURATION
# ─────────────────────────────────────────────
_SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
_CONFIG_FILE = os.path.join(_SCRIPT_DIR, "config.ini")

_CFG_DEFAULTS = {
    "diffusique": {
        "db_host":            "localhost",
        "db_port":            "3306",
        "db_user":            "root",
        "db_password":        "",
        "db_name":            "diffusique",
    },
}

def _load_config():
    cfg = configparser.ConfigParser()
    if not os.path.exists(_CONFIG_FILE):
        print(f"[ERREUR] Fichier de configuration introuvable : {_CONFIG_FILE}")
        sys.exit(1)
    cfg.read(_CONFIG_FILE, encoding='utf-8')
    for section, values in _CFG_DEFAULTS.items():
        if not cfg.has_section(section):
            cfg.add_section(section)
        for key, default in values.items():
            if not cfg.has_option(section, key):
                cfg.set(section, key, default)
    return cfg

_cfg = _load_config()

DB_HOST     = _cfg.get("diffusique", "db_host")
DB_PORT     = _cfg.getint("diffusique", "db_port")
DB_USER     = _cfg.get("diffusique", "db_user")
DB_PASSWORD = _cfg.get("diffusique", "db_password")
DB_NAME     = _cfg.get("diffusique", "db_name")

JOURS_COLS = ['lundi', 'mardi', 'mercredi', 'jeudi',
              'vendredi', 'samedi', 'dimanche']


# ─────────────────────────────────────────────
#  CONNEXION BASE DE DONNÉES
# ─────────────────────────────────────────────
def connect_db():
    try:
        conn = pymysql.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD,
            database=DB_NAME,
            connect_timeout=5,
            cursorclass=pymysql.cursors.DictCursor,
            charset='utf8mb4')
        return conn
    except Exception as e:
        print(f"[ERREUR] Connexion à la base de données impossible : {e}")
        sys.exit(1)


def fetch_all(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


# ─────────────────────────────────────────────
#  LOGIQUE PRINCIPALE
# ─────────────────────────────────────────────
def pub_active_pour_date(pub, jour_date):
    """Vérifie si une pub est active pour une date donnée."""
    debut = pub.get('date_debut')
    fin   = pub.get('date_fin')
    if debut and isinstance(debut, datetime) and debut.date() > jour_date:
        return False
    if fin and isinstance(fin, datetime) and fin.date() < jour_date:
        return False
    return True


def main():
    aujourd_hui = datetime.now().date()
    jour_idx    = aujourd_hui.weekday()          # 0=lundi … 6=dimanche
    col_jour    = JOURS_COLS[jour_idx]

    print(f"Génération M3U pour le {aujourd_hui.strftime('%d/%m/%Y')} "
          f"(colonne : {col_jour})")

    # ── Préparer le répertoire de sortie ──
    os.makedirs(M3U_DIR, exist_ok=True)
    anciens = glob.glob(os.path.join(M3U_DIR, "*.m3u"))
    for f in anciens:
        try:
            os.remove(f)
        except OSError as e:
            print(f"  [AVERT] Impossible de supprimer {f} : {e}")
    print(f"  {len(anciens)} fichier(s) M3U effacé(s) dans {M3U_DIR}")

    # ── Connexion DB ──
    conn = connect_db()

    # ── Charger toutes les pubs (pour filtre date + chemin fichier) ──
    pubs = {p['numero']: p
            for p in fetch_all(conn, "SELECT * FROM publicites")}

    # ── Charger les chemins décro / extro ──
    def get_config(cle):
        rows = fetch_all(conn,
            "SELECT valeur FROM config WHERE cle=%s", (cle,))
        return rows[0]['valeur'] if rows else ''

    decro_path = get_config('decro_path')
    extro_path = get_config('extro_path')

    # ── Parcourir le planning ──
    planning = fetch_all(conn,
        "SELECT heure, " + col_jour + " AS ecran "
        "FROM planning ORDER BY heure")

    nb_fichiers = 0

    for row in planning:
        heure = row['heure']       # ex: "06:45"
        ecran = row['ecran'] or '' # codes concaténés

        if not ecran:
            continue

        # Résoudre chaque code en chemin de fichier
        chemins = []
        for i in range(0, len(ecran), 3):
            code = ecran[i:i+3]

            if code == 'DEC':
                if decro_path:
                    chemins.append(decro_path)
                continue

            if code == 'EXT':
                if extro_path:
                    chemins.append(extro_path)
                continue

            # Pub normale : vérifier qu'elle est active aujourd'hui
            pub = pubs.get(code)
            if pub is None:
                print(f"  [AVERT] Code pub '{code}' introuvable (heure {heure})")
                continue
            if not pub_active_pour_date(pub, aujourd_hui):
                continue
            fichier = (pub.get('fichier') or '').strip()
            if fichier:
                chemins.append(fichier)
            else:
                print(f"  [AVERT] Pub {code} ({pub.get('description','')}) "
                      f"n'a pas de fichier audio (heure {heure})")

        if not chemins:
            # Écran non vide en DB mais aucune pub active/valide aujourd'hui
            continue

        # Construire le nom de fichier : dd-MM-yyyy-H-m
        # "06:45" → heure=6, minute=45
        h, m = heure.split(':')
        nom_fichier = (f"{aujourd_hui.strftime('%d-%m-%Y')}"
                       f"-{int(h)}-{int(m)}.m3u")
        chemin_complet = os.path.join(M3U_DIR, nom_fichier)

        # Écrire le fichier M3U
        with open(chemin_complet, 'w', encoding='utf-8') as f:
            f.write("#EXTM3U\n")
            for chemin in chemins:
                f.write(chemin.replace('/', '\\') + "\n")

        print(f"  ✔ {nom_fichier}  ({len(chemins)} piste(s))")
        nb_fichiers += 1

    conn.close()
    print(f"\n{nb_fichiers} fichier(s) M3U généré(s) dans {M3U_DIR}")


if __name__ == "__main__":
    main()
