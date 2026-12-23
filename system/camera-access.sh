#!/bin/bash
# The verification service may only reach V4L2 camera nodes. A camera read
# through libcamera (a raw sensor behind an ISP, like the Surface Pro 4-6
# ones) also needs the media controller nodes, and buffers for the cameras
# libcamera processes in software. This adds them with a drop-in, and only
# while the engine picks such a camera, so every other laptop keeps the
# tighter sandbox. Run as root by `omaface setup` and `omaface set`:
#   camera-access          add or remove the drop-in, as the camera needs
#   camera-access remove   remove it (uninstall)
#   camera-access check    exit 1 if the drop-in does not match the camera

set -euo pipefail

LIB=@PREFIX@/lib/omaface
DIR=/etc/systemd/system/omaface@.service.d
DROPIN=$DIR/50-libcamera.conf
CONTENT='# Written by omaFace (camera-access): the camera is read through libcamera.
[Service]
DeviceAllow=char-media rw
DeviceAllow=char-dma_heap rw
DeviceAllow=/dev/udmabuf rw
Environment=LIBCAMERA_LOG_LEVELS=*:ERROR'

needed() {
  local cam
  # The same choice the service makes: the engine reads the same settings.
  cam=$(OPENCV_LOG_LEVEL=ERROR "$LIB/omaface-engine" probe 2>/dev/null) || return 1
  [[ $(cut -f1 <<<"$cam") == libcamera:* ]]
}

case ${1:-} in
  check)
    if needed; then [[ -f $DROPIN && $(<"$DROPIN") == "$CONTENT" ]]; else [[ ! -f $DROPIN ]]; fi
    exit ;;
  remove | "") ;;
  *) echo "usage: camera-access [remove|check]" >&2; exit 2 ;;
esac

(( EUID == 0 )) || { echo "camera-access: run through omaface" >&2; exit 1; }

if [[ ${1:-} != remove ]] && needed; then
  if [[ ! -f $DROPIN || $(<"$DROPIN") != "$CONTENT" ]]; then
    install -d -m0755 "$DIR"
    printf '%s\n' "$CONTENT" >"$DROPIN.new"
    chmod 0644 "$DROPIN.new"
    mv -f "$DROPIN.new" "$DROPIN"
    systemctl daemon-reload
  fi
  echo "  the camera is read through libcamera: the service may reach its media devices"
elif [[ -f $DROPIN ]]; then
  rm -f "$DROPIN"
  rmdir "$DIR" 2>/dev/null || true
  systemctl daemon-reload
fi
