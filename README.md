# omaFace

Face unlock for [Omarchy](https://omarchy.org) 4, made by the community. Look at the screen to unlock
the lock screen, sign in at the login screen, answer `sudo`, or approve system
prompts. Your password keeps working everywhere, always.

<p align="center">
  <img src="docs/demo.gif" alt="omaFace in use: the lock screen opens when you look at it, sudo asks first and then recognizes you, and changing an omaFace setting brings up the system prompt, which accepts your face too" width="720">
</p>

It looks and moves like the rest of Omarchy: the lock screen is Omarchy's own,
system prompts drop in from under the bar as a slim card in your theme's
colours (Omarchy 4.6; centred on older versions), and a mark made of square
pixels scans, turns into a check when it knows you, and shakes when it does not.

<p align="center">
  <img src="docs/omaface-mark.gif" alt="The omaFace mark: idle, scanning, a pixel check mark on success, a shake on failure" width="200">
</p>

As a package, built from this repository (the AUR listing follows once AUR
registration reopens):

```
git clone https://github.com/L0adn9/omaface ~/.local/src/omaface
cd ~/.local/src/omaface/packaging/aur && makepkg -si
omaface setup
```

(Coming from a git install? `omaface uninstall --keep-data` first; your
faces and settings carry over.)

Or installed straight from git:

```
git clone https://github.com/L0adn9/omaface ~/.local/src/omaface
cd ~/.local/src/omaface && ./install.sh
```

The package only puts files in place. `omaface setup` (run as your user; the
git installer runs it for you) is what switches omaFace on: one line above the
password in sudo, polkit and the login screen, and the lock screen and polkit
dialog handed to the omaFace plugin. Then open **omaFace** from the app launcher (or run `omaface settings`) and
choose **Set up omaFace**.

## What you need

* **Omarchy 4** or newer (the Quickshell lock screen). The 4.0, 4.5 and 4.6
  shell plugin APIs are supported.
* **A camera.** omaFace looks for an infrared (Windows Hello) camera first and
  uses it when there is one. A laptop without one uses its regular webcam, for
  everything, with liveness and attention checks on every scan (see
  [Laptops without an IR camera](#laptops-without-an-ir-camera)). This is
  automatic; you do not need to know which camera you have.
* About 120 MB for OpenCV if it is not installed yet. pacman lists what it
  adds and asks first.

## How it looks

<table>
  <tr>
    <td width="50%"><img src="docs/system-prompt.png" alt="The system prompt for changing omaFace settings, a slim card under the bar: Enter or click for omaFace, type for password"></td>
    <td width="50%"><img src="docs/sudo.png" alt="sudo in a terminal: Enter to use your face, Esc or any other key for your password"></td>
  </tr>
  <tr>
    <td><sub>System prompts drop in from under the bar and wait for you: click or Enter for omaFace, or just type the password.</sub></td>
    <td><sub><code>sudo</code> asks the same way in the terminal. The camera stays off until you choose.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/settings.png" alt="The omaFace settings window: places, attention, ask first, appearances"></td>
    <td><img src="docs/enroll.png" alt="Enrollment: a ring of ticks fills as the head moves in a circle around a braille preview"><br><br><img src="docs/lock-screen-scan.png" alt="The lock screen while omaFace scans: Look at the screen, above the password field"></td>
  </tr>
  <tr>
    <td><sub>Settings: where omaFace is used, attention, ask first, appearances.</sub></td>
    <td><sub>Enrolling (the preview is braille, drawn here), and the lock screen while it scans.</sub></td>
  </tr>
</table>

## Where it is used

| Place  | When it scans | Notes |
|--------|---------------|-------|
| lock   | on activity after locking (key, pointer, a click on the mark), and right after waking from sleep | a lock you just asked for is not undone while you still sit there |
| login  | when the login screen appears; Enter on the empty field scans again | SDDM as the login manager, and a face enrolled |
| sudo   | after you press Enter at the omaFace prompt | any other key goes to the password; typed keys are not echoed while it looks |
| polkit | after you click the mark or press Enter | typing goes straight to the password field, nothing lost |

Each one can be switched off in the settings window or with `omaface disable`.

### Ask first

Unlocking the screen is something you are already doing when you sit down, so
the lock and login screens scan by themselves. `sudo` and system prompts
approve changes to the system, so there omaFace waits until you ask for it:
Enter in the terminal, Enter or a click in the dialog. Until then the camera
stays off; type instead and it uses the password. Dismissing the prompt ends
the wait at once, and after 30 seconds without a choice it falls back to the
password. (`omaface set confirm off` scans right away instead.)

### Require attention

On by default. omaFace only unlocks when **both eyes are open and on the
screen**, so it does not open for someone asleep, looking at their phone, or
turned away.

Two small models look at every frame that matches, on the IR camera and the
webcam alike: Google's MediaPipe eye model checks that both eyelids are open,
and a gaze model checks where the eyes point, against where they pointed at
the screen when you enrolled. Your head's angle is checked too.

* Anywhere on the screen counts, down to its bottom edge; you do not need to
  look into the camera.
* Eyes closed, eyes on your phone or your lap, or the head turned away do not
  unlock. A miss never counts toward the lockout.
* Eyes turned far to the side while the face still points at the screen are
  not always caught on the IR camera; turning the head is.
* Some glasses throw glare over the eyes. If omaFace recognizes you
  (`omaface test` says so) but never unlocks, turn attention off in Settings.

### Password reminder

Using your face every day makes it easy to forget the password, and you still
need it (after a restart, when the camera can't see you). So once every 7 days
omaFace steps aside and the lock screen asks for the password instead. Typing
it there starts the count again. `sudo` and system prompts also go to the
password while it is due. Change the number of days with
`omaface set password_every 3`, or turn it off with
`omaface set password_every 0` (also a switch in Settings).

## Laptops without an IR camera

When no IR camera is found, omaFace uses the regular webcam, for everything:
the lock screen, the login screen, `sudo` and system prompts. It works the same
way: glance at the screen and it unlocks. A webcam sees what your eyes see, so
a photo or a phone screen showing your face looks like you; three checks run on
the same frames, with nothing for you to do:

* **Is it a live face.** Two small anti-spoofing models (Minivision's
  Silent-Face, trained to tell live faces from prints and screens) score every
  frame. A photo or a screen may fool them on a lucky frame, so it takes a run
  of about eight good frames in a row (a third of a second).
* **Are you paying attention**, the same check as on the IR camera (see
  [Require attention](#require-attention)).
* **Is it you**, with a stricter match threshold than the IR camera.

Measured on a laptop webcam: the user unlocked in about 0.4 seconds; eyes
closed, eyes on a phone held low or at the chest, a photo of the user on a
phone (close, far, tilted) and a video of the user on a phone never unlocked. That is one webcam in one room; lighting matters, and
in a dark room the webcam simply falls back to the password.

More, still with nothing to do:

* **`sudo` and system prompts always ask first** with a webcam: nothing scans
  until you press Enter or click, even if ask first is switched off.
* **Three failed tries and it waits for your password**, until you use it once.
* Webcam and IR appearances are kept apart.

It is still weaker than an IR camera: a good enough video or mask might get
past a passive check. For the strictest setting, **Head turns** in Settings adds
a few random head turns to every scan (a recording cannot follow a sequence it
does not know); it is off by default because it is slower than typing. The
switch **Webcam fallback** turns webcam mode off; an IR camera, when there is
one, is always used instead.

### Cameras only libcamera can read (Surface Pro 4-6, Surface Book and Go)

Some laptops have raw sensors behind an image processor (Intel IPU3 on the
Surface Pro 4, 2017 and 6, Surface Book and Surface Go) instead of a USB
webcam: their `/dev/video` nodes only carry raw data. When omaFace is built
with libcamera installed (`sudo pacman -S libcamera libcamera-ipa`, then
`./install.sh` or rebuild the package), it reads these cameras through
libcamera, installed service included. It looks there last:

1. an IR camera, the usual way (or behind a Snapdragon camera pipeline, below)
2. a regular webcam, the usual way
3. through libcamera: an IR camera first, then the front camera

A back camera is never picked on its own. `omaface set device libcamera:back`
(or `libcamera:front`, `libcamera:external`, `libcamera:ir`) chooses one by
hand, and `omaface set device auto` goes back. A camera read through
libcamera gets the same checks as any other of its kind: a colour one the
webcam checks, an IR one the IR checks. The service only gets access to the
extra devices libcamera needs on a laptop that uses such a camera.
`omaface cameras` lists them:

```text
libcamera:front  ov5693 front camera (\_SB_.PCI0.I2C2.CAMF)  NV12  used by omaFace
libcamera:back   ov8865 back camera (\_SB_.PCI0.I2C3.CAMR)   NV12  back camera, only by hand (device=libcamera:back)
```

The IR sensor on these Surfaces (ov7251) is not exposed by libcamera, so
they run in webcam mode. If `cam -c 2 -C 30` (libcamera-tools) gives only
black frames from the front camera, that is the kernel driver, not omaFace.
Thanks to Umer Nazir for finding the way and testing it on a Surface Pro.

The color webcam on the Snapdragon Lenovo Yoga Slim 7x shows up through
libcamera too, so this should read it, but that is not tested on the Yoga
yet. Run under `libcamerify`, omaFace leaves libcamera to it and reads the
camera's XR24 pictures through V4L2 instead.

### IR cameras behind a camera pipeline (Snapdragon X)

On Snapdragon X laptops the IR camera is not a USB camera: its sensor sits in
Qualcomm's camera pipeline (CAMSS), and the video device only gives pictures
once the sensor is linked through to it. omaFace finds a greyscale sensor
there, links it to the second capture path (the first one is libcamera's, for
the colour camera), and reads it like any IR camera. If the board describes
the IR light as the sensor's flash, omaFace switches it on while it scans and
off afterwards.

Tested on the Lenovo Yoga Slim 7x (83ED), whose ST VD55G0 IR sensor needs
Omarchy's `linux-omarchy-dtbs` with the camera described
([omacom/omarchy-pkgs#5691](https://github.com/omacom/omarchy-pkgs/pull/5691));
`omaface cameras` should list `vd55g0` as used by omaFace.

## How it works

<p align="center">
  <img src="docs/how-it-works.svg" alt="Lock screen, login, sudo and system prompts each have one PAM line that asks a sandboxed scanner over a socket; the scanner asks first, finds a face, checks it is you and that you are there, and otherwise the password is used" width="860">
</p>

* **Nothing stays in memory.** The scanner starts when something asks, looks
  for a few seconds and exits (about 100 MB while scanning, nothing at rest).
  No daemon. OpenCL is off, so a discrete GPU is never woken.
* **The camera turns off as soon as the answer is known**, or within about a
  fifth of a second when a prompt is cancelled or the settings window closes.
* **The password always works.** Each omaFace PAM line is `sufficient` and
  sits directly above the password line: success skips the password, and
  anything else (no face, wrong face, timeout, lid closed, camera busy, engine
  broken, service stopped) falls straight through to it. Omarchy's fingerprint
  lines, if you use them, keep their place above it.
* **Everything stays on the machine.** No network access, no images saved.
  Faces are YuNet detections turned into SFace templates, fully offline.
* **The shell plugin `io.github.l0adn9.omaface`** replaces `omarchy.lock` and
  `omarchy.polkit`. It is built on your machine from Omarchy's installed files
  plus small anchored patches (`tools/patches.py`), not shipped as a frozen
  copy, and the build refuses to produce a half-patched lock screen.

## Security, honestly

* Phone screens show no face to the IR camera: photos and videos, held
  straight or tilted, at full brightness, did not give even a weak detection
  (measured on one ASUS IR camera). A report of a phone photo unlocking
  1.2.1 turned out to be the owner's own face, half out of view at the edge
  of the picture, next to the phone. Since 1.2.2 a face only counts when it
  is in view up to the mouth (only the chin may leave the picture). Attention needs live eyes reflecting the camera's own
  light.
* There is still no depth sensor: a good enough replica lit like skin (a
  print, a mask), or a close relative, might pass. Treat it as convenient,
  not as strong as your password. `omaface set threshold 0.6` makes matching
  stricter (default 0.55, webcam 0.60; `omaface test` shows your scores).
* How far a stranger gets: 13,000 public photos (LFW, as they are and turned
  IR-like) scored at most 0.46 against one enrolled IR face, whose own live
  frames scored 0.58-0.72. Converted photos are not real IR strangers, so
  treat that as a rough margin, not a guarantee.
* One face at a time. With a second face in view omaFace does not unlock,
  nor for a second after, nor for a second after a face that is clearly not
  yours, for any face somewhere else in the frame. (Before
  1.2.2 it judged the largest face in view, so a person standing behind
  someone else at the screen could be the one recognized.)
* With an IR camera, five scans that see a face that is not yours pause Face
  ID for five minutes. With a webcam, three failed tries pause it until the
  password is used. The password always works.
* Face templates are root-owned (`/var/lib/omaface/<user>`, mode 0640, group =
  your user), so nothing running as you can swap in another face. Only root
  can enroll, rename or remove.
* `sudo` and polkit only accept a face while you have an active local session,
  and only after you ask for omaFace. `sudo` from SSH or another remote session
  never uses the camera.
* The scan service runs with no capabilities, no network, a read-only
  filesystem apart from `/run/omaface`, and access to video devices only.

## Commands

```
omaface                     status
omaface setup               switch omaFace on for you (the git installer runs it)
omaface settings            the omaFace window
omaface enroll              add your face (up to 3 appearances, e.g. with glasses)
omaface test                look at the screen and see the scores
omaface rename <N> <name>   rename an appearance
omaface remove <N|all>      remove one, or all
omaface enable|disable lock login sudo polkit
omaface set attention on|off
omaface set confirm on|off  ask first for sudo and system prompts
omaface set rgb_fallback on|off
omaface set rotate 90       a camera turned on its side (0, 90, 180 or 270)
omaface set password_every 7  ask for the password once every 7 days (0: never)
omaface cameras             cameras on this machine and which one is used
omaface emitter             check that the IR light comes on
omaface doctor              check every part
omaface sync                rebuild the shell plugin (after updates it happens by itself)
omaface uninstall           put everything back the way Omarchy had it
```

## Troubleshooting

* **No camera found**: `omaface cameras`. If your IR camera is listed but not
  picked: `omaface set device /dev/videoN`.
* **Camera on a vertical monitor (turned sideways)**: `omaface set rotate 90`
  (or 270, whichever finds your face in `omaface test`), then
  `omaface enroll`.
* **"No face found" all the time with an IR camera**: `omaface emitter`. Many
  Lenovo, Dell and HP laptops keep the IR light off until it is switched on.
  omaFace does that itself on cameras with Microsoft's face authentication
  control; for others: `omarchy pkg aur add linux-enable-ir-emitter`, then
  `sudo linux-enable-ir-emitter configure`.
* **Recognized but never unlocks**: `omaface test` says why for every frame
  (eyes closed, looking away, head turned). Re-enrolling records where your
  eyes point at the screen; `omaface set attention off` turns the check off.
* **Lock screen misbehaving**: `omarchy plugin disable io.github.l0adn9.omaface` (brings
  back `omarchy.lock`), `omarchy plugin enable omarchy.polkit`, then
  `omarchy restart shell`. The same commands work from a TTY (Ctrl+Alt+F3).
* **Login screen misbehaving**: `sudo rm /etc/sddm.conf.d/20-omaface.conf`
  returns to Omarchy's theme. SDDM also falls back to its built-in theme on a
  broken one.
* `omaface doctor` checks every part and names the fix.

Doesn't work on your laptop, or works and you want to say so? [Open a camera
report](https://github.com/L0adn9/omaface/issues/new?template=hardware.yml).
It asks for your laptop model and what `omaface cameras` and `omaface doctor`
say, which is what it takes to make omaFace work on more laptops.

## Updates

* **OpenCV or libcamera upgrade**: the git install has a pacman hook that
  rebuilds the engine and swaps it in only after it passes a self-test. The
  package is rebuilt like any AUR package; until then omaFace steps aside and
  the password works, and `omaface doctor` says so. libcamera is only an
  add-on: when it is out of date, only the cameras read through it are gone.
* **Omarchy update**: a post-update hook runs `omaface doctor --after-update`.
  If Omarchy changed its lock screen or polkit dialog, the plugin is rebuilt
  from the new files; if that cannot be done cleanly, the working copy stays.
  If the plugin ever fails to load, Omarchy's own lock screen and polkit
  dialog are switched back on, so you are never left without a lock. A later
  `omaface sync` rebuilds the plugin and puts the handover back.
* **omaFace itself**: the package updates with the rest of the system, and
  the plugin is rebuilt after the next `omarchy update` (or now: `omaface
  sync`). From git: `git pull && ./install.sh`. Enrolled faces and settings
  are kept either way.

## Files

The package installs under `/usr`, the git install under `/usr/local`
(written `<prefix>` here); the git install's units live in `/etc/systemd`.

| Path | What |
|------|------|
| `<prefix>/lib/omaface/` | `omaface-engine`, `omaface-pam`, setup and teardown (git: also `rebuild`, `uninstall`) |
| `<prefix>/bin/omaface` | the command |
| `<prefix>/share/omaface/` | models (checksummed), plugin sources and build tool, default settings |
| `/usr/share/sddm/themes/omaface/` | the login theme |
| `omaface.socket`, `omaface@.service` | the scanner |
| `/usr/local/src/omaface/`, `/etc/pacman.d/hooks/omaface.hook` | git only: rebuilds the engine when OpenCV or libcamera upgrades |

`omaface setup` adds:

| Path | What |
|------|------|
| `/etc/omaface/config` | places, attention, ask first, webcam, thresholds, timeouts |
| `/var/lib/omaface/` | enrolled faces, PAM backups |
| `/etc/pam.d/{sudo,polkit-1,sddm}` | one marked line each; `omaface-lock` |
| `/etc/sddm.conf.d/20-omaface.conf` | selects the login theme once a face is enrolled |
| `~/.config/omarchy/plugins/io.github.l0adn9.omaface/` | lock screen, polkit dialog, settings |
| `~/.config/omarchy/hooks/post-update.d/omaface` | runs the doctor after updates |

`omaface uninstall` takes all of that back out (`--keep-data` keeps enrolled
faces) and puts PAM, the lock screen, polkit and the login screen back as they
were. A git install's files go with it; the package is then removed with
`sudo pacman -Rns omaface`. Removing the package without it still takes
omaFace out of PAM and the login screen first.

## Credits

Built on [Omarchy](https://github.com/basecamp/omarchy) (MIT), the
[YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
face detector (MIT) and
[SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface)
recognizer (Apache 2.0) from OpenCV Zoo, and [OpenCV](https://opencv.org). For
webcams: Minivision's
[Silent-Face](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing)
anti-spoofing models (Apache 2.0, via
[yakhyo/face-anti-spoofing](https://github.com/yakhyo/face-anti-spoofing)),
Google's [MediaPipe](https://github.com/google-ai-edge/mediapipe) iris model
(Apache 2.0) and the
[yakhyo/gaze-estimation](https://github.com/yakhyo/gaze-estimation) gaze model
(MIT). See `NOTICE`. omaFace is MIT licensed.

Omarchy is a registered trademark of 37signals LLC. omaFace is an independent
community project, not affiliated with or endorsed by 37signals, the Omacom
Foundation or Apple.
