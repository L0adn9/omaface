#!/bin/bash
# The verification service may only reach V4L2 camera nodes. A camera read
# through libcamera (a raw sensor behind an ISP, like the Surface Pro 4-6
# ones) also needs the media controller nodes, and buffers for the cameras
# libcamera processes in software; an IR camera behind a Snapdragon camera
# pipeline needs the media nodes to link it up. This adds them with a
# drop-in, and only while the engine picks such a camera, so every other
# laptop keeps the tighter sandbox. Run as root by `omaface setup`,
# `omaface set` and the rebuild hook:
#   camera-access          add or remove the drop-in, as the camera needs
#   camera-access remove   remove it (uninstall)
#   camera-access check    exit 1 if the drop-in does not match the camera

set -euo pipefail

LIB=@PREFIX@/lib/omaface
DIR=/etc/systemd/system/omaface@.service.d
DROPIN=$DIR/50-camera.conf

# What the camera the engine picks needs, as the drop-in's text (empty:
# nothing beyond V4L2). The same choice the service makes: the engine reads
# the same settings.
wanted() {
  local cam
  cam=$(OPENCV_LOG_LEVEL=ERROR "$LIB/omaface-engine" probe 2>/dev/null) || return 0
  case $(cut -f6 <<<"$cam") in
    libcamera) printf '%s\n' '# Written by omaFace (camera-access): the camera is read through libcamera.' '[Service]' \
      'DeviceAllow=char-media rw' 'DeviceAllow=char-dma_heap rw' 'DeviceAllow=/dev/udmabuf rw' \
      'Environment=LIBCAMERA_LOG_LEVELS=*:ERROR' ;;
    media) printf '%s\n' '# Written by omaFace (camera-access): the IR camera sits behind a camera pipeline.' '[Service]' \
      'DeviceAllow=char-media rw' ;;
  esac
}

case ${1:-} in
  check)
    want=$(wanted)
    if [[ -n $want ]]; then [[ -f $DROPIN && $(<"$DROPIN") == "$want" ]]; else [[ ! -f $DROPIN ]]; fi
    exit ;;
  remove | "") ;;
  *) echo "usage: camera-access [remove|check]" >&2; exit 2 ;;
esac

(( EUID == 0 )) || { echo "camera-access: run through omaface" >&2; exit 1; }

want=
[[ ${1:-} == remove ]] || want=$(wanted)
if [[ -n $want ]]; then
  if [[ ! -f $DROPIN || $(<"$DROPIN") != "$want" ]]; then
    install -d -m0755 "$DIR"
    printf '%s\n' "$want" >"$DROPIN.new"
    chmod 0644 "$DROPIN.new"
    mv -f "$DROPIN.new" "$DROPIN"
    systemctl daemon-reload
  fi
  echo "  this camera needs more than V4L2: the service may reach its media devices"
elif [[ -f $DROPIN ]]; then
  rm -f "$DROPIN"
  rmdir "$DIR" 2>/dev/null || true
  systemctl daemon-reload
fi
