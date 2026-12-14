#!/bin/bash
# Root half of `omaface setup`: settings, the service, and one omaFace line
# above the password in each PAM stack. Run through the omaface command:
#   setup-root <login: greetd|sddm|yes|no> <webcam: yes|no>
# Safe to re-run: every step is idempotent and PAM edits are made once.
# `omaface uninstall` (teardown) reverses it.

set -euo pipefail

LOGIN=${1:-no}
WEBCAM=${2:-no}
[[ $LOGIN == yes ]] && LOGIN=sddm

LIB=@PREFIX@/lib/omaface
SHARE=@PREFIX@/share/omaface
CONF=/etc/omaface/config
PAM_BACKUP=/var/lib/omaface/pam-backup
PAM_LINE="pam_exec.so quiet $LIB/omaface-pam"
MARK="# omaface: omaFace first, then the usual password (omaface uninstall removes this)"
GREETD_DROPIN=/etc/systemd/system/greetd.service.d/50-omaface.conf
GREETD_DIR=/var/lib/omaface/greeter

(( EUID == 0 )) || { echo "run through: omaface setup" >&2; exit 1; }
source "$LIB/pam.sh"

# Re-validate the login backend as root rather than trusting the caller's flag.
if [[ $LOGIN != no ]]; then
  detected=$(login_backend)
  [[ $detected == "$LOGIN" ]] || LOGIN=$detected
  [[ $LOGIN == none ]] && LOGIN=no
fi

had_login_pam=0
if grep -q omaface-pam /etc/pam.d/omarchy-login 2>/dev/null || grep -q omaface-pam /etc/pam.d/sddm 2>/dev/null; then
  had_login_pam=1
fi

echo "  settings (kept if they already exist)"
install -d -m0755 /etc/omaface /var/lib/omaface
[[ -f $CONF ]] || install -m0644 "$SHARE/config" "$CONF"
set_conf() {
  if grep -qE "^[[:space:]]*$1[[:space:]]*=" "$CONF"; then
    sed -i "s/^[[:space:]]*$1[[:space:]]*=.*/$1=$2/" "$CONF"
  else
    echo "$1=$2" >>"$CONF"
  fi
}
if [[ $LOGIN == no ]]; then
  # No supported greeter on this machine: nothing to show a face to at login.
  set_conf login off
elif (( ! had_login_pam )); then
  # First time wiring up a supported login screen (including after an earlier
  # setup on Omarchy 4.6 before greetd login support existed).
  set_conf login on
fi
if [[ $WEBCAM == yes ]]; then
  # No IR camera: the regular webcam, everywhere, with its liveness checks.
  set_conf rgb_fallback on
fi

echo "  service"
systemd-tmpfiles --create omaface.conf
systemctl daemon-reload
systemctl enable --now omaface.socket >/dev/null

echo "  PAM"
install -d -m0700 "$PAM_BACKUP"

# polkit keeps its stack in /usr/lib/pam.d unless something (Omarchy's
# fingerprint setup) made an /etc copy. Make one from the vendor file, and
# remember that we did, so teardown can take it away again.
if [[ ! -f /etc/pam.d/polkit-1 ]]; then
  src=$(polkit_pam_file) || { echo "polkit has no PAM configuration" >&2; exit 1; }
  install -m0644 "$src" /etc/pam.d/polkit-1
  touch "$PAM_BACKUP/polkit-1.created"
fi

for f in sudo polkit-1 sddm omarchy-login; do
  [[ -f /etc/pam.d/$f ]] || continue
  [[ -f $PAM_BACKUP/$f ]] || cp -a "/etc/pam.d/$f" "$PAM_BACKUP/$f"
done

# insert_before <file> <module args> <anchor regex...>
# One omaFace line right above the password, so success skips the password
# prompt and anything else falls straight through to it.
insert_before() {
  local file=$1 args=$2
  shift 2
  grep -q omaface-pam "$file" && return 0
  local anchor
  anchor=$(pam_anchor "$file" "$@") || { echo "unexpected layout in $file; not changed" >&2; return 1; }
  local tmp
  tmp=$(mktemp "$file.omaface.XXXXXX")
  awk -v anchor="$anchor" -v mark="$MARK" -v line="auth      sufficient  $args" '
    $0 ~ anchor && !done { print mark; print line; done = 1 }
    { print }
  ' "$file" >"$tmp"
  chmod --reference="$file" "$tmp"
  chown --reference="$file" "$tmp"
  mv "$tmp" "$file"
}

# For Omarchy's greetd stack (/etc/pam.d/omarchy-login), keep securetty,
# nologin, valid shell, and faillock preauth checks ahead of omaface-pam so
# face auth preserves the same account and lockout policy as password login.
# During autologin's pam_setcred path, all five lines evaluate without taking
# any numeric jump (no PAM_IGNORE accumulated) and fall cleanly into `greetd`.
# Prior faillock failures are cleared by omaface-engine on login success.
insert_greetd_block() {
  local file=/etc/pam.d/omarchy-login
  grep -q omaface-pam "$file" && return 0
  local anchor faillock_args
  anchor=$(pam_anchor "$file" "${PAM_ANCHORS_GREETD[@]}") || { echo "unexpected layout in $file; not changed" >&2; return 1; }
  # Match any deny=/unlock_time= options configured on system-auth's preauth line.
  faillock_args=$(awk '/^[[:space:]]*auth[[:space:]].*pam_faillock\.so.*preauth/ {
    sub(/^.*pam_faillock\.so[[:space:]]+/, ""); print; exit
  }' /etc/pam.d/system-auth 2>/dev/null)
  [[ -n $faillock_args ]] || faillock_args="preauth silent"
  local tmp
  tmp=$(mktemp "$file.omaface.XXXXXX")
  awk -v anchor="$anchor" -v pam_line="$PAM_LINE" -v fl_args="$faillock_args" '
    $0 ~ anchor && !done {
      print "# omaface: begin (omaface uninstall removes this)"
      print "auth      [success=ignore ignore=ignore default=4]  pam_securetty.so"
      print "auth      [success=ignore ignore=ignore default=3]  pam_nologin.so"
      print "auth      [success=ignore ignore=ignore default=2]  pam_shells.so"
      print "auth      [success=ignore ignore=ignore default=1]  pam_faillock.so " fl_args
      print "auth      sufficient                                " pam_line
      print "# omaface: end"
      done = 1
    }
    { print }
  ' "$file" >"$tmp"
  chmod --reference="$file" "$tmp"
  chown --reference="$file" "$tmp"
  mv "$tmp" "$file"
}

insert_before /etc/pam.d/sudo "$PAM_LINE" "${PAM_ANCHORS_SUDO[@]}"
insert_before /etc/pam.d/polkit-1 "$PAM_LINE" "${PAM_ANCHORS_POLKIT[@]}"
if [[ $LOGIN == sddm ]]; then
  # At the login screen pam_exec passes on what was typed; omaface-pam only
  # looks at the camera when the field was empty.
  insert_before /etc/pam.d/sddm "pam_exec.so quiet expose_authtok $LIB/omaface-pam" \
    "${PAM_ANCHORS_SDDM[@]}"
elif [[ $LOGIN == greetd ]]; then
  insert_greetd_block
fi

cat >/etc/pam.d/omaface-lock <<EOF
#%PAM-1.0
# omaFace for the Omarchy lock screen (io.github.l0adn9.omaface). Managed by omaface.
auth       required                    $PAM_LINE
account    include                     system-local-login
EOF
chmod 0644 /etc/pam.d/omaface-lock

if [[ $LOGIN == sddm ]]; then
  echo "  login screen (SDDM)"
  # The omaFace theme is Omarchy's with the mark added; doctor says when
  # Omarchy's has changed since.
  if [[ -f /usr/share/sddm/themes/omarchy/Main.qml ]]; then
    sha256sum /usr/share/sddm/themes/omarchy/Main.qml | cut -d' ' -f1 >/var/lib/omaface/sddm-upstream.sha256
  fi
  # Selected once a face exists (omaface enroll does it otherwise).
  owner=${SUDO_USER:-$(getent passwd "${PKEXEC_UID:-65534}" | cut -d: -f1)}
  if grep -qE '^login=on' "$CONF" && [[ -s /var/lib/omaface/${owner:-none}/faces.yml ]]; then
    write_login_conf /etc/sddm.conf.d/20-omaface.conf
  fi
elif [[ $LOGIN == greetd ]]; then
  echo "  login screen (greetd)"
  python3 -I "$SHARE/tools/build-greeter.py" --prefix "@PREFIX@" "$SHARE/greeter" "$GREETD_DIR"
  install -Dm0644 "$SHARE/greetd-omaface.conf" "$GREETD_DROPIN"
  systemctl daemon-reload
fi

echo "  done"
