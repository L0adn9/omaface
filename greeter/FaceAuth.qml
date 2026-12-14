pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Greetd

// omaFace login controller for Omarchy's greetd greeter.
//
// Coordinates a one-shot face-intent Unix socket with Quickshell.Services.Greetd:
//   - Starts one face scan when the login screen appears (keeping the password
//     field visible and immediately typeable).
//   - Typing any character or submitting a password cancels an active face scan
//     immediately so PAM falls straight through to the password prompt.
//   - Retrying after a wrong password creates a password-only session (never
//     re-triggering the camera unless the person presses Enter on an empty field
//     or clicks the omaFace mark).
//   - Only omaface-pam (root) talking to omaface.socket can satisfy PAM; this
//     socket communicates intent ("FACE" / "PASSWORD" / "CANCEL") and live UI
//     status only.
Item {
  id: root

  required property string user
  required property var session
  required property var password

  // Presentation state consumed by greeter.qml / Splash.qml.
  // Keep phase === "password" while scanning so Splash.qml leaves the password
  // field visible and editable at all times.
  property string phase: "password"
  property real progress: 0
  property string faceState: "idle"
  property string message: ""
  property bool faceLockedOut: false
  readonly property bool faceAvailable: user !== "" && !faceLockedOut && Greetd.available
  readonly property bool faceVisible: user !== "" && Greetd.available

  // Authentication state machine:
  //   idle | scanning | awaitingPassword | submitting | launching |
  //   cancellingForFace | cancellingForPassword
  property string authState: "idle"
  property string pendingPassword: ""
  property bool promptReady: false
  property bool faceArmed: false
  property var activeConn: null
  property bool ignoringPasswordChange: false

  readonly property string runtimeDir: Quickshell.env("XDG_RUNTIME_DIR") || ""
  readonly property string socketPath: runtimeDir !== "" ? runtimeDir + "/omaface-login.sock" : ""

  function cancelActiveConn() {
    if (!activeConn) return
    const conn = activeConn
    activeConn = null
    if (conn.connected) {
      conn.write("CANCEL\n")
      conn.flush()
      conn.connected = false
    }
  }

  function disarmFace() {
    faceArmed = false
    cancelActiveConn()
    faceIdleTimer.stop()
  }

  function beginFaceSession() {
    if (!faceAvailable || !intentServer.active) {
      authState = "idle"
      return
    }
    faceIdleTimer.stop()
    promptReady = false
    faceArmed = true
    authState = "scanning"
    faceState = "scanning"
    message = "look at the screen"
    password.failed = false
    Greetd.createSession(user)
  }

  function startFace() {
    if (!faceAvailable || !intentServer.active) return
    if (authState === "scanning" || authState === "submitting" || authState === "launching"
        || authState === "cancellingForFace" || authState === "cancellingForPassword") return
    if (password.text !== "") {
      ignoringPasswordChange = true
      password.clear()
      ignoringPasswordChange = false
    }
    password.failed = false
    if (Greetd.state === GreetdState.Inactive) {
      beginFaceSession()
    } else {
      authState = "cancellingForFace"
      promptReady = false
      faceState = "scanning"
      message = "look at the screen"
      Greetd.cancelSession()
      // Quickshell 0.3.2 (2b4501a, shipped on Omarchy 4.6.1) does not yet track
      // mCancelledResponses: cancelSession() sets state=Inactive synchronously
      // and later swallows greetd's `{"type":"success"}` reply silently without
      // emitting a QML signal (or mistakes it for ReadyToLaunch if createSession
      // was called immediately). Wait briefly so the cancel reply lands while
      // Quickshell is still Inactive; harmless once Quickshell updates past
      // the mCancelledResponses fix.
      cancelRestartTimer.restart()
    }
  }

  function submit(isAutoRepeat) {
    if (phase !== "password" || authState === "launching") return
    if (password.text === "") {
      if (!isAutoRepeat && faceAvailable) startFace()
      return
    }

    ignoringPasswordChange = true
    pendingPassword = password.take()
    ignoringPasswordChange = false

    disarmFace()
    faceState = "idle"
    message = ""
    phase = "progress"
    fakeProgress.restart()

    if (promptReady && Greetd.state === GreetdState.Authenticating) {
      authState = "submitting"
      promptReady = false
      const pw = pendingPassword
      pendingPassword = ""
      Greetd.respond(pw)
    } else if (authState === "scanning" || authState === "awaitingPassword") {
      // PAM is exiting omaface-pam and moving to pam_unix; onAuthMessage will
      // send pendingPassword as soon as the prompt arrives.
      authState = "submitting"
    } else if (authState === "cancellingForFace") {
      // A cancel_session is already in flight; wait for cancelRestartTimer to
      // finish settling before creating the password-only session.
      authState = "cancellingForPassword"
      cancelRestartTimer.restart()
    } else if (Greetd.state === GreetdState.Inactive) {
      authState = "submitting"
      Greetd.createSession(user)
    } else {
      authState = "cancellingForPassword"
      if (Greetd.state !== GreetdState.Inactive) Greetd.cancelSession()
      cancelRestartTimer.restart()
    }
  }

  function refuse() {
    cancelRestartTimer.stop()
    pendingPassword = ""
    promptReady = false
    disarmFace()
    faceState = "idle"
    message = ""
    password.failed = true
    phase = "password"
    authState = "idle"
    fakeProgress.stop()
    progress = 0
  }

  function handlePamLine(conn, line) {
    const text = String(line || "").trim()
    if (text === "") return

    if (text.indexOf("HELLO ") === 0) {
      const helloUser = text.slice(6).trim()
      if (faceArmed && authState === "scanning" && helloUser === root.user && root.password.text === "") {
        faceArmed = false
        activeConn = conn
        conn.write("FACE\n")
        conn.flush()
      } else {
        conn.write("PASSWORD\n")
        conn.flush()
        conn.connected = false
      }
      return
    }

    if (conn !== activeConn) return

    if (text === "STATUS scanning") {
      message = "look at the screen"
    } else if (text === "STATUS turn-left") {
      message = "\u2190  turn your head left"
    } else if (text === "STATUS turn-right") {
      message = "turn your head right  \u2192"
    } else if (text === "STATUS turn-back") {
      message = "face the camera again"
    } else if (text === "STATUS attention") {
      message = "open your eyes and look at the screen"
    } else if (text === "STATUS nomatch") {
      message = "not recognized yet…"
    } else if (text.indexOf("RESULT ") === 0) {
      const res = text.slice(7).trim()
      activeConn = null
      if (res === "ok") {
        faceState = "success"
        message = ""
      } else if (res === "locked-out") {
        faceLockedOut = true
        faceState = "failure"
        message = "too many attempts — use your password"
      } else if (res === "fail" || res.indexOf("fail ") === 0) {
        faceState = "failure"
        message = res.indexOf("spoof") !== -1 ? "not recognized as a live face" : "not recognized"
        faceIdleTimer.restart()
      } else if (res === "attention") {
        faceState = "idle"
        message = "open your eyes and look at the screen"
      } else {
        faceState = "idle"
        message = ""
      }
    }
  }

  SocketServer {
    id: intentServer
    active: root.socketPath !== ""
    path: root.socketPath
    handler: Socket {
      id: conn
      parser: SplitParser {
        onRead: line => root.handlePamLine(conn, line)
      }
      onConnectedChanged: {
        if (!connected && root.activeConn === conn) {
          root.activeConn = null
        }
      }
    }
  }

  Connections {
    target: root.password
    function onTextChanged() {
      if (root.ignoringPasswordChange || root.password.text === "" || root.authState === "launching") return
      if (root.authState === "cancellingForFace") {
        cancelRestartTimer.stop()
        root.authState = "idle"
        root.faceState = "idle"
        root.message = ""
        return
      }
      if (root.authState === "scanning" || root.faceArmed) {
        root.disarmFace()
        root.faceState = "idle"
        root.message = ""
        if (root.authState === "scanning") root.authState = "awaitingPassword"
      }
    }
  }

  Connections {
    target: Greetd

    function onAuthMessage(msg, error, responseRequired, echoResponse) {
      if (!responseRequired) return
      if (root.authState === "cancellingForFace" || root.authState === "cancellingForPassword") return
      root.faceArmed = false
      root.activeConn = null
      if (root.authState === "submitting") {
        if (root.pendingPassword === "") {
          Greetd.cancelSession()
          root.refuse()
          return
        }
        const pw = root.pendingPassword
        root.pendingPassword = ""
        root.promptReady = false
        Greetd.respond(pw)
        return
      }
      if (root.authState === "scanning" || root.authState === "awaitingPassword") {
        root.authState = "awaitingPassword"
        root.promptReady = true
        if (root.faceState === "scanning") root.faceState = "idle"
        if (root.message === "look at the screen") root.message = ""
        return
      }
      Greetd.cancelSession()
      root.refuse()
    }

    function onReadyToLaunch() {
      if (root.authState === "cancellingForFace" || root.authState === "cancellingForPassword") return
      const wasFace = root.authState === "scanning" || root.faceState === "success"
      root.pendingPassword = ""
      root.promptReady = false
      root.disarmFace()
      root.authState = "launching"
      root.message = ""
      if (wasFace) {
        root.faceState = "success"
        launchTimer.restart()
      } else {
        Greetd.launch(root.session, [], true)
      }
    }

    function onAuthFailure(msg) {
      if (root.authState === "cancellingForFace" || root.authState === "cancellingForPassword") return
      const wasSubmitting = root.authState === "submitting"
      root.pendingPassword = ""
      root.promptReady = false
      root.disarmFace()
      if (wasSubmitting) {
        root.refuse()
      } else {
        root.phase = "password"
        root.authState = "idle"
        fakeProgress.stop()
        root.progress = 0
        if (root.faceState === "scanning") root.faceState = "idle"
        if (root.message === "look at the screen") root.message = ""
      }
    }

    function onError(err) {
      console.warn("greetd:", err)
      if (root.authState === "cancellingForFace" || root.authState === "cancellingForPassword") return
      const wasSubmitting = root.authState === "submitting"
      root.pendingPassword = ""
      root.promptReady = false
      root.disarmFace()
      if (wasSubmitting) {
        root.refuse()
      } else {
        root.phase = "password"
        root.authState = "idle"
        fakeProgress.stop()
        root.progress = 0
        if (root.faceState === "scanning") root.faceState = "idle"
        root.message = ""
      }
    }

    function onStateChanged() {
      if (Greetd.state !== GreetdState.Inactive) return
      root.promptReady = false
    }
  }

  Timer {
    id: cancelRestartTimer
    interval: 150
    onTriggered: {
      if (Greetd.state !== GreetdState.Inactive) {
        restart()
        return
      }
      if (root.authState === "cancellingForFace") {
        root.beginFaceSession()
      } else if (root.authState === "cancellingForPassword") {
        root.authState = "submitting"
        Greetd.createSession(root.user)
      }
    }
  }

  Timer {
    id: startTimer
    interval: 350
    running: true
    onTriggered: {
      if (root.authState === "idle" && root.password.text === "" && root.faceAvailable) {
        root.startFace()
      }
    }
  }

  Timer {
    id: faceIdleTimer
    interval: 1200
    onTriggered: {
      if (root.faceState === "failure" && !root.faceLockedOut) {
        root.faceState = "idle"
      }
    }
  }

  Timer {
    id: launchTimer
    interval: 180
    onTriggered: {
      if (root.authState === "launching") {
        root.phase = "progress"
        fakeProgress.restart()
        Greetd.launch(root.session, [], true)
      }
    }
  }

  NumberAnimation {
    id: fakeProgress
    target: root
    property: "progress"
    from: 0
    to: 0.7
    duration: 15000
    easing.type: Easing.OutQuad
  }
}
