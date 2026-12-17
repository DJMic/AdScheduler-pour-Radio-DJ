"""
Diffusique - Gestion des Publicités
Réécriture Python/PyQt6 + MySQL/MariaDB de l'application Delphi originale.

Dépendances :
    pip install PyQt6 pymysql pygame reportlab

Configuration :
    Tous les paramètres sont lus depuis config.ini (même dossier que ce fichier).
    Si la connexion échoue, une boîte de dialogue demande les identifiants
    et les enregistre dans config.ini.
"""

import sys
import os
import re
import random
import configparser
from datetime import datetime, timedelta, date as date_type

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QListWidget, QTableWidget, QTableWidgetItem,
    QLineEdit, QCheckBox, QProgressBar, QMessageBox, QFileDialog,
    QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QAbstractItemView, QHeaderView, QFrame, QSpinBox, QDateTimeEdit,
    QGridLayout, QScrollArea, QListWidgetItem, QComboBox, QInputDialog,
    QSplitter, QRadioButton, QButtonGroup, QMenu,
)
from PyQt6.QtCore import Qt, QTimer, QDateTime, QTime, QMimeData
from PyQt6.QtGui import QColor, QBrush, QDrag

import pymysql
import pymysql.cursors
MySQLError = pymysql.Error


# ─────────────────────────────────────────────
#  DIALOGUE "VEUILLEZ PATIENTER"
# ─────────────────────────────────────────────
class DialogPatience(QDialog):
    """Fenêtre modale simple affichée pendant les opérations longues.
    Usage :
        with DialogPatience(self) as dlg:
            ... opération longue ...
    """
    def __init__(self, parent):
        super().__init__(parent,
            Qt.WindowType.Dialog |
            Qt.WindowType.CustomizeWindowHint |
            Qt.WindowType.WindowTitleHint)
        self.setWindowTitle("Veuillez patienter")
        self.setModal(True)
        self.setFixedSize(260, 70)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)

        lbl = QLabel("Veuillez patienter…")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl)

    def __enter__(self):
        self.show()
        QApplication.processEvents()
        return self

    def __exit__(self, *_):
        self.close()


# ─────────────────────────────────────────────
#  CONFIGURATION — chargée depuis config.ini
# ─────────────────────────────────────────────
_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.ini")

_CFG_DEFAULTS = {
    "diffusique": {
        "db_host":           "localhost",
        "db_port":           "3306",
        "db_user":           "root",
        "db_password":       "",
        "db_name":           "diffusique",
        "max_pubs":          "999",
        "max_exemplaires":   "2",
        "max_pubs_par_ecran":"4",
    },
    "radiodj": {
        "db_name":           "radiodj",
        "categorie_pub":     "Pubs Normales",
    },
}


def _nouveau_configparser():
    # interpolation=None : un "%" dans un mot de passe ne provoque pas d'erreur
    return configparser.ConfigParser(interpolation=None)


def _load_config():
    cfg = _nouveau_configparser()
    # Écrire le fichier avec les valeurs par défaut s'il n'existe pas encore
    if not os.path.exists(_CONFIG_FILE):
        for section, values in _CFG_DEFAULTS.items():
            cfg[section] = values
        with open(_CONFIG_FILE, 'w', encoding='utf-8') as f:
            cfg.write(f)
    else:
        cfg.read(_CONFIG_FILE, encoding='utf-8')
        # Compléter les clés manquantes sans écraser l'existant
        changed = False
        for section, values in _CFG_DEFAULTS.items():
            if not cfg.has_section(section):
                cfg.add_section(section)
                changed = True
            for key, default in values.items():
                if not cfg.has_option(section, key):
                    cfg.set(section, key, default)
                    changed = True
        if changed:
            with open(_CONFIG_FILE, 'w', encoding='utf-8') as f:
                cfg.write(f)
    return cfg


def sauver_parametres_connexion(params):
    """Enregistre dans config.ini les paramètres saisis dans la boîte de connexion."""
    cfg = _nouveau_configparser()
    cfg.read(_CONFIG_FILE, encoding='utf-8')
    if not cfg.has_section("diffusique"):
        cfg.add_section("diffusique")
    cfg.set("diffusique", "db_host",     str(params['host']))
    cfg.set("diffusique", "db_port",     str(params['port']))
    cfg.set("diffusique", "db_user",     str(params['user']))
    cfg.set("diffusique", "db_password", str(params['password']))
    cfg.set("diffusique", "db_name",     str(params['database']))
    try:
        with open(_CONFIG_FILE, 'w', encoding='utf-8') as f:
            cfg.write(f)
    except OSError:
        pass


_cfg = _load_config()

DB_HOST              = _cfg.get("diffusique", "db_host")
DB_PORT              = _cfg.getint("diffusique", "db_port")
DB_USER              = _cfg.get("diffusique", "db_user")
DB_PASSWORD          = _cfg.get("diffusique", "db_password")
DB_NAME              = _cfg.get("diffusique", "db_name")
MAX_PUBS             = _cfg.getint("diffusique", "max_pubs")
MAX_EXEMPLAIRES      = _cfg.getint("diffusique", "max_exemplaires")
MAX_PUBS_PAR_ECRAN   = _cfg.getint("diffusique", "max_pubs_par_ecran")
RADIODJ_DB           = _cfg.get("radiodj", "db_name")
RADIODJ_CATEGORIE_PUB= _cfg.get("radiodj", "categorie_pub")

JOURS_NOMS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']
JOURS_COLS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']

# Couleurs statut publicité (fond, texte)
COULEUR_FUTURE  = ('#cce5ff', '#004085')   # bleu : aucune campagne commencée
COULEUR_EXPIREE = ('#f8d7da', '#721c24')   # rouge : toutes les campagnes terminées
COULEUR_AUCUNE  = ('#e9ecef', '#6c757d')   # gris : aucune campagne


# ═══════════════════════════════════════════════
#  OUTILS : ÉCRANS ET CAMPAGNES
# ═══════════════════════════════════════════════
# Un écran est une chaîne de codes de 3 caractères collés :
#   ex. "DEC012045EXT" = décro, pub 012, pub 045, extro.
# Toutes les manipulations passent par decouper() pour respecter
# les blocs de 3 caractères.

JINGLES = ('DEC', 'EXT')


def decouper(ecran):
    """'DEC012045EXT' → ['DEC', '012', '045', 'EXT']"""
    ecran = ecran or ''
    return [ecran[i:i+3] for i in range(0, len(ecran), 3)]


def codes_pubs(ecran):
    """Codes des publicités d'un écran (sans décro/extro)."""
    return [c for c in decouper(ecran) if c not in JINGLES]


def inserer_pub(ecran, numero):
    """Ajoute une pub en fin d'écran, avant l'extro s'il est présent."""
    codes = decouper(ecran)
    if codes and codes[-1] == 'EXT':
        codes.insert(len(codes) - 1, numero)
    else:
        codes.append(numero)
    return ''.join(codes)


def retirer_code(ecran, numero, tous=True):
    """Retire toutes les occurrences (ou la première) d'un code."""
    codes = decouper(ecran)
    if tous:
        codes = [c for c in codes if c != numero]
    elif numero in codes:
        codes.remove(numero)
    return ''.join(codes)


def as_date(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date_type):
        return valeur
    return datetime.strptime(str(valeur)[:10], '%Y-%m-%d').date()


def fmt_minute(dt):
    return dt.strftime('%Y-%m-%d %H:%M')


def moment(jour, heure):
    """Date + heure type → 'YYYY-MM-DD HH:MM' (comparable à fmt_minute)."""
    return f"{jour.isoformat()} {heure}"


def jours_entre(d0, d1):
    d = d0
    while d <= d1:
        yield d
        d += timedelta(days=1)


def campagne_couvre(camp, jour, heure=None):
    """La campagne couvre-t-elle ce jour (et cette heure type) ?
    Au premier jour : à partir de l'heure de début.
    Au dernier jour : jusqu'à l'heure de fin incluse."""
    debut, fin = camp['date_debut'], camp['date_fin']
    if heure is None:
        return debut.date() <= jour <= fin.date()
    m = moment(jour, heure)
    return fmt_minute(debut) <= m <= fmt_minute(fin)


def campagnes_se_chevauchent(a, b):
    return (fmt_minute(a['date_debut']) <= fmt_minute(b['date_fin']) and
            fmt_minute(b['date_debut']) <= fmt_minute(a['date_fin']))


def statut_campagnes(camps, now=None):
    """'active', 'future', 'expiree' ou 'aucune'."""
    now = now or datetime.now()
    if not camps:
        return 'aucune'
    if any(c['date_debut'] <= now <= c['date_fin'] for c in camps):
        return 'active'
    if any(c['date_debut'] > now for c in camps):
        return 'future'
    return 'expiree'


def campagne_de_reference(camps, now=None):
    """Campagne en cours, sinon la prochaine, sinon la dernière."""
    now = now or datetime.now()
    if not camps:
        return None
    for c in camps:
        if c['date_debut'] <= now <= c['date_fin']:
            return c
    futures = sorted((c for c in camps if c['date_debut'] > now),
                     key=lambda c: c['date_debut'])
    if futures:
        return futures[0]
    return max(camps, key=lambda c: c['date_fin'])


def nom_campagne(c):
    return (c.get('libelle') or '').strip() or '(sans libellé)'


def libelle_campagne(c):
    return (f"{nom_campagne(c)} — {c['date_debut']:%d/%m/%Y %H:%M} "
            f"→ {c['date_fin']:%d/%m/%Y %H:%M}")


# ═══════════════════════════════════════════════
#  COUCHE D'ACCÈS AUX DONNÉES
# ═══════════════════════════════════════════════

class Database:

    def __init__(self):
        self.conn = None
        self.params = None

    def connect(self, host=None, port=None, user=None, password=None, database=None):
        self.params = {
            'host':     host     or DB_HOST,
            'port':     port     or DB_PORT,
            'user':     user     or DB_USER,
            'password': password if password is not None else DB_PASSWORD,
            'database': database or DB_NAME,
        }
        try:
            self.conn = pymysql.connect(
                **self.params,
                cursorclass=pymysql.cursors.DictCursor,
                charset='utf8mb4',
                autocommit=True,
            )
            return True
        except MySQLError as e:
            QMessageBox.critical(None, "Erreur de connexion",
                f"Impossible de se connecter à MySQL :\n{e}\n\n"
                "Vérifiez les paramètres de connexion dans config.ini.")
            return False

    def close(self):
        try:
            if self.conn:
                self.conn.close()
        except Exception:
            pass

    def _ping(self):
        """Rétablit la connexion si le serveur l'a fermée (wait_timeout)."""
        try:
            self.conn.ping(reconnect=True)
        except Exception:
            pass

    def execute(self, sql, params=None, fetch=False, lever=False):
        """Exécute une requête.
        lever=True : l'erreur est propagée au lieu d'être affichée."""
        try:
            self._ping()
            with self.conn.cursor() as cursor:
                cursor.execute(sql, params or ())
                if fetch:
                    return cursor.fetchall()
            self.conn.commit()
            return True
        except MySQLError as e:
            if lever:
                raise
            QMessageBox.critical(None, "Erreur SQL", f"Erreur base de données :\n{e}")
            return [] if fetch else False

    def execute_silencieux(self, sql, params=None, fetch=False):
        """Exécute sans afficher d'erreur. Retourne None en cas d'échec."""
        try:
            return self.execute(sql, params, fetch, lever=True)
        except MySQLError:
            return None

    def insert_id(self, sql, params=None):
        """Exécute un INSERT et retourne l'identifiant AUTO_INCREMENT créé."""
        try:
            self._ping()
            with self.conn.cursor() as cursor:
                cursor.execute(sql, params or ())
                new_id = cursor.lastrowid
            self.conn.commit()
            return new_id
        except MySQLError as e:
            QMessageBox.critical(None, "Erreur SQL", f"Erreur base de données :\n{e}")
            return None

    # ── Création / migration des tables ─────────

    def create_tables(self):
        self.execute("""
            CREATE TABLE IF NOT EXISTS publicites (
                numero       VARCHAR(3)    NOT NULL PRIMARY KEY,
                description  VARCHAR(255)  NOT NULL DEFAULT '',
                duree        DECIMAL(6,2)  NOT NULL DEFAULT 0,
                fichier      VARCHAR(512)           DEFAULT '',
                client       VARCHAR(255)           DEFAULT '',
                date_debut   DATETIME               DEFAULT NULL,
                date_fin     DATETIME               DEFAULT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # Migration : ajouter les colonnes manquantes si base très ancienne
        for col_sql in [
            "ALTER TABLE publicites ADD COLUMN client VARCHAR(255) DEFAULT '' AFTER fichier",
            "ALTER TABLE publicites ADD COLUMN date_debut DATETIME DEFAULT NULL AFTER client",
            "ALTER TABLE publicites ADD COLUMN date_fin DATETIME DEFAULT NULL AFTER date_debut",
        ]:
            self.execute_silencieux(col_sql)
        self.execute("""
            CREATE TABLE IF NOT EXISTS planning (
                heure  VARCHAR(5)    NOT NULL,
                date   DATE          NOT NULL,
                ecran  VARCHAR(255)  NOT NULL DEFAULT '',
                PRIMARY KEY (heure, date)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        self.execute("""
            CREATE TABLE IF NOT EXISTS config (
                cle     VARCHAR(50)    NOT NULL PRIMARY KEY,
                valeur  VARCHAR(2048)  NOT NULL DEFAULT ''
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        self._migrer_planning_semaine()
        # Agrandissements : écrans plus longs (si max_pubs_par_ecran augmente)
        # et liste des heures types plus longue.
        self.execute_silencieux(
            "ALTER TABLE planning MODIFY ecran VARCHAR(255) NOT NULL DEFAULT ''")
        self.execute_silencieux(
            "ALTER TABLE config MODIFY valeur VARCHAR(2048) NOT NULL DEFAULT ''")
        self.execute("""
            CREATE TABLE IF NOT EXISTS presets (
                id    INT           NOT NULL AUTO_INCREMENT PRIMARY KEY,
                nom   VARCHAR(100)  NOT NULL DEFAULT ''
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        self.execute("""
            CREATE TABLE IF NOT EXISTS preset_slots (
                preset_id  INT         NOT NULL,
                heure      VARCHAR(5)  NOT NULL,
                jour       VARCHAR(10) NOT NULL,
                PRIMARY KEY (preset_id, heure, jour),
                FOREIGN KEY (preset_id) REFERENCES presets(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        self._creer_table_campagnes()
        self._migrer_campagnes()

    def _migrer_planning_semaine(self):
        """Ancienne structure planning (colonnes lundi..dimanche)
        → nouvelle structure (heure, date, ecran) sur les 4 semaines à venir."""
        rows = self.execute_silencieux(
            "SELECT COUNT(*) AS cnt FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'planning' "
            "AND COLUMN_NAME = 'lundi'", fetch=True)
        if not rows or not rows[0]['cnt']:
            return
        old_rows = self.execute(
            "SELECT heure, lundi, mardi, mercredi, jeudi, vendredi, samedi, "
            "dimanche FROM planning ORDER BY heure", fetch=True) or []
        self.execute("DROP TABLE IF EXISTS planning")
        self.execute("""
            CREATE TABLE planning (
                heure  VARCHAR(5)    NOT NULL,
                date   DATE          NOT NULL,
                ecran  VARCHAR(255)  NOT NULL DEFAULT '',
                PRIMARY KEY (heure, date)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        today = date_type.today()
        lundi = today - timedelta(days=today.weekday())
        heures = set(self.get_heures_types())
        for row in old_rows:
            heures.add(row['heure'])
        for week in range(4):
            for wd, col in enumerate(JOURS_COLS):
                d = lundi + timedelta(weeks=week, days=wd)
                for row in old_rows:
                    ecran = row.get(col) or ''
                    if codes_pubs(ecran):
                        self.execute(
                            "INSERT IGNORE INTO planning (heure, date, ecran) "
                            "VALUES (%s,%s,%s)", (row['heure'], str(d), ecran))
        if heures:
            self.set_config('heures_types', ','.join(sorted(heures)))

    def _creer_table_campagnes(self):
        # La clé étrangère exige le même jeu de caractères / la même collation
        # que publicites.numero : on les lit dans le schéma existant.
        cs, co = 'utf8mb4', 'utf8mb4_general_ci'
        rows = self.execute_silencieux(
            "SELECT CHARACTER_SET_NAME AS cs, COLLATION_NAME AS co "
            "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
            "AND TABLE_NAME = 'publicites' AND COLUMN_NAME = 'numero'", fetch=True)
        if rows and rows[0].get('cs') and rows[0].get('co'):
            if re.match(r'^\w+$', rows[0]['cs']) and re.match(r'^\w+$', rows[0]['co']):
                cs, co = rows[0]['cs'], rows[0]['co']
        colonnes = f"""
                id          INT           NOT NULL AUTO_INCREMENT PRIMARY KEY,
                numero      VARCHAR(3)    CHARACTER SET {cs} COLLATE {co} NOT NULL,
                libelle     VARCHAR(255)  NOT NULL DEFAULT '',
                date_debut  DATETIME      NOT NULL,
                date_fin    DATETIME      NOT NULL,
                nbr_diff    INT           NOT NULL DEFAULT 0,
                KEY idx_campagnes_numero (numero)"""
        try:
            self.execute(f"""
                CREATE TABLE IF NOT EXISTS campagnes ({colonnes},
                CONSTRAINT fk_campagnes_publicite FOREIGN KEY (numero)
                    REFERENCES publicites(numero)
                    ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET={cs} COLLATE={co}""", lever=True)
        except MySQLError:
            # Sans clé étrangère si le serveur la refuse (les campagnes
            # sont de toute façon supprimées explicitement avec la pub).
            self.execute(f"""
                CREATE TABLE IF NOT EXISTS campagnes ({colonnes}
                ) ENGINE=InnoDB DEFAULT CHARSET={cs} COLLATE={co}""")

    def _migrer_campagnes(self):
        """Migration unique : les dates de chaque pub deviennent sa 1re campagne."""
        if self.get_config('migration_campagnes', '') == '1':
            return
        pubs = self.execute(
            "SELECT numero, date_debut, date_fin FROM publicites", fetch=True) or []
        existantes = {r['numero'] for r in (self.execute(
            "SELECT DISTINCT numero FROM campagnes", fetch=True) or [])}
        for p in pubs:
            if p['numero'] in existantes:
                continue
            debut, fin = p.get('date_debut'), p.get('date_fin')
            # Sans dates, la pub était toujours diffusable : on conserve ce
            # comportement avec une campagne très large.
            debut = debut or datetime(2000, 1, 1, 0, 0)
            fin   = fin   or datetime(2099, 12, 31, 23, 59)
            if fin <= debut:
                fin = debut + timedelta(minutes=1)
            self.execute(
                "INSERT INTO campagnes (numero, libelle, date_debut, date_fin, nbr_diff) "
                "VALUES (%s,%s,%s,%s,%s)",
                (p['numero'], 'Campagne initiale', debut, fin, 0))
        self.set_config('migration_campagnes', '1')

    # ── Presets ─────────────────────────────────

    def get_all_presets(self):
        return self.execute("SELECT id, nom FROM presets ORDER BY nom", fetch=True) or []

    def get_preset(self, preset_id):
        rows = self.execute("SELECT id, nom FROM presets WHERE id=%s",
                            (preset_id,), fetch=True)
        return rows[0] if rows else None

    def add_preset(self, nom):
        return self.insert_id("INSERT INTO presets (nom) VALUES (%s)", (nom,))

    def rename_preset(self, preset_id, nom):
        self.execute("UPDATE presets SET nom=%s WHERE id=%s", (nom, preset_id))

    def delete_preset(self, preset_id):
        self.execute("DELETE FROM presets WHERE id=%s", (preset_id,))

    def get_preset_slots(self, preset_id):
        """Retourne la liste des (heure, jour) cochés pour ce preset."""
        return self.execute(
            "SELECT heure, jour FROM preset_slots WHERE preset_id=%s",
            (preset_id,), fetch=True) or []

    def set_preset_slots(self, preset_id, slots):
        """Remplace tous les slots du preset. slots = [(heure, jour), …]"""
        self.execute("DELETE FROM preset_slots WHERE preset_id=%s", (preset_id,))
        for heure, jour in slots:
            self.execute(
                "INSERT INTO preset_slots (preset_id, heure, jour) VALUES (%s,%s,%s)",
                (preset_id, heure, jour))

    def delete_heure_from_presets(self, heure):
        """Appelé quand une heure type est supprimée."""
        self.execute("DELETE FROM preset_slots WHERE heure=%s", (heure,))

    # ── Configuration (décro / extro / heures types) ──

    def get_config(self, cle, defaut=''):
        rows = self.execute(
            "SELECT valeur FROM config WHERE cle=%s", (cle,), fetch=True)
        return rows[0]['valeur'] if rows else defaut

    def set_config(self, cle, valeur):
        self.execute(
            "INSERT INTO config (cle, valeur) VALUES (%s,%s) "
            "ON DUPLICATE KEY UPDATE valeur=VALUES(valeur)", (cle, valeur))

    def get_db_params(self):
        """Paramètres de connexion réellement utilisés (pour Radio DJ)."""
        p = self.params or {'host': DB_HOST, 'port': DB_PORT,
                            'user': DB_USER, 'password': DB_PASSWORD}
        return {k: p[k] for k in ('host', 'port', 'user', 'password')}

    # ── Publicités ──────────────────────────────

    def get_all_pubs(self):
        return self.execute(
            "SELECT numero, description, duree, fichier, client "
            "FROM publicites ORDER BY numero", fetch=True) or []

    def get_pub(self, numero):
        rows = self.execute("SELECT * FROM publicites WHERE numero=%s", (numero,), fetch=True)
        return rows[0] if rows else None

    def count_pubs(self):
        rows = self.execute("SELECT COUNT(*) AS n FROM publicites", fetch=True)
        return rows[0]['n'] if rows else 0

    def next_numero(self):
        rows = self.execute("SELECT numero FROM publicites ORDER BY numero", fetch=True)
        used = {r['numero'] for r in rows}
        for i in range(1, 1000):
            n = f"{i:03d}"
            if n not in used:
                return n
        return None

    def add_pub(self, numero, description, duree, fichier, client=''):
        return self.execute(
            "INSERT INTO publicites (numero, description, duree, fichier, client) "
            "VALUES (%s,%s,%s,%s,%s)",
            (numero, description, duree, fichier, client))

    def update_pub(self, numero, description, duree, fichier, client=''):
        return self.execute(
            "UPDATE publicites SET description=%s, duree=%s, fichier=%s, client=%s "
            "WHERE numero=%s",
            (description, duree, fichier, client, numero))

    def delete_pub(self, numero):
        self.execute("DELETE FROM campagnes WHERE numero=%s", (numero,))
        return self.execute("DELETE FROM publicites WHERE numero=%s", (numero,))

    def lookup_pub(self, numero):
        rows = self.execute(
            "SELECT description, duree FROM publicites WHERE numero=%s",
            (numero,), fetch=True)
        if rows:
            return rows[0]['description'], float(rows[0]['duree'])
        return None, 0.0

    # ── Campagnes ───────────────────────────────

    def get_all_campagnes(self):
        """{numero: [campagne, …]} triées par date de début."""
        rows = self.execute(
            "SELECT id, numero, libelle, date_debut, date_fin, nbr_diff "
            "FROM campagnes ORDER BY numero, date_debut", fetch=True) or []
        par_pub = {}
        for r in rows:
            par_pub.setdefault(r['numero'], []).append(r)
        return par_pub

    def get_campagnes(self, numero):
        return self.execute(
            "SELECT id, numero, libelle, date_debut, date_fin, nbr_diff "
            "FROM campagnes WHERE numero=%s ORDER BY date_debut",
            (numero,), fetch=True) or []

    def add_campagne(self, numero, libelle, date_debut, date_fin, nbr_diff):
        return self.insert_id(
            "INSERT INTO campagnes (numero, libelle, date_debut, date_fin, nbr_diff) "
            "VALUES (%s,%s,%s,%s,%s)",
            (numero, libelle, date_debut, date_fin, nbr_diff))

    def update_campagne(self, cid, libelle, date_debut, date_fin, nbr_diff):
        return self.execute(
            "UPDATE campagnes SET libelle=%s, date_debut=%s, date_fin=%s, nbr_diff=%s "
            "WHERE id=%s", (libelle, date_debut, date_fin, nbr_diff, cid))

    def delete_campagne(self, cid):
        return self.execute("DELETE FROM campagnes WHERE id=%s", (cid,))

    # ── Planning ────────────────────────────────

    def get_heures_types(self):
        """Retourne la liste ordonnée des heures types depuis config."""
        val = self.get_config('heures_types', '')
        return sorted({h.strip() for h in val.split(',') if h.strip()})

    def get_all_planning(self, dates=None):
        """Retourne les écrans pour une liste de dates (objets date).
        Si dates=None, retourne toutes les lignes."""
        if dates is None:
            return self.execute(
                "SELECT heure, date, ecran FROM planning ORDER BY heure, date",
                fetch=True) or []
        if not dates:
            return []
        placeholders = ','.join(['%s'] * len(dates))
        return self.execute(
            f"SELECT heure, date, ecran FROM planning "
            f"WHERE date IN ({placeholders}) ORDER BY heure, date",
            [str(d) for d in dates], fetch=True) or []

    def get_planning_range(self, d0, d1):
        return self.execute(
            "SELECT heure, date, ecran FROM planning "
            "WHERE date BETWEEN %s AND %s ORDER BY date, heure",
            (str(d0), str(d1)), fetch=True) or []

    def get_planning_depuis(self, d0):
        return self.execute(
            "SELECT heure, date, ecran FROM planning WHERE date >= %s "
            "ORDER BY date, heure", (str(d0),), fetch=True) or []

    def get_planning_row(self, heure, date):
        """Retourne le dict {heure, date, ecran} pour une heure+date, ou None."""
        rows = self.execute(
            "SELECT heure, date, ecran FROM planning "
            "WHERE heure=%s AND date=%s",
            (heure, str(date)), fetch=True)
        return rows[0] if rows else None

    def get_ecran(self, heure, date):
        row = self.get_planning_row(heure, date)
        return (row['ecran'] if row else '') or ''

    def add_planning_heure(self, heure):
        """Enregistre une heure type dans config."""
        liste = self.get_heures_types()
        if heure not in liste:
            liste.append(heure)
            liste.sort()
            self.set_config('heures_types', ','.join(liste))

    def delete_planning_heure(self, heure):
        """Supprime une heure type et toutes ses lignes planning."""
        self.execute("DELETE FROM planning WHERE heure=%s", (heure,))
        liste = [h for h in self.get_heures_types() if h != heure]
        self.set_config('heures_types', ','.join(liste))

    def rename_planning_heure(self, ancien, nouveau):
        """Renomme une heure type."""
        self.execute(
            "UPDATE planning SET heure=%s WHERE heure=%s", (nouveau, ancien))
        self.execute(
            "UPDATE IGNORE preset_slots SET heure=%s WHERE heure=%s", (nouveau, ancien))
        self.execute("DELETE FROM preset_slots WHERE heure=%s", (ancien,))
        liste = [nouveau if h == ancien else h
                 for h in self.get_heures_types()]
        liste.sort()
        self.set_config('heures_types', ','.join(liste))

    def update_planning_cell(self, heure, date, valeur):
        """Crée, met à jour ou supprime l'écran (heure, date).
        Un écran sans aucune publicité (seulement décro/extro) est supprimé.
        Retourne la valeur réellement enregistrée ('' si supprimé)."""
        if not codes_pubs(valeur):
            self.execute(
                "DELETE FROM planning WHERE heure=%s AND date=%s",
                (heure, str(date)))
            return ''
        self.execute(
            "INSERT INTO planning (heure, date, ecran) VALUES (%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE ecran=VALUES(ecran)",
            (heure, str(date), valeur))
        return valeur

    def clear_all_planning(self):
        self.execute("DELETE FROM planning")

    def clear_planning_heure_date(self, heure, date):
        """Vide l'écran d'une heure+date (supprime la ligne)."""
        self.execute(
            "DELETE FROM planning WHERE heure=%s AND date=%s",
            (heure, str(date)))

    def retirer_pub_si(self, numero, d0=None, d1=None, condition=None):
        """Retire la pub des écrans entre d0 et d1 (toutes dates si None)
        pour lesquels condition(jour, heure) est vraie (tous si None).
        Retourne le nombre de diffusions retirées."""
        if d0 is None or d1 is None:
            rows = self.execute(
                "SELECT heure, date, ecran FROM planning WHERE ecran LIKE %s",
                (f"%{numero}%",), fetch=True) or []
        else:
            rows = self.execute(
                "SELECT heure, date, ecran FROM planning "
                "WHERE date BETWEEN %s AND %s AND ecran LIKE %s",
                (str(d0), str(d1), f"%{numero}%"), fetch=True) or []
        nb = 0
        for row in rows:
            codes = decouper(row['ecran'])
            if numero not in codes:
                continue
            jour = as_date(row['date'])
            if condition is not None and not condition(jour, row['heure']):
                continue
            self.update_planning_cell(row['heure'], jour,
                                      retirer_code(row['ecran'], numero))
            nb += codes.count(numero)
        return nb

    def remove_pub_from_all_planning(self, numero):
        return self.retirer_pub_si(numero)


class RadioDJDatabase:
    """
    Accès à la base de données Radio DJ sur le même serveur MySQL.
    Utilise les mêmes identifiants que Diffusique, seul le nom de la BDD change.
    """

    def __init__(self):
        self.conn = None
        self._params = None

    def connect(self, host, port, user, password):
        self._params = {'host': host, 'port': port, 'user': user, 'password': password}
        return self._ouvrir()

    def _ouvrir(self):
        try:
            self.conn = pymysql.connect(
                **self._params,
                database=RADIODJ_DB,
                connect_timeout=5,
                cursorclass=pymysql.cursors.DictCursor,
                charset='utf8mb4')
            return True
        except Exception:
            self.conn = None
            return False

    def _assurer_connexion(self):
        if self.conn is not None:
            try:
                self.conn.ping(reconnect=True)
                return
            except Exception:
                self.conn = None
        if not self._params or not self._ouvrir():
            raise RuntimeError(
                f"Connexion à la base Radio DJ « {RADIODJ_DB} » impossible.")

    def close(self):
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def _execute(self, sql, params=(), fetch=False):
        self._assurer_connexion()
        try:
            with self.conn.cursor() as cur:
                cur.execute(sql, params)
                if fetch:
                    return cur.fetchall()
                self.conn.commit()
                return True
        except Exception:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise

    def get_subcat_id(self, nom_categorie):
        """Retourne l'ID de la sous-catégorie, ou None si introuvable."""
        rows = self._execute(
            "SELECT ID FROM subcategory WHERE name=%s LIMIT 1",
            (nom_categorie,), fetch=True)
        if rows:
            return rows[0]['ID']
        return None

    def _subcat_pub(self):
        id_subcat = self.get_subcat_id(RADIODJ_CATEGORIE_PUB)
        if id_subcat is None:
            raise ValueError(
                f"Catégorie \"{RADIODJ_CATEGORIE_PUB}\" introuvable "
                f"dans la base Radio DJ.")
        return id_subcat

    @staticmethod
    def _valeurs(path, duration, titre):
        path_rdj  = path.replace('/', '\\')          # format Windows
        cue_times = f"&sta=0&xta={duration}&end={duration}&fin=0&fou=0"
        titre_rdj = os.path.splitext(os.path.basename(path))[0] if path else titre
        return path_rdj, cue_times, titre_rdj

    def ajouter_song(self, path, duration, numero, titre):
        """Insère une publicité dans la table songs de Radio DJ."""
        id_subcat = self._subcat_pub()
        path_rdj, cue_times, titre_rdj = self._valeurs(path, duration, titre)
        self._execute("""
            INSERT INTO songs
                (path, enabled, startEvent, endEvent, song_type, id_subcat, weight, duration,
                 original_duration, cue_times, loudness, bs_loudness, artist, title, publisher)
            VALUES
                (%s, 1, 0, 0, 4, %s, 50.00, %s, %s, %s, 1.0, 1.0, 'Publicité', %s, %s)
        """, (path_rdj, id_subcat, duration, duration,
              cue_times, titre_rdj, str(numero)))
        return True

    def maj_song(self, path, duration, numero, titre):
        """Met à jour la piste Radio DJ d'une pub (la crée si absente,
        la supprime si la pub n'a plus de fichier)."""
        id_subcat = self._subcat_pub()
        if not path:
            self.supprimer_song(numero)
            return True
        rows = self._execute(
            "SELECT ID FROM songs WHERE publisher=%s AND id_subcat=%s",
            (str(numero), id_subcat), fetch=True)
        if not rows:
            return self.ajouter_song(path, duration, numero, titre)
        path_rdj, cue_times, titre_rdj = self._valeurs(path, duration, titre)
        self._execute(
            "UPDATE songs SET path=%s, duration=%s, original_duration=%s, "
            "cue_times=%s, title=%s WHERE publisher=%s AND id_subcat=%s",
            (path_rdj, duration, duration, cue_times, titre_rdj,
             str(numero), id_subcat))
        return True

    def supprimer_song(self, numero):
        """Supprime la publicité identifiée par son numéro Diffusique
        (champ publisher), uniquement dans la sous-catégorie des pubs."""
        id_subcat = self._subcat_pub()
        self._execute(
            "DELETE FROM songs WHERE publisher=%s AND id_subcat=%s",
            (str(numero), id_subcat))
        return True


# ═══════════════════════════════════════════════
#  DIALOGUE DE CONNEXION MySQL
# ═══════════════════════════════════════════════

class DialogConnexion(QDialog):
    def __init__(self, parent=None, message=""):
        super().__init__(parent)
        self.setWindowTitle("Connexion à MySQL")
        self.setMinimumWidth(380)
        layout = QFormLayout(self)
        if message:
            lbl = QLabel(f"⚠️  {message}")
            lbl.setStyleSheet("color: red; font-weight: bold;")
            lbl.setWordWrap(True)
            layout.addRow(lbl)
        self.edit_host = QLineEdit(DB_HOST)
        self.spin_port = QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(DB_PORT)
        self.edit_user = QLineEdit(DB_USER)
        self.edit_pass = QLineEdit(DB_PASSWORD)
        self.edit_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_db   = QLineEdit(DB_NAME)
        layout.addRow("Serveur :",         self.edit_host)
        layout.addRow("Port :",            self.spin_port)
        layout.addRow("Utilisateur :",     self.edit_user)
        layout.addRow("Mot de passe :",    self.edit_pass)
        layout.addRow("Base de données :", self.edit_db)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def get_params(self):
        return {
            'host':     self.edit_host.text().strip(),
            'port':     self.spin_port.value(),
            'user':     self.edit_user.text().strip(),
            'password': self.edit_pass.text(),
            'database': self.edit_db.text().strip(),
        }


# ═══════════════════════════════════════════════
#  DIALOGUE : AJOUTER / MODIFIER UNE CAMPAGNE
# ═══════════════════════════════════════════════

class DialogCampagne(QDialog):
    """Saisie d'une campagne : libellé, période, diffusions par jour
    et programmation éventuelle (automatique ou par preset)."""

    def __init__(self, parent=None, campagne=None, autres=(), presets=(),
                 existante=False):
        super().__init__(parent)
        self.setWindowTitle("Modifier la campagne" if campagne else "Nouvelle campagne")
        self.setMinimumWidth(480)
        self._autres = list(autres)
        self._existante = existante

        layout = QFormLayout(self)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.edit_libelle = QLineEdit()
        self.edit_libelle.setMaxLength(255)
        self.edit_libelle.setPlaceholderText("ex : Promo printemps")

        maintenant = QDateTime.currentDateTime()
        t = maintenant.time()
        maintenant.setTime(QTime(t.hour(), t.minute()))
        self.dt_debut = QDateTimeEdit(maintenant)
        self.dt_debut.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.dt_debut.setCalendarPopup(True)
        self.dt_fin = QDateTimeEdit(maintenant.addDays(1))
        self.dt_fin.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.dt_fin.setCalendarPopup(True)

        self.spin_nbr = QSpinBox()
        self.spin_nbr.setRange(0, 50)
        self.spin_nbr.setSpecialValueText("Non renseigné")
        self.spin_nbr.setValue(4)

        layout.addRow("Libellé :",               self.edit_libelle)
        layout.addRow("Date/heure de début :",   self.dt_debut)
        layout.addRow("Date/heure de fin :",     self.dt_fin)
        layout.addRow("Diffusions par jour :",   self.spin_nbr)

        # ── Programmation ──
        grp = QGroupBox("Programmation")
        gl = QFormLayout(grp)
        self.radio_aucune = QRadioButton(
            "Ne pas modifier la programmation" if existante
            else "Ne pas programmer maintenant")
        self.radio_auto   = QRadioButton("Programmation automatique")
        self.radio_preset = QRadioButton("Programmation par preset")
        self._groupe = QButtonGroup(self)
        for r in (self.radio_aucune, self.radio_auto, self.radio_preset):
            self._groupe.addButton(r)
        self.radio_aucune.setChecked(True)

        self.spin_ecart = QSpinBox()
        self.spin_ecart.setRange(0, 100)
        self.spin_ecart.setValue(2)

        self.combo_preset = QComboBox()
        self.combo_preset.addItem("— Sélectionner un preset —", None)
        for p in presets:
            self.combo_preset.addItem(p['nom'], p['id'])

        lbl_info = QLabel(
            "La programmation existante de cette campagne sera remplacée.\n"
            "Automatique : l'écart (en nombre d'écrans) est ignoré s'il ne peut "
            "pas être respecté ; un seul spot par client et par écran.")
        lbl_info.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")
        lbl_info.setWordWrap(True)

        gl.addRow(self.radio_aucune)
        gl.addRow(self.radio_auto)
        gl.addRow("    Écart (écrans à sauter) :", self.spin_ecart)
        gl.addRow(self.radio_preset)
        gl.addRow("    Preset :", self.combo_preset)
        gl.addRow(lbl_info)
        if existante:
            lbl_dates = QLabel(
                "Sans reprogrammation, les diffusions hors de la nouvelle période "
                "sont retirées et les jours ajoutés ne sont pas programmés.")
            lbl_dates.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")
            lbl_dates.setWordWrap(True)
            gl.addRow(lbl_dates)
        layout.addRow(grp)

        for r in (self.radio_aucune, self.radio_auto, self.radio_preset):
            r.toggled.connect(self._maj_etat)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

        if campagne:
            self.edit_libelle.setText(campagne.get('libelle') or '')
            self.dt_debut.setDateTime(QDateTime(campagne['date_debut']))
            self.dt_fin.setDateTime(QDateTime(campagne['date_fin']))
            self.spin_nbr.setValue(int(campagne.get('nbr_diff') or 0))
            prog = campagne.get('prog')
            if prog and prog['mode'] == 'auto':
                self.radio_auto.setChecked(True)
                self.spin_ecart.setValue(prog.get('ecart', 2))
            elif prog and prog['mode'] == 'preset':
                self.radio_preset.setChecked(True)
                idx = self.combo_preset.findData(prog.get('preset_id'))
                if idx >= 0:
                    self.combo_preset.setCurrentIndex(idx)
        self._maj_etat()

    def _maj_etat(self, *_):
        self.spin_ecart.setEnabled(self.radio_auto.isChecked())
        self.combo_preset.setEnabled(self.radio_preset.isChecked())

    def _dates(self):
        debut = self.dt_debut.dateTime().toPyDateTime().replace(second=0, microsecond=0)
        fin   = self.dt_fin.dateTime().toPyDateTime().replace(second=0, microsecond=0)
        return debut, fin

    def _validate(self):
        debut, fin = self._dates()
        if debut >= fin:
            QMessageBox.warning(self, "Dates invalides",
                "La date de fin doit être postérieure à la date de début.")
            return
        nouvelle = {'date_debut': debut, 'date_fin': fin}
        for autre in self._autres:
            if campagnes_se_chevauchent(nouvelle, autre):
                QMessageBox.warning(self, "Chevauchement",
                    "Cette période chevauche une autre campagne de la publicité :\n\n"
                    f"{libelle_campagne(autre)}")
                return
        if self.radio_auto.isChecked() and self.spin_nbr.value() == 0:
            QMessageBox.warning(self, "Diffusions par jour",
                "Indiquez le nombre de diffusions par jour pour la "
                "programmation automatique.")
            return
        if self.radio_preset.isChecked() and self.combo_preset.currentData() is None:
            QMessageBox.warning(self, "Preset",
                "Sélectionnez un preset.")
            return
        self.accept()

    def get_data(self):
        debut, fin = self._dates()
        prog = None
        if self.radio_auto.isChecked():
            prog = {'mode': 'auto', 'ecart': self.spin_ecart.value()}
        elif self.radio_preset.isChecked():
            prog = {'mode': 'preset',
                    'preset_id':  self.combo_preset.currentData(),
                    'preset_nom': self.combo_preset.currentText()}
        return {
            'libelle':    self.edit_libelle.text().strip(),
            'date_debut': debut,
            'date_fin':   fin,
            'nbr_diff':   self.spin_nbr.value(),
            'prog':       prog,
        }


# ═══════════════════════════════════════════════
#  DIALOGUE : AJOUTER / MODIFIER UNE PUBLICITÉ
# ═══════════════════════════════════════════════

class DialogPub(QDialog):
    """Fiche publicité + liste de ses campagnes.
    Les campagnes sont modifiées en mémoire ; MainWindow applique
    les changements à la validation (OK)."""

    def __init__(self, parent=None, pub=None, campagnes=(), presets=()):
        super().__init__(parent)
        self.pub = pub
        self._presets = list(presets)
        self._campagnes = [dict(c, prog=None, modifiee=False) for c in campagnes]
        self._supprimees = []
        self.setWindowTitle("Nouvelle publicité" if pub is None else
                            f"Modifier la publicité {pub['numero']}")
        self.setMinimumWidth(640)
        self._build_ui()
        if pub:
            self.edit_desc.setText(pub.get('description', ''))
            self.edit_client.setText(pub.get('client', '') or '')
            self.edit_duree.setText(str(pub.get('duree', '')))
            self.edit_fichier.setText(pub.get('fichier', '') or '')
        self._rafraichir_table()

    def _build_ui(self):
        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)

        self.edit_desc   = QLineEdit(); self.edit_desc.setMaxLength(255)
        self.edit_client = QLineEdit(); self.edit_client.setMaxLength(255)
        self.edit_client.setPlaceholderText("Nom du client (optionnel)")
        self.edit_duree  = QLineEdit()
        self.edit_duree.setPlaceholderText("Sélectionnez un fichier pour détecter automatiquement")

        self.edit_fichier = QLineEdit()
        btn_parcourir = QPushButton("Parcourir…")
        btn_parcourir.clicked.connect(self._parcourir)
        fichier_layout = QHBoxLayout()
        fichier_layout.addWidget(self.edit_fichier)
        fichier_layout.addWidget(btn_parcourir)

        lbl_duree_info = QLabel("⚡ Détectée automatiquement à la sélection du fichier")
        lbl_duree_info.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")

        form.addRow("Fichier MP3/WAV :", fichier_layout)
        form.addRow("",                  lbl_duree_info)
        form.addRow("Description :",     self.edit_desc)
        form.addRow("Type Client :",     self.edit_client)
        form.addRow("Durée (sec) :",     self.edit_duree)
        root.addLayout(form)

        # ── Campagnes ──
        grp = QGroupBox("Campagnes")
        gl = QVBoxLayout(grp)
        self.table_camp = QTableWidget(0, 5)
        self.table_camp.setHorizontalHeaderLabels(
            ["Libellé", "Début", "Fin", "Diff./jour", "Programmation à appliquer"])
        self.table_camp.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_camp.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_camp.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_camp.verticalHeader().setVisible(False)
        hh = self.table_camp.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table_camp.setMinimumHeight(150)
        self.table_camp.doubleClicked.connect(self._modifier_campagne)
        gl.addWidget(self.table_camp)

        btns = QHBoxLayout()
        b_add = QPushButton("➕ Ajouter une campagne")
        b_mod = QPushButton("✏️ Modifier")
        b_del = QPushButton("🗑 Supprimer")
        b_add.clicked.connect(self._ajouter_campagne)
        b_mod.clicked.connect(self._modifier_campagne)
        b_del.clicked.connect(self._supprimer_campagne)
        btns.addWidget(b_add)
        btns.addWidget(b_mod)
        btns.addWidget(b_del)
        btns.addStretch()
        gl.addLayout(btns)

        lbl = QLabel(
            "Les campagnes d'une même publicité ne peuvent pas se chevaucher.\n"
            "Les changements (et la programmation) sont appliqués en cliquant sur OK.")
        lbl.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")
        gl.addWidget(lbl)
        root.addWidget(grp, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    # ── Campagnes (en mémoire) ──

    @staticmethod
    def _texte_prog(c):
        prog = c.get('prog')
        if not prog:
            return ''
        if prog['mode'] == 'auto':
            return f"Automatique ({c['nbr_diff']}/jour, écart {prog['ecart']})"
        return f"Preset « {prog.get('preset_nom', '')} »"

    def _rafraichir_table(self, selection=None):
        self._campagnes.sort(key=lambda c: c['date_debut'])
        self.table_camp.setRowCount(len(self._campagnes))
        now = datetime.now()
        for r, c in enumerate(self._campagnes):
            vals = [nom_campagne(c),
                    c['date_debut'].strftime('%d/%m/%Y %H:%M'),
                    c['date_fin'].strftime('%d/%m/%Y %H:%M'),
                    str(c['nbr_diff']) if c.get('nbr_diff') else '—',
                    self._texte_prog(c)]
            for col, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c['date_fin'] < now:
                    item.setForeground(QBrush(QColor(COULEUR_EXPIREE[1])))
                elif c['date_debut'] > now:
                    item.setForeground(QBrush(QColor(COULEUR_FUTURE[1])))
                self.table_camp.setItem(r, col, item)
        if selection is not None and selection in self._campagnes:
            self.table_camp.selectRow(self._campagnes.index(selection))

    def _campagne_selectionnee(self):
        row = self.table_camp.currentRow()
        if 0 <= row < len(self._campagnes):
            return self._campagnes[row]
        return None

    def _ajouter_campagne(self):
        dlg = DialogCampagne(self, autres=self._campagnes, presets=self._presets)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        c = dlg.get_data()
        c.update(id=None, modifiee=True)
        self._campagnes.append(c)
        self._rafraichir_table(selection=c)

    def _modifier_campagne(self, *_):
        c = self._campagne_selectionnee()
        if c is None:
            return
        autres = [x for x in self._campagnes if x is not c]
        dlg = DialogCampagne(self, campagne=c, autres=autres, presets=self._presets,
                             existante=c.get('id') is not None)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        c.update(dlg.get_data())
        c['modifiee'] = True
        self._rafraichir_table(selection=c)

    def _supprimer_campagne(self):
        c = self._campagne_selectionnee()
        if c is None:
            return
        if QMessageBox.question(
                self, "Supprimer la campagne",
                f"Supprimer la campagne :\n{libelle_campagne(c)} ?\n\n"
                "Ses diffusions seront retirées du planning à la validation.",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if c.get('id') is not None:
            self._supprimees.append(c['id'])
        self._campagnes.remove(c)
        self._rafraichir_table()

    # ── Fichier / durée ──

    def _parcourir(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir un fichier audio", "",
            "Fichiers audio (*.mp3 *.wav *.MP3 *.WAV);;Tous (*.*)")
        if path:
            self.edit_fichier.setText(path)
            self._detecter_duree(path)
            # Description = nom du fichier si le champ est vide
            if not self.edit_desc.text().strip():
                nom = os.path.splitext(os.path.basename(path))[0]
                self.edit_desc.setText(nom)

    def _detecter_duree(self, path):
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            snd = pygame.mixer.Sound(path)
            duree = round(snd.get_length(), 2)
            self.edit_duree.setText(str(duree))
            self.edit_duree.setStyleSheet("background-color: #d4edda;")
        except Exception:
            self.edit_duree.setStyleSheet("background-color: #fff3cd;")
            self.edit_duree.setPlaceholderText("Détection échouée — saisir manuellement")

    def _validate(self):
        if not self.edit_desc.text().strip():
            QMessageBox.warning(self, "Champ manquant", "La description est obligatoire.")
            return
        duree_txt = self.edit_duree.text().replace(',', '.')
        if duree_txt:
            try:
                float(duree_txt)
            except ValueError:
                QMessageBox.warning(self, "Valeur invalide",
                    "La durée doit être un nombre (ex: 30 ou 30.5).")
                return
        if not self._campagnes:
            if QMessageBox.question(
                    self, "Aucune campagne",
                    "Cette publicité n'a aucune campagne : elle ne pourra pas "
                    "être diffusée.\n\nEnregistrer quand même ?",
                    QMessageBox.StandardButton.Yes |
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    def get_data(self):
        duree_txt = self.edit_duree.text().replace(',', '.')
        duree = float(duree_txt) if duree_txt else 0.0
        return {
            'description': self.edit_desc.text().strip(),
            'client':      self.edit_client.text().strip(),
            'duree':       duree,
            'fichier':     self.edit_fichier.text().strip(),
            'campagnes':   self._campagnes,
            'supprimees':  self._supprimees,
        }


# ═══════════════════════════════════════════════
#  DIALOGUE : GESTION DES PRESETS
# ═══════════════════════════════════════════════

class DialogPresets(QDialog):
    """Fenêtre de gestion des presets de programmation."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Gestion des presets")
        self.setMinimumSize(720, 480)
        self._preset_id = None   # preset courant
        self._build_ui()
        self._load_presets()
        self._build_grille()

    def _build_ui(self):
        main = QHBoxLayout(self)

        # ── Panneau gauche : liste des presets ──
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Presets</b>"))
        self.list_presets = QListWidget()
        self.list_presets.setFixedWidth(180)
        self.list_presets.currentRowChanged.connect(self._on_preset_selected)
        left.addWidget(self.list_presets, 1)

        btn_nouveau   = QPushButton("➕ Nouveau")
        btn_renommer  = QPushButton("✏️ Renommer")
        btn_supprimer = QPushButton("🗑 Supprimer")
        btn_nouveau.clicked.connect(self._nouveau_preset)
        btn_renommer.clicked.connect(self._renommer_preset)
        btn_supprimer.clicked.connect(self._supprimer_preset)
        left.addWidget(btn_nouveau)
        left.addWidget(btn_renommer)
        left.addWidget(btn_supprimer)
        main.addLayout(left)

        # ── Panneau droit : grille heure × jour ──
        right = QVBoxLayout()
        self.lbl_preset = QLabel("Sélectionnez ou créez un preset")
        self.lbl_preset.setStyleSheet("font-weight: bold; font-size: 11px;")
        right.addWidget(self.lbl_preset)

        btns_row = QHBoxLayout()
        btn_tout  = QPushButton("✅ Tout cocher")
        btn_rien  = QPushButton("☐ Tout décocher")
        btn_tout.clicked.connect(self._tout_cocher)
        btn_rien.clicked.connect(self._tout_decocher)
        btns_row.addWidget(btn_tout)
        btns_row.addWidget(btn_rien)
        btns_row.addStretch()
        right.addLayout(btns_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grille_widget = QWidget()
        self.grille_layout = QGridLayout(self.grille_widget)
        self.grille_layout.setSpacing(2)
        scroll.setWidget(self.grille_widget)
        right.addWidget(scroll, 1)

        btn_save = QPushButton("💾 Enregistrer les modifications")
        btn_save.setStyleSheet(
            "font-weight: bold; background-color: #1a1a2e; color: white; padding: 5px;")
        btn_save.clicked.connect(self._enregistrer)
        right.addWidget(btn_save)

        main.addLayout(right, 1)

        # Stockage des checkboxes : {(heure, jour): QCheckBox}
        self._checkboxes = {}

    def _build_grille(self):
        """(Re)construit la grille heure × jour avec les heures types actuelles."""
        while self.grille_layout.count():
            item = self.grille_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._checkboxes.clear()

        heures = self.db.get_heures_types()

        for c, jour in enumerate(JOURS_NOMS, 1):
            lbl = QLabel(jour[:3])   # Lun, Mar, Mer…
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("font-weight: bold; font-size: 9px;")
            self.grille_layout.addWidget(lbl, 0, c)

        for r, heure in enumerate(heures, 1):
            lbl_h = QLabel(heure)
            lbl_h.setStyleSheet("font-size: 9px;")
            self.grille_layout.addWidget(lbl_h, r, 0)
            for c, col in enumerate(JOURS_COLS, 1):
                cb = QCheckBox()
                cb.setEnabled(self._preset_id is not None)
                self.grille_layout.addWidget(cb, r, c,
                    Qt.AlignmentFlag.AlignCenter)
                self._checkboxes[(heure, col)] = cb

    def _load_presets(self):
        self.list_presets.clear()
        for p in self.db.get_all_presets():
            item = QListWidgetItem(p['nom'])
            item.setData(Qt.ItemDataRole.UserRole, p['id'])
            self.list_presets.addItem(item)

    def _on_preset_selected(self, row):
        if row < 0:
            self._preset_id = None
            self.lbl_preset.setText("Sélectionnez ou créez un preset")
            self._build_grille()
            return
        item = self.list_presets.item(row)
        self._preset_id = item.data(Qt.ItemDataRole.UserRole)
        self.lbl_preset.setText(f"Preset : {item.text()}")
        self._build_grille()
        slots = self.db.get_preset_slots(self._preset_id)
        actifs = {(s['heure'], s['jour']) for s in slots}
        for (heure, jour), cb in self._checkboxes.items():
            cb.setChecked((heure, jour) in actifs)
            cb.setEnabled(True)

    def _nouveau_preset(self):
        nom, ok = QInputDialog.getText(self, "Nouveau preset", "Nom du preset :")
        if not ok or not nom.strip():
            return
        pid = self.db.add_preset(nom.strip())
        self._load_presets()
        for i in range(self.list_presets.count()):
            if self.list_presets.item(i).data(Qt.ItemDataRole.UserRole) == pid:
                self.list_presets.setCurrentRow(i)
                break

    def _renommer_preset(self):
        row = self.list_presets.currentRow()
        if row < 0:
            return
        item = self.list_presets.item(row)
        nom, ok = QInputDialog.getText(self, "Renommer", "Nouveau nom :",
                                        text=item.text())
        if not ok or not nom.strip():
            return
        self.db.rename_preset(self._preset_id, nom.strip())
        self._load_presets()
        for i in range(self.list_presets.count()):
            if self.list_presets.item(i).data(Qt.ItemDataRole.UserRole) == self._preset_id:
                self.list_presets.setCurrentRow(i)
                break

    def _supprimer_preset(self):
        row = self.list_presets.currentRow()
        if row < 0:
            return
        nom = self.list_presets.item(row).text()
        if QMessageBox.question(
                self, "Confirmer",
                f"Supprimer le preset \"{nom}\" ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.delete_preset(self._preset_id)
        self._preset_id = None
        self._load_presets()
        self._build_grille()

    def _tout_cocher(self):
        for cb in self._checkboxes.values():
            if cb.isEnabled():
                cb.setChecked(True)

    def _tout_decocher(self):
        for cb in self._checkboxes.values():
            if cb.isEnabled():
                cb.setChecked(False)

    def _enregistrer(self):
        if self._preset_id is None:
            QMessageBox.information(self, "Aucun preset",
                "Sélectionnez ou créez un preset avant d'enregistrer.")
            return
        slots = [(heure, jour)
                 for (heure, jour), cb in self._checkboxes.items()
                 if cb.isChecked()]
        self.db.set_preset_slots(self._preset_id, slots)
        QMessageBox.information(self, "Enregistré",
            f"{len(slots)} créneau(x) enregistré(s).")


# ═══════════════════════════════════════════════
#  DIALOGUE : AJOUTER UNE HEURE TYPE
# ═══════════════════════════════════════════════

class DialogHeure(QDialog):
    def __init__(self, parent=None, heure_actuelle=None):
        super().__init__(parent)
        self.setWindowTitle(
            "Modifier l'heure type" if heure_actuelle else "Nouvelle heure type")
        layout = QFormLayout(self)
        self.edit_heure = QLineEdit()
        self.edit_heure.setMaxLength(5)
        self.edit_heure.setPlaceholderText("ex: 08:00")
        if heure_actuelle:
            self.edit_heure.setText(heure_actuelle)
        layout.addRow("Heure (HH:MM) :", self.edit_heure)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _validate(self):
        h = self.edit_heure.text().strip()
        if not re.match(r'^([01]\d|2[0-3]):[0-5]\d$', h):
            QMessageBox.warning(self, "Format invalide",
                "L'heure doit être au format HH:MM (ex: 08:00).")
            return
        self.accept()

    def get_heure(self):
        return self.edit_heure.text().strip()


# ═══════════════════════════════════════════════
#  LECTEUR AUDIO
# ═══════════════════════════════════════════════

class AudioPlayer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._duration  = 0
        self._fichier   = ''
        self._timer     = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._update_progress)
        self._init_pygame()
        self._build_ui()

    def _init_pygame(self):
        try:
            import pygame
            pygame.mixer.init()
            self._pygame    = pygame
            self._pygame_ok = True
        except Exception:
            self._pygame_ok = False

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.btn_play = QPushButton("▶ Écouter")
        self.btn_stop = QPushButton("■ Arrêter")
        self.btn_stop.setEnabled(False)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(14)
        layout.addWidget(self.btn_play)
        layout.addWidget(self.btn_stop)
        layout.addWidget(self.progress, 1)
        self.btn_play.clicked.connect(self.play)
        self.btn_stop.clicked.connect(self.stop)

    def set_file(self, path):
        self._fichier  = path
        self._duration = 0
        self.progress.setValue(0)
        if not path or not os.path.exists(path):
            self.btn_play.setEnabled(False)
            return
        self.btn_play.setEnabled(True)
        if self._pygame_ok:
            try:
                snd = self._pygame.mixer.Sound(path)
                self._duration = int(snd.get_length() * 1000)
                self.progress.setMaximum(max(self._duration, 1))
            except Exception:
                self._duration = 0

    def play(self):
        if not self._pygame_ok or not self._fichier:
            return
        try:
            self._pygame.mixer.music.load(self._fichier)
            self._pygame.mixer.music.play()
            self.btn_play.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self._start_time = self._pygame.time.get_ticks()
            self._timer.start()
        except Exception as e:
            QMessageBox.warning(self, "Lecture impossible", str(e))

    def stop(self):
        if self._pygame_ok:
            try:
                self._pygame.mixer.music.stop()
            except Exception:
                pass
        self._timer.stop()
        self.progress.setValue(0)
        self.btn_play.setEnabled(bool(self._fichier) and os.path.exists(self._fichier))
        self.btn_stop.setEnabled(False)

    def _update_progress(self):
        if not self._pygame_ok:
            return
        if not self._pygame.mixer.music.get_busy():
            self._timer.stop()
            self.progress.setValue(0)
            self.btn_play.setEnabled(True)
            self.btn_stop.setEnabled(False)
            return
        elapsed = self._pygame.time.get_ticks() - self._start_time
        self.progress.setValue(min(elapsed, self._duration))


# ═══════════════════════════════════════════════
#  TABLES AVEC GLISSER-DÉPOSER
# ═══════════════════════════════════════════════

class CataloguePubsTable(QTableWidget):
    """QTableWidget avec gestion du drag depuis le catalogue."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._press_pos = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & Qt.MouseButton.LeftButton) or self._press_pos is None:
            return
        # Ne démarrer le glisser qu'au-delà de la distance système
        distance = (event.position().toPoint() - self._press_pos).manhattanLength()
        if distance < QApplication.startDragDistance():
            return
        row = self.currentRow()
        if row < 0:
            return
        item = self.item(row, 0)   # colonne N°
        if item is None or not item.text().strip():
            return
        self._press_pos = None
        mime = QMimeData()
        mime.setText(item.text().strip())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class PlanningTable(QTableWidget):
    """QTableWidget avec gestion du drop depuis le catalogue."""

    def __init__(self, main_window, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._mw = main_window

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if not event.mimeData().hasText():
            event.ignore()
            return
        numero = event.mimeData().text()
        pos = event.position().toPoint()
        row = self.rowAt(pos.y())
        col = self.columnAt(pos.x())
        if row < 0 or col <= 0:   # col 0 = colonne heure
            event.ignore()
            return
        self._mw._drop_pub_sur_ecran(numero, row, col)
        event.acceptProposedAction()


# ═══════════════════════════════════════════════
#  FENÊTRE PRINCIPALE
# ═══════════════════════════════════════════════

ROLE_ECRAN   = Qt.ItemDataRole.UserRole        # contenu brut de l'écran
ROLE_DATE    = Qt.ItemDataRole.UserRole + 1    # date de la cellule
ROLE_ACTIVES = Qt.ItemDataRole.UserRole + 2    # pubs réellement diffusables


class MainWindow(QMainWindow):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.setWindowTitle("Gestion des publicités")
        self.setMinimumSize(1200, 750)

        # État interne
        self._pub_selectionnee = ''   # numéro 3 chars
        self._ecran_copie      = ''
        self._semaine_offset   = 0    # 0 = semaine courante
        self._campagnes        = {}   # {numero: [campagne, …]}
        self._cache_durees     = {}   # {chemin: (mtime, durée)}

        # Connexion Radio DJ
        self.radiodj = RadioDJDatabase()
        self._connect_radiodj()

        self._build_ui()
        self._load_pubs()
        self._load_planning()
        self._load_jingles()
        self._update_status()

    # ── Construction de l'interface ─────────────

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # ── Panneau gauche : catalogue ──────────
        left = QGroupBox("Catalogue des publicités")
        left.setMinimumWidth(650)
        ll = QVBoxLayout(left)

        self.table_pubs = CataloguePubsTable()
        self.table_pubs.setColumnCount(7)
        self.table_pubs.setHorizontalHeaderLabels(
            ["N°", "Type Client", "Description", "Durée (s)",
             "Campagne", "Début", "Fin"])
        self.table_pubs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_pubs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_pubs.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch)
        self.table_pubs.setColumnWidth(0, 35)
        self.table_pubs.setColumnWidth(1, 100)
        self.table_pubs.setColumnWidth(3, 65)
        self.table_pubs.setColumnWidth(4, 120)
        self.table_pubs.setColumnWidth(5, 110)
        self.table_pubs.setColumnWidth(6, 110)
        self.table_pubs.currentCellChanged.connect(
            lambda r, c, pr, pc: self._on_pub_selected(r))
        self.table_pubs.doubleClicked.connect(self._modifier_pub)
        self.table_pubs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_pubs.customContextMenuRequested.connect(self._menu_contextuel_pub)
        self.table_pubs.setDragEnabled(True)
        self.table_pubs.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        ll.addWidget(self.table_pubs)

        legende = QLabel(
            "  🔵 Pas encore active   🔴 Expirée (barrée)   "
            "⚪ Aucune campagne   ⬜ Active      "
            "(+n) = autres campagnes")
        legende.setStyleSheet("font-size: 10px; color: #555;")
        ll.addWidget(legende)

        self.lbl_pub_count = QLabel("")
        self.lbl_pub_count.setAlignment(Qt.AlignmentFlag.AlignRight)
        ll.addWidget(self.lbl_pub_count)

        self.edit_pub_info = QLineEdit()
        self.edit_pub_info.setReadOnly(True)
        self.edit_pub_info.setPlaceholderText("Pub sélectionnée")
        ll.addWidget(self.edit_pub_info)

        self.audio_player = AudioPlayer()
        ll.addWidget(self.audio_player)

        grp_cat = QGroupBox("Actions catalogue")
        cat_grid = QGridLayout(grp_cat)
        self.btn_ajout_pub     = QPushButton("➕ Ajouter")
        self.btn_modif_pub     = QPushButton("✏️ Modifier / campagnes")
        self.btn_suppr_pub     = QPushButton("🗑 Supprimer")
        self.btn_suppr_pub_son = QPushButton("🗑 Supprimer + son")
        self.btn_ajout_pub.clicked.connect(self._ajouter_pub)
        self.btn_modif_pub.clicked.connect(self._modifier_pub)
        self.btn_suppr_pub.clicked.connect(
            lambda: self._supprimer_pub(avec_fichier=False))
        self.btn_suppr_pub_son.clicked.connect(
            lambda: self._supprimer_pub(avec_fichier=True))
        cat_grid.addWidget(self.btn_ajout_pub,     0, 0)
        cat_grid.addWidget(self.btn_modif_pub,     0, 1)
        cat_grid.addWidget(self.btn_suppr_pub,     1, 0)
        cat_grid.addWidget(self.btn_suppr_pub_son, 1, 1)
        ll.addWidget(grp_cat)

        # ── Décro / Extro pub ──
        grp_jingles = QGroupBox("Décro / Extro pub")
        jingles_layout = QVBoxLayout(grp_jingles)

        decro_row = QHBoxLayout()
        lbl_decro = QLabel("Décro :")
        lbl_decro.setFixedWidth(45)
        self.edit_decro = QLineEdit()
        self.edit_decro.setPlaceholderText("Chemin du fichier décro pub…")
        self.edit_decro.setReadOnly(True)
        btn_decro = QPushButton("📂")
        btn_decro.setFixedWidth(30)
        btn_decro.setToolTip("Choisir le fichier décro pub")
        btn_decro.clicked.connect(self._choisir_decro)
        self.btn_play_decro = QPushButton("▶")
        self.btn_play_decro.setFixedWidth(26)
        self.btn_play_decro.setToolTip("Écouter le décro pub")
        self.btn_play_decro.clicked.connect(self._ecouter_decro)
        btn_clear_decro = QPushButton("✕")
        btn_clear_decro.setFixedWidth(24)
        btn_clear_decro.setToolTip("Effacer le décro pub")
        btn_clear_decro.clicked.connect(self._effacer_decro)
        decro_row.addWidget(lbl_decro)
        decro_row.addWidget(self.edit_decro, 1)
        decro_row.addWidget(btn_decro)
        decro_row.addWidget(self.btn_play_decro)
        decro_row.addWidget(btn_clear_decro)
        jingles_layout.addLayout(decro_row)

        extro_row = QHBoxLayout()
        lbl_extro = QLabel("Extro :")
        lbl_extro.setFixedWidth(45)
        self.edit_extro = QLineEdit()
        self.edit_extro.setPlaceholderText("Chemin du fichier extro pub…")
        self.edit_extro.setReadOnly(True)
        btn_extro = QPushButton("📂")
        btn_extro.setFixedWidth(30)
        btn_extro.setToolTip("Choisir le fichier extro pub")
        btn_extro.clicked.connect(self._choisir_extro)
        self.btn_play_extro = QPushButton("▶")
        self.btn_play_extro.setFixedWidth(26)
        self.btn_play_extro.setToolTip("Écouter l'extro pub")
        self.btn_play_extro.clicked.connect(self._ecouter_extro)
        btn_clear_extro = QPushButton("✕")
        btn_clear_extro.setFixedWidth(24)
        btn_clear_extro.setToolTip("Effacer l'extro pub")
        btn_clear_extro.clicked.connect(self._effacer_extro)
        extro_row.addWidget(lbl_extro)
        extro_row.addWidget(self.edit_extro, 1)
        extro_row.addWidget(btn_extro)
        extro_row.addWidget(self.btn_play_extro)
        extro_row.addWidget(btn_clear_extro)
        jingles_layout.addLayout(extro_row)

        self.btn_appliquer_jingles = QPushButton(
            "▶ Appliquer décro/extro à tous les écrans non vides")
        self.btn_appliquer_jingles.setStyleSheet(
            "font-weight: bold; background-color: #1a1a2e; color: white; padding: 4px;")
        self.btn_appliquer_jingles.clicked.connect(lambda: self._appliquer_jingles())
        jingles_layout.addWidget(self.btn_appliquer_jingles)

        self.btn_suppr_jingles = QPushButton(
            "✕ Supprimer décro/extro pub des écrans")
        self.btn_suppr_jingles.setStyleSheet("padding: 4px;")
        self.btn_suppr_jingles.clicked.connect(self._supprimer_jingles)
        jingles_layout.addWidget(self.btn_suppr_jingles)

        lbl_jingle_info = QLabel(
            "Le décro est placé en 1ère position, l'extro en dernière.\n"
            "Ils ne comptent pas dans la limite de pubs par écran.\n"
            "Appliqués aux écrans d'aujourd'hui et des jours suivants.")
        lbl_jingle_info.setStyleSheet(
            "color: gray; font-style: italic; font-size: 9px;")
        jingles_layout.addWidget(lbl_jingle_info)

        ll.addWidget(grp_jingles)

        # ── Panneau droit : planning ────────────
        right = QWidget()
        rl = QVBoxLayout(right)

        grp_planning = QGroupBox("Planning hebdomadaire")
        pl = QVBoxLayout(grp_planning)

        nav = QHBoxLayout()
        self.btn_sem_prec = QPushButton("◀ Semaine précédente")
        self.btn_sem_suiv = QPushButton("Semaine suivante ▶")
        self.btn_sem_today = QPushButton("Aujourd'hui")
        self.lbl_semaine  = QLabel("")
        self.lbl_semaine.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_semaine.setStyleSheet("font-weight: bold; font-size: 12px;")
        nav.addWidget(self.btn_sem_prec)
        nav.addWidget(self.btn_sem_today)
        nav.addWidget(self.lbl_semaine, 1)
        nav.addWidget(self.btn_sem_suiv)
        pl.addLayout(nav)

        self.btn_sem_prec.clicked.connect(self._semaine_precedente)
        self.btn_sem_suiv.clicked.connect(self._semaine_suivante)
        self.btn_sem_today.clicked.connect(self._semaine_aujourd_hui)

        self.table_planning = PlanningTable(self)
        self.table_planning.setColumnCount(8)
        self.table_planning.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectItems)
        self.table_planning.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_planning.setColumnWidth(0, 55)
        for c in range(1, 8):
            self.table_planning.setColumnWidth(c, 90)
        self.table_planning.cellClicked.connect(self._on_planning_cell_click)
        self.table_planning.currentCellChanged.connect(
            self._on_planning_cell_changed)
        self.table_planning.setAcceptDrops(True)
        self.table_planning.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.table_planning.viewport().setAcceptDrops(True)
        self.table_planning.setDropIndicatorShown(True)
        pl.addWidget(self.table_planning)

        btn_r1 = QHBoxLayout()
        self.btn_ajout_heure  = QPushButton("➕ Ajouter heure type")
        self.btn_modif_heure  = QPushButton("✏️ Modifier heure type")
        self.btn_suppr_heure  = QPushButton("🗑 Supprimer heure type")
        self.btn_vider_heure  = QPushButton("⬜ Vider heure type")
        self.btn_vider_ecran  = QPushButton("⬜ Vider cet écran")
        self.btn_vider_tout   = QPushButton("⬜⬜ Vider tous les écrans")
        for b in [self.btn_ajout_heure, self.btn_modif_heure,
                  self.btn_suppr_heure, self.btn_vider_heure,
                  self.btn_vider_ecran, self.btn_vider_tout]:
            btn_r1.addWidget(b)
        pl.addLayout(btn_r1)

        btn_r2 = QHBoxLayout()
        self.btn_copier_ecran = QPushButton("📋 Copier écran")
        self.chk_coller       = QCheckBox("Click = Coller")
        self.chk_coller.setEnabled(False)
        btn_r2.addWidget(self.btn_copier_ecran)
        btn_r2.addWidget(self.chk_coller)
        btn_r2.addStretch()
        pl.addLayout(btn_r2)

        grp_ecran = QGroupBox("Contenu de l'écran sélectionné")
        el = QHBoxLayout(grp_ecran)

        self.list_ecran = QListWidget()
        self.list_ecran.currentRowChanged.connect(self._on_ecran_item_selected)
        el.addWidget(self.list_ecran, 1)

        ctrl = QVBoxLayout()
        self.lbl_duree_ecran = QLabel("Durée : 0.00 sec")
        self.lbl_duree_ecran.setStyleSheet("font-weight: bold; color: navy;")
        self.btn_add_to_ecran   = QPushButton("➕ Ajouter pub sélectionnée")
        self.btn_del_from_ecran = QPushButton("➖ Retirer un exemplaire")
        self.btn_monter         = QPushButton("▲ Monter")
        self.btn_descendre      = QPushButton("▼ Descendre")
        ctrl.addWidget(self.lbl_duree_ecran)
        ctrl.addWidget(self.btn_add_to_ecran)
        ctrl.addWidget(self.btn_del_from_ecran)
        ctrl.addWidget(self.btn_monter)
        ctrl.addWidget(self.btn_descendre)
        ctrl.addStretch()
        el.addLayout(ctrl)

        splitter_vert = QSplitter(Qt.Orientation.Vertical)
        splitter_vert.addWidget(grp_planning)
        splitter_vert.addWidget(grp_ecran)
        splitter_vert.setStretchFactor(0, 2)
        splitter_vert.setStretchFactor(1, 1)
        splitter_vert.setSizes([500, 200])
        rl.addWidget(splitter_vert)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([460, 900])
        root.addWidget(splitter)

        self.btn_ajout_heure.clicked.connect(self._ajouter_heure)
        self.btn_modif_heure.clicked.connect(self._modifier_heure)
        self.btn_suppr_heure.clicked.connect(self._supprimer_heure)
        self.btn_vider_heure.clicked.connect(self._vider_heure)
        self.btn_vider_ecran.clicked.connect(self._vider_ecran)
        self.btn_vider_tout.clicked.connect(self._vider_tous_ecrans)
        self.btn_copier_ecran.clicked.connect(self._copier_ecran)
        self.btn_add_to_ecran.clicked.connect(self._ajouter_dans_ecran)
        self.btn_del_from_ecran.clicked.connect(self._retirer_de_ecran)
        self.btn_monter.clicked.connect(self._monter_pub)
        self.btn_descendre.clicked.connect(self._descendre_pub)

        menu = self.menuBar().addMenu("Fichier")
        menu.addAction("🔀 Mélanger les publicités").triggered.connect(
            self._melanger_publicites)
        menu.addSeparator()
        menu.addAction("💾 Sauvegarder la base de données…").triggered.connect(
            self._sauvegarder_base)
        menu.addAction("📂 Restaurer une sauvegarde…").triggered.connect(
            self._restaurer_base)
        menu.addSeparator()
        menu.addAction("Quitter").triggered.connect(self.close)

        menu_presets = self.menuBar().addMenu("Presets")
        menu_presets.addAction("⚙️ Gérer les presets…").triggered.connect(
            self._ouvrir_gestion_presets)

        self.statusBar().showMessage("Prêt")

    # ── Radio DJ ────────────────────────────────

    def _connect_radiodj(self):
        """Tente la connexion à Radio DJ. Silencieux si échec (avertissement différé)."""
        params = self.db.get_db_params()
        self.radiodj.connect(params['host'], params['port'],
                             params['user'], params['password'])

    def _radiodj_ajouter(self, path, duration, numero, description):
        try:
            self.radiodj.ajouter_song(path, duration, numero, description)
        except Exception as e:
            QMessageBox.warning(
                self, "Radio DJ — Avertissement",
                f"La publicité a été ajoutée dans Diffusique,\n"
                f"mais l'insertion dans Radio DJ a échoué :\n\n{e}\n\n"
                f"Vérifiez la section [radiodj] de config.ini.")

    def _radiodj_maj(self, path, duration, numero, description):
        try:
            self.radiodj.maj_song(path, duration, numero, description)
        except Exception as e:
            QMessageBox.warning(
                self, "Radio DJ — Avertissement",
                f"La publicité a été modifiée dans Diffusique,\n"
                f"mais la mise à jour dans Radio DJ a échoué :\n\n{e}\n\n"
                f"Vérifiez la section [radiodj] de config.ini.")

    def _radiodj_supprimer(self, numero):
        try:
            self.radiodj.supprimer_song(numero)
        except Exception as e:
            QMessageBox.warning(
                self, "Radio DJ — Avertissement",
                f"La publicité a été supprimée de Diffusique,\n"
                f"mais la suppression dans Radio DJ a échoué :\n\n{e}")

    # ── Campagnes ───────────────────────────────

    def _recharger_campagnes(self):
        self._campagnes = self.db.get_all_campagnes()

    def _pub_active(self, numero, jour, heure=None):
        """La pub a-t-elle une campagne qui couvre ce jour (et cette heure) ?"""
        return any(campagne_couvre(c, jour, heure)
                   for c in self._campagnes.get(numero, []))

    # ── Données ─────────────────────────────────

    def _load_pubs(self):
        self._recharger_campagnes()
        self.table_pubs.setRowCount(0)
        pubs = self.db.get_all_pubs()
        self.table_pubs.setRowCount(len(pubs))
        now = datetime.now()
        for row, pub in enumerate(pubs):
            camps  = self._campagnes.get(pub['numero'], [])
            statut = statut_campagnes(camps, now)
            ref    = campagne_de_reference(camps, now)
            camp_txt, fmt_debut, fmt_fin = '', '', ''
            if ref:
                camp_txt = nom_campagne(ref)
                if len(camps) > 1:
                    camp_txt += f"  (+{len(camps) - 1})"
                fmt_debut = ref['date_debut'].strftime('%d/%m/%Y %H:%M')
                fmt_fin   = ref['date_fin'].strftime('%d/%m/%Y %H:%M')
            tooltip = ("\n".join(libelle_campagne(c) for c in camps)
                       if camps else "Aucune campagne")
            vals = [
                pub['numero'],
                pub.get('client', '') or '',
                pub['description'],
                str(pub['duree']),
                camp_txt,
                fmt_debut,
                fmt_fin,
            ]
            for col, val in enumerate(vals):
                item = QTableWidgetItem(val)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                item.setToolTip(tooltip)
                couleurs = {'future': COULEUR_FUTURE, 'expiree': COULEUR_EXPIREE,
                            'aucune': COULEUR_AUCUNE}.get(statut)
                if couleurs:
                    item.setBackground(QBrush(QColor(couleurs[0])))
                    item.setForeground(QBrush(QColor(couleurs[1])))
                if statut == 'expiree':
                    f = item.font(); f.setStrikeOut(True); item.setFont(f)
                self.table_pubs.setItem(row, col, item)
        self.lbl_pub_count.setText(
            f"Pub {self.table_pubs.currentRow()+1} de {len(pubs)}")

    def _selectionner_pub(self, numero):
        for r in range(self.table_pubs.rowCount()):
            if self._item_text(self.table_pubs, r, 0) == numero:
                self.table_pubs.setCurrentCell(r, 0)
                return

    def _semaine_dates(self):
        """Retourne les 7 dates lun-dim de la semaine affichée."""
        today = datetime.now().date()
        lundi = (today - timedelta(days=today.weekday())
                 + timedelta(weeks=self._semaine_offset))
        return [lundi + timedelta(days=i) for i in range(7)]

    def _update_semaine_label(self):
        dates = self._semaine_dates()
        lundi, dimanche = dates[0], dates[6]
        label = (f"Semaine du {lundi.strftime('%d/%m/%Y')} "
                 f"au {dimanche.strftime('%d/%m/%Y')}")
        if self._semaine_offset == 0:
            label += "  ✅ semaine courante"
        self.lbl_semaine.setText(label)
        headers = ['Heure'] + [
            f"{JOURS_NOMS[i]}\n{dates[i].strftime('%d/%m')}"
            for i in range(7)]
        self.table_planning.setHorizontalHeaderLabels(headers)

    def _load_planning(self):
        self._update_semaine_label()
        sem_dates = self._semaine_dates()
        heures    = self.db.get_heures_types()

        ecrans = {}
        for row in self.db.get_all_planning(dates=sem_dates):
            ecrans[(row['heure'], as_date(row['date']))] = row['ecran']

        self.table_planning.setRowCount(len(heures))
        for r, heure in enumerate(heures):
            item_h = QTableWidgetItem(heure)
            item_h.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_planning.setItem(r, 0, item_h)
            for c, jour_date in enumerate(sem_dates, 1):
                item = QTableWidgetItem()
                self._remplir_cellule(item, heure, jour_date,
                                      ecrans.get((heure, jour_date), ''))
                self.table_planning.setItem(r, c, item)

    def _remplir_cellule(self, item, heure, jour, ecran):
        """Met à jour texte, données et couleur d'une cellule du planning.
        Le contenu brut de l'écran est conservé (ROLE_ECRAN) : les pubs
        hors campagne ne sont jamais effacées en silence."""
        pubs    = codes_pubs(ecran)
        actives = [p for p in pubs if self._pub_active(p, jour, heure)]
        n, n_hors = len(actives), len(pubs) - len(actives)
        if n:
            texte = f"{n} pub{'s' if n > 1 else ''}" + ("  ⚠" if n_hors else '')
        elif n_hors:
            texte = "hors camp."
        else:
            texte = ''
        item.setText(texte)
        item.setData(ROLE_ECRAN, ecran or '')
        item.setData(ROLE_DATE, jour)
        item.setData(ROLE_ACTIVES, ''.join(actives))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setToolTip(
            f"{n_hors} publicité(s) hors campagne à cette date/heure : "
            "elles ne seront pas diffusées." if n_hors else '')
        self._colorer_cellule(item)

    def _colorer_cellule(self, item):
        ecran   = item.data(ROLE_ECRAN) or ''
        actives = decouper(item.data(ROLE_ACTIVES) or '')
        if not codes_pubs(ecran):
            fond, texte = 'white', 'black'
        elif not actives:
            fond, texte = '#eeeeee', '#888888'
        elif self._pub_selectionnee and self._pub_selectionnee in actives:
            fond, texte = '#1a1a2e', 'white'
        else:
            fond, texte = '#c8f0c8', 'black'
        item.setBackground(QBrush(QColor(fond)))
        item.setForeground(QBrush(QColor(texte)))

    def _refresh_planning_colors(self):
        """Recolorie uniquement sans recharger depuis la DB."""
        for r in range(self.table_planning.rowCount()):
            for c in range(1, 8):
                item = self.table_planning.item(r, c)
                if item:
                    self._colorer_cellule(item)

    # ── Navigation semaine ───────────────────────

    def _semaine_precedente(self):
        self._semaine_offset -= 1
        self._load_planning()
        self._update_ecran_panel()

    def _semaine_suivante(self):
        self._semaine_offset += 1
        self._load_planning()
        self._update_ecran_panel()

    def _semaine_aujourd_hui(self):
        self._semaine_offset = 0
        self._load_planning()
        self._update_ecran_panel()

    # ── Sélection pub ────────────────────────────

    def _on_pub_selected(self, row):
        if row < 0 or row >= self.table_pubs.rowCount():
            return
        numero = self._item_text(self.table_pubs, row, 0)
        desc   = self._item_text(self.table_pubs, row, 2)
        pub    = self.db.get_pub(numero) if numero else None
        fich   = (pub.get('fichier', '') or '') if pub else ''

        self._pub_selectionnee = numero
        self.edit_pub_info.setText(f"{numero} - {desc}" if numero else "")
        self.audio_player.set_file(fich)
        self._refresh_planning_colors()
        self._update_ecran_panel()
        self.lbl_pub_count.setText(
            f"Pub {row+1} de {self.table_pubs.rowCount()}")

    def _current_pub_numero(self):
        row = self.table_pubs.currentRow()
        return self._item_text(self.table_pubs, row, 0) if row >= 0 else ''

    # ── Sélection planning ───────────────────────

    def _current_planning_row(self):
        row = self.table_planning.currentRow()
        heure = self._item_text(self.table_planning, row, 0) if row >= 0 else ''
        return row, heure

    def _current_planning_col(self):
        col = self.table_planning.currentColumn()
        return max(1, min(7, col)) if col >= 1 else 1

    def _current_ecran(self):
        """Retourne (heure, ecran_brut, date) de la cellule sélectionnée."""
        row_idx, heure = self._current_planning_row()
        if not heure:
            return '', '', None
        col  = self._current_planning_col()
        item = self.table_planning.item(row_idx, col)
        date = item.data(ROLE_DATE) if item else None
        if date is None:
            date = self._semaine_dates()[col - 1]
        ecran = (item.data(ROLE_ECRAN) if item else '') or ''
        return heure, ecran, date

    def _cellule_heure_date(self, row, col):
        heure = self._item_text(self.table_planning, row, 0)
        cell  = self.table_planning.item(row, col)
        date  = cell.data(ROLE_DATE) if cell else None
        if date is None:
            date = self._semaine_dates()[col - 1]
        return heure, date

    def _on_planning_cell_click(self, row, col):
        if col < 1:
            return
        if self.chk_coller.isChecked() and self._ecran_copie:
            self._coller_ecran(row, col)
        self._update_ecran_panel()

    def _on_planning_cell_changed(self, row, col, pr, pc):
        self._update_ecran_panel()

    # ── Panneau écran ────────────────────────────

    def _update_ecran_panel(self):
        heure, ecran, date = self._current_ecran()
        self.list_ecran.clear()
        if not ecran:
            self.lbl_duree_ecran.setText("Durée : 0.00 sec")
            self._update_ecran_buttons()
            return
        duree_totale = 0.0
        decro_path   = self.db.get_config('decro_path', '')
        extro_path   = self.db.get_config('extro_path', '')
        for code in decouper(ecran):
            if code == 'DEC':
                dur = self._duree_fichier(decro_path)
                duree_totale += dur
                self.list_ecran.addItem(
                    f"🎵 Décro pub ({dur:.1f}s)" if dur else "🎵 Décro pub")
            elif code == 'EXT':
                dur = self._duree_fichier(extro_path)
                duree_totale += dur
                self.list_ecran.addItem(
                    f"🎵 Extro pub ({dur:.1f}s)" if dur else "🎵 Extro pub")
            else:
                desc, duree = self.db.lookup_pub(code)
                texte = f"{code} - {desc}" if desc else code
                active = date is not None and self._pub_active(code, date, heure)
                if active:
                    duree_totale += duree
                else:
                    texte += "   ⚠ hors campagne (non diffusée)"
                it = QListWidgetItem(texte)
                if not active:
                    it.setForeground(QBrush(QColor('#888888')))
                    f = it.font(); f.setItalic(True); it.setFont(f)
                self.list_ecran.addItem(it)
        self.lbl_duree_ecran.setText(f"Durée : {duree_totale:.2f} sec")
        self._update_ecran_buttons()

    def _duree_fichier(self, path):
        """Durée en secondes d'un fichier audio (mise en cache), 0.0 si échec."""
        if not path:
            return 0.0
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return 0.0
        cache = self._cache_durees.get(path)
        if cache and cache[0] == mtime:
            return cache[1]
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            duree = pygame.mixer.Sound(path).get_length()
        except Exception:
            duree = 0.0
        self._cache_durees[path] = (mtime, duree)
        return duree

    def _update_ecran_buttons(self):
        heure, ecran, date = self._current_ecran()
        pub_numero  = self._current_pub_numero()
        codes       = decouper(ecran)
        pubs        = codes_pubs(ecran)
        exemplaires = pubs.count(pub_numero) if pub_numero else 0
        self.btn_add_to_ecran.setEnabled(
            bool(pub_numero) and bool(heure) and date is not None and
            exemplaires < MAX_EXEMPLAIRES and len(pubs) < MAX_PUBS_PAR_ECRAN)
        self.btn_del_from_ecran.setEnabled(
            bool(pub_numero) and exemplaires > 0)
        pos = self.list_ecran.currentRow()
        # Le décro reste en tête et l'extro en queue
        self.btn_monter.setEnabled(
            0 < pos < len(codes) and
            codes[pos] not in JINGLES and codes[pos - 1] not in JINGLES)
        self.btn_descendre.setEnabled(
            0 <= pos < len(codes) - 1 and
            codes[pos] not in JINGLES and codes[pos + 1] not in JINGLES)

    def _on_ecran_item_selected(self, idx):
        self._update_ecran_buttons()

    # ── Actions catalogue ────────────────────────

    def _ajouter_pub(self):
        if self.db.count_pubs() >= MAX_PUBS:
            QMessageBox.warning(self, "Limite atteinte",
                f"Maximum de {MAX_PUBS} publicités atteint.")
            return
        dlg = DialogPub(self, presets=self.db.get_all_presets())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data   = dlg.get_data()
        numero = self.db.next_numero()
        if not numero:
            QMessageBox.critical(self, "Erreur",
                "Impossible de générer un numéro.")
            return
        if not self.db.add_pub(numero, data['description'], data['duree'],
                               data['fichier'], data['client']):
            return
        if data.get('fichier'):
            self._radiodj_ajouter(
                data['fichier'], data['duree'], numero, data['description'])
        msg = self._enregistrer_campagnes(
            numero, data['client'], data['campagnes'], data['supprimees'], [])
        self._load_pubs()
        self._selectionner_pub(numero)
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Publicité {numero} ajoutée." + (f" {msg}" if msg else ''))

    def _modifier_pub(self, *_):
        row = self.table_pubs.currentRow()
        if row < 0:
            return
        numero = self._item_text(self.table_pubs, row, 0)
        pub    = self.db.get_pub(numero)
        if not pub:
            return
        originales = self.db.get_campagnes(numero)
        dlg = DialogPub(self, pub=pub, campagnes=originales,
                        presets=self.db.get_all_presets())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.get_data()
        self.db.update_pub(numero, data['description'], data['duree'],
                           data['fichier'], data['client'])

        # Synchronisation Radio DJ si le fichier ou la durée a changé
        ancien_fichier = (pub.get('fichier') or '').strip()
        ancienne_duree = float(pub.get('duree') or 0)
        if ((data['fichier'] or ancien_fichier) and
                (data['fichier'] != ancien_fichier or
                 abs(data['duree'] - ancienne_duree) > 0.001)):
            self._radiodj_maj(data['fichier'], data['duree'],
                              numero, data['description'])

        msg = self._enregistrer_campagnes(
            numero, data['client'], data['campagnes'], data['supprimees'],
            originales)
        self._load_pubs()
        self._selectionner_pub(numero)
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Publicité {numero} mise à jour." + (f" {msg}" if msg else ''))

    def _enregistrer_campagnes(self, numero, client, campagnes, supprimees,
                               originales):
        """Applique en base les changements de campagnes faits dans DialogPub :
          1. retire les diffusions qui ne sont plus couvertes par une campagne ;
          2. enregistre les campagnes (ajouts, modifications, suppressions) ;
          3. lance la programmation demandée pour chaque campagne.
        Retourne un résumé pour la barre d'état."""
        changement = bool(supprimees) or any(c.get('modifiee') for c in campagnes)
        if not changement:
            return ''
        messages = []
        with DialogPatience(self):
            # 1. Diffusions qui ne sont plus couvertes
            if originales:
                d0 = min(c['date_debut'] for c in originales).date()
                d1 = max(c['date_fin'] for c in originales).date()

                def plus_couverte(jour, heure):
                    avant = any(campagne_couvre(c, jour, heure) for c in originales)
                    apres = any(campagne_couvre(c, jour, heure) for c in campagnes)
                    return avant and not apres

                nb = self.db.retirer_pub_si(numero, d0, d1, plus_couverte)
                if nb:
                    messages.append(f"{nb} diffusion(s) hors campagne retirée(s).")

            # 2. Enregistrement
            for cid in supprimees:
                self.db.delete_campagne(cid)
            for c in campagnes:
                if c.get('id') is None:
                    c['id'] = self.db.add_campagne(
                        numero, c['libelle'], c['date_debut'], c['date_fin'],
                        c['nbr_diff'])
                elif c.get('modifiee'):
                    self.db.update_campagne(
                        c['id'], c['libelle'], c['date_debut'], c['date_fin'],
                        c['nbr_diff'])
            self._recharger_campagnes()

            # 3. Programmation
            for c in campagnes:
                prog = c.get('prog')
                if not prog:
                    continue
                if prog['mode'] == 'auto':
                    self.db.retirer_pub_si(
                        numero, c['date_debut'].date(), c['date_fin'].date(),
                        lambda j, h, c=c: campagne_couvre(c, j, h))
                    places = self._programmer_auto(
                        numero, client, c['nbr_diff'], prog['ecart'],
                        c['date_debut'], c['date_fin'])
                    messages.append(
                        f"« {nom_campagne(c)} » : {places} diffusion(s) programmée(s).")
                else:
                    ok, msg = self._appliquer_preset(
                        numero, prog['preset_id'], c['date_debut'], c['date_fin'])
                    messages.append(f"« {nom_campagne(c)} » : {msg}")
        return ' '.join(messages)

    def _programmer_auto(self, numero, client, nbr_diff, ecart,
                          date_debut, date_fin):
        """
        Répartit nbr_diff diffusions par jour de la pub sur chaque date
        de la plage date_debut→date_fin.
        Le premier jour, seules les heures à partir de l'heure de début sont
        candidates ; le dernier jour, seules celles jusqu'à l'heure de fin.
        """
        heures = self.db.get_heures_types()
        if not heures or nbr_diff <= 0:
            return 0
        camp = {'date_debut': date_debut, 'date_fin': date_fin}
        d0, d1 = date_debut.date(), date_fin.date()

        # Pubs du même client
        pubs_meme_client = set()
        if client:
            for p in self.db.get_all_pubs():
                if (p.get('client', '') or '').strip().lower() == client.strip().lower():
                    if p['numero'] != numero:
                        pubs_meme_client.add(p['numero'])

        # Tout le planning de la période en une seule requête
        cache = {(r['heure'], as_date(r['date'])): r['ecran'] or ''
                 for r in self.db.get_planning_range(d0, d1)}

        total_places = 0
        for jour_num, d in enumerate(jours_entre(d0, d1)):
            heures_jour = [h for h in heures if campagne_couvre(camp, d, h)]
            disponibles_avec_charge = []
            for h in heures_jour:
                pubs_ecran = codes_pubs(cache.get((h, d), ''))
                if (numero not in pubs_ecran
                        and len(pubs_ecran) < MAX_PUBS_PAR_ECRAN
                        and not (client and any(p in pubs_ecran
                                               for p in pubs_meme_client))):
                    disponibles_avec_charge.append((h, len(pubs_ecran)))
            if not disponibles_avec_charge:
                continue
            n_placer = min(nbr_diff, len(disponibles_avec_charge))
            selectionnees = self._selectionner_heures(
                disponibles_avec_charge, heures, n_placer, ecart, offset=jour_num)
            for heure in selectionnees[:n_placer]:
                nouveau = inserer_pub(cache.get((heure, d), ''), numero)
                cache[(heure, d)] = self.db.update_planning_cell(heure, d, nouveau)
                total_places += 1
        return total_places

    @staticmethod
    def _selectionner_heures(disponibles_avec_charge, toutes_heures, n_placer,
                              ecart, offset=0):
        """
        Sélectionne n_placer heures parmi les disponibles :
          1. réparties régulièrement sur la journée, avec un point de départ
             décalé chaque jour (offset) pour varier les écrans choisis ;
          2. en respectant un écart minimum (en nombre d'heures types) entre
             TOUTES les heures retenues ;
          3. si l'écart ne peut pas être respecté, on complète sans lui
             (en privilégiant les écrans les moins chargés).
        """
        if not disponibles_avec_charge or n_placer <= 0:
            return []
        charge = {h: c for h, c in disponibles_avec_charge}
        idx    = {h: i for i, h in enumerate(toutes_heures)}
        chrono = sorted(charge, key=lambda h: idx.get(h, 0))
        n_dispo  = len(chrono)
        n_placer = min(n_placer, n_dispo)
        pas      = n_dispo / n_placer
        start    = offset % n_dispo

        ideales = []
        for k in range(n_placer):
            h = chrono[int(start + k * pas) % n_dispo]
            if h not in ideales:
                ideales.append(h)

        if ecart <= 0:
            return ideales

        def compatible(h, selection):
            return all(abs(idx.get(h, 0) - idx.get(s, 0)) > ecart for s in selection)

        selection = []
        for h in ideales:
            if h not in selection and compatible(h, selection):
                selection.append(h)
                continue
            # Remplaçant le plus proche de l'heure idéale, puis le moins chargé
            remplacants = sorted(
                (x for x in chrono if x not in selection and compatible(x, selection)),
                key=lambda x: (abs(idx.get(x, 0) - idx.get(h, 0)), charge[x]))
            if remplacants:
                selection.append(remplacants[0])

        if len(selection) < n_placer:
            # Écart impossible à respecter : on complète sans lui
            for h in ideales + sorted(chrono, key=lambda x: charge[x]):
                if len(selection) >= n_placer:
                    break
                if h not in selection:
                    selection.append(h)
        return selection

    def _supprimer_pub(self, avec_fichier=False):
        row = self.table_pubs.currentRow()
        if row < 0:
            return
        numero = self._item_text(self.table_pubs, row, 0)
        desc   = self._item_text(self.table_pubs, row, 2)
        pub    = self.db.get_pub(numero)
        fich   = (pub.get('fichier', '') or '') if pub else ''
        msg    = (f"Supprimer '{desc}', ses campagnes ET son fichier sonore ?"
                  if avec_fichier else
                  f"Supprimer '{desc}' et ses campagnes (fichier son conservé) ?")
        if QMessageBox.question(
                self, "Confirmer", msg,
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if avec_fichier and fich and os.path.exists(fich):
            try:
                os.remove(fich)
            except OSError as e:
                QMessageBox.warning(self, "Fichier",
                    f"Impossible de supprimer le fichier :\n{e}")
        self.db.remove_pub_from_all_planning(numero)
        self.db.delete_pub(numero)
        self._radiodj_supprimer(numero)
        if self._pub_selectionnee == numero:
            self._pub_selectionnee = ''
        self._load_pubs()
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(f"Publicité {numero} supprimée.")

    # ── Actions planning ─────────────────────────

    def _ajouter_heure(self):
        dlg = DialogHeure(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        heure = dlg.get_heure()
        if heure in self.db.get_heures_types():
            QMessageBox.warning(self, "Doublon",
                f"L'heure type '{heure}' existe déjà.")
            return
        self.db.add_planning_heure(heure)
        self._load_planning()
        self.statusBar().showMessage(f"Heure type {heure} ajoutée.")

    def _modifier_heure(self):
        _, heure = self._current_planning_row()
        if not heure:
            QMessageBox.information(self, "Aucune sélection",
                "Veuillez sélectionner une heure type à modifier.")
            return
        dlg = DialogHeure(self, heure_actuelle=heure)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        nouvelle_heure = dlg.get_heure()
        if nouvelle_heure == heure:
            return
        if nouvelle_heure in self.db.get_heures_types():
            QMessageBox.warning(self, "Doublon",
                f"L'heure type '{nouvelle_heure}' existe déjà.")
            return
        self.db.rename_planning_heure(heure, nouvelle_heure)
        self._load_planning()
        for r in range(self.table_planning.rowCount()):
            if self._item_text(self.table_planning, r, 0) == nouvelle_heure:
                self.table_planning.setCurrentCell(r, 0)
                break
        self.statusBar().showMessage(
            f"Heure type '{heure}' renommée en '{nouvelle_heure}'.")

    def _supprimer_heure(self):
        _, heure = self._current_planning_row()
        if not heure:
            return
        if QMessageBox.question(
                self, "Confirmer",
                f"Supprimer l'heure type '{heure}' et tous ses écrans ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.delete_planning_heure(heure)
        self.db.delete_heure_from_presets(heure)
        self._load_planning()
        self._update_ecran_panel()

    def _vider_heure(self):
        _, heure = self._current_planning_row()
        if not heure:
            return
        if QMessageBox.question(
                self, "Confirmer",
                f"Vider tous les écrans de l'heure type '{heure}' (toutes les dates) ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.execute("DELETE FROM planning WHERE heure=%s", (heure,))
        self._load_planning()
        self._update_ecran_panel()

    def _vider_ecran(self):
        heure, ecran, date = self._current_ecran()
        if not heure or date is None:
            return
        self._ecrire_ecran(heure, date, '')
        self._update_ecran_panel()

    def _vider_tous_ecrans(self):
        if QMessageBox.question(
                self, "Confirmer",
                "Vider TOUS les écrans publicitaires (toutes les dates) ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.clear_all_planning()
        self._load_planning()
        self._update_ecran_panel()

    def _copier_ecran(self):
        heure, ecran, date = self._current_ecran()
        self._ecran_copie = ecran
        self.chk_coller.setEnabled(bool(ecran))
        if not ecran:
            self.chk_coller.setChecked(False)
        self.statusBar().showMessage(
            f"Écran copié ({len(codes_pubs(ecran))} pub(s)). "
            "Cochez 'Click = Coller' puis cliquez sur une cellule cible.")

    def _coller_ecran(self, row, col):
        """Remplace l'écran cible par l'écran copié. Les pubs dont aucune
        campagne ne couvre la date/heure cible sont ignorées."""
        heure, date = self._cellule_heure_date(row, col)
        if not heure:
            return
        gardes, ignores = [], []
        for code in decouper(self._ecran_copie):
            if code in JINGLES or self._pub_active(code, date, heure):
                gardes.append(code)
            else:
                ignores.append(code)
        self._ecrire_ecran(heure, date, ''.join(gardes))
        msg = f"Écran collé dans {heure} / {date:%d/%m/%Y}."
        if ignores:
            msg += (" Ignorée(s) car hors campagne à cette date/heure : "
                    + ', '.join(ignores) + ".")
        self.statusBar().showMessage(msg)

    def _controle_ajout(self, numero, heure, date, ecran):
        """Vérifie qu'on peut ajouter la pub dans l'écran.
        Retourne None si c'est possible, sinon le message d'erreur."""
        pubs = codes_pubs(ecran)
        if len(pubs) >= MAX_PUBS_PAR_ECRAN:
            return f"Écran plein : maximum {MAX_PUBS_PAR_ECRAN} publicités par écran."
        if pubs.count(numero) >= MAX_EXEMPLAIRES:
            return f"Maximum {MAX_EXEMPLAIRES} exemplaires d'une même pub par écran."
        if not self._pub_active(numero, date, heure):
            if not self._campagnes.get(numero):
                return "Cette publicité n'a aucune campagne."
            return (f"Aucune campagne de cette publicité ne couvre le "
                    f"{date:%d/%m/%Y} à {heure}.")
        pub = self.db.get_pub(numero)
        client = (pub.get('client', '') or '').strip().lower() if pub else ''
        if client:
            pubs_all = {p['numero']: p for p in self.db.get_all_pubs()}
            for code in pubs:
                other = pubs_all.get(code)
                if other and code != numero and \
                        (other.get('client', '') or '').strip().lower() == client:
                    return "Un spot de ce client est déjà dans cet écran."
        return None

    def _drop_pub_sur_ecran(self, numero, table_row, table_col):
        """Appelée par PlanningTable.dropEvent : ajoute 'numero' dans l'écran
        (table_row, table_col)."""
        heure, date = self._cellule_heure_date(table_row, table_col)
        if not heure:
            return
        ecran = self.db.get_ecran(heure, date)
        erreur = self._controle_ajout(numero, heure, date, ecran)
        if erreur:
            QMessageBox.warning(self, "Ajout impossible", erreur)
            return
        self._ecrire_ecran(heure, date, inserer_pub(ecran, numero))
        self.table_planning.setCurrentCell(table_row, table_col)
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Pub {numero} ajoutée dans l'écran {heure} / {date:%d/%m/%Y} "
            "par glisser-déposer.")

    def _ajouter_dans_ecran(self):
        pub_numero = self._current_pub_numero()
        heure, _, date = self._current_ecran()
        if not pub_numero or not heure or date is None:
            return
        ecran = self.db.get_ecran(heure, date)
        erreur = self._controle_ajout(pub_numero, heure, date, ecran)
        if erreur:
            QMessageBox.warning(self, "Ajout impossible", erreur)
            return
        self._ecrire_ecran(heure, date, inserer_pub(ecran, pub_numero))
        self._update_ecran_panel()

    def _retirer_de_ecran(self):
        pub_numero = self._current_pub_numero()
        heure, ecran, date = self._current_ecran()
        if not pub_numero or not heure or date is None:
            return
        codes = decouper(ecran)
        pos = self.list_ecran.currentRow()
        if 0 <= pos < len(codes) and codes[pos] == pub_numero:
            del codes[pos]                 # l'exemplaire sélectionné
        elif pub_numero in codes:
            codes.remove(pub_numero)       # sinon le premier
        else:
            return
        self._ecrire_ecran(heure, date, ''.join(codes))
        self._update_ecran_panel()

    def _deplacer_pub(self, sens):
        pos = self.list_ecran.currentRow()
        heure, ecran, date = self._current_ecran()
        codes = decouper(ecran)
        cible = pos + sens
        if not (0 <= pos < len(codes) and 0 <= cible < len(codes)):
            return
        if codes[pos] in JINGLES or codes[cible] in JINGLES:
            return
        codes[pos], codes[cible] = codes[cible], codes[pos]
        self._ecrire_ecran(heure, date, ''.join(codes))
        self._update_ecran_panel()
        self.list_ecran.setCurrentRow(cible)

    def _monter_pub(self):
        self._deplacer_pub(-1)

    def _descendre_pub(self):
        self._deplacer_pub(+1)

    def _ecrire_ecran(self, heure, date, nouveau):
        """Sauvegarde l'écran en DB et met à jour sa cellule si elle est affichée."""
        valeur = self.db.update_planning_cell(heure, date, nouveau)
        if valeur is False:
            return
        dates = self._semaine_dates()
        if date not in dates:
            return
        col = dates.index(date) + 1
        for r in range(self.table_planning.rowCount()):
            if self._item_text(self.table_planning, r, 0) == heure:
                item = self.table_planning.item(r, col)
                if item:
                    self._remplir_cellule(item, heure, date, valeur)
                break

    # ── Utilitaires ─────────────────────────────

    @staticmethod
    def _item_text(table, row, col):
        if row < 0:
            return ''
        item = table.item(row, col)
        return item.text() if item else ''

    # ── Décro / Extro ────────────────────────────

    def _load_jingles(self):
        decro = self.db.get_config('decro_path', '')
        extro = self.db.get_config('extro_path', '')
        self.edit_decro.setText(decro)
        self.edit_extro.setText(extro)
        self.btn_play_decro.setEnabled(bool(decro))
        self.btn_play_extro.setEnabled(bool(extro))

    def _choisir_decro(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir le fichier décro pub", "",
            "Fichiers audio (*.mp3 *.wav *.MP3 *.WAV);;Tous (*.*)")
        if path:
            self.edit_decro.setText(path)
            self.db.set_config('decro_path', path)
            self.btn_play_decro.setEnabled(True)
            self.statusBar().showMessage("Décro pub défini.")

    def _choisir_extro(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir le fichier extro pub", "",
            "Fichiers audio (*.mp3 *.wav *.MP3 *.WAV);;Tous (*.*)")
        if path:
            self.edit_extro.setText(path)
            self.db.set_config('extro_path', path)
            self.btn_play_extro.setEnabled(True)
            self.statusBar().showMessage("Extro pub défini.")

    def _effacer_decro(self):
        self.audio_player.stop()
        self.edit_decro.clear()
        self.db.set_config('decro_path', '')
        self.btn_play_decro.setEnabled(False)
        self.statusBar().showMessage("Décro pub effacé.")

    def _effacer_extro(self):
        self.audio_player.stop()
        self.edit_extro.clear()
        self.db.set_config('extro_path', '')
        self.btn_play_extro.setEnabled(False)
        self.statusBar().showMessage("Extro pub effacé.")

    def _ecouter_decro(self):
        path = self.edit_decro.text().strip()
        if not path:
            return
        self.audio_player.set_file(path)
        self.audio_player.play()

    def _ecouter_extro(self):
        path = self.edit_extro.text().strip()
        if not path:
            return
        self.audio_player.set_file(path)
        self.audio_player.play()

    def _appliquer_jingles(self, silencieux=False):
        """Place le décro en 1ère et l'extro en dernière position de chaque
        écran contenant au moins une pub, à partir d'aujourd'hui (l'historique
        n'est pas modifié). Retourne le nombre d'écrans modifiés."""
        decro = self.db.get_config('decro_path', '')
        extro = self.db.get_config('extro_path', '')
        if not decro and not extro:
            if not silencieux:
                QMessageBox.information(self, "Aucun jingle",
                    "Définissez d'abord un décro pub et/ou un extro pub.")
            return 0
        modif = 0
        for row in self.db.get_planning_depuis(datetime.now().date()):
            ecran = row['ecran'] or ''
            pubs  = codes_pubs(ecran)
            nouveau = (('DEC' if decro else '') + ''.join(pubs) +
                       ('EXT' if extro else '')) if pubs else ''
            if nouveau != ecran:
                self.db.update_planning_cell(row['heure'], row['date'], nouveau)
                modif += 1
        if not silencieux:
            self._load_planning()
            self._update_ecran_panel()
            self.statusBar().showMessage(
                f"Décro/Extro appliqués sur {modif} écran(s).")
        return modif

    def _supprimer_jingles(self):
        """Retire les marqueurs DEC et EXT des écrans à partir d'aujourd'hui."""
        modif = 0
        for row in self.db.get_planning_depuis(datetime.now().date()):
            ecran = row['ecran'] or ''
            nouveau = ''.join(codes_pubs(ecran))
            if nouveau != ecran:
                self.db.update_planning_cell(row['heure'], row['date'], nouveau)
                modif += 1
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Décro/Extro retirés de {modif} écran(s).")

    # ── Presets ──────────────────────────────────

    def _ouvrir_gestion_presets(self):
        dlg = DialogPresets(self.db, self)
        dlg.exec()

    def _appliquer_preset(self, numero, preset_id, date_debut, date_fin):
        """
        Déploie le preset sur chaque date de la plage, en respectant les heures
        de début/fin le premier et le dernier jour. Les diffusions existantes
        de la pub sur la période sont remplacées.
        """
        slots = self.db.get_preset_slots(preset_id)
        if not slots:
            return False, "Le preset sélectionné ne contient aucun créneau."
        camp = {'date_debut': date_debut, 'date_fin': date_fin}
        d0, d1 = date_debut.date(), date_fin.date()

        slots_par_jour = {}   # {weekday: [heure, …]}
        for s in slots:
            if s['jour'] in JOURS_COLS:
                slots_par_jour.setdefault(JOURS_COLS.index(s['jour']), []).append(s['heure'])

        pub = self.db.get_pub(numero)
        client = (pub.get('client', '') or '').strip().lower() if pub else ''
        pubs_meme_client = set()
        if client:
            for p in self.db.get_all_pubs():
                if (p.get('client', '') or '').strip().lower() == client:
                    if p['numero'] != numero:
                        pubs_meme_client.add(p['numero'])

        cache = {(r['heure'], as_date(r['date'])): r['ecran'] or ''
                 for r in self.db.get_planning_range(d0, d1)}

        cibles = [(heure, d)
                  for d in jours_entre(d0, d1)
                  for heure in sorted(slots_par_jour.get(d.weekday(), []))
                  if campagne_couvre(camp, d, heure)]
        if not cibles:
            return False, "Aucun créneau du preset ne tombe dans la période."

        # Vérification préalable (la pub elle-même sera remplacée)
        conflits, conflits_client = [], []
        for heure, d in cibles:
            pubs_ecran = [p for p in codes_pubs(cache.get((heure, d), '')) if p != numero]
            date_str = d.strftime('%d/%m/%Y')
            if len(pubs_ecran) >= MAX_PUBS_PAR_ECRAN:
                conflits.append(f"{heure} / {date_str} : écran plein "
                                f"({len(pubs_ecran)}/{MAX_PUBS_PAR_ECRAN})")
            elif client and any(p in pubs_ecran for p in pubs_meme_client):
                conflits_client.append(f"{heure} / {date_str}")

        if conflits:
            msg_conflits = "\n".join(f"  \u2022 {c}" for c in conflits[:15])
            if len(conflits) > 15:
                msg_conflits += f"\n  \u2026 et {len(conflits)-15} autre(s)"
            QMessageBox.warning(self, "Conflits détectés",
                f"Impossible d'appliquer le preset \u2014 {len(conflits)} conflit(s) :\n\n"
                f"{msg_conflits}\n\n"
                "Veuillez résoudre ces conflits avant d'appliquer le preset.")
            return False, "Application du preset annulée (conflits détectés)."

        if conflits_client:
            rep = QMessageBox.question(self, "Conflit client",
                "Un ou plusieurs écrans contiennent déjà une publicité de ce client.\n"
                "Souhaitez-vous continuer ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if rep != QMessageBox.StandardButton.Yes:
                return False, "Application du preset annulée."

        # Retirer les diffusions existantes de la pub sur la période
        for (h, d), ecran in list(cache.items()):
            if numero in decouper(ecran) and campagne_couvre(camp, d, h):
                cache[(h, d)] = self.db.update_planning_cell(
                    h, d, retirer_code(ecran, numero))

        places = 0
        for heure, d in cibles:
            nouveau = inserer_pub(cache.get((heure, d), ''), numero)
            cache[(heure, d)] = self.db.update_planning_cell(heure, d, nouveau)
            places += 1

        preset = self.db.get_preset(preset_id)
        nom = preset['nom'] if preset else str(preset_id)
        return True, f"Preset « {nom} » appliqué : {places} créneau(x) programmé(s)."

    # ── Sauvegarde / restauration ────────────────

    def _sauvegarder_base(self):
        """
        Génère un fichier .sql complet (CREATE TABLE + INSERT) via pymysql.
        Le fichier est nommé : dbname_YYYYMMDD_HHMMSS.sql
        """
        now        = datetime.now()
        db_name    = self.db.params['database'] if self.db.params else DB_NAME
        nom_defaut = f"{db_name}_{now.strftime('%Y%m%d_%H%M%S')}.sql"

        chemin, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer la sauvegarde",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), nom_defaut),
            "Fichiers SQL (*.sql);;Tous (*.*)")
        if not chemin:
            return

        try:
            with open(chemin, 'w', encoding='utf-8') as f:
                f.write("-- Sauvegarde Diffusique\n")
                f.write(f"-- Base    : {db_name}\n")
                f.write(f"-- Date    : {now.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"-- Serveur : {DB_HOST}:{DB_PORT}\n")
                f.write("\n")
                f.write(f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                        f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n")
                f.write(f"USE `{db_name}`;\n\n")
                f.write("SET FOREIGN_KEY_CHECKS = 0;\n\n")

                tables = self.db.execute("SHOW TABLES", fetch=True, lever=True) or []
                table_names = [list(t.values())[0] for t in tables]

                for table in table_names:
                    create = self.db.execute(
                        f"SHOW CREATE TABLE `{table}`", fetch=True, lever=True)
                    if create:
                        ddl = list(create[0].values())[1]
                        f.write(f"-- Table : {table}\n")
                        f.write(f"DROP TABLE IF EXISTS `{table}`;\n")
                        f.write(ddl + ";\n\n")

                    rows = self.db.execute(
                        f"SELECT * FROM `{table}`", fetch=True, lever=True) or []
                    if rows:
                        cols = ", ".join(f"`{c}`" for c in rows[0].keys())
                        f.write(f"INSERT INTO `{table}` ({cols}) VALUES\n")
                        lignes = []
                        for row in rows:
                            vals = []
                            for v in row.values():
                                if v is None:
                                    vals.append("NULL")
                                elif isinstance(v, (int, float)):
                                    vals.append(str(v))
                                else:
                                    s = str(v)
                                    s = s.replace("\\", "\\\\")
                                    s = s.replace("'",  "\\'")
                                    s = s.replace("\n", "\\n")
                                    s = s.replace("\r", "\\r")
                                    vals.append(f"'{s}'")
                            lignes.append("  (" + ", ".join(vals) + ")")
                        f.write(",\n".join(lignes) + ";\n\n")

                f.write("SET FOREIGN_KEY_CHECKS = 1;\n")

            QMessageBox.information(
                self, "Sauvegarde réussie",
                f"Base de données sauvegardée avec succès :\n{chemin}")
            self.statusBar().showMessage(f"Sauvegarde : {os.path.basename(chemin)}")

        except Exception as e:
            QMessageBox.critical(
                self, "Erreur de sauvegarde",
                f"La sauvegarde a échoué :\n\n{e}")

    def _restaurer_base(self):
        """
        Importe un fichier .sql pour restaurer la base de données.
        Les instructions sont exécutées une par une ; les erreurs sont
        regroupées dans un seul message final.
        """
        rep = QMessageBox.warning(
            self, "Restaurer une sauvegarde",
            "⚠️  ATTENTION\n\n"
            "Cette opération va remplacer toutes les données actuelles "
            "par celles contenues dans le fichier de sauvegarde.\n\n"
            "Les données non sauvegardées seront perdues définitivement.\n\n"
            "Voulez-vous continuer ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if rep != QMessageBox.StandardButton.Yes:
            return

        chemin, _ = QFileDialog.getOpenFileName(
            self, "Choisir le fichier de sauvegarde",
            os.path.dirname(os.path.abspath(__file__)),
            "Fichiers SQL (*.sql);;Tous (*.*)")
        if not chemin:
            return

        try:
            with open(chemin, 'r', encoding='utf-8') as f:
                sql_brut = f.read()

            instructions = []
            tampon = []
            for ligne in sql_brut.splitlines():
                ligne_strip = ligne.strip()
                if ligne_strip.startswith('--') or ligne_strip == '':
                    continue
                tampon.append(ligne)
                if ligne_strip.endswith(';'):
                    instruction = ' '.join(tampon).strip()
                    if instruction and instruction != ';':
                        instructions.append(instruction)
                    tampon = []

            if not instructions:
                QMessageBox.warning(self, "Fichier invalide",
                    "Aucune instruction SQL valide trouvée dans ce fichier.")
                return

            nb_ok   = 0
            erreurs = []
            with DialogPatience(self):
                for instr in instructions:
                    try:
                        self.db.execute(instr, lever=True)
                        nb_ok += 1
                    except MySQLError as e:
                        erreurs.append(f"{str(e)[:80]}…")

                # Sauvegarde antérieure aux campagnes : on repart des dates
                # de la fiche publicité restaurée.
                if not re.search(r'CREATE\s+TABLE\s+`?campagnes`?', sql_brut, re.I):
                    self.db.execute_silencieux("DROP TABLE IF EXISTS campagnes")
                    self.db.execute_silencieux(
                        "DELETE FROM config WHERE cle='migration_campagnes'")
                # Remet la structure à jour (migrations éventuelles)
                self.db.create_tables()

            self._load_pubs()
            self._load_planning()
            self._load_jingles()
            self._update_ecran_panel()

            if erreurs:
                detail = "\n".join(f"  • {e}" for e in erreurs[:10])
                if len(erreurs) > 10:
                    detail += f"\n  … et {len(erreurs)-10} autre(s)"
                QMessageBox.warning(
                    self, "Restauration partielle",
                    f"{nb_ok} instruction(s) exécutée(s), "
                    f"{len(erreurs)} erreur(s) :\n\n{detail}\n\n"
                    "La restauration peut être incomplète.")
            else:
                QMessageBox.information(
                    self, "Restauration réussie",
                    f"Base de données restaurée avec succès.\n"
                    f"{nb_ok} instruction(s) exécutée(s).")
            self.statusBar().showMessage(
                f"Restauration : {os.path.basename(chemin)} — {nb_ok} instruction(s)")

        except Exception as e:
            QMessageBox.critical(
                self, "Erreur de restauration",
                f"La restauration a échoué :\n\n{e}")

    def _melanger_publicites(self):
        """
        Mélange aléatoirement l'ordre des pubs dans chaque écran contenant
        au moins 2 publicités (à partir d'aujourd'hui), puis réapplique
        le décro/extro.
        """
        rep = QMessageBox.question(
            self, "Mélanger les publicités",
            "Cette action va mélanger aléatoirement l'ordre des publicités "
            "dans chaque écran (à partir d'aujourd'hui) contenant au moins 2 spots.\n\n"
            "Le décro et l'extro pub seront retirés puis réappliqués.\n\n"
            "Continuer ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if rep != QMessageBox.StandardButton.Yes:
            return

        nb_melanges = 0
        for row in self.db.get_planning_depuis(datetime.now().date()):
            ecran = row['ecran'] or ''
            pubs  = codes_pubs(ecran)
            if len(pubs) >= 2:
                random.shuffle(pubs)
                nb_melanges += 1
            nouveau = ''.join(pubs)
            if nouveau != ecran:
                self.db.update_planning_cell(row['heure'], row['date'], nouveau)

        self._appliquer_jingles(silencieux=True)
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Mélange effectué sur {nb_melanges} écran(s).")

    def _update_status(self):
        nb   = self.db.count_pubs()
        nb_h = len(self.db.get_heures_types())
        self.statusBar().showMessage(
            f"{nb} publicité(s) — {nb_h} heure(s) type")

    # ── Menu contextuel catalogue ────────────────

    def _menu_contextuel_pub(self, pos):
        row = self.table_pubs.rowAt(pos.y())
        if row < 0:
            return
        self.table_pubs.setCurrentCell(row, 0)
        menu = QMenu(self)
        action_rapport  = menu.addAction("📄 Générer rapport de diffusion d'une campagne (PDF)")
        action_effacer  = menu.addAction("🗑 Effacer toute la programmation de cette publicité")
        action = menu.exec(self.table_pubs.viewport().mapToGlobal(pos))
        if action == action_rapport:
            self._generer_rapport_pdf(row)
        elif action == action_effacer:
            self._effacer_programmation_pub(row)

    def _effacer_programmation_pub(self, row):
        numero = self._item_text(self.table_pubs, row, 0)
        desc   = self._item_text(self.table_pubs, row, 2)
        rep = QMessageBox.question(
            self, "Confirmer",
            f"Effacer toute la programmation de la publicité \"{desc}\" ({numero}) ?\n\n"
            "Cette action retirera la publicité de tous les écrans du planning "
            "(toutes campagnes confondues).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if rep != QMessageBox.StandardButton.Yes:
            return
        self.db.remove_pub_from_all_planning(numero)
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Programmation de la publicité {numero} effacée.")

    def _generer_rapport_pdf(self, row):
        """Génère et ouvre le rapport PDF de diffusion d'une campagne."""
        import subprocess

        numero = self._item_text(self.table_pubs, row, 0)
        pub    = self.db.get_pub(numero)
        if not pub:
            return
        camps = self.db.get_campagnes(numero)
        if not camps:
            QMessageBox.information(self, "Rapport de diffusion",
                "Cette publicité n'a aucune campagne.")
            return
        if len(camps) == 1:
            camp = camps[0]
        else:
            items = [libelle_campagne(c) for c in camps]
            ref = campagne_de_reference(camps)
            choix, ok = QInputDialog.getItem(
                self, "Rapport de diffusion", "Campagne :", items,
                camps.index(ref) if ref in camps else 0, False)
            if not ok:
                return
            camp = camps[items.index(choix)]

        def nettoyer(txt):
            return "".join(c if c.isalnum() or c in " _-" else "_" for c in txt).strip()

        default_name = (f"Rapport_{numero}_{nettoyer(pub.get('description', numero))}"
                        f"_{nettoyer(nom_campagne(camp))}.pdf")
        path, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le rapport", default_name, "PDF (*.pdf)")
        if not path:
            return

        try:
            self._creer_pdf_rapport(pub, camp, path)
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.call(["open", path])
            else:
                subprocess.call(["xdg-open", path])
            self.statusBar().showMessage(f"Rapport généré : {path}")
        except Exception as e:
            QMessageBox.critical(self, "Erreur PDF",
                f"Impossible de générer le rapport :\n{e}\n\n"
                "Vérifiez que reportlab est installé :\n"
                "pip install reportlab")

    def _diffusions_campagne(self, numero, camp):
        """[(date, heure, nb)] des diffusions de la pub couvertes par la campagne."""
        lignes = []
        for row in self.db.get_planning_range(camp['date_debut'].date(),
                                              camp['date_fin'].date()):
            jour = as_date(row['date'])
            nb = decouper(row['ecran']).count(numero)
            if nb and campagne_couvre(camp, jour, row['heure']):
                lignes.append((jour, row['heure'], nb))
        lignes.sort(key=lambda x: (x[0], x[1]))
        return lignes

    def _creer_pdf_rapport(self, pub, camp, path):
        """Construit le PDF du rapport de diffusion d'une campagne (reportlab)."""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                        Table, TableStyle, HRFlowable)
        from reportlab.lib.enums import TA_CENTER

        doc    = SimpleDocTemplate(path, pagesize=A4,
                                   topMargin=2*cm, bottomMargin=2*cm,
                                   leftMargin=2*cm, rightMargin=2*cm)
        story  = []

        titre_style = ParagraphStyle("titre",
            fontSize=16, fontName="Helvetica-Bold",
            spaceAfter=6, textColor=colors.HexColor("#1a1a2e"),
            alignment=TA_CENTER)
        sous_titre_style = ParagraphStyle("sous_titre",
            fontSize=10, fontName="Helvetica",
            spaceAfter=12, textColor=colors.grey,
            alignment=TA_CENTER)
        section_style = ParagraphStyle("section",
            fontSize=11, fontName="Helvetica-Bold",
            spaceBefore=14, spaceAfter=6,
            textColor=colors.HexColor("#1a1a2e"),
            borderPad=4)

        now = datetime.now()
        numero = pub["numero"]

        story.append(Paragraph("Rapport de diffusion", titre_style))
        story.append(Paragraph(
            f"Campagne « {nom_campagne(camp)} » — généré le "
            f"{now.strftime('%d/%m/%Y à %H:%M')}", sous_titre_style))
        story.append(HRFlowable(width="100%", thickness=1,
                                color=colors.HexColor("#1a1a2e")))
        story.append(Spacer(1, 12))

        info_style = TableStyle([
            ("FONTNAME",    (0,0), (0,-1), "Helvetica-Bold"),
            ("FONTNAME",    (1,0), (1,-1), "Helvetica"),
            ("FONTSIZE",    (0,0), (-1,-1), 9),
            ("TEXTCOLOR",   (0,0), (0,-1), colors.HexColor("#555555")),
            ("ROWBACKGROUNDS", (0,0), (-1,-1),
             [colors.HexColor("#f8f9fa"), colors.white]),
            ("GRID",        (0,0), (-1,-1), 0.25, colors.HexColor("#dee2e6")),
            ("VALIGN",      (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING",  (0,0), (-1,-1), 5),
            ("BOTTOMPADDING",(0,0), (-1,-1), 5),
            ("LEFTPADDING", (0,0), (-1,-1), 6),
        ])

        # ── Fiche publicité + campagne ──
        story.append(Paragraph("Publicité et campagne", section_style))
        nbr_diff = int(camp.get('nbr_diff') or 0)
        fiche_data = [
            ["Publicité",            f"{numero} — {pub.get('description', '')}"],
            ["Type Client",          pub.get("client", "") or "—"],
            ["Durée",                f"{pub.get('duree', 0)} sec"],
            ["Campagne",             nom_campagne(camp)],
            ["Date de début",        camp["date_debut"].strftime("%d/%m/%Y %H:%M")],
            ["Date de fin",          camp["date_fin"].strftime("%d/%m/%Y %H:%M")],
            ["Diffusions prévues / jour", str(nbr_diff) if nbr_diff else "Non renseigné"],
        ]
        fiche_table = Table(fiche_data, colWidths=[5*cm, 12*cm])
        fiche_table.setStyle(info_style)
        story.append(fiche_table)
        story.append(Spacer(1, 14))

        # ── Planning de diffusion ──
        story.append(Paragraph("Planning de diffusion", section_style))
        story.append(HRFlowable(width="100%", thickness=0.5,
                                color=colors.HexColor("#dee2e6")))
        story.append(Spacer(1, 6))

        lignes_pub = self._diffusions_campagne(numero, camp)
        data = [["Date", "Heure", "Nb diffusions"]]
        total_global = 0
        for d, heure, nb in lignes_pub:
            data.append([d.strftime('%d/%m/%Y'), heure, str(nb)])
            total_global += nb
        if not lignes_pub:
            data.append(["—", "—", "Aucune diffusion programmée"])
        data.append(["TOTAL", "", str(total_global)])

        plan_table = Table(data, colWidths=[3.5*cm, 2.5*cm, 4*cm], repeatRows=1)
        plan_table.setStyle(TableStyle([
            ("BACKGROUND",   (0,0), (-1,0), colors.HexColor("#1a1a2e")),
            ("TEXTCOLOR",    (0,0), (-1,0), colors.white),
            ("FONTNAME",     (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE",     (0,0), (-1,0), 9),
            ("ALIGN",        (0,0), (-1,0), "CENTER"),
            ("FONTNAME",     (0,1), (-1,-2), "Helvetica"),
            ("FONTSIZE",     (0,1), (-1,-1), 9),
            ("ALIGN",        (2,1), (2,-1), "CENTER"),
            ("ROWBACKGROUNDS",(0,1), (-1,-2),
             [colors.HexColor("#f8f9fa"), colors.white]),
            ("TEXTCOLOR",    (2,1), (2,-2), colors.HexColor("#155724")),
            ("FONTNAME",     (2,1), (2,-2), "Helvetica-Bold"),
            ("BACKGROUND",   (0,-1), (-1,-1), colors.HexColor("#e9ecef")),
            ("FONTNAME",     (0,-1), (-1,-1), "Helvetica-Bold"),
            ("FONTSIZE",     (0,-1), (-1,-1), 9),
            ("ALIGN",        (0,-1), (-1,-1), "CENTER"),
            ("GRID",         (0,0), (-1,-1), 0.25, colors.HexColor("#dee2e6")),
            ("TOPPADDING",   (0,0), (-1,-1), 4),
            ("BOTTOMPADDING",(0,0), (-1,-1), 4),
        ]))
        story.append(plan_table)
        story.append(Spacer(1, 14))

        # ── Statistiques ──
        story.append(Paragraph("Statistiques de diffusion", section_style))
        story.append(HRFlowable(width="100%", thickness=0.5,
                                color=colors.HexColor("#dee2e6")))
        story.append(Spacer(1, 6))

        nb_jours_camp = (camp['date_fin'].date() - camp['date_debut'].date()).days + 1
        nb_jours = len({d for d, h, nb in lignes_pub})
        moy_par_jour = f"{total_global/nb_jours:.1f}" if nb_jours > 0 else "0"
        stats_data = [
            ["Diffusions programmées", str(total_global)],
            ["Jours de campagne", str(nb_jours_camp)],
            ["Jours avec diffusion", str(nb_jours)],
            ["Diffusions par jour (moyenne)", moy_par_jour],
        ]
        if nbr_diff:
            prevues = nbr_diff * nb_jours_camp
            stats_data.append(["Diffusions prévues "
                               f"({nbr_diff}/jour × {nb_jours_camp} jours)", str(prevues)])
            stats_data.append(["Écart programmé − prévu", f"{total_global - prevues:+d}"])
        stats_table = Table(stats_data, colWidths=[9*cm, 8*cm])
        stats_table.setStyle(info_style)
        story.append(stats_table)

        doc.build(story)

    def closeEvent(self, event):
        self.audio_player.stop()

        # Vérifier que les écrans à venir ont leur décro/extro
        decro = self.db.get_config('decro_path', '')
        extro = self.db.get_config('extro_path', '')
        if decro or extro:
            ecrans_sans_jingle = False
            for row in self.db.get_planning_depuis(datetime.now().date()):
                codes = decouper(row['ecran'])
                if not codes_pubs(row['ecran']):
                    continue
                if (decro and 'DEC' not in codes) or (extro and 'EXT' not in codes):
                    ecrans_sans_jingle = True
                    break
            if ecrans_sans_jingle:
                rep = QMessageBox.question(
                    self,
                    "Décro/Extro manquants",
                    "Certains écrans publicitaires ne possèdent pas de "
                    "Décro/Extro Pub.\nSouhaitez-vous les ajouter ?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if rep == QMessageBox.StandardButton.Yes:
                    self._appliquer_jingles(silencieux=True)

        self.radiodj.close()
        self.db.close()
        event.accept()


# ═══════════════════════════════════════════════
#  INITIALISATION BASE DE DONNÉES
# ═══════════════════════════════════════════════

def create_database_if_needed(params):
    try:
        conn = pymysql.connect(
            host=params['host'], port=params['port'],
            user=params['user'], password=params['password'],
            database=params['database'],
            connect_timeout=5,
        )
        conn.close()
        return True
    except MySQLError:
        pass
    try:
        conn = pymysql.connect(
            host=params['host'], port=params['port'],
            user=params['user'], password=params['password'],
            connect_timeout=5,
        )
        cursor = conn.cursor()
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{params['database']}` "
            "DEFAULT CHARACTER SET utf8mb4")
        cursor.close()
        conn.close()
        return True
    except MySQLError as e:
        return str(e)


# ═══════════════════════════════════════════════
#  POINT D'ENTRÉE
# ═══════════════════════════════════════════════

def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    params = {
        'host': DB_HOST, 'port': DB_PORT,
        'user': DB_USER, 'password': DB_PASSWORD,
        'database': DB_NAME,
    }
    params_saisis = False
    erreur = ""

    while True:
        result = create_database_if_needed(params)
        if result is True:
            break
        erreur = str(result)
        dlg = DialogConnexion(message=erreur)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            sys.exit(0)
        params = dlg.get_params()
        params_saisis = True

    db = Database()
    if not db.connect(**params):
        sys.exit(1)
    if params_saisis:
        sauver_parametres_connexion(params)
    db.create_tables()

    win = MainWindow(db)
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
