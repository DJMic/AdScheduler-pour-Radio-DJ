"""
generate_m3u.py — Générateur de fichiers M3U pour Diffusique
=============================================================
Pour la date du jour, génère un fichier .m3u par écran contenant au moins
une publicité diffusable.

Nom du fichier : dd-MM-yyyy-H-m.m3u
  Exemple : 21-02-2026-6-45.m3u  (écran de 06h45)

Contenu :
  - Première ligne : #EXTM3U
  - Une ligne par fichier audio (chemin complet)
  - Les marqueurs DEC / EXT sont remplacés par le chemin
    du décro / extro défini dans la config Diffusique.

Une pub n'est reprise que si une de ses campagnes couvre la date et l'heure
de l'écran. Un écran qui ne contient que le décro/extro n'est pas généré.

Répertoire de sortie : Z:\\Pubs\\m3u
  Les .m3u existants sont effacés seulement après la lecture réussie de la
  base : en cas de problème de connexion, les anciens fichiers restent en place.

Journal : generate_m3u.log (même dossier que ce script).
Configuration : lue depuis config.ini dans le même dossier que ce script.
"""

import sys
import os
import configparser
import glob
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime

import pymysql
import pymysql.cursors

# ─────────────────────────────────────────────
#  RÉPERTOIRE DE SORTIE
# ─────────────────────────────────────────────
M3U_DIR = r"Z:\Pubs\m3u"

_SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
_CONFIG_FILE = os.path.join(_SCRIPT_DIR, "config.ini")
_LOG_FILE    = os.path.join(_SCRIPT_DIR, "generate_m3u.log")


# ─────────────────────────────────────────────
#  JOURNAL (fichier + console)
# ─────────────────────────────────────────────
def _init_log():
    logger = logging.getLogger("generate_m3u")
    logger.setLevel(logging.INFO)
    try:
        fh = RotatingFileHandler(_LOG_FILE, maxBytes=1_000_000,
                                 backupCount=3, encoding='utf-8')
        fh.setFormatter(logging.Formatter(
            "%(asctime)s  %(levelname)-8s %(message)s", "%d/%m/%Y %H:%M:%S"))
        logger.addHandler(fh)
    except OSError:
        pass
    sh = logging.StreamHandler()
    sh.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(sh)
    return logger

log = _init_log()


# ─────────────────────────────────────────────
#  CHARGEMENT DE LA CONFIGURATION
# ─────────────────────────────────────────────
_CFG_DEFAULTS = {
    "diffusique": {
        "db_host":     "localhost",
        "db_port":     "3306",
        "db_user":     "root",
        "db_password": "",
        "db_name":     "diffusique",
    },
}

def _load_config():
    cfg = configparser.ConfigParser(interpolation=None)
    if not os.path.exists(_CONFIG_FILE):
        log.error(f"Fichier de configuration introuvable : {_CONFIG_FILE}")
        sys.exit(1)
    cfg.read(_CONFIG_FILE, encoding='utf-8')
    for section, values in _CFG_DEFAULTS.items():
        if not cfg.has_section(section):
            cfg.add_section(section)
        for key, default in values.items():
            if not cfg.has_option(section, key):
                cfg.set(section, key, default)
    return cfg


# ─────────────────────────────────────────────
#  CONNEXION BASE DE DONNÉES
# ─────────────────────────────────────────────
def connect_db(cfg):
    try:
        return pymysql.connect(
            host=cfg.get("diffusique", "db_host"),
            port=cfg.getint("diffusique", "db_port"),
            user=cfg.get("diffusique", "db_user"),
            password=cfg.get("diffusique", "db_password"),
            database=cfg.get("diffusique", "db_name"),
            connect_timeout=5,
            cursorclass=pymysql.cursors.DictCursor,
            charset='utf8mb4')
    except Exception as e:
        log.error(f"Connexion à la base de données impossible : {e}")
        log.error("Aucun fichier M3U n'a été modifié.")
        sys.exit(1)


def fetch_all(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


# ─────────────────────────────────────────────
#  CAMPAGNES
# ─────────────────────────────────────────────
def decouper(ecran):
    ecran = ecran or ''
    return [ecran[i:i+3] for i in range(0, len(ecran), 3)]


def _fmt_minute(dt):
    return dt.strftime('%Y-%m-%d %H:%M')


def campagne_couvre(camp, jour_date, heure_str):
    """Premier jour : à partir de l'heure de début.
    Dernier jour : jusqu'à l'heure de fin incluse."""
    m = f"{jour_date.isoformat()} {heure_str}"
    debut, fin = camp.get('date_debut'), camp.get('date_fin')
    if isinstance(debut, datetime) and m < _fmt_minute(debut):
        return False
    if isinstance(fin, datetime) and m > _fmt_minute(fin):
        return False
    return True


def charger_campagnes(conn, pubs):
    """{numero: [campagne, …]}. Si la table campagnes n'existe pas encore
    (pubs.py pas encore lancé après la mise à jour), on utilise les dates
    de la fiche publicité comme avant."""
    try:
        rows = fetch_all(conn,
            "SELECT numero, date_debut, date_fin FROM campagnes")
    except pymysql.err.ProgrammingError:
        log.warning("Table 'campagnes' absente : utilisation des dates de la "
                    "fiche publicité (lancez pubs.py une fois pour migrer).")
        rows = [{'numero': n, 'date_debut': p.get('date_debut'),
                 'date_fin': p.get('date_fin')} for n, p in pubs.items()]
    par_pub = {}
    for r in rows:
        par_pub.setdefault(r['numero'], []).append(r)
    return par_pub


# ─────────────────────────────────────────────
#  LOGIQUE PRINCIPALE
# ─────────────────────────────────────────────
def preparer_playlists(conn, aujourd_hui):
    """Lit la base et retourne la liste [(nom_fichier, [chemins])]."""
    pubs = {p['numero']: p for p in fetch_all(conn, "SELECT * FROM publicites")}
    campagnes = charger_campagnes(conn, pubs)

    def get_config(cle):
        rows = fetch_all(conn, "SELECT valeur FROM config WHERE cle=%s", (cle,))
        return rows[0]['valeur'] if rows else ''

    decro_path = get_config('decro_path')
    extro_path = get_config('extro_path')

    planning = fetch_all(conn,
        "SELECT heure, ecran FROM planning WHERE date = %s ORDER BY heure",
        (str(aujourd_hui),))

    playlists = []
    for row in planning:
        heure = row['heure']        # ex: "06:45"
        ecran = row['ecran'] or ''
        if not ecran:
            continue

        chemins = []
        nb_pubs = 0
        for code in decouper(ecran):
            if code == 'DEC':
                if decro_path:
                    chemins.append(decro_path)
                continue
            if code == 'EXT':
                if extro_path:
                    chemins.append(extro_path)
                continue

            pub = pubs.get(code)
            if pub is None:
                log.warning(f"Code pub '{code}' introuvable (heure {heure})")
                continue
            if not any(campagne_couvre(c, aujourd_hui, heure)
                       for c in campagnes.get(code, [])):
                continue   # hors campagne à cette date/heure
            fichier = (pub.get('fichier') or '').strip()
            if fichier:
                chemins.append(fichier)
                nb_pubs += 1
            else:
                log.warning(f"Pub {code} ({pub.get('description', '')}) "
                            f"n'a pas de fichier audio (heure {heure})")

        if nb_pubs == 0:
            # Aucune pub diffusable : on ne génère pas un écran
            # qui ne contiendrait que le décro/extro.
            continue

        h, m = heure.split(':')
        nom_fichier = (f"{aujourd_hui.strftime('%d-%m-%Y')}"
                       f"-{int(h)}-{int(m)}.m3u")
        playlists.append((nom_fichier, chemins, nb_pubs))
    return playlists


def main():
    cfg = _load_config()
    aujourd_hui = datetime.now().date()
    log.info(f"Génération M3U pour le {aujourd_hui.strftime('%d/%m/%Y')}")

    # ── 1. Lecture de la base (sans toucher aux fichiers existants) ──
    conn = connect_db(cfg)
    try:
        playlists = preparer_playlists(conn, aujourd_hui)
    except Exception as e:
        log.error(f"Erreur pendant la lecture de la base : {e}")
        log.error("Aucun fichier M3U n'a été modifié.")
        sys.exit(1)
    finally:
        conn.close()

    # ── 2. Remplacement des fichiers ──
    try:
        os.makedirs(M3U_DIR, exist_ok=True)
    except OSError as e:
        log.error(f"Impossible de créer le dossier {M3U_DIR} : {e}")
        sys.exit(1)

    anciens = glob.glob(os.path.join(M3U_DIR, "*.m3u"))
    for f in anciens:
        try:
            os.remove(f)
        except OSError as e:
            log.warning(f"Impossible de supprimer {f} : {e}")
    log.info(f"  {len(anciens)} fichier(s) M3U effacé(s) dans {M3U_DIR}")

    nb_fichiers = 0
    for nom_fichier, chemins, nb_pubs in playlists:
        chemin_complet = os.path.join(M3U_DIR, nom_fichier)
        try:
            with open(chemin_complet, 'w', encoding='utf-8') as f:
                f.write("#EXTM3U\n")
                for chemin in chemins:
                    f.write(chemin.replace('/', '\\') + "\n")
        except OSError as e:
            log.error(f"Impossible d'écrire {chemin_complet} : {e}")
            continue
        log.info(f"  \u2714 {nom_fichier}  ({nb_pubs} pub(s), {len(chemins)} piste(s))")
        nb_fichiers += 1

    log.info(f"{nb_fichiers} fichier(s) M3U généré(s) dans {M3U_DIR}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        log.exception("Erreur inattendue")
        sys.exit(1)
