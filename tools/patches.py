"""omaFace additions to Omarchy's lock screen and polkit dialog.

Each patch replaces one exact snippet of the upstream file. Every `old` must
appear exactly once, otherwise the build stops and the installed plugin is
left alone (see build-plugin.py). Keep snippets small so upstream changes
elsewhere in the files never conflict.

Omarchy 4.5 changed three anchors in lock/Service.qml and added
lock/FingerprintModel.js, which the lock service imports. LOCK_SERVICE_45
carries those variants; build-plugin picks the file set that matches the
installed Omarchy.
"""


def _replace(patches, *variants):
    """Return patches with 4.0 entries replaced by their version variant."""
    result = list(patches)
    for old, replacement in variants:
        for index, patch in enumerate(result):
            if patch[0] == old:
                result[index] = replacement
                break
        else:
            raise ValueError(f"no patch entry for anchor: {old!r}")
    return result


def _shell_ipc(patches):
    """The 4.5 IPC patch is the 4.0 one with ShellIpc instead of IpcHandler."""
    matches = [p for p in patches if p[0].startswith("  IpcHandler {\n")]
    if len(matches) != 1:
        raise ValueError(f"expected one IpcHandler anchor, found {len(matches)}")
    old, new = matches[0]
    return old.replace("IpcHandler", "ShellIpc"), new.replace("IpcHandler", "ShellIpc")


LOCK_SERVICE = [
    # State for the third authentication flow.
    (
        "  property bool strandedLockResolved: false\n",
        """  property bool strandedLockResolved: false

  // omaFace (io.github.l0adn9.omaface): a third PAM flow beside password and
  // fingerprint. It only ever adds a way in; the password always works.
  property bool faceConfigured: false
  property string faceState: "idle"
  property int faceFailures: 0
  property double faceLockedAt: 0
  property double faceStartedAt: 0
  property double faceEndedAt: 0
  readonly property int faceMaxFailures: 5
  readonly property bool faceAvailable: faceConfigured && faceFailures < faceMaxFailures
  // After the engine reports the camera unusable (lid shut, camera gone),
  // keys and the pointer don't start another scan for this long.
  readonly property int faceUnavailableHoldMs: 30000
  // When the engine last wrote "unavailable" for the lock (ms, 0 if not),
  // from the status file watcher: the read after a PAM result can still see
  // the previous scan's status, so faceState alone is not reliable for this.
  property double faceUnavailableAt: 0
  property bool faceLidWasClosed: false
  property string faceLive: ""
""",
    ),
    (
        "    fingerprintRetryTimer.stop()\n    if (passwordPam.active) passwordPam.abort()\n",
        """    fingerprintRetryTimer.stop()
    faceSuccessTimer.stop()
    faceIdleTimer.stop()
    faceFailures = 0
    faceState = "idle"
    if (facePam.active) facePam.abort()
    if (passwordPam.active) passwordPam.abort()
""",
    ),
    (
        "    lockRequested = true\n    armBlankTimer()\n",
        "    lockRequested = true\n    faceLockedAt = Date.now()\n    armBlankTimer()\n",
    ),
    (
        "      root.refreshBackground()\n      root.refreshFingerprintStatus()\n    })\n\n    return true\n",
        "      root.refreshBackground()\n      root.refreshFingerprintStatus()\n      root.refreshFaceStatus()\n    })\n\n    return true\n",
    ),
    # Scan control.
    (
        "  WlSessionLock {\n    id: sessionLock\n",
        """  function refreshFaceStatus() {
    if (!faceCheckProc.running) faceCheckProc.running = true
  }

  // Activity on the lock screen (a key, the pointer, a click on the mark)
  // starts a scan. A lock you have just asked for stays locked while you are
  // still sitting there, so the first moments after locking are ignored.
  function faceWake() {
    if (!lockRequested || !sessionLock.secure || !faceAvailable) return
    if (facePam.active || faceState === "success") return
    var now = Date.now()
    if (now - faceLockedAt < 1500) return
    if (now - faceEndedAt < 1200) return
    // Unavailable is not a failed face: with the lid shut on an external
    // monitor, every key typed into the password would otherwise start a
    // scan that ends at once and flashes the mark. Opening the lid or a
    // wake still scans right away (faceLidWatch, faceResumeWatch).
    if (faceUnavailableAt > 0 && now - faceUnavailableAt < faceUnavailableHoldMs) return
    startFace()
  }

  function startFace() {
    if (!lockRequested || !sessionLock.secure || !faceAvailable) return
    if (facePam.active || faceState === "success") return
    faceIdleTimer.stop()
    faceStartedAt = Date.now()
    faceState = "scanning"
    if (!facePam.start()) {
      faceState = "idle"
      faceEndedAt = Date.now()
    }
  }

  // The PAM result only says yes or no; the engine's status file says
  // whether "no" was a stranger's face or simply nobody in front.
  function readFaceOutcome() {
    faceStatusFile.reload()
    try {
      var status = JSON.parse(String(faceStatusFile.text() || "{}"))
      if (status.service === "lock" && status.at * 1000 >= faceStartedAt - 2000) return String(status.state || "")
    } catch (e) {}
    return ""
  }

  function handleFaceFinished(result) {
    faceEndedAt = Date.now()
    if (!lockRequested) return
    if (result === PamResult.Success) {
      faceState = "success"
      faceSuccessTimer.restart()
      return
    }
    var outcome = readFaceOutcome()
    if (outcome === "failure") {
      faceFailures += 1
      faceState = "failure"
      faceIdleTimer.restart()
    } else {
      // "attention": your face, but eyes closed or not on the camera; the
      // view says so until the next scan. "password": the password reminder
      // is due, so this time it is the password.
      faceState = outcome === "unavailable" || outcome === "attention" || outcome === "password" ? outcome : "idle"
    }
  }

  WlSessionLock {
    id: sessionLock
""",
    ),
    (
        "        failedAttempts: root.failedAttempts\n        inputEnabled: root.lockRequested\n",
        """        failedAttempts: root.failedAttempts
        faceState: root.faceState
        faceLive: root.faceLive
        faceAvailable: root.faceAvailable
        inputEnabled: root.lockRequested
""",
    ),
    (
        "        onClearFailureRequested: root.failureMessage = \"\"\n        onWakeRequested: root.runWake()\n",
        """        onClearFailureRequested: root.failureMessage = ""
        onWakeRequested: {
          root.runWake()
          root.faceWake()
        }
        onFaceRequested: root.startFace()
""",
    ),
    (
        "      failedAttempts: 0\n      inputEnabled: false\n      loadBackground: root.previewVisible\n",
        "      failedAttempts: 0\n      faceAvailable: root.faceConfigured\n      inputEnabled: false\n      loadBackground: root.previewVisible\n",
    ),
    # PAM context, timers and the readiness probe.
    (
        "  Timer {\n    id: fingerprintRetryTimer\n",
        """  PamContext {
    id: facePam
    config: "omaface-lock"
    user: root.userName

    onCompleted: function(result) {
      root.handleFaceFinished(result)
    }

    onError: function(error) {
      root.handleFaceFinished(PamResult.Error)
    }
  }

  // Lets the check mark finish drawing before the lock surface goes away.
  Timer {
    id: faceSuccessTimer
    interval: 420
    repeat: false
    onTriggered: if (root.lockRequested) root.finishUnlock()
  }

  Timer {
    id: faceIdleTimer
    interval: 1100
    repeat: false
    onTriggered: if (root.faceState === "failure") root.faceState = "idle"
  }

  // Opening the lid wakes the machine while the lock is up. A suspend shows
  // up as a jump in wall-clock time between ticks; scan right away then, the
  // way Windows Hello greets you when the lid opens.
  Timer {
    id: faceResumeWatch
    interval: 2000
    repeat: true
    running: root.lockRequested && root.faceAvailable
    property double lastTick: 0
    onRunningChanged: lastTick = Date.now()
    onTriggered: {
      var now = Date.now()
      var resumed = lastTick > 0 && now - lastTick > interval + 4000
      lastTick = now
      if (resumed) root.startFace()
    }
  }

  // Opening the lid of a machine that stayed awake on a dock is no resume,
  // so while a scan is held as unavailable, watch the lid and scan when it
  // goes from closed to open. procfs files report size 0, which FileView
  // reads as empty, so the state is read with cat.
  Process {
    id: faceLidProc
    command: ["sh", "-c", "cat /proc/acpi/button/lid/*/state 2>/dev/null"]
    stdout: StdioCollector { id: faceLidStdout; waitForEnd: true }
    onExited: {
      var text = String(faceLidStdout.text || "")
      var closed = text.indexOf("closed") !== -1
      if (root.faceLidWasClosed && !closed && text.indexOf("open") !== -1) root.startFace()
      root.faceLidWasClosed = closed
    }
  }

  Timer {
    id: faceLidWatch
    interval: 1000
    repeat: true
    triggeredOnStart: true
    running: root.lockRequested && root.faceUnavailableAt > 0
    onRunningChanged: if (!running) root.faceLidWasClosed = false
    onTriggered: if (!faceLidProc.running) faceLidProc.running = true
  }

  FileView {
    id: faceStatusFile
    path: "/run/omaface/status"
    blockLoading: true
    printErrors: false
  }

  // The webcam's head-turn check asks for moves while it scans; the lock
  // view shows them as they come.
  FileView {
    path: "/run/omaface/status"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      try {
        var status = JSON.parse(String(text() || "{}"))
        var state = String(status.state || "")
        root.faceLive = status.service === "lock" && state.indexOf("turn-") === 0 ? state : ""
        if (status.service === "lock")
          root.faceUnavailableAt = state === "unavailable" ? Number(status.at || 0) * 1000 : 0
      } catch (e) {
        root.faceLive = ""
      }
    }
  }

  // After the password unlocks, earlier rejected scans no longer count
  // (webcam strikes otherwise stay until then).
  Process {
    id: faceResetProc
    command: ["bash", "-c", "[[ -x @PREFIX@/bin/omaface ]] && @PREFIX@/bin/omaface reset"]
  }

  Process {
    id: faceCheckProc
    command: ["bash", "-c", "[[ -f /etc/pam.d/omaface-lock ]] && [[ -x @PREFIX@/bin/omaface ]] && @PREFIX@/bin/omaface ready lock && echo yes || echo no"]
    stdout: StdioCollector { id: faceCheckStdout; waitForEnd: true }
    onExited: {
      root.faceConfigured = String(faceCheckStdout.text || "").trim() === "yes"
      if (!root.faceConfigured && facePam.active) facePam.abort()
    }
  }

  Timer {
    id: fingerprintRetryTimer
""",
    ),
    (
        "  Component.onCompleted: {\n    refreshBackground()\n    refreshFingerprintStatus()\n",
        "  Component.onCompleted: {\n    refreshBackground()\n    refreshFingerprintStatus()\n    refreshFaceStatus()\n",
    ),
    (
        "        fingerprint: root.fingerprintConfigured,\n",
        "        fingerprint: root.fingerprintConfigured,\n        face: root.faceConfigured,\n        faceState: root.faceState,\n        faceFailures: root.faceFailures,\n",
    ),
    (
        "      root.refreshBackground()\n      root.refreshFingerprintStatus()\n      root.previewVisible = true\n",
        "      root.refreshBackground()\n      root.refreshFingerprintStatus()\n      root.refreshFaceStatus()\n      root.previewVisible = true\n",
    ),
    # The polkit dialog lives in this service too, so one plugin owns every
    # password prompt in the shell; omarchy.polkit stays disabled meanwhile.
    (
        "  IpcHandler {\n    target: \"lock\"\n",
        """  Polkit {
    id: polkitDialog
  }

  // Settings exist only while open (omarchy-shell omaface settings).
  Loader {
    id: faceSettings
    active: false
    source: "Settings.qml"
    onLoaded: item.closed.connect(function() { faceSettings.active = false })
  }

  IpcHandler {
    target: "omaface"

    function status(): string {
      return JSON.stringify({
        plugin: "io.github.l0adn9.omaface",
        lock: true,
        polkitRegistered: polkitDialog.agentRegistered,
        face: root.faceConfigured,
        faceState: root.faceState
      })
    }

    function refresh(): string {
      root.refreshFaceStatus()
      polkitDialog.refreshFace()
      return "ok"
    }

    function settings(): string {
      if (!faceSettings.active) {
        faceSettings.active = true
        return "open"
      }
      // Through dismiss(), so a running enrollment releases the camera first.
      if (faceSettings.item) faceSettings.item.dismiss()
      else faceSettings.active = false
      return "closed"
    }
  }

  IpcHandler {
    target: "lock"
""",
    ),
    (
        "      if (result === PamResult.Success) root.finishUnlock()\n      else root.handlePasswordFailure()\n",
        """      if (result === PamResult.Success) {
        if (!faceResetProc.running) faceResetProc.running = true
        root.finishUnlock()
      } else root.handlePasswordFailure()
""",
    ),
]

# Omarchy 4.5 moved the lock service's reset and Component.onCompleted blocks
# and replaced IpcHandler with ShellIpc. Keep the 4.0 anchors above and derive
# the 4.5 variants, so the shared patches stay defined once.
LOCK_SERVICE_45 = _replace(
    LOCK_SERVICE,
    (
        "    fingerprintRetryTimer.stop()\n    if (passwordPam.active) passwordPam.abort()\n",
        (
            "    fingerprintRetryTimer.stop()\n    fingerprintReachTimer.stop()\n"
            "    fingerprintResumeTimer.stop()\n    if (passwordPam.active) passwordPam.abort()\n"
            "    if (fingerprintPam.active) fingerprintPam.abort()\n",
            """    fingerprintRetryTimer.stop()
    fingerprintReachTimer.stop()
    fingerprintResumeTimer.stop()
    faceSuccessTimer.stop()
    faceIdleTimer.stop()
    faceFailures = 0
    faceState = "idle"
    if (facePam.active) facePam.abort()
    if (passwordPam.active) passwordPam.abort()
    if (fingerprintPam.active) fingerprintPam.abort()
""",
        ),
    ),
    (
        "  Component.onCompleted: {\n    refreshBackground()\n    refreshFingerprintStatus()\n",
        (
            "  Component.onCompleted: {\n    knownScreenCount = realScreenCount()\n"
            "    refreshBackground()\n    refreshFingerprintStatus()\n",
            """  Component.onCompleted: {
    knownScreenCount = realScreenCount()
    refreshBackground()
    refreshFingerprintStatus()
    refreshFaceStatus()
""",
        ),
    ),
    (
        "  IpcHandler {\n    target: \"lock\"\n",
        _shell_ipc(LOCK_SERVICE),
    ),
)


LOCK_VIEW = [
    (
        "  property string passwordText: \"\"\n  property bool syncingPasswordText: false\n",
        """  property string passwordText: ""
  property bool syncingPasswordText: false
  property string faceState: "idle"
  property string faceLive: ""
  property bool faceAvailable: false
""",
    ),
    (
        "  signal wakeRequested()\n",
        "  signal wakeRequested()\n  signal faceRequested()\n",
    ),
    (
        "    BorderSurface {\n      id: inputField\n",
        """    // omaFace: the mark sits above the field and animates while the IR
    // camera looks. Clicking it asks for another scan.
    Rectangle {
      id: faceTile
      width: Math.round(root.fieldHeight * 1.25)
      height: width
      radius: Style.cornerRadius
      color: Commons.Color.lock.background
      anchors.horizontalCenter: inputField.horizontalCenter
      anchors.bottom: inputField.top
      anchors.bottomMargin: Math.round(root.fieldHeight * 0.45)
      visible: (root.faceAvailable && root.faceState !== "unavailable") || root.faceState === "success"
      opacity: visible ? 1 : 0

      FaceGlyph {
        objectName: "faceIndicator"
        anchors.centerIn: parent
        width: Math.round(parent.width * 0.66)
        height: width
        mode: root.faceState
        opacity: root.faceState === "idle" ? 0.6 : 1
        color: Commons.Color.lock.text
        successColor: Commons.Color.lock.borderActive
        errorColor: Commons.Color.lock.textError
        Behavior on opacity { NumberAnimation { duration: 180 } }
      }

      MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: {
          root.wakeRequested()
          root.faceRequested()
        }
      }
    }

    Text {
      anchors.horizontalCenter: faceTile.horizontalCenter
      anchors.bottom: faceTile.top
      anchors.bottomMargin: Math.round(root.fieldHeight * 0.25)
      visible: faceTile.visible && (root.faceLive !== "" || root.faceState === "scanning" || root.faceState === "attention"
        || root.faceState === "password")
      text: root.faceLive === "turn-left" ? "\u2190  Turn your head left"
        : root.faceLive === "turn-right" ? "Turn your head right  \u2192"
        : root.faceLive === "turn-back" ? "Face the camera again"
        : root.faceState === "password" ? "Type your password this time, so you don't forget it"
        : root.faceState === "attention" ? "Open your eyes and look at the screen" : "Look at the screen"
      color: Commons.Color.lock.text
      opacity: root.faceLive !== "" ? 1 : 0.7
      font.family: Style.font.family
      font.pixelSize: root.faceLive !== "" ? Style.font.body : Style.font.bodySmall
    }

    BorderSurface {
      id: inputField
""",
    ),
]

POLKIT = [
    (
        "  property bool laptopClosed: false\n",
        """  property bool laptopClosed: false
  // omaFace: omaface-pam sits in the polkit stack and a face is enrolled.
  // The engine's status file drives the animation while the camera looks.
  property bool facePamConfigured: false
  property bool faceReady: false
  readonly property bool faceConfigured: facePamConfigured && faceReady
  property string faceState: "idle"
  property double flowStartedAt: 0
  property string pendingPassword: ""
  property string faceLive: ""
  readonly property bool agentRegistered: polkitAgent.isRegistered
  // The face check answers after the dialog has taken focus, often for the
  // first prompt after login. Switching to the face card then hides the
  // focused password field, and Enter went nowhere until a click; move the
  // focus to the card's key catcher whenever the mode changes.
  onFingerprintModeChanged: Qt.callLater(refocus)
""",
    ),
    (
        "  readonly property bool fingerprintMode: fingerprintConfigured && !laptopClosed",
        "  readonly property bool fingerprintMode: (fingerprintConfigured || faceConfigured) && !laptopClosed",
    ),
    (
        "  function loadPamConfig(raw) {\n    fingerprintConfigured = PolkitModel.fingerprintConfiguredFromPamConfig(raw)\n  }\n",
        """  function loadPamConfig(raw) {
    fingerprintConfigured = PolkitModel.fingerprintConfiguredFromPamConfig(raw)
    facePamConfigured = String(raw || "").indexOf("omaface-pam") !== -1
  }

  function refreshFace() {
    if (!faceReadyProc.running) faceReadyProc.running = true
  }

  function loadFaceStatus(raw) {
    try {
      var status = JSON.parse(String(raw || "{}"))
      if (status.service !== "polkit" || status.at * 1000 < flowStartedAt - 2000) return
      var state = String(status.state || "")
      // The webcam's head-turn prompts are still a scan, with a live hint.
      faceLive = state.indexOf("turn-") === 0 ? state : ""
      if (faceLive !== "") state = "scanning"
      faceState = state === "choose" || state === "scanning" || state === "success" || state === "failure" ? state : "idle"
    } catch (e) {}
  }

  // Ask first: the camera waits until the person picks omaFace (Enter or a
  // click). Typing picks the password instead, and what was typed is kept
  // for the password field polkit asks for next.
  function chooseFace(choice) {
    if (faceChooseProc.running) return
    faceState = choice === "face" ? "scanning" : "idle"
    faceChooseProc.command = ["@PREFIX@/bin/omaface", "choose", choice]
    faceChooseProc.running = true
  }

  function takeTyping(event) {
    if (event.key === Qt.Key_Backspace) {
      pendingPassword = pendingPassword.slice(0, -1)
      return true
    }
    var text = String(event.text || "")
    if (text.length === 0 || text.charCodeAt(0) < 32) return false
    pendingPassword += text
    if (faceState === "choose" || faceState === "scanning") chooseFace("password")
    return true
  }
""",
    ),
    (
        "  function beginFlow() {\n    closeTimer.stop()\n    closing = false\n",
        """  function beginFlow() {
    closeTimer.stop()
    closeTimer.interval = 300
    closing = false
    flowStartedAt = Date.now()
    faceState = "idle"
    pendingPassword = ""
    refreshFace()
""",
    ),
    (
        "    function onAuthenticationSucceeded() {\n      root.closing = true\n      closeTimer.restart()\n",
        """    function onAuthenticationSucceeded() {
      root.closing = true
      // Let the check mark draw when the face is what got you in.
      closeTimer.interval = root.faceState === "success" ? 520 : 300
      closeTimer.restart()
""",
    ),
    (
        "  Process {\n    id: laptopClosedProc\n",
        """  FileView {
    path: "/run/omaface/status"
    watchChanges: true
    printErrors: false
    onLoaded: root.loadFaceStatus(text())
    onFileChanged: reload()
  }

  Process {
    id: faceChooseProc
  }

  Process {
    id: faceReadyProc
    command: ["bash", "-c", "[[ -x @PREFIX@/bin/omaface ]] && @PREFIX@/bin/omaface ready polkit && echo yes || echo no"]
    stdout: StdioCollector { id: faceReadyOut; waitForEnd: true }
    onExited: root.faceReady = String(faceReadyOut.text || "").trim() === "yes"
  }

  Process {
    id: laptopClosedProc
""",
    ),
    (
        "        visible: root.fingerprintMode\n        text: \"\\udb80\\ude37\"\n",
        "        visible: root.fingerprintMode && !root.faceConfigured\n        text: \"\\udb80\\ude37\"\n",
    ),
    (
        "      Row {\n        id: cardRow\n",
        """      FaceGlyph {
        anchors.centerIn: parent
        width: Math.round(root.fieldHeight * 0.8)
        height: width
        visible: root.fingerprintMode && root.faceConfigured
        mode: root.faceState
        color: root.foreground
        successColor: root.accent
        errorColor: Commons.Color.polkit.textError
      }

      MouseArea {
        anchors.fill: parent
        visible: root.fingerprintMode && root.faceConfigured && root.faceState === "choose"
        cursorShape: Qt.PointingHandCursor
        onClicked: root.chooseFace("face")
      }

      Row {
        id: cardRow
""",
    ),
    (
        "    if (responseRequired) submitted = false\n  }\n",
        """    if (responseRequired) submitted = false
    // Keys typed while omaFace was on offer belong to the password.
    if (responseRequired && pendingPassword.length) {
      passwordInput.text = pendingPassword
      pendingPassword = ""
      passwordInput.cursorPosition = passwordInput.text.length
    }
  }
""",
    ),
    (
        "  function cancelRequest() {\n    var flow = polkitAgent.flow\n    passwordInput.text = \"\"\n",
        "  function cancelRequest() {\n    var flow = polkitAgent.flow\n    passwordInput.text = \"\"\n    pendingPassword = \"\"\n    // Polkit's helper only learns of the cancel after PAM returns; tell the\n    // engine now so the wait (or the camera) ends at once.\n    if (faceState === \"choose\" || faceState === \"scanning\") chooseFace(\"password\")\n",
    ),
    (
        """          } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (root.responseRequired) root.submitResponse()
            event.accepted = true
          }
""",
        """          } else if (root.faceState === "choose" && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
            root.chooseFace("face")
            event.accepted = true
          } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (root.responseRequired) root.submitResponse()
            event.accepted = true
          } else if (root.fingerprintMode && root.faceConfigured && !root.responseRequired && root.takeTyping(event)) {
            event.accepted = true
          }
""",
    ),
    (
        "    Rectangle {\n      width: Math.min(justificationText.implicitWidth",
        """    // On its own pill like the heading above the card, so whatever window is
    // behind the dialog can't run through it; Cancel goes below it.
    Rectangle {
      id: faceHint
      anchors.horizontalCenter: card.horizontalCenter
      anchors.top: card.bottom
      anchors.topMargin: Style.space(10)
      visible: root.fingerprintMode && root.faceConfigured && (root.faceState === "choose" || root.faceState === "scanning")
      width: Math.min(Math.ceil(faceHintText.implicitWidth) + Style.space(24), panel.width - Style.gapsOut * 2)
      height: Math.max(Style.space(28), Math.ceil(faceHintText.implicitHeight) + Style.space(10))
      radius: root.cornerRadius
      color: root.background

      Text {
        id: faceHintText
        anchors.centerIn: parent
        width: Math.min(implicitWidth, parent.width - Style.space(24))
        textFormat: Text.PlainText
        elide: Text.ElideRight
        text: root.faceState === "choose" ? "Enter or click for omaFace  \u00b7  type for password"
          : root.faceLive === "turn-left" ? "\u2190  Turn your head left"
          : root.faceLive === "turn-right" ? "Turn your head right  \u2192"
          : root.faceLive === "turn-back" ? "Face the camera again"
          : "Look at the screen"
        color: root.foreground
        opacity: 0.7
        font.family: root.fontFamily
        font.pixelSize: Style.font.bodySmall
      }
    }

    Rectangle {
      width: Math.min(justificationText.implicitWidth""",
    ),
    (
        "    function onAuthenticationRequestCancelled() {\n      root.closing = true\n      closeTimer.restart()\n    }\n",
        """    function onAuthenticationRequestCancelled() {
      root.closing = true
      closeTimer.restart()
      // Cancelled by polkit (the asking program went away): end omaFace too.
      if (root.faceState === "choose" || root.faceState === "scanning") root.chooseFace("password")
    }
""",
    ),
]

# (upstream path relative to the shell plugins dir, file name in the plugin, patches)
FILES_40 = [
    ("lock/Service.qml", "Service.qml", LOCK_SERVICE),
    ("lock/LockView.qml", "LockView.qml", LOCK_VIEW),
    ("polkit/PolkitAgent.qml", "Polkit.qml", POLKIT),
    ("polkit/PolkitModel.js", "PolkitModel.js", []),
]

# Omarchy 4.5's lock service imports FingerprintModel.js; 4.0 has no such file.
FILES_45 = [
    ("lock/Service.qml", "Service.qml", LOCK_SERVICE_45),
    ("lock/LockView.qml", "LockView.qml", LOCK_VIEW),
    ("lock/FingerprintModel.js", "FingerprintModel.js", []),
    ("polkit/PolkitAgent.qml", "Polkit.qml", POLKIT),
    ("polkit/PolkitModel.js", "PolkitModel.js", []),
]

# Omarchy 4.6 (omacom/omarchy#19970) settles each password attempt once, so
# the success branch is a block.
LOCK_SERVICE_46 = _replace(
    LOCK_SERVICE_45,
    (
        "      if (result === PamResult.Success) root.finishUnlock()\n      else root.handlePasswordFailure()\n",
        (
            "      if (result === PamResult.Success) {\n        root.authenticatingPassword = false\n"
            "        root.pendingPassword = \"\"\n        root.finishUnlock()\n",
            """      if (result === PamResult.Success) {
        root.authenticatingPassword = false
        root.pendingPassword = ""
        if (!faceResetProc.running) faceResetProc.running = true
        root.finishUnlock()
""",
        ),
    ),
)

# On Omarchy 4.6 (omacom/omarchy#19884, #20099, #20141) the polkit
# dialog has no closing delay: dismissPolkit() hides it at once on success or
# cancel, and the card also asks for encrypted drives. omaFace keeps the card
# up for the check mark only when the face is what got you in.
_JUSTIFICATION_40 = "    Rectangle {\n      width: Math.min(justificationText.implicitWidth"
_JUSTIFICATION_46 = "    Rectangle {\n      // Waits for the agent with the mark when its line names it,"

POLKIT_46 = _replace(
    POLKIT,
    (
        "  function beginFlow() {\n    closeTimer.stop()\n    closing = false\n",
        (
            "  function beginFlow() {\n",
            """  property bool faceClosing: false

  Timer {
    id: faceCloseTimer
    interval: 520
    repeat: false
    onTriggered: {
      root.faceClosing = false
      root.dismissPolkit()
    }
  }

  function beginFlow() {
    faceCloseTimer.stop()
    faceClosing = false
    flowStartedAt = Date.now()
    faceState = "idle"
    pendingPassword = ""
    refreshFace()
""",
        ),
    ),
    (
        "    function onAuthenticationSucceeded() {\n      root.closing = true\n      closeTimer.restart()\n",
        (
            "    function onAuthenticationSucceeded() {\n      root.dismissPolkit()\n    }\n",
            """    function onAuthenticationSucceeded() {
      // Let the check mark draw when the face is what got you in.
      if (root.faceState === "success") {
        root.faceClosing = true
        faceCloseTimer.restart()
      } else root.dismissPolkit()
    }
""",
        ),
    ),
    (
        "  function cancelRequest() {\n    var flow = polkitAgent.flow\n    passwordInput.text = \"\"\n",
        (
            "  function cancelRequest() {\n    var flow = polkitAgent.flow\n",
            "  function cancelRequest() {\n    var flow = polkitAgent.flow\n    pendingPassword = \"\"\n    // Polkit's helper only learns of the cancel after PAM returns; tell the\n    // engine now so the wait (or the camera) ends at once.\n    if (faceState === \"choose\" || faceState === \"scanning\") chooseFace(\"password\")\n",
        ),
    ),
    (
        "    function onAuthenticationRequestCancelled() {\n      root.closing = true\n      closeTimer.restart()\n    }\n",
        (
            "    function onAuthenticationRequestCancelled() {\n      root.dismissPolkit()\n    }\n",
            """    function onAuthenticationRequestCancelled() {
      root.dismissPolkit()
      // Cancelled by polkit (the asking program went away): end omaFace too.
      if (root.faceState === "choose" || root.faceState === "scanning") root.chooseFace("password")
    }
""",
        ),
    ),
    # The justification box now opens with a comment instead of its width
    # line; the hint goes in front of it the same way.
    (
        _JUSTIFICATION_40,
        (
            _JUSTIFICATION_46,
            next(new for old, new in POLKIT if old == _JUSTIFICATION_40).replace(
                _JUSTIFICATION_40, _JUSTIFICATION_46
            ),
        ),
    ),
) + [
    (
        "  readonly property bool dialogVisible: (polkitAgent.isActive && !dismissed) || driveDevice !== \"\"\n",
        "  readonly property bool dialogVisible: (polkitAgent.isActive && !dismissed) || driveDevice !== \"\" || faceClosing\n",
    ),
    # Cancel shows up under the card when the pointer moves, where the face
    # hint is: put it below the hint instead of on top of it.
    (
        "      anchors.top: card.bottom\n      anchors.topMargin: Style.space(10)\n      radius: root.cornerRadius\n      color: cancelMouse.containsMouse",
        "      anchors.top: faceHint.visible ? faceHint.bottom : card.bottom\n      anchors.topMargin: faceHint.visible ? Style.space(6) : Style.space(10)\n      radius: root.cornerRadius\n      color: cancelMouse.containsMouse",
    ),
    # The coding agent's icon is in Omarchy's agents plugin, which is not
    # next to this copy of the dialog.
    (
        "    return Qt.resolvedUrl(\"../agents/assets/\" + currentAgent.mark + suffix)\n",
        "    return \"file://\" + Quickshell.env(\"OMARCHY_PATH\") + \"/shell/plugins/agents/assets/\" + currentAgent.mark + suffix\n",
    ),
]

FILES_46 = [
    ("lock/Service.qml", "Service.qml", LOCK_SERVICE_46),
    ("lock/LockView.qml", "LockView.qml", LOCK_VIEW),
    ("lock/FingerprintModel.js", "FingerprintModel.js", []),
    ("polkit/PolkitAgent.qml", "Polkit.qml", POLKIT_46),
    ("polkit/PolkitModel.js", "PolkitModel.js", []),
]

# build-plugin.py tries each set and uses the first whose anchors all match.
FILE_SETS = [("4.6", FILES_46), ("4.5", FILES_45), ("4.0", FILES_40)]
