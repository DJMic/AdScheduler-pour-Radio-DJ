"""
Diffusique - Gestion des Publicités
Réécriture Python/PyQt6 + MySQL de l'application Delphi originale.

Dépendances :
    pip install PyQt6 pymysql pygame

Configuration MySQL :
    Modifier les constantes DB_* ci-dessous selon votre serveur,
    OU laisser telles quelles : une boîte de dialogue demandera
    les identifiants au démarrage si la connexion échoue.
"""

import sys
import os
import re
import configparser
from datetime import datetime, timedelta

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QListWidget, QTableWidget, QTableWidgetItem,
    QLineEdit, QCheckBox, QProgressBar, QMessageBox, QFileDialog,
    QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QAbstractItemView, QHeaderView, QFrame, QSpinBox, QDateTimeEdit,
    QGridLayout, QScrollArea, QListWidgetItem, QComboBox, QInputDialog,
    QSplitter,
)
from PyQt6.QtCore import Qt, QTimer, QDateTime
from PyQt6.QtGui import QColor, QBrush, QFont

import pymysql
import pymysql.cursors
MySQLError = pymysql.Error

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

def _load_config():
    cfg = configparser.ConfigParser()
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

# Couleurs statut publicité
COULEUR_FUTURE  = ('#cce5ff', '#004085')   # fond bleu, texte bleu foncé
COULEUR_EXPIREE = ('#f8d7da', '#721c24')   # fond rouge, texte rouge foncé
COULEUR_ACTIVE  = (None, None)             # pas de couleur spéciale


# ═══════════════════════════════════════════════
#  COUCHE D'ACCÈS AUX DONNÉES
# ═══════════════════════════════════════════════

class Database:

    def __init__(self):
        self.conn = None

    def connect(self, host=None, port=None, user=None, password=None, database=None):
        try:
            self.conn = pymysql.connect(
                host=host         or DB_HOST,
                port=port         or DB_PORT,
                user=user         or DB_USER,
                password=password if password is not None else DB_PASSWORD,
                database=database or DB_NAME,
                cursorclass=pymysql.cursors.DictCursor,
                autocommit=True,
            )
            return True
        except MySQLError as e:
            QMessageBox.critical(None, "Erreur de connexion",
                f"Impossible de se connecter à MySQL :\n{e}\n\n"
                "Vérifiez les paramètres DB_* dans main.py.")
            return False

    def close(self):
        try:
            if self.conn:
                self.conn.close()
        except Exception:
            pass

    def execute(self, sql, params=None, fetch=False):
        try:
            cursor = self.conn.cursor()
            cursor.execute(sql, params or ())
            if fetch:
                result = cursor.fetchall()
                cursor.close()
                return result
            else:
                self.conn.commit()
                cursor.close()
                return True
        except MySQLError as e:
            QMessageBox.critical(None, "Erreur SQL", f"Erreur base de données :\n{e}")
            return [] if fetch else False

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
        # Migration : ajouter les colonnes manquantes si base existante
        for col_sql in [
            "ALTER TABLE publicites ADD COLUMN client VARCHAR(255) DEFAULT '' AFTER fichier",
            "ALTER TABLE publicites ADD COLUMN date_debut DATETIME DEFAULT NULL AFTER client",
            "ALTER TABLE publicites ADD COLUMN date_fin DATETIME DEFAULT NULL AFTER date_debut",
        ]:
            try:
                cursor = self.conn.cursor()
                cursor.execute(col_sql)
                cursor.close()
            except Exception:
                pass
        self.execute("""
            CREATE TABLE IF NOT EXISTS planning (
                heure     VARCHAR(5)   NOT NULL PRIMARY KEY,
                lundi     VARCHAR(30)  NOT NULL DEFAULT '',
                mardi     VARCHAR(30)  NOT NULL DEFAULT '',
                mercredi  VARCHAR(30)  NOT NULL DEFAULT '',
                jeudi     VARCHAR(30)  NOT NULL DEFAULT '',
                vendredi  VARCHAR(30)  NOT NULL DEFAULT '',
                samedi    VARCHAR(30)  NOT NULL DEFAULT '',
                dimanche  VARCHAR(30)  NOT NULL DEFAULT ''
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        self.execute("""
            CREATE TABLE IF NOT EXISTS config (
                cle     VARCHAR(50)   NOT NULL PRIMARY KEY,
                valeur  VARCHAR(512)  NOT NULL DEFAULT ''
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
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

    # ── Presets ─────────────────────────────────

    def get_all_presets(self):
        return self.execute("SELECT id, nom FROM presets ORDER BY nom", fetch=True) or []

    def get_preset(self, preset_id):
        rows = self.execute("SELECT id, nom FROM presets WHERE id=%s",
                            (preset_id,), fetch=True)
        return rows[0] if rows else None

    def add_preset(self, nom):
        self.execute("INSERT INTO presets (nom) VALUES (%s)", (nom,))
        rows = self.execute("SELECT LAST_INSERT_ID() AS id", fetch=True)
        return rows[0]['id'] if rows else None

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

    def rename_heure_in_presets(self, ancien, nouveau):
        """Appelé quand une heure type est renommée."""
        self.execute(
            "UPDATE preset_slots SET heure=%s WHERE heure=%s", (nouveau, ancien))

    # ── Configuration (décro / extro) ───────────

    def get_config(self, cle, defaut=''):
        rows = self.execute(
            "SELECT valeur FROM config WHERE cle=%s", (cle,), fetch=True)
        return rows[0]['valeur'] if rows else defaut

    def set_config(self, cle, valeur):
        rows = self.execute(
            "SELECT 1 FROM config WHERE cle=%s", (cle,), fetch=True)
        if rows:
            self.execute(
                "UPDATE config SET valeur=%s WHERE cle=%s", (valeur, cle))
        else:
            self.execute(
                "INSERT INTO config (cle, valeur) VALUES (%s,%s)", (cle, valeur))

    def get_db_params(self):
        """Retourne les paramètres de connexion actuels pour réutilisation."""
        if self.conn:
            return {
                'host':     self.conn.host,
                'port':     self.conn.port,
                'user':     self.conn.user.decode() if isinstance(
                                self.conn.user, bytes) else self.conn.user,
                'password': DB_PASSWORD,
            }
        return {'host': DB_HOST, 'port': DB_PORT,
                'user': DB_USER, 'password': DB_PASSWORD}

    # ── Publicités ──────────────────────────────

    def get_all_pubs(self):
        return self.execute(
            "SELECT numero, description, duree, fichier, client, date_debut, date_fin "
            "FROM publicites ORDER BY numero", fetch=True)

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

    def add_pub(self, numero, description, duree, fichier, client='',
                date_debut=None, date_fin=None):
        return self.execute(
            "INSERT INTO publicites "
            "(numero, description, duree, fichier, client, date_debut, date_fin) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (numero, description, duree, fichier, client, date_debut, date_fin))

    def update_pub(self, numero, description, duree, fichier, client='',
                   date_debut=None, date_fin=None):
        return self.execute(
            "UPDATE publicites SET description=%s, duree=%s, fichier=%s, "
            "client=%s, date_debut=%s, date_fin=%s WHERE numero=%s",
            (description, duree, fichier, client, date_debut, date_fin, numero))

    def delete_pub(self, numero):
        return self.execute("DELETE FROM publicites WHERE numero=%s", (numero,))

    def lookup_pub(self, numero):
        rows = self.execute(
            "SELECT description, duree FROM publicites WHERE numero=%s",
            (numero,), fetch=True)
        if rows:
            return rows[0]['description'], float(rows[0]['duree'])
        return None, 0.0

    @staticmethod
    def statut_pub(pub, reference_dt=None):
        """Retourne 'future', 'expiree' ou 'active'."""
        now = reference_dt or datetime.now()
        debut = pub.get('date_debut')
        fin   = pub.get('date_fin')
        if debut and isinstance(debut, datetime) and debut > now:
            return 'future'
        if fin and isinstance(fin, datetime) and fin < now:
            return 'expiree'
        return 'active'

    @staticmethod
    def pub_active_pour_date(pub, jour_date):
        """Vérifie si une pub est active pour un jour donné (date object)."""
        debut = pub.get('date_debut')
        fin   = pub.get('date_fin')
        if debut and isinstance(debut, datetime) and debut.date() > jour_date:
            return False
        if fin and isinstance(fin, datetime) and fin.date() < jour_date:
            return False
        return True

    # ── Planning ────────────────────────────────

    def get_all_planning(self):
        return self.execute(
            "SELECT heure, lundi, mardi, mercredi, jeudi, vendredi, samedi, dimanche "
            "FROM planning ORDER BY heure", fetch=True)

    def get_planning_row(self, heure):
        rows = self.execute("SELECT * FROM planning WHERE heure=%s", (heure,), fetch=True)
        return rows[0] if rows else None

    def add_planning_row(self, heure):
        return self.execute("INSERT INTO planning (heure) VALUES (%s)", (heure,))

    def delete_planning_row(self, heure):
        return self.execute("DELETE FROM planning WHERE heure=%s", (heure,))

    def update_planning_cell(self, heure, jour_col, valeur):
        col = JOURS_COLS[jour_col - 1]
        return self.execute(
            f"UPDATE planning SET {col}=%s WHERE heure=%s", (valeur, heure))

    def update_planning_row(self, heure, *jours):
        return self.execute(
            "UPDATE planning SET lundi=%s, mardi=%s, mercredi=%s, jeudi=%s, "
            "vendredi=%s, samedi=%s, dimanche=%s WHERE heure=%s",
            (*jours, heure))

    def clear_all_planning(self):
        return self.execute(
            "UPDATE planning SET lundi='', mardi='', mercredi='', jeudi='', "
            "vendredi='', samedi='', dimanche=''")

    def clear_planning_row(self, heure):
        return self.execute(
            "UPDATE planning SET lundi='', mardi='', mercredi='', jeudi='', "
            "vendredi='', samedi='', dimanche='' WHERE heure=%s", (heure,))

    def remove_pub_from_all_planning(self, numero):
        rows = self.execute("SELECT * FROM planning", fetch=True)
        for row in rows:
            for col in JOURS_COLS:
                ecran = row[col]
                new_ecran = self._remove_from_ecran(ecran, numero)
                if new_ecran != ecran:
                    self.execute(
                        f"UPDATE planning SET {col}=%s WHERE heure=%s",
                        (new_ecran, row['heure']))

    @staticmethod
    def _remove_from_ecran(ecran: str, numero: str) -> str:
        result = ecran
        while numero in result:
            idx = result.find(numero)
            result = result[:idx] + result[idx+3:]
        return result


# ═══════════════════════════════════════════════
#  INTÉGRATION RADIO DJ
# ═══════════════════════════════════════════════

class RadioDJDatabase:
    """
    Accès à la base de données Radio DJ sur le même serveur MySQL.
    Utilise les mêmes credentials que Diffusique, seul le nom de la BDD change.
    """

    def __init__(self):
        self.conn = None

    def connect(self, host, port, user, password):
        try:
            self.conn = pymysql.connect(
                host=host, port=port, user=user, password=password,
                database=RADIODJ_DB,
                connect_timeout=5,
                cursorclass=pymysql.cursors.DictCursor,
                charset='utf8mb4')
            return True
        except Exception:
            self.conn = None
            return False

    def close(self):
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def _execute(self, sql, params=(), fetch=False):
        if not self.conn:
            raise RuntimeError("Non connecté à Radio DJ.")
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

    def ajouter_song(self, path, duration, numero, titre):
        """
        Insère une publicité dans la table songs de Radio DJ.
        Retourne True en cas de succès, lève une exception sinon.
        """
        id_subcat = self.get_subcat_id(RADIODJ_CATEGORIE_PUB)
        if id_subcat is None:
            raise ValueError(
                f"Catégorie \"{RADIODJ_CATEGORIE_PUB}\" introuvable "
                f"dans la base Radio DJ.")

        # cue_times : durée en secondes telle quelle (ex: 20.14)


        # Chemin : antislashes pour Radio DJ (format Windows)
        path_rdj = path.replace('/', '\\')

        cue_times = f"&sta=0&xta={duration}&end={duration}&fin=0&fou=0"

        # Titre = nom du fichier sans extension
        import os as _os
        titre_rdj = _os.path.splitext(_os.path.basename(path))[0] if path else titre

        self._execute("""
            INSERT INTO songs
                (path, enabled, song_type, id_subcat, duration,
                 original_duration, cue_times, artist, title, publisher)
            VALUES
                (%s, 1, 4, %s, %s, %s, %s, 'Publicité', %s, %s)
        """, (path_rdj, id_subcat, duration, duration,
              cue_times, titre_rdj, str(numero)))
        return True

    def supprimer_song(self, numero):
        """
        Supprime la publicité identifiée par son numéro Diffusique
        (stocké dans le champ publisher).
        """
        self._execute(
            "DELETE FROM songs WHERE publisher=%s", (str(numero),))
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
#  DIALOGUE : AJOUTER / MODIFIER UNE PUBLICITÉ
# ═══════════════════════════════════════════════

class DialogPub(QDialog):
    def __init__(self, parent=None, pub=None):
        super().__init__(parent)
        self.pub = pub
        self.setWindowTitle("Nouvelle publicité" if pub is None else "Modifier la publicité")
        self.setMinimumWidth(520)
        self._build_ui()
        if pub:
            self.edit_desc.setText(pub.get('description', ''))
            self.edit_client.setText(pub.get('client', '') or '')
            self.edit_duree.setText(str(pub.get('duree', '')))
            self.edit_fichier.setText(pub.get('fichier', '') or '')
            if pub.get('date_debut'):
                self.dt_debut.setDateTime(QDateTime(pub['date_debut']))
                self.chk_debut.setChecked(True)
            if pub.get('date_fin'):
                self.dt_fin.setDateTime(QDateTime(pub['date_fin']))
                self.chk_fin.setChecked(True)
            self._toggle_debut(self.chk_debut.isChecked())
            self._toggle_fin(self.chk_fin.isChecked())

    def _build_ui(self):
        layout = QFormLayout(self)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)

        self.edit_desc   = QLineEdit(); self.edit_desc.setMaxLength(255)
        self.edit_client = QLineEdit(); self.edit_client.setMaxLength(255)
        self.edit_client.setPlaceholderText("Nom du client (optionnel)")
        self.edit_duree  = QLineEdit()
        self.edit_duree.setPlaceholderText("Sélectionnez un fichier pour détecter automatiquement")

        # Fichier audio
        self.edit_fichier = QLineEdit()
        btn_parcourir = QPushButton("Parcourir…")
        btn_parcourir.clicked.connect(self._parcourir)
        fichier_layout = QHBoxLayout()
        fichier_layout.addWidget(self.edit_fichier)
        fichier_layout.addWidget(btn_parcourir)

        lbl_duree_info = QLabel("⚡ Détectée automatiquement à la sélection du fichier")
        lbl_duree_info.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")

        # Date début
        debut_layout = QHBoxLayout()
        self.chk_debut = QCheckBox("Activer")
        self.dt_debut  = QDateTimeEdit(QDateTime.currentDateTime())
        self.dt_debut.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.dt_debut.setCalendarPopup(True)
        self.dt_debut.setEnabled(False)
        self.chk_debut.toggled.connect(self._toggle_debut)
        debut_layout.addWidget(self.chk_debut)
        debut_layout.addWidget(self.dt_debut, 1)

        # Date fin
        fin_layout = QHBoxLayout()
        self.chk_fin = QCheckBox("Activer")
        self.dt_fin  = QDateTimeEdit(QDateTime.currentDateTime())
        self.dt_fin.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.dt_fin.setCalendarPopup(True)
        self.dt_fin.setEnabled(False)
        self.chk_fin.toggled.connect(self._toggle_fin)
        fin_layout.addWidget(self.chk_fin)
        fin_layout.addWidget(self.dt_fin, 1)

        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.HLine)
        sep1.setStyleSheet("color: #cccccc;")

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color: #cccccc;")

        # ── Section programmation automatique ──
        self.chk_prog_auto = QCheckBox("Programmation automatique")
        self.chk_prog_auto.toggled.connect(self._toggle_prog_auto)

        self.chk_prog_preset = QCheckBox("Programmation par preset")
        self.chk_prog_preset.toggled.connect(self._toggle_prog_preset)

        # Liaison exclusive : un seul mode à la fois
        self.chk_prog_auto.toggled.connect(
            lambda c: self.chk_prog_preset.setChecked(False) if c else None)
        self.chk_prog_preset.toggled.connect(
            lambda c: self.chk_prog_auto.setChecked(False) if c else None)

        lbl_nbr = QLabel("Nombre de diffusions par jour :")
        self.spin_nbr_diff = QSpinBox()
        self.spin_nbr_diff.setRange(1, 50)
        self.spin_nbr_diff.setValue(4)
        self.spin_nbr_diff.setEnabled(False)

        lbl_ecart = QLabel("Écart (nombre d'écrans à sauter) :")
        self.spin_ecart = QSpinBox()
        self.spin_ecart.setRange(0, 100)
        self.spin_ecart.setValue(2)
        self.spin_ecart.setEnabled(False)

        lbl_info_prog = QLabel(
            "L'écart est ignoré s'il ne peut pas être respecté.\n"
            "La publicité ne peut pas apparaître deux fois dans le même écran.\n"
            "Un seul spot par client et par écran.")
        lbl_info_prog.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")
        lbl_info_prog.setWordWrap(True)

        prog_nbr_layout = QHBoxLayout()
        prog_nbr_layout.addWidget(self.spin_nbr_diff)
        prog_nbr_layout.addStretch()

        prog_ecart_layout = QHBoxLayout()
        prog_ecart_layout.addWidget(self.spin_ecart)
        prog_ecart_layout.addStretch()

        # Preset
        self.combo_preset = QComboBox()
        self.combo_preset.setEnabled(False)
        self.combo_preset.addItem("— Sélectionner un preset —", None)
        lbl_info_preset = QLabel("La programmation actuelle sera remplacée.")
        lbl_info_preset.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")

        layout.addRow("Fichier MP3/WAV :",     fichier_layout)
        layout.addRow("",                      lbl_duree_info)
        layout.addRow("Description :",        self.edit_desc)
        layout.addRow("Client :",              self.edit_client)
        layout.addRow("Durée (sec) :",         self.edit_duree)
        layout.addRow(sep1)
        layout.addRow("Date/heure de début :", debut_layout)
        layout.addRow("Date/heure de fin :",   fin_layout)
        layout.addRow(sep2)
        layout.addRow(self.chk_prog_auto)
        layout.addRow(lbl_nbr,                 prog_nbr_layout)
        layout.addRow(lbl_ecart,               prog_ecart_layout)
        layout.addRow("",                      lbl_info_prog)
        layout.addRow(self.chk_prog_preset)
        layout.addRow("Preset :",              self.combo_preset)
        layout.addRow("",                      lbl_info_preset)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _toggle_prog_auto(self, checked):
        self.spin_nbr_diff.setEnabled(checked)
        self.spin_ecart.setEnabled(checked)

    def _toggle_prog_preset(self, checked):
        self.combo_preset.setEnabled(checked)

    def _toggle_debut(self, checked):
        self.dt_debut.setEnabled(checked)

    def _toggle_fin(self, checked):
        self.dt_fin.setEnabled(checked)

    def _parcourir(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir un fichier audio", "",
            "Fichiers audio (*.mp3 *.wav *.MP3 *.WAV);;Tous (*.*)")
        if path:
            self.edit_fichier.setText(path)
            self._detecter_duree(path)
            # Remplir la description avec le nom du fichier (sans extension)
            # seulement si le champ description est vide
            if not self.edit_desc.text().strip():
                import os as _os
                nom = _os.path.splitext(_os.path.basename(path))[0]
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
        if self.chk_debut.isChecked() and self.chk_fin.isChecked():
            if self.dt_debut.dateTime() >= self.dt_fin.dateTime():
                QMessageBox.warning(self, "Dates invalides",
                    "La date de fin doit être postérieure à la date de début.")
                return
        self.accept()

    def load_presets(self, presets):
        """Charge la liste des presets dans le combo (appelé par MainWindow)."""
        self.combo_preset.clear()
        self.combo_preset.addItem("— Sélectionner un preset —", None)
        for p in presets:
            self.combo_preset.addItem(p['nom'], p['id'])

    def get_data(self):
        duree_txt = self.edit_duree.text().replace(',', '.')
        duree = float(duree_txt) if duree_txt else 0.0
        debut = self.dt_debut.dateTime().toPyDateTime() if self.chk_debut.isChecked() else None
        fin   = self.dt_fin.dateTime().toPyDateTime()   if self.chk_fin.isChecked()   else None
        return {
            'description':  self.edit_desc.text().strip(),
            'client':       self.edit_client.text().strip(),
            'duree':        duree,
            'fichier':      self.edit_fichier.text().strip(),
            'date_debut':   debut,
            'date_fin':     fin,
            'prog_auto':    self.chk_prog_auto.isChecked(),
            'nbr_diff':     self.spin_nbr_diff.value(),
            'ecart':        self.spin_ecart.value(),
            'prog_preset':  self.chk_prog_preset.isChecked(),
            'preset_id':    self.combo_preset.currentData(),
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

        # Boutons tout cocher / tout décocher
        btns_row = QHBoxLayout()
        btn_tout  = QPushButton("✅ Tout cocher")
        btn_rien  = QPushButton("☐ Tout décocher")
        btn_tout.clicked.connect(self._tout_cocher)
        btn_rien.clicked.connect(self._tout_decocher)
        btns_row.addWidget(btn_tout)
        btns_row.addWidget(btn_rien)
        btns_row.addStretch()
        right.addLayout(btns_row)

        # Grille scrollable
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grille_widget = QWidget()
        self.grille_layout = QGridLayout(self.grille_widget)
        self.grille_layout.setSpacing(2)
        scroll.setWidget(self.grille_widget)
        right.addWidget(scroll, 1)

        # Bouton Enregistrer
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
        # Vider la grille
        while self.grille_layout.count():
            item = self.grille_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._checkboxes.clear()

        heures = [r['heure'] for r in
                  sorted(self.db.get_all_planning(), key=lambda r: r['heure'])]
        jours  = JOURS_NOMS   # ['Lundi', 'Mardi', …]
        cols   = JOURS_COLS   # ['lundi', 'mardi', …]

        # En-têtes jours
        for c, jour in enumerate(jours, 1):
            lbl = QLabel(jour[:3])   # Lun, Mar, Mer…
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("font-weight: bold; font-size: 9px;")
            self.grille_layout.addWidget(lbl, 0, c)

        # Lignes heures
        for r, heure in enumerate(heures, 1):
            lbl_h = QLabel(heure)
            lbl_h.setStyleSheet("font-size: 9px;")
            self.grille_layout.addWidget(lbl_h, r, 0)
            for c, col in enumerate(cols, 1):
                cb = QCheckBox()
                cb.setEnabled(self._preset_id is not None)
                self.grille_layout.addWidget(cb, r, c,
                    Qt.AlignmentFlag.AlignCenter)
                self._checkboxes[(heure, col)] = cb

    def _load_presets(self):
        """Charge la liste des presets."""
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
        # Cocher les slots enregistrés
        slots = self.db.get_preset_slots(self._preset_id)
        actifs = {(s['heure'], s['jour']) for s in slots}
        for (heure, jour), cb in self._checkboxes.items():
            cb.setChecked((heure, jour) in actifs)
            cb.setEnabled(True)

    def _nouveau_preset(self):
        nom, ok = QInputDialog.getText(self, "Nouveau preset", "Nom du preset :")
        if not ok or not nom.strip():
            return
        nom = nom.strip()
        pid = self.db.add_preset(nom)
        self._load_presets()
        # Sélectionner le nouveau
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
        # Resélectionner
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
        if not re.match(r'^\d{2}:\d{2}$', h):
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
        except ImportError:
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
            self._pygame.mixer.music.stop()
        self._timer.stop()
        self.progress.setValue(0)
        self.btn_play.setEnabled(True)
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
#  FENÊTRE PRINCIPALE
# ═══════════════════════════════════════════════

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
        left.setMinimumWidth(600)
        ll = QVBoxLayout(left)

        self.table_pubs = QTableWidget()
        self.table_pubs.setColumnCount(6)
        self.table_pubs.setHorizontalHeaderLabels(
            ["N°", "Client", "Description", "Durée (s)", "Début", "Fin"])
        self.table_pubs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_pubs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_pubs.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch)
        self.table_pubs.setColumnWidth(0, 35)
        self.table_pubs.setColumnWidth(1, 100)
        self.table_pubs.setColumnWidth(3, 65)
        self.table_pubs.setColumnWidth(4, 120)
        self.table_pubs.setColumnWidth(5, 120)
        self.table_pubs.currentCellChanged.connect(
            lambda r, c, pr, pc: self._on_pub_selected(r))
        self.table_pubs.doubleClicked.connect(self._modifier_pub)
        self.table_pubs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_pubs.customContextMenuRequested.connect(self._menu_contextuel_pub)
        ll.addWidget(self.table_pubs)

        # Légende couleurs
        legende = QLabel(
            "  🔵 Pas encore active   🔴 Expirée (barrée)   ⬜ Active")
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

        # Boutons catalogue
        grp_cat = QGroupBox("Actions catalogue")
        cat_grid = QGridLayout(grp_cat)
        self.btn_ajout_pub     = QPushButton("➕ Ajouter")
        self.btn_modif_pub     = QPushButton("✏️ Modifier")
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

        # Décro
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

        # Extro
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

        # Bouton Appliquer
        self.btn_appliquer_jingles = QPushButton(
            "▶ Appliquer décro/extro à tous les écrans non vides")
        self.btn_appliquer_jingles.setStyleSheet(
            "font-weight: bold; background-color: #1a1a2e; color: white; padding: 4px;")
        self.btn_appliquer_jingles.clicked.connect(self._appliquer_jingles)
        jingles_layout.addWidget(self.btn_appliquer_jingles)

        self.btn_suppr_jingles = QPushButton(
            "✕ Supprimer décro/extro pub des écrans")
        self.btn_suppr_jingles.setStyleSheet("padding: 4px;")
        self.btn_suppr_jingles.clicked.connect(self._supprimer_jingles)
        jingles_layout.addWidget(self.btn_suppr_jingles)

        lbl_jingle_info = QLabel(
            "Le décro est placé en 1ère position, l'extro en dernière.\n"
            "Ils ne comptent pas dans la limite MAX_PUBS_PAR_ECRAN.")
        lbl_jingle_info.setStyleSheet(
            "color: gray; font-style: italic; font-size: 9px;")
        jingles_layout.addWidget(lbl_jingle_info)

        ll.addWidget(grp_jingles)

        # ── Panneau droit : planning ────────────
        right = QWidget()
        rl = QVBoxLayout(right)

        grp_planning = QGroupBox("Planning hebdomadaire")
        pl = QVBoxLayout(grp_planning)

        # Navigation semaine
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

        # Grille planning
        self.table_planning = QTableWidget()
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
        pl.addWidget(self.table_planning)

        # Boutons planning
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
        btn_r2.addWidget(self.btn_copier_ecran)
        btn_r2.addWidget(self.chk_coller)
        btn_r2.addStretch()
        pl.addLayout(btn_r2)

        # Panneau écran sélectionné
        grp_ecran = QGroupBox("Contenu de l'écran sélectionné")
        el = QHBoxLayout(grp_ecran)

        self.list_ecran = QListWidget()
        self.list_ecran.currentRowChanged.connect(self._on_ecran_item_selected)
        el.addWidget(self.list_ecran, 1)

        ctrl = QVBoxLayout()
        self.lbl_duree_ecran = QLabel("Durée : 0.00 sec")
        self.lbl_duree_ecran.setStyleSheet("font-weight: bold; color: navy;")
        self.btn_add_to_ecran  = QPushButton("➕ Ajouter pub sélectionnée")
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

        # Splitter vertical : permet de redimensionner planning / contenu écran
        splitter_vert = QSplitter(Qt.Orientation.Vertical)
        splitter_vert.addWidget(grp_planning)
        splitter_vert.addWidget(grp_ecran)
        splitter_vert.setStretchFactor(0, 2)   # planning : 2/3
        splitter_vert.setStretchFactor(1, 1)   # écran    : 1/3
        splitter_vert.setSizes([500, 200])
        rl.addWidget(splitter_vert)

        # Utiliser un QSplitter pour permettre le redimensionnement manuel
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)   # gauche : ne s'étire pas automatiquement
        splitter.setStretchFactor(1, 1)   # droite : prend l'espace restant
        splitter.setSizes([460, 900])      # tailles initiales en pixels
        root.addWidget(splitter)

        # Connexions planning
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

        # Menu Fichier
        menu = self.menuBar().addMenu("Fichier")
        menu.addAction("🔀 Mélanger les publicités").triggered.connect(
            self._melanger_publicites)
        menu.addSeparator()
        menu.addAction("Quitter").triggered.connect(self.close)

        # Menu Presets
        menu_presets = self.menuBar().addMenu("Presets")
        menu_presets.addAction("⚙️ Gérer les presets…").triggered.connect(
            self._ouvrir_gestion_presets)

        self.statusBar().showMessage("Prêt")

    # ── Données ─────────────────────────────────

    def _connect_radiodj(self):
        """Tente la connexion à Radio DJ. Silencieux si échec (avertissement différé)."""
        params = self.db.get_db_params()
        ok = self.radiodj.connect(
            params['host'], params['port'],
            params['user'], params['password'])
        if not ok:
            # On ne bloque pas le démarrage — on préviendra à la première opération
            pass

    def _radiodj_ajouter(self, path, duration, numero, description):
        """Ajoute une pub dans Radio DJ. Avertit si échec mais ne bloque pas."""
        try:
            self.radiodj.ajouter_song(path, duration, numero, description)
        except Exception as e:
            QMessageBox.warning(
                self, "Radio DJ — Avertissement",
                f"La publicité a été ajoutée dans Diffusique,\n"
                f"mais l'insertion dans Radio DJ a échoué :\n\n{e}\n\n"
                f"Vérifiez les paramètres RADIODJ_DB et RADIODJ_CATEGORIE_PUB "
                f"en début de fichier.")

    def _radiodj_supprimer(self, numero):
        """Supprime une pub dans Radio DJ. Avertit si échec mais ne bloque pas."""
        try:
            self.radiodj.supprimer_song(numero)
        except Exception as e:
            QMessageBox.warning(
                self, "Radio DJ — Avertissement",
                f"La publicité a été supprimée de Diffusique,\n"
                f"mais la suppression dans Radio DJ a échoué :\n\n{e}")

    def _load_pubs(self):
        self.table_pubs.setRowCount(0)
        pubs = self.db.get_all_pubs()
        self.table_pubs.setRowCount(len(pubs))
        now = datetime.now()
        for row, pub in enumerate(pubs):
            statut = Database.statut_pub(pub, now)
            fmt_debut = (pub['date_debut'].strftime('%d/%m/%Y %H:%M')
                         if pub.get('date_debut') else '')
            fmt_fin   = (pub['date_fin'].strftime('%d/%m/%Y %H:%M')
                         if pub.get('date_fin') else '')
            vals = [
                pub['numero'],
                pub.get('client', '') or '',
                pub['description'],
                str(pub['duree']),
                fmt_debut,
                fmt_fin,
            ]
            for col, val in enumerate(vals):
                item = QTableWidgetItem(val)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                if statut == 'future':
                    item.setBackground(QBrush(QColor(COULEUR_FUTURE[0])))
                    item.setForeground(QBrush(QColor(COULEUR_FUTURE[1])))
                elif statut == 'expiree':
                    item.setBackground(QBrush(QColor(COULEUR_EXPIREE[0])))
                    item.setForeground(QBrush(QColor(COULEUR_EXPIREE[1])))
                    f = item.font(); f.setStrikeOut(True); item.setFont(f)
                self.table_pubs.setItem(row, col, item)
        nb = len(pubs)
        self.lbl_pub_count.setText(
            f"Pub {self.table_pubs.currentRow()+1} de {nb}")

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
        # En-têtes avec dates
        headers = ['Heure'] + [
            f"{JOURS_NOMS[i]}\n{dates[i].strftime('%d/%m')}"
            for i in range(7)]
        self.table_planning.setHorizontalHeaderLabels(headers)

    def _load_planning(self):
        self._update_semaine_label()
        rows      = self.db.get_all_planning()
        all_pubs  = {p['numero']: p for p in self.db.get_all_pubs()}
        sem_dates = self._semaine_dates()

        self.table_planning.setRowCount(len(rows))
        for r, row in enumerate(rows):
            # Colonne Heure
            item_h = QTableWidgetItem(row['heure'])
            item_h.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_planning.setItem(r, 0, item_h)

            for c, col in enumerate(JOURS_COLS, 1):
                ecran_brut = row[col]
                jour_date  = sem_dates[c - 1]

                # Filtrer les pubs actives pour ce jour
                pubs_actives = ''
                for i in range(0, len(ecran_brut), 3):
                    code = ecran_brut[i:i+3]
                    if code in ('DEC', 'EXT'):
                        continue   # les jingles ne sont pas filtrés par date ici
                    pub = all_pubs.get(code)
                    if pub and Database.pub_active_pour_date(pub, jour_date):
                        pubs_actives += code

                pubs_codes = [pubs_actives[i:i+3]
                              for i in range(0, len(pubs_actives), 3)]
                nb_pubs = len(pubs_codes)

                # Les jingles ne s'affichent (et ne colorient) que si au moins
                # une pub est active ce jour-là
                if nb_pubs > 0:
                    # Reconstruire ecran_filtre avec DEC/EXT si présents dans le brut
                    brut_codes = [ecran_brut[i:i+3] for i in range(0, len(ecran_brut), 3)]
                    ecran_filtre = ''
                    if 'DEC' in brut_codes:
                        ecran_filtre += 'DEC'
                    ecran_filtre += pubs_actives
                    if 'EXT' in brut_codes:
                        ecran_filtre += 'EXT'
                else:
                    ecran_filtre = ''   # pas de pub active → cellule vide, pas de jingles

                affichage = (f"{nb_pubs} pub{'s' if nb_pubs > 1 else ''}"
                             if nb_pubs else '')

                item = QTableWidgetItem(affichage)
                item.setData(Qt.ItemDataRole.UserRole, ecran_filtre)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                # Coloration basée sur nb_pubs (pas sur ecran_filtre)
                if nb_pubs == 0:
                    item.setBackground(QBrush(QColor('white')))
                    item.setForeground(QBrush(QColor('black')))
                elif (self._pub_selectionnee and
                      self._pub_selectionnee in pubs_codes):
                    item.setBackground(QBrush(QColor('#1a1a2e')))
                    item.setForeground(QBrush(QColor('white')))
                else:
                    item.setBackground(QBrush(QColor('#c8f0c8')))
                    item.setForeground(QBrush(QColor('black')))

                self.table_planning.setItem(r, c, item)

    def _refresh_planning_colors(self):
        """Recolorie uniquement sans recharger depuis la DB."""
        for r in range(self.table_planning.rowCount()):
            for c in range(1, 8):
                item = self.table_planning.item(r, c)
                if not item:
                    continue
                ecran = item.data(Qt.ItemDataRole.UserRole) or item.text()
                codes = [ecran[i:i+3] for i in range(0, len(ecran), 3)
                         if ecran[i:i+3] not in ('DEC', 'EXT')]
                if not ecran:
                    item.setBackground(QBrush(QColor('white')))
                    item.setForeground(QBrush(QColor('black')))
                elif self._pub_selectionnee and self._pub_selectionnee in codes:
                    item.setBackground(QBrush(QColor('#1a1a2e')))
                    item.setForeground(QBrush(QColor('white')))
                else:
                    item.setBackground(QBrush(QColor('#c8f0c8')))
                    item.setForeground(QBrush(QColor('black')))

    # ── Navigation semaine ───────────────────────

    def _semaine_precedente(self):
        self._semaine_offset -= 1
        self._load_planning()

    def _semaine_suivante(self):
        self._semaine_offset += 1
        self._load_planning()

    def _semaine_aujourd_hui(self):
        self._semaine_offset = 0
        self._load_planning()

    # ── Sélection pub ────────────────────────────

    def _on_pub_selected(self, row):
        if row < 0 or row >= self.table_pubs.rowCount():
            return
        numero = self._item_text(self.table_pubs, row, 0)
        desc   = self._item_text(self.table_pubs, row, 2)
        fich_col = 3  # colonne "Durée" est col 3, fichier n'est pas affiché
        # Récupérer le fichier depuis la DB pour le lecteur audio
        pub = self.db.get_pub(numero) if numero else None
        fich = pub.get('fichier', '') if pub else ''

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
        row_idx, heure = self._current_planning_row()
        if not heure:
            return '', '', 1
        col  = self._current_planning_col()
        item = self.table_planning.item(row_idx, col)
        if not item:
            return heure, '', col
        # Lire les codes bruts (stockés dans UserRole), pas le texte d'affichage
        ecran = item.data(Qt.ItemDataRole.UserRole)
        if ecran is None:
            ecran = item.text()   # fallback si UserRole non défini
        return heure, ecran, col

    def _on_planning_cell_click(self, row, col):
        if col < 1:
            return
        if self.chk_coller.isChecked() and self._ecran_copie:
            heure = self._item_text(self.table_planning, row, 0)
            if heure:
                self.db.update_planning_cell(heure, col, self._ecran_copie)
                item = self.table_planning.item(row, col)
                if item:
                    item.setText(self._ecran_copie)
        self._update_ecran_panel()

    def _on_planning_cell_changed(self, row, col, pr, pc):
        self._update_ecran_panel()

    # ── Panneau écran ────────────────────────────

    def _update_ecran_panel(self):
        heure, ecran, col = self._current_ecran()
        self.list_ecran.clear()
        if not ecran:
            self.lbl_duree_ecran.setText("Durée : 0.00 sec")
            self._update_ecran_buttons()
            return
        duree_totale = 0.0
        pub_numero   = self._current_pub_numero()
        decro_path   = self.db.get_config('decro_path', '')
        extro_path   = self.db.get_config('extro_path', '')
        for i in range(0, len(ecran), 3):
            code = ecran[i:i+3]
            if code == 'DEC':
                # Durée du décro depuis pygame si disponible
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
                duree_totale += duree
                self.list_ecran.addItem(f"{code} - {desc}" if desc else code)
        sec   = int(duree_totale)
        cents = round((duree_totale - sec) * 100)
        self.lbl_duree_ecran.setText(f"Durée : {sec}.{cents:02d} sec")
        self._update_ecran_buttons()

    @staticmethod
    def _duree_fichier(path):
        """Retourne la durée en secondes d'un fichier audio, ou 0.0 si échec."""
        if not path:
            return 0.0
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            return pygame.mixer.Sound(path).get_length()
        except Exception:
            return 0.0

    def _update_ecran_buttons(self):
        heure, ecran, col = self._current_ecran()
        pub_numero  = self._current_pub_numero()
        # Compter uniquement les vraies pubs (sans DEC/EXT)
        codes_pubs  = [ecran[i:i+3] for i in range(0, len(ecran), 3)
                       if ecran[i:i+3] not in ('DEC', 'EXT')]
        nb_pubs     = len(codes_pubs)
        exemplaires = codes_pubs.count(pub_numero) if pub_numero else 0
        self.btn_add_to_ecran.setEnabled(
            bool(pub_numero) and bool(heure) and col >= 1 and
            exemplaires < MAX_EXEMPLAIRES and nb_pubs < MAX_PUBS_PAR_ECRAN)
        self.btn_del_from_ecran.setEnabled(
            bool(pub_numero) and exemplaires > 0)
        pos = self.list_ecran.currentRow()
        self.btn_monter.setEnabled(pos > 0)
        self.btn_descendre.setEnabled(
            pos >= 0 and pos < self.list_ecran.count() - 1)

    def _on_ecran_item_selected(self, idx):
        self._update_ecran_buttons()

    # ── Actions catalogue ────────────────────────

    def _ajouter_pub(self):
        if self.db.count_pubs() >= MAX_PUBS:
            QMessageBox.warning(self, "Limite atteinte",
                f"Maximum de {MAX_PUBS} publicités atteint.")
            return
        dlg = DialogPub(self)
        dlg.load_presets(self.db.get_all_presets())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data   = dlg.get_data()
        numero = self.db.next_numero()
        if not numero:
            QMessageBox.critical(self, "Erreur",
                "Impossible de générer un numéro.")
            return
        self.db.add_pub(numero, data['description'], data['duree'],
                        data['fichier'], data['client'],
                        data['date_debut'], data['date_fin'])
        # Insertion dans Radio DJ
        if data.get('fichier'):
            self._radiodj_ajouter(
                data['fichier'], data['duree'],
                numero, data['description'])
        self._load_pubs()
        # Sélectionner la nouvelle pub
        for r in range(self.table_pubs.rowCount()):
            if self._item_text(self.table_pubs, r, 0) == numero:
                self.table_pubs.setCurrentCell(r, 0)
                break
        # Programmation automatique si demandée
        if data.get('prog_auto'):
            places = self._programmer_auto(
                numero, data['client'] or '',
                data['nbr_diff'], data['ecart'],
                data['date_debut'], data['date_fin'])
            self._load_planning()
            self.statusBar().showMessage(
                f"Publicité {numero} ajoutée et programmée dans {places} écran(s).")
        elif data.get('prog_preset') and data.get('preset_id'):
            ok, msg = self._appliquer_preset(
                numero, data['preset_id'],
                data['date_debut'], data['date_fin'])
            self._load_planning()
            self.statusBar().showMessage(msg)
        else:
            self.statusBar().showMessage(f"Publicité {numero} ajoutée.")

    def _programmer_auto(self, numero, client, nbr_diff, ecart,
                          date_debut, date_fin):
        """
        Répartit nbr_diff diffusions de la pub dans les heures types,
        pour chaque JOUR DE SEMAINE (lundi…dimanche) séparément.

        La table planning stocke UN écran par heure+jour_de_semaine (pas par date),
        donc programmer "lundi" vaut pour TOUS les lundis de la campagne.
        On programme les 7 colonnes indépendamment, en ne traitant que les jours
        qui tombent au moins une fois dans la plage date_debut→date_fin.
        """
        today = datetime.now().date()

        # ── Heures types triées ──
        all_rows = self.db.get_all_planning()
        if not all_rows:
            return 0
        all_rows.sort(key=lambda r: r['heure'])
        heures = [r['heure'] for r in all_rows]

        # ── Plage de dates ──
        date_debut_d = date_debut.date() if date_debut and isinstance(date_debut, datetime) else today
        date_fin_d   = date_fin.date()   if date_fin   and isinstance(date_fin,   datetime) else today + timedelta(days=6)

        # ── Déterminer quels jours de semaine (0=lun…6=dim) sont dans la plage ──
        # Un jour de semaine est "actif" si au moins une date de ce jour existe
        # entre date_debut_d et date_fin_d.
        jours_actifs = set()
        jour = date_debut_d
        while jour <= date_fin_d:
            jours_actifs.add(jour.weekday())   # 0=lundi … 6=dimanche
            if len(jours_actifs) == 7:
                break                          # tous les jours actifs, inutile de continuer
            jour += timedelta(days=1)

        # ── Pubs du même client ──
        pubs_meme_client = set()
        if client:
            for p in self.db.get_all_pubs():
                if (p.get('client', '') or '').strip().lower() == client.strip().lower():
                    if p['numero'] != numero:
                        pubs_meme_client.add(p['numero'])

        total_places = 0

        # ── Construction de la grille de disponibilité (heure × jour) ──
        # Pour chaque heure et chaque jour actif, on note si l'écran peut
        # accueillir la pub (True/False).
        # Structure : dispo[heure][jour_idx] = True/False
        dispo = {}
        for row in all_rows:
            h = row['heure']
            dispo[h] = {}
            for jour_idx in sorted(jours_actifs):
                col_name   = JOURS_COLS[jour_idx]
                ecran      = row[col_name]
                pubs_ecran = [ecran[i:i+3] for i in range(0, len(ecran), 3)
                              if ecran[i:i+3] not in ('DEC', 'EXT')]
                ok = (numero not in pubs_ecran
                      and len(pubs_ecran) < MAX_PUBS_PAR_ECRAN
                      and not (client and any(p in pubs_ecran
                                             for p in pubs_meme_client)))
                dispo[h][jour_idx] = ok

        # ── Stratégie de distribution variée ──
        # Objectif : chaque jour sélectionne nbr_diff heures, mais en évitant
        # de toujours prendre les mêmes. On calcule pour chaque heure son
        # "score de charge" = nombre de jours où elle est déjà sélectionnée,
        # et on privilégie les heures les moins chargées.
        #
        # Algorithme :
        # 1. Calculer un ordre de traitement des jours (entrelacé, pas séquentiel)
        # 2. Pour chaque jour, sélectionner nbr_diff heures en priorisant celles
        #    avec le moins d'affectations inter-jours, tout en respectant l'écart.

        jours_tries = sorted(jours_actifs)
        n_jours     = len(jours_tries)

        # Compteur d'affectations par heure (toutes colonnes confondues)
        charge = {h: 0 for h in heures}
        # Mémoriser les sélections : selections[jour_idx] = [heure, …]
        selections = {j: [] for j in jours_tries}

        # Traiter les jours dans un ordre entrelacé (0,4,1,5,2,6,3 pour 7 jours)
        # pour éviter que les premiers jours "épuisent" les meilleures heures.
        step   = max(1, n_jours // 2)
        ordre  = []
        vus    = set()
        idx    = 0
        while len(ordre) < n_jours:
            j = jours_tries[idx % n_jours]
            if j not in vus:
                ordre.append(j)
                vus.add(j)
            idx += step
            if len(vus) == n_jours:
                break
        # Compléter si manquants (au cas où)
        for j in jours_tries:
            if j not in ordre:
                ordre.append(j)

        idx_map = {h: i for i, h in enumerate(heures)}

        for jour_idx in ordre:
            # Heures disponibles pour ce jour, triées par charge croissante
            # puis par position dans la journée (pour garder la cohérence)
            disponibles = [h for h in heures if dispo[h].get(jour_idx, False)]
            if not disponibles:
                continue

            # Trier par charge puis par index pour favoriser les écrans peu utilisés
            disponibles_tries = sorted(disponibles,
                                       key=lambda h: (charge[h], idx_map[h]))

            n_placer = min(nbr_diff, len(disponibles_tries))

            # Sélection avec écart, sur la liste triée par charge
            selectionnees = self._selectionner_heures(
                disponibles_tries, heures, n_placer, ecart,
                respecter_ecart=True, offset=0)
            if len(selectionnees) < n_placer:
                selectionnees = self._selectionner_heures(
                    disponibles_tries, heures, n_placer, ecart,
                    respecter_ecart=False, offset=0)

            selections[jour_idx] = selectionnees[:n_placer]
            for h in selections[jour_idx]:
                charge[h] += 1
                # Marquer comme indisponible pour les prochains jours si écran plein
                # (re-vérification réelle à l'écriture)

        # ── Enregistrer en DB ──
        for jour_idx in jours_tries:
            col_name = JOURS_COLS[jour_idx]
            col_num  = jour_idx + 1
            for heure in selections.get(jour_idx, []):
                row_data     = self.db.get_planning_row(heure)
                ecran_actuel = row_data[col_name] if row_data else ''
                pubs_ecran   = [ecran_actuel[i:i+3]
                                for i in range(0, len(ecran_actuel), 3)
                                if ecran_actuel[i:i+3] not in ('DEC', 'EXT')]
                if numero in pubs_ecran or len(pubs_ecran) >= MAX_PUBS_PAR_ECRAN:
                    continue
                if ecran_actuel.endswith('EXT'):
                    new_ecran = ecran_actuel[:-3] + numero + 'EXT'
                else:
                    new_ecran = ecran_actuel + numero
                self.db.update_planning_cell(heure, col_num, new_ecran)
                total_places += 1

        return total_places

    @staticmethod
    def _selectionner_heures(disponibles, toutes_heures, n_placer,
                              ecart, respecter_ecart=True, offset=0):
        """
        Sélectionne n_placer heures parmi 'disponibles' de façon équilibrée.

        offset : décalage du point de départ dans la liste disponibles (rotation).
                 Permet à chaque jour de semaine de commencer à un endroit différent,
                 évitant ainsi que la pub passe toujours aux mêmes heures.

        Exemple : 24 écrans, 6 diffusions, pas=4
          jour_idx=0 (lundi)    → offset=0  → écrans 0,4,8,12,16,20
          jour_idx=1 (mardi)    → offset=4  → écrans 4,8,12,16,20,0
          jour_idx=2 (mercredi) → offset=8  → écrans 8,12,16,20,0,4
          … etc.
        """
        if not disponibles or n_placer <= 0:
            return []

        n_dispo  = len(disponibles)
        n_placer = min(n_placer, n_dispo)

        # Rotation de la liste selon l'offset
        offset   = offset % n_dispo
        rotated  = disponibles[offset:] + disponibles[:offset]

        # Indices dans toutes_heures pour calculer l'écart réel entre deux heures
        idx_map  = {h: i for i, h in enumerate(toutes_heures)}

        # Répartition équilibrée : n_placer points espacés uniformément
        pas       = n_dispo / n_placer
        candidats = []
        vus       = set()
        for k in range(n_placer):
            i = int(round(k * pas)) % n_dispo
            h = rotated[i]
            if h not in vus:
                candidats.append(h)
                vus.add(h)

        if not respecter_ecart or ecart <= 0:
            return candidats

        # Vérifier et corriger les violations d'écart
        resultat    = []
        dernier_idx = -9999

        for h in candidats:
            idx_global = idx_map.get(h, -1)
            if idx_global < 0:
                continue
            if resultat and abs(idx_global - dernier_idx) <= ecart:
                # Violation : chercher dans la liste rotée la prochaine heure valide
                trouve = False
                for h2 in rotated:
                    idx2 = idx_map.get(h2, -1)
                    if h2 not in resultat and abs(idx2 - dernier_idx) > ecart:
                        resultat.append(h2)
                        dernier_idx = idx2
                        trouve = True
                        break
                if not trouve:
                    return resultat   # l'appelant retentera sans écart
            else:
                resultat.append(h)
                dernier_idx = idx_global

        return resultat

    def _modifier_pub(self):
        row = self.table_pubs.currentRow()
        if row < 0:
            return
        numero = self._item_text(self.table_pubs, row, 0)
        pub    = self.db.get_pub(numero)
        if not pub:
            return
        dlg = DialogPub(self, pub=pub)
        dlg.load_presets(self.db.get_all_presets())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.get_data()
        self.db.update_pub(numero, data['description'], data['duree'],
                           data['fichier'], data['client'],
                           data['date_debut'], data['date_fin'])
        self._load_pubs()

        if data.get('prog_auto'):
            self.db.remove_pub_from_all_planning(numero)
            places = self._programmer_auto(
                numero, data['client'] or '',
                data['nbr_diff'], data['ecart'],
                data['date_debut'], data['date_fin'])
            self._load_planning()
            self.statusBar().showMessage(
                f"Publicité {numero} mise à jour et reprogrammée dans {places} écran(s).")
        elif data.get('prog_preset') and data.get('preset_id'):
            self.db.remove_pub_from_all_planning(numero)
            ok, msg = self._appliquer_preset(
                numero, data['preset_id'],
                data['date_debut'], data['date_fin'])
            self._load_planning()
            self.statusBar().showMessage(msg)
        else:
            self._refresh_planning_colors()
            self.statusBar().showMessage(f"Publicité {numero} mise à jour.")

    def _supprimer_pub(self, avec_fichier=False):
        row = self.table_pubs.currentRow()
        if row < 0:
            return
        if self.table_pubs.rowCount() <= 1:
            QMessageBox.warning(self, "Impossible",
                "La base doit toujours contenir au moins une publicité.")
            return
        numero = self._item_text(self.table_pubs, row, 0)
        desc   = self._item_text(self.table_pubs, row, 2)
        pub    = self.db.get_pub(numero)
        fich   = pub.get('fichier', '') if pub else ''
        msg    = (f"Supprimer '{desc}' ET son fichier sonore ?"
                  if avec_fichier else
                  f"Supprimer '{desc}' (fichier son conservé) ?")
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
        # Suppression dans Radio DJ
        self._radiodj_supprimer(numero)
        self._load_pubs()
        self._load_planning()
        self.statusBar().showMessage(f"Publicité {numero} supprimée.")

    # ── Actions planning ─────────────────────────

    def _ajouter_heure(self):
        dlg = DialogHeure(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        heure = dlg.get_heure()
        if self.db.get_planning_row(heure):
            QMessageBox.warning(self, "Doublon",
                f"L'heure type '{heure}' existe déjà.")
            return
        self.db.add_planning_row(heure)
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
        if self.db.get_planning_row(nouvelle_heure):
            QMessageBox.warning(self, "Doublon",
                f"L'heure type '{nouvelle_heure}' existe déjà.")
            return
        # Renommer : insérer nouvelle ligne, copier les données, supprimer l'ancienne
        row_data = self.db.get_planning_row(heure)
        self.db.add_planning_row(nouvelle_heure)
        self.db.update_planning_row(
            nouvelle_heure,
            row_data['lundi'], row_data['mardi'], row_data['mercredi'],
            row_data['jeudi'], row_data['vendredi'], row_data['samedi'],
            row_data['dimanche'])
        self.db.delete_planning_row(heure)
        self.db.rename_heure_in_presets(heure, nouvelle_heure)
        self._load_planning()
        # Resélectionner la ligne renommée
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
        if self.table_planning.rowCount() <= 1:
            QMessageBox.warning(self, "Impossible",
                "Le planning doit contenir au moins une heure type.")
            return
        if QMessageBox.question(
                self, "Confirmer",
                f"Supprimer l'heure type '{heure}' et tous ses écrans ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.delete_planning_row(heure)
        self.db.delete_heure_from_presets(heure)
        self._load_planning()

    def _vider_heure(self):
        _, heure = self._current_planning_row()
        if not heure:
            return
        if QMessageBox.question(
                self, "Confirmer",
                f"Vider tous les écrans de l'heure type '{heure}' ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.clear_planning_row(heure)
        self._load_planning()
        self._update_ecran_panel()

    def _vider_ecran(self):
        heure, ecran, col = self._current_ecran()
        if not heure:
            return
        self.db.update_planning_cell(heure, col, '')
        row_idx = self.table_planning.currentRow()
        item = self.table_planning.item(row_idx, col)
        if item:
            item.setText('')
            item.setData(Qt.ItemDataRole.UserRole, '')
            item.setBackground(QBrush(QColor('white')))
            item.setForeground(QBrush(QColor('black')))
        self._update_ecran_panel()

    def _vider_tous_ecrans(self):
        if QMessageBox.question(
                self, "Confirmer",
                "Vider TOUS les écrans publicitaires ?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.db.clear_all_planning()
        self._load_planning()
        self._update_ecran_panel()

    def _copier_ecran(self):
        heure, ecran, col = self._current_ecran()
        self._ecran_copie = ecran
        self.chk_coller.setEnabled(True)
        self.statusBar().showMessage(
            f"Écran copié ({len(ecran)//3} pub(s)). "
            "Cochez 'Click = Coller' puis cliquez sur une cellule cible.")

    def _verifier_plage_pub(self, pub_numero, col):
        """Vérifie si la pub est dans sa plage de validité pour le jour sélectionné.
        La comparaison se fait uniquement sur la DATE (jour/mois/année) :
          - date_debut : la pub peut être diffusée à partir de ce jour (heure ignorée)
          - date_fin   : la pub peut être diffusée jusqu'à ce jour inclus (heure ignorée)
        Retourne True si la planification est autorisée, False sinon."""
        pub = self.db.get_pub(pub_numero)
        if not pub:
            return True  # pub introuvable : on laisse passer

        debut = pub.get('date_debut')
        fin   = pub.get('date_fin')

        # Aucune contrainte de dates : toujours autorisé
        if not debut and not fin:
            return True

        # Date du jour de la cellule cible (sans l'heure)
        sem_dates = self._semaine_dates()
        jour_date = sem_dates[col - 1]   # objet date (date uniquement)

        # date_debut : le jour de diffusion doit être >= au jour de début
        if debut and isinstance(debut, datetime):
            if jour_date < debut.date():
                return False

        # date_fin : le jour de diffusion doit être <= au jour de fin
        if fin and isinstance(fin, datetime):
            if jour_date > fin.date():
                return False

        return True

    def _ajouter_dans_ecran(self):
        pub_numero = self._current_pub_numero()
        heure, ecran, col = self._current_ecran()
        if not pub_numero or not heure:
            return
        # Compter uniquement les vraies pubs (sans DEC/EXT)
        codes_pubs  = [ecran[i:i+3] for i in range(0, len(ecran), 3)
                       if ecran[i:i+3] not in ('DEC', 'EXT')]
        nb_pubs     = len(codes_pubs)
        exemplaires = codes_pubs.count(pub_numero)
        if nb_pubs >= MAX_PUBS_PAR_ECRAN:
            QMessageBox.warning(self, "Écran plein",
                f"Maximum {MAX_PUBS_PAR_ECRAN} publicités par écran.")
            return
        if exemplaires >= MAX_EXEMPLAIRES:
            QMessageBox.warning(self, "Limite",
                f"Maximum {MAX_EXEMPLAIRES} exemplaires par écran.")
            return
        # ── Vérification de la plage de validité de la campagne ──
        if not self._verifier_plage_pub(pub_numero, col):
            QMessageBox.warning(self, "Planification impossible",
                "Planification impossible. Vérifiez les dates et heures de la campagne.")
            return
        # Insérer la pub AVANT l'extro (s'il est présent en dernière position)
        if ecran.endswith('EXT'):
            new_ecran = ecran[:-3] + pub_numero + 'EXT'
        else:
            new_ecran = ecran + pub_numero
        self._ecrire_ecran(heure, col, new_ecran)
        self._update_ecran_panel()
        self._refresh_planning_colors()

    def _retirer_de_ecran(self):
        pub_numero = self._current_pub_numero()
        heure, ecran, col = self._current_ecran()
        if not pub_numero or not heure:
            return
        idx = ecran.find(pub_numero)
        if idx == -1:
            return
        new_ecran = ecran[:idx] + ecran[idx+3:]
        self._ecrire_ecran(heure, col, new_ecran)
        self._update_ecran_panel()
        self._refresh_planning_colors()

    def _monter_pub(self):
        pos = self.list_ecran.currentRow()
        if pos <= 0:
            return
        heure, ecran, col = self._current_ecran()
        codes = [ecran[i:i+3] for i in range(0, len(ecran), 3)]
        codes[pos], codes[pos-1] = codes[pos-1], codes[pos]
        new_ecran = ''.join(codes)
        self._ecrire_ecran(heure, col, new_ecran)
        self._update_ecran_panel()
        self.list_ecran.setCurrentRow(pos - 1)

    def _descendre_pub(self):
        pos = self.list_ecran.currentRow()
        if pos < 0 or pos >= self.list_ecran.count() - 1:
            return
        heure, ecran, col = self._current_ecran()
        codes = [ecran[i:i+3] for i in range(0, len(ecran), 3)]
        codes[pos], codes[pos+1] = codes[pos+1], codes[pos]
        new_ecran = ''.join(codes)
        self._ecrire_ecran(heure, col, new_ecran)
        self._update_ecran_panel()
        self.list_ecran.setCurrentRow(pos + 1)

    def _ecrire_ecran(self, heure, col, new_ecran):
        """Sauvegarde new_ecran en DB et met à jour la cellule du planning
        (texte d'affichage + UserRole) sans recharger toute la grille."""
        self.db.update_planning_cell(heure, col, new_ecran)
        item = self.table_planning.item(self.table_planning.currentRow(), col)
        if not item:
            return
        # Recalculer le texte d'affichage (nb pubs uniquement, sans jingles)
        codes    = [new_ecran[i:i+3] for i in range(0, len(new_ecran), 3)]
        nb_pubs  = sum(1 for c in codes if c not in ('DEC', 'EXT'))
        affichage = f"{nb_pubs} pub{'s' if nb_pubs > 1 else ''}" if nb_pubs else ''
        item.setText(affichage)
        item.setData(Qt.ItemDataRole.UserRole, new_ecran)

    # ── Utilitaires ─────────────────────────────

    @staticmethod
    def _item_text(table, row, col):
        if row < 0:
            return ''
        item = table.item(row, col)
        return item.text() if item else ''

    # ── Décro / Extro ────────────────────────────

    def _load_jingles(self):
        """Charge les chemins décro/extro depuis la DB et les affiche."""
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
        """Charge le décro dans le lecteur audio existant et lance la lecture."""
        path = self.edit_decro.text().strip()
        if not path:
            return
        self.audio_player.set_file(path)
        self.audio_player.play()

    def _ecouter_extro(self):
        """Charge l'extro dans le lecteur audio existant et lance la lecture."""
        path = self.edit_extro.text().strip()
        if not path:
            return
        self.audio_player.set_file(path)
        self.audio_player.play()

    def _appliquer_jingles(self):
        """
        Insère le décro en 1ère position et l'extro en dernière position
        de chaque écran non vide. Les jingles sont stockés tels quels
        (chemin complet) dans une colonne dédiée — mais ici on les injecte
        dans l'affichage du panneau écran, PAS dans la table planning
        (qui ne stocke que des numéros de pubs sur 3 chars).

        Approche retenue : stocker décro/extro comme marqueurs spéciaux
        dans la config, et les afficher/injecter dynamiquement dans le
        panneau "Contenu de l'écran" et dans le rapport.
        """
        decro = self.edit_decro.text().strip()
        extro = self.edit_extro.text().strip()

        if not decro and not extro:
            QMessageBox.information(self, "Aucun jingle",
                "Définissez d'abord un décro pub et/ou un extro pub.")
            return

        all_rows = self.db.get_all_planning()
        modif    = 0

        for row in all_rows:
            for j, col in enumerate(JOURS_COLS):
                ecran = row[col]
                if not ecran.strip():
                    continue   # écran vide : on ne touche pas

                # Extraire les codes pubs (3 chars chacun) en ignorant
                # les marqueurs jingles déjà présents (DECRO / EXTRO)
                codes = [ecran[i:i+3] for i in range(0, len(ecran), 3)
                         if ecran[i:i+3] not in ('DEC', 'EXT')]

                # Reconstruire avec décro/extro
                nouveau = ''
                if decro:
                    nouveau += 'DEC'
                nouveau += ''.join(codes)
                if extro:
                    nouveau += 'EXT'

                if nouveau != ecran:
                    self.db.update_planning_cell(row['heure'], j + 1, nouveau)
                    modif += 1

        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Décro/Extro appliqués sur {modif} écran(s).")

    def _supprimer_jingles(self):
        """Retire les marqueurs DEC et EXT de tous les écrans."""
        all_rows = self.db.get_all_planning()
        modif = 0
        for row in all_rows:
            for j, col in enumerate(JOURS_COLS):
                ecran = row[col]
                if 'DEC' not in [ecran[i:i+3] for i in range(0, len(ecran), 3)] and                    'EXT' not in [ecran[i:i+3] for i in range(0, len(ecran), 3)]:
                    continue
                nouveau = ''.join(ecran[i:i+3]
                                  for i in range(0, len(ecran), 3)
                                  if ecran[i:i+3] not in ('DEC', 'EXT'))
                if nouveau != ecran:
                    self.db.update_planning_cell(row['heure'], j + 1, nouveau)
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
        Applique le preset à la pub 'numero'.
        Retourne (True, message) ou (False, message_erreur).
        Vérifie d'abord tous les conflits avant d'écrire quoi que ce soit.
        """
        slots = self.db.get_preset_slots(preset_id)
        if not slots:
            return False, "Le preset sélectionné ne contient aucun créneau."

        today = datetime.now().date()
        date_debut_d = date_debut.date() if date_debut and isinstance(
            date_debut, datetime) else today
        date_fin_d   = date_fin.date()   if date_fin   and isinstance(
            date_fin,   datetime) else None

        # Filtrer les slots selon les jours actifs dans la plage de dates
        jours_actifs = set()
        if date_fin_d:
            jour = date_debut_d
            while jour <= date_fin_d:
                jours_actifs.add(jour.weekday())
                if len(jours_actifs) == 7:
                    break
                jour += timedelta(days=1)
        else:
            jours_actifs = set(range(7))

        # Convertir les slots filtrés en (heure, col_name)
        slots_actifs = []
        for s in slots:
            try:
                jour_idx = JOURS_COLS.index(s['jour'])
            except ValueError:
                continue
            if jour_idx in jours_actifs:
                slots_actifs.append((s['heure'], s['jour'], jour_idx))

        if not slots_actifs:
            return False, "Aucun créneau du preset ne correspond à la plage de dates."

        # ── Récupérer le client de la pub ──
        pub = self.db.get_pub(numero)
        client = (pub.get('client', '') or '').strip().lower() if pub else ''

        # Pubs du même client (pour détection conflit client)
        pubs_meme_client = set()
        if client:
            for p in self.db.get_all_pubs():
                if (p.get('client', '') or '').strip().lower() == client:
                    if p['numero'] != numero:
                        pubs_meme_client.add(p['numero'])

        # ── Vérification préalable des conflits bloquants ──
        conflits = []
        conflits_client = []   # conflits non bloquants (même client)

        for heure, col_name, jour_idx in slots_actifs:
            row_data = self.db.get_planning_row(heure)
            if not row_data:
                conflits.append(
                    f"{heure} / {JOURS_NOMS[jour_idx]} : heure type introuvable")
                continue
            ecran = row_data[col_name]
            pubs_ecran = [ecran[i:i+3] for i in range(0, len(ecran), 3)
                          if ecran[i:i+3] not in ('DEC', 'EXT')]
            if numero in pubs_ecran:
                conflits.append(
                    f"{heure} / {JOURS_NOMS[jour_idx]} : publicité déjà présente")
            elif len(pubs_ecran) >= MAX_PUBS_PAR_ECRAN:
                conflits.append(
                    f"{heure} / {JOURS_NOMS[jour_idx]} : écran plein "
                    f"({len(pubs_ecran)}/{MAX_PUBS_PAR_ECRAN})")
            elif client and any(p in pubs_ecran for p in pubs_meme_client):
                conflits_client.append(
                    f"{heure} / {JOURS_NOMS[jour_idx]}")

        # Conflits bloquants (écran plein, pub déjà présente, heure introuvable)
        if conflits:
            msg_conflits = "\n".join(f"  • {c}" for c in conflits[:15])
            if len(conflits) > 15:
                msg_conflits += f"\n  … et {len(conflits)-15} autre(s)"
            QMessageBox.warning(
                self, "Conflits détectés",
                f"Impossible d'appliquer le preset — {len(conflits)} conflit(s) :\n\n"
                f"{msg_conflits}\n\n"
                "Veuillez résoudre ces conflits avant d'appliquer le preset.")
            return False, "Application du preset annulée (conflits détectés)."

        # Conflits client (non bloquants — demande confirmation)
        if conflits_client:
            rep = QMessageBox.question(
                self, "Conflit client",
                "Un ou plusieurs écrans contiennent déjà une publicité de ce client.\n"
                "Souhaitez-vous continuer ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if rep != QMessageBox.StandardButton.Yes:
                return False, "Application du preset annulée."

        # ── Enregistrement ──
        places = 0
        for heure, col_name, jour_idx in slots_actifs:
            row_data     = self.db.get_planning_row(heure)
            ecran_actuel = row_data[col_name] if row_data else ''
            if ecran_actuel.endswith('EXT'):
                new_ecran = ecran_actuel[:-3] + numero + 'EXT'
            else:
                new_ecran = ecran_actuel + numero
            self.db.update_planning_cell(heure, jour_idx + 1, new_ecran)
            places += 1

        preset = self.db.get_preset(preset_id)
        nom    = preset['nom'] if preset else str(preset_id)
        return True, f"Preset \"{nom}\" appliqué : {places} écran(s) programmé(s)."

    def _melanger_publicites(self):
        """
        1. Retire DEC/EXT de tous les écrans.
        2. Mélange aléatoirement les pubs dans chaque écran contenant
           au moins 2 publicités.
        3. Réapplique DEC/EXT sur tous les écrans non vides.
        """
        import random

        rep = QMessageBox.question(
            self, "Mélanger les publicités",
            "Cette action va mélanger aléatoirement l'ordre des publicités "
            "dans chaque écran contenant au moins 2 spots.\n\n"
            "Le décro et l'extro pub seront retirés puis réappliqués.\n\n"
            "Continuer ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if rep != QMessageBox.StandardButton.Yes:
            return

        all_rows = self.db.get_all_planning()
        nb_melanges = 0

        for row in all_rows:
            for j, col in enumerate(JOURS_COLS):
                ecran = row[col]
                if not ecran:
                    continue

                # Extraire les pubs (sans DEC/EXT)
                codes = [ecran[i:i+3] for i in range(0, len(ecran), 3)]
                pubs  = [c for c in codes if c not in ('DEC', 'EXT')]

                if len(pubs) < 2:
                    # Rien à mélanger (0 ou 1 pub)
                    # On retire quand même DEC/EXT pour la passe suivante
                    nouveau = ''.join(pubs)
                else:
                    random.shuffle(pubs)
                    nouveau = ''.join(pubs)
                    nb_melanges += 1

                if nouveau != ecran:
                    self.db.update_planning_cell(row['heure'], j + 1, nouveau)

        # Réappliquer décro/extro sur tous les écrans non vides
        self._appliquer_jingles()

        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Mélange effectué sur {nb_melanges} écran(s).")

    def _update_status(self):
        nb   = self.db.count_pubs()
        nb_h = len(self.db.get_all_planning())
        self.statusBar().showMessage(
            f"{nb} publicité(s) — {nb_h} heure(s) type")

    # ── Menu contextuel catalogue ────────────────

    def _menu_contextuel_pub(self, pos):
        """Affiche un menu contextuel sur clic droit dans le catalogue."""
        from PyQt6.QtWidgets import QMenu
        row = self.table_pubs.rowAt(pos.y())
        if row < 0:
            return
        self.table_pubs.setCurrentCell(row, 0)
        menu = QMenu(self)
        action_rapport  = menu.addAction("📄 Générer rapport de diffusion (PDF)")
        action_effacer  = menu.addAction("🗑 Effacer la programmation de cette publicité")
        action = menu.exec(self.table_pubs.viewport().mapToGlobal(pos))
        if action == action_rapport:
            self._generer_rapport_pdf(row)
        elif action == action_effacer:
            self._effacer_programmation_pub(row)

    def _effacer_programmation_pub(self, row):
        """Retire la pub de tous les écrans du planning après confirmation."""
        numero = self._item_text(self.table_pubs, row, 0)
        desc   = self._item_text(self.table_pubs, row, 2)
        rep = QMessageBox.question(
            self, "Confirmer",
            f"Effacer toute la programmation de la publicité \"{desc}\" ({numero}) ?\n\n"
            "Cette action retirera la publicité de tous les écrans du planning.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if rep != QMessageBox.StandardButton.Yes:
            return
        self.db.remove_pub_from_all_planning(numero)
        self._load_planning()
        self._update_ecran_panel()
        self.statusBar().showMessage(
            f"Programmation de la publicité {numero} effacée.")

    def _generer_rapport_pdf(self, row):
        """Génère et ouvre un rapport PDF de diffusion pour la pub sélectionnée."""
        import os, tempfile, subprocess, sys
        from datetime import datetime as dt

        numero = self._item_text(self.table_pubs, row, 0)
        pub    = self.db.get_pub(numero)
        if not pub:
            return

        # Demander où sauvegarder
        desc_safe = "".join(c if c.isalnum() or c in " _-" else "_"
                            for c in pub.get("description", numero))
        default_name = f"Rapport_{numero}_{desc_safe}.pdf"
        path, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le rapport", default_name,
            "PDF (*.pdf)")
        if not path:
            return

        try:
            self._creer_pdf_rapport(pub, path)
            # Ouvrir le PDF avec l'application par défaut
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

    def _creer_pdf_rapport(self, pub, path):
        """Construit le PDF du rapport de diffusion avec reportlab."""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                        Table, TableStyle, HRFlowable)
        from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

        doc    = SimpleDocTemplate(path, pagesize=A4,
                                   topMargin=2*cm, bottomMargin=2*cm,
                                   leftMargin=2*cm, rightMargin=2*cm)
        styles = getSampleStyleSheet()
        story  = []

        # ── Styles personnalisés ──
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
        normal = styles["Normal"]
        normal.fontSize = 9

        now = datetime.now()

        # ── En-tête ──
        story.append(Paragraph("Rapport de diffusion", titre_style))
        story.append(Paragraph(
            f"Généré le {now.strftime('%d/%m/%Y à %H:%M')}",
            sous_titre_style))
        story.append(HRFlowable(width="100%", thickness=1,
                                color=colors.HexColor("#1a1a2e")))
        story.append(Spacer(1, 12))

        # ── Fiche publicité ──
        story.append(Paragraph("Informations de la publicité", section_style))

        debut_fmt = (pub["date_debut"].strftime("%d/%m/%Y %H:%M")
                     if pub.get("date_debut") else "Non définie")
        fin_fmt   = (pub["date_fin"].strftime("%d/%m/%Y %H:%M")
                     if pub.get("date_fin") else "Non définie")
        statut    = Database.statut_pub(pub)
        statut_lbl = {"future": "Pas encore active", "expiree": "Expirée",
                      "active": "Active"}.get(statut, statut)
        statut_col = {"future": colors.HexColor("#004085"),
                      "expiree": colors.HexColor("#721c24"),
                      "active": colors.HexColor("#155724")}.get(statut, colors.black)

        fiche_data = [
            ["N° publicité",  pub.get("numero", "")],
            ["Description",   pub.get("description", "")],
            ["Client",        pub.get("client", "") or "—"],
            ["Durée",         f"{pub.get('duree', 0)} sec"],
            ["Date de début", debut_fmt],
            ["Date de fin",   fin_fmt],
            ["Statut",        statut_lbl],
        ]
        fiche_table = Table(fiche_data, colWidths=[4*cm, 13*cm])
        fiche_style = TableStyle([
            ("FONTNAME",    (0,0), (0,-1), "Helvetica-Bold"),
            ("FONTNAME",    (1,0), (1,-1), "Helvetica"),
            ("FONTSIZE",    (0,0), (-1,-1), 9),
            ("TEXTCOLOR",   (0,0), (0,-1), colors.HexColor("#555555")),
            ("TEXTCOLOR",   (1,5), (1,5), statut_col),
            ("FONTNAME",    (1,6), (1,6), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0,0), (-1,-1),
             [colors.HexColor("#f8f9fa"), colors.white]),
            ("GRID",        (0,0), (-1,-1), 0.25, colors.HexColor("#dee2e6")),
            ("VALIGN",      (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING",  (0,0), (-1,-1), 5),
            ("BOTTOMPADDING",(0,0), (-1,-1), 5),
            ("LEFTPADDING", (0,0), (-1,-1), 6),
        ])
        fiche_table.setStyle(fiche_style)
        story.append(fiche_table)
        story.append(Spacer(1, 14))

        # ── Planning de diffusion ──
        story.append(Paragraph("Planning de diffusion", section_style))
        story.append(HRFlowable(width="100%", thickness=0.5,
                                color=colors.HexColor("#dee2e6")))
        story.append(Spacer(1, 6))

        planning_rows = self.db.get_all_planning()
        numero        = pub["numero"]

        # Construire le tableau : une ligne par heure, une colonne par jour
        entete = ["Heure"] + JOURS_NOMS
        data   = [entete]
        total_par_jour = [0] * 7
        total_global   = 0

        for row_data in sorted(planning_rows, key=lambda r: r["heure"]):
            ligne = [row_data["heure"]]
            for j, col in enumerate(JOURS_COLS):
                ecran = row_data[col]
                # Exclure DEC/EXT du décompte de la pub
                nb = sum(1 for i in range(0, len(ecran), 3)
                         if ecran[i:i+3] == numero)
                if nb > 0:
                    total_par_jour[j] += nb
                    total_global      += nb
                ligne.append(str(nb) if nb > 0 else "")
            data.append(ligne)

        # Ligne totaux
        totaux = ["TOTAL"] + [str(t) if t > 0 else "" for t in total_par_jour]
        data.append(totaux)

        col_w  = [2*cm] + [2.1*cm]*7
        plan_table = Table(data, colWidths=col_w, repeatRows=1)
        plan_style = TableStyle([
            # En-tête
            ("BACKGROUND",   (0,0), (-1,0), colors.HexColor("#1a1a2e")),
            ("TEXTCOLOR",    (0,0), (-1,0), colors.white),
            ("FONTNAME",     (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE",     (0,0), (-1,0), 8),
            ("ALIGN",        (0,0), (-1,0), "CENTER"),
            # Corps
            ("FONTNAME",     (0,1), (0,-2), "Helvetica-Bold"),
            ("FONTNAME",     (1,1), (-1,-2), "Helvetica"),
            ("FONTSIZE",     (0,1), (-1,-1), 8),
            ("ALIGN",        (1,0), (-1,-1), "CENTER"),
            ("ROWBACKGROUNDS",(0,1), (-1,-2),
             [colors.HexColor("#f8f9fa"), colors.white]),
            # Cellules avec diffusions
            ("TEXTCOLOR",    (1,1), (-1,-2), colors.HexColor("#155724")),
            ("FONTNAME",     (1,1), (-1,-2), "Helvetica-Bold"),
            # Ligne totaux
            ("BACKGROUND",   (0,-1), (-1,-1), colors.HexColor("#e9ecef")),
            ("FONTNAME",     (0,-1), (-1,-1), "Helvetica-Bold"),
            ("FONTSIZE",     (0,-1), (-1,-1), 8),
            ("ALIGN",        (0,-1), (-1,-1), "CENTER"),
            # Grille
            ("GRID",         (0,0), (-1,-1), 0.25, colors.HexColor("#dee2e6")),
            ("TOPPADDING",   (0,0), (-1,-1), 4),
            ("BOTTOMPADDING",(0,0), (-1,-1), 4),
        ])
        plan_table.setStyle(plan_style)
        story.append(plan_table)
        story.append(Spacer(1, 14))

        # ── Statistiques ──
        story.append(Paragraph("Statistiques de diffusion", section_style))
        story.append(HRFlowable(width="100%", thickness=0.5,
                                color=colors.HexColor("#dee2e6")))
        story.append(Spacer(1, 6))

        nb_heures_planifiees = sum(
            1 for row_data in planning_rows
            for col in JOURS_COLS
            if numero in [row_data[col][i:i+3]
                          for i in range(0, len(row_data[col]), 3)])

        stats_data = [
            ["Diffusions totales par semaine", str(total_global)],
            ["Diffusions par jour (moy.)",
             f"{total_global/7:.1f}" if total_global else "0"],
            ["Écrans occupés",
             f"{nb_heures_planifiees} / {len(planning_rows) * 7}"],
        ]
        stats_table = Table(stats_data, colWidths=[9*cm, 8*cm])
        stats_style = TableStyle([
            ("FONTNAME",    (0,0), (0,-1), "Helvetica-Bold"),
            ("FONTNAME",    (1,0), (1,-1), "Helvetica"),
            ("FONTSIZE",    (0,0), (-1,-1), 9),
            ("TEXTCOLOR",   (0,0), (0,-1), colors.HexColor("#555555")),
            ("ROWBACKGROUNDS", (0,0), (-1,-1),
             [colors.HexColor("#f8f9fa"), colors.white]),
            ("GRID",        (0,0), (-1,-1), 0.25, colors.HexColor("#dee2e6")),
            ("TOPPADDING",  (0,0), (-1,-1), 5),
            ("BOTTOMPADDING",(0,0), (-1,-1), 5),
            ("LEFTPADDING", (0,0), (-1,-1), 6),
        ])
        stats_table.setStyle(stats_style)
        story.append(stats_table)

        # ── Pied de page ──
        story.append(Spacer(1, 20))
        story.append(HRFlowable(width="100%", thickness=0.5,
                                color=colors.HexColor("#dee2e6")))
        story.append(Paragraph(
            f"Rapport confidentiel — {now.strftime('%d/%m/%Y')}",
            ParagraphStyle("footer", fontSize=7, textColor=colors.grey,
                           alignment=TA_CENTER, spaceBefore=4)))

        doc.build(story)

    def closeEvent(self, event):
        self.audio_player.stop()
        self.radiodj.close()

        # Vérifier si tous les écrans non-vides ont un décro et/ou extro
        decro = self.db.get_config('decro_path', '')
        extro = self.db.get_config('extro_path', '')

        # La vérification n'a de sens que si au moins un jingle est défini
        if decro or extro:
            all_rows = self.db.get_all_planning()
            ecrans_sans_jingle = False
            for row in all_rows:
                for col in JOURS_COLS:
                    ecran = row[col]
                    if not ecran:
                        continue   # écran vide : on ignore
                    codes = [ecran[i:i+3] for i in range(0, len(ecran), 3)]
                    pubs  = [c for c in codes if c not in ('DEC', 'EXT')]
                    if not pubs:
                        continue   # que des jingles, pas de pub : on ignore
                    # Écran avec pub(s) : vérifier la présence des jingles
                    if (decro and 'DEC' not in codes) or                        (extro and 'EXT' not in codes):
                        ecrans_sans_jingle = True
                        break
                if ecrans_sans_jingle:
                    break

            if ecrans_sans_jingle:
                rep = QMessageBox.question(
                    self,
                    "Décro/Extro manquants",
                    "Certains écrans publicitaires ne possèdent pas de "
                    "Décro/Extro Pub.\nSouhaitez-vous les ajouter ?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if rep == QMessageBox.StandardButton.Yes:
                    self._appliquer_jingles()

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
    erreur = ""

    while True:
        result = create_database_if_needed(params)
        if result is True:
            break
        if not erreur:
            erreur = str(result)
        dlg = DialogConnexion(message=erreur)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            sys.exit(0)
        params = dlg.get_params()
        erreur = ""
        result = create_database_if_needed(params)
        if result is True:
            break
        erreur = str(result)

    db = Database()
    if not db.connect(**params):
        sys.exit(1)
    db.create_tables()

    win = MainWindow(db)
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
