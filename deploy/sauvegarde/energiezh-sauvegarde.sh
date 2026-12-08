#!/bin/sh
# Copie les sauvegardes nocturnes d'energiezh vers Google Drive (rclone), puis garde
# les KEEP plus récentes. On compte des fichiers, pas des jours : si energiezh s'arrête,
# les anciennes copies restent. Lancé chaque nuit par energiezh-sauvegarde.timer.
set -eu

SRC="${ENERGIEZH_BACKUP_DIR:-$HOME/energiezh/data/backups}"
DEST="${ENERGIEZH_BACKUP_REMOTE:-gdrive:energiezh-sauvegardes}"
KEEP="${ENERGIEZH_BACKUP_KEEP:-7}"
PATTERN="energiezh-*.sqlite.gz"

rclone copy "$SRC" "$DEST" --include "$PATTERN"

# Noms datés (energiezh-AAAA-MM-JJ) : l'ordre alphabétique est l'ordre chronologique.
rclone lsf "$DEST" --files-only --include "$PATTERN" | sort | head -n "-$KEEP" |
  while read -r old; do
    rclone deletefile "$DEST/$old"
  done

# Pour energiezh : date du dernier envoi réussi (alerte « sauvegarde en retard », ALR-07).
touch "$SRC/.drive-ok"

echo "Sauvegardes sur $DEST :"
rclone lsl "$DEST" --include "$PATTERN"
