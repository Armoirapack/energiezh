#!/bin/sh
# Copie les sauvegardes nocturnes de Fluzh vers Google Drive (rclone), puis garde
# les KEEP plus récentes. On compte des fichiers, pas des jours : si fluzh s'arrête,
# les anciennes copies restent. Lancé chaque nuit par fluzh-sauvegarde.timer.
set -eu

SRC="${FLUZH_BACKUP_DIR:-$HOME/fluzh/data/backups}"
DEST="${FLUZH_BACKUP_REMOTE:-gdrive:fluzh-sauvegardes}"
KEEP="${FLUZH_BACKUP_KEEP:-7}"
PATTERN="fluzh-*.sqlite.gz"

rclone copy "$SRC" "$DEST" --include "$PATTERN"

# Noms datés (fluzh-AAAA-MM-JJ) : l'ordre alphabétique est l'ordre chronologique.
rclone lsf "$DEST" --files-only --include "$PATTERN" | sort | head -n "-$KEEP" |
  while read -r old; do
    rclone deletefile "$DEST/$old"
  done

# Pour fluzh : date du dernier envoi réussi (alerte « sauvegarde en retard », ALR-07).
touch "$SRC/.drive-ok"

echo "Sauvegardes sur $DEST :"
rclone lsl "$DEST" --include "$PATTERN"
