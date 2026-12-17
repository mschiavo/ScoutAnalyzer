#!/bin/sh
# Run once on the NAS as root (or with sudo) to allow passwordless Docker deploys.
set -eu

if [ "$#" -ne 1 ] || ! printf '%s' "$1" | grep -Eq '^[A-Za-z_][A-Za-z0-9_.-]*[$]?$'; then
    printf 'Usage: sudo sh configure_synology_docker_sudo.sh <ssh-user>\n' >&2
    exit 2
fi

deploy_user=$1
docker_bin=$(command -v docker || true)
if [ -z "$docker_bin" ] || [ ! -x "$docker_bin" ]; then
    printf '%s\n' 'Comando docker non trovato nel PATH.' >&2
    exit 1
fi

sudoers_dir=/etc/sudoers.d
sudoers_file="$sudoers_dir/scoutanalyzer-docker"
visudo=$(command -v visudo || true)
if [ -z "$visudo" ]; then
    printf '%s\n' 'visudo non è disponibile sul NAS; non è stata modificata la configurazione sudo.' >&2
    exit 1
fi

umask 077
temporary_file=$(mktemp "$sudoers_dir/.scoutanalyzer-docker.XXXXXX")
trap 'rm -f "$temporary_file"' EXIT HUP INT TERM
printf '%s ALL=(root) NOPASSWD: %s\n' "$deploy_user" "$docker_bin" > "$temporary_file"
chmod 0440 "$temporary_file"
if ! "$visudo" -cf "$temporary_file"; then
    printf '%s\n' 'Configurazione sudo non valida; nessuna modifica applicata.' >&2
    exit 1
fi
mv -f "$temporary_file" "$sudoers_file"
trap - EXIT HUP INT TERM
printf 'Configurato sudo senza password per %s e %s.\n' "$deploy_user" "$docker_bin"
printf '%s\n' 'Docker consente accesso equivalente a root: limita l’accesso all’account SSH dedicato al deploy.'
