"""omaFace additions to Omarchy's greetd login screen.

Each patch replaces one exact snippet of the upstream file in
/usr/share/omarchy/default/splash. Every `old` must appear exactly once,
otherwise build-greeter.py stops and leaves the existing greeter (or stock
fallback) untouched. Keep snippets small so upstream Omarchy edits elsewhere
never conflict.
"""

GREETER_SCRIPT = [
    (
        "exec systemd-cat --identifier=omarchy-greeter Hyprland --config /usr/share/omarchy/default/splash/greeter.lua",
        "exec systemd-cat --identifier=omarchy-greeter Hyprland --config @GREETER_DIR@/greeter.lua",
    ),
]

GREETER_LUA = [
    (
        'hl.exec_cmd("quickshell --path /usr/share/omarchy/default/splash/ui/greeter.qml; hyprctl dispatch \'hl.dsp.exit()\'")',
        'hl.exec_cmd("quickshell --path @GREETER_DIR@/ui/greeter.qml || : > \\"${XDG_RUNTIME_DIR:-/tmp}/omaface-greeter-qs-failed\\"; hyprctl dispatch \'hl.dsp.exit()\'")',
    ),
]

GREETER_QML = [
    (
        """  // password: the field. progress: while greetd checks it and starts the
  // session.
  property string phase: "password"
  readonly property Password password: Password {
    editable: root.phase === "password"
  }
  property real progress: 0
  property string pending: ""
""",
        """  // password: the field. progress: while greetd checks it and starts the
  // session. omaFace keeps phase === "password" while scanning so the field
  // stays visible and immediately typeable.
  readonly property string phase: faceAuth.phase
  readonly property Password password: Password {
    editable: root.phase === "password"
  }
  readonly property real progress: faceAuth.progress
  readonly property string message: faceAuth.message
  readonly property string faceState: faceAuth.faceState
  readonly property bool faceVisible: faceAuth.faceVisible
  readonly property bool faceAvailable: faceAuth.faceAvailable
""",
    ),
    (
        """  function submit() {
    if (phase !== "password") return
    pending = password.take()
    phase = "progress"
    fakeProgress.restart()
    Greetd.createSession(user)
  }
""",
        """  function submit(isAutoRepeat) {
    faceAuth.submit(!!isAutoRepeat)
  }

  function retryFace() {
    faceAuth.startFace()
  }
""",
    ),
    (
        """  function refuse() {
    pending = ""
    password.failed = true
    phase = "password"
    fakeProgress.stop()
    progress = 0
  }

  Connections {
    target: Greetd

    function onAuthMessage(message, error, responseRequired, echoResponse) {
      if (!responseRequired) return
      // PAM asks for the password once. Anything it asks after that (a new
      // password for an expired one, say) has no answer here.
      if (root.pending === "") {
        Greetd.cancelSession()
        root.refuse()
        return
      }
      Greetd.respond(root.pending)
      root.pending = ""
    }

    function onReadyToLaunch() {
      Greetd.launch(root.session, [], true)
    }

    function onAuthFailure(message) {
      root.refuse()
    }

    function onError(error) {
      console.warn("greetd:", error)
      root.refuse()
    }
  }
""",
        """  FaceAuth {
    id: faceAuth
    user: root.user
    session: root.session
    password: root.password
  }
""",
    ),
    (
        """  NumberAnimation {
    id: fakeProgress
    target: root
    property: "progress"
    from: 0
    to: 0.7
    duration: 15000
    easing.type: Easing.OutQuad
  }
""",
        "",
    ),
]

SPLASH_QML = [
    (
        """  // A boot hook's message, under the field or the bar.
  Text {
    x: (parent.width - width) / 2
    y: field.y + field.height + 24
    width: Math.min(implicitWidth, parent.width - 80)
    text: window.shell.message ?? ""
    textFormat: Text.PlainText
    elide: Text.ElideRight
    font.family: mono.name
    font.pixelSize: 16
    color: window.colors.foreground
  }
""",
        """  // A boot hook's message, under the field or the bar.
  Text {
    x: (parent.width - width) / 2
    y: field.y + field.height + 24
    width: Math.min(implicitWidth, parent.width - 80)
    text: window.shell.message ?? ""
    textFormat: Text.PlainText
    elide: Text.ElideRight
    font.family: mono.name
    font.pixelSize: 16
    color: window.colors.foreground
  }

  // omaFace mark beneath the password field and status line. Never shifts the
  // logo or field so the boot splash handoff stays pixel-identical.
  Item {
    visible: field.visible && !!window.shell.faceVisible
    width: 44
    height: 44
    x: (parent.width - width) / 2
    y: field.y + field.height + 58
    opacity: window.shell.faceAvailable ? (window.shell.faceState === "idle" ? 0.55 : 1) : 0.25

    FaceGlyph {
      anchors.fill: parent
      mode: window.shell.faceState ?? "idle"
      color: window.colors.foreground
      successColor: window.colors.accent
      errorColor: window.colors.error
    }

    MouseArea {
      anchors.fill: parent
      acceptedButtons: Qt.LeftButton
      cursorShape: window.shell.faceAvailable ? Qt.PointingHandCursor : Qt.ArrowCursor
      onClicked: if (window.shell.retryFace) window.shell.retryFace()
    }
  }
""",
    ),
    (
        """      } else if (action === "submit") {
        window.shell.submit()
      }""",
        """      } else if (action === "submit") {
        window.shell.submit(event.isAutoRepeat)
      }""",
    ),
]

COPY_UI_FILES = [
    "Eye.qml",
    "Keyboard.qml",
    "Layouts.qml",
    "Lock.qml",
    "Logo.qml",
    "Password.qml",
    "SplashColors.qml",
]

FILE_SETS = [
    (
        "4.6",
        [
            ("greeter", "greeter", GREETER_SCRIPT, 0o755),
            ("greeter.lua", "greeter.lua", GREETER_LUA, 0o644),
            ("ui/greeter.qml", "ui/greeter.qml", GREETER_QML, 0o644),
            ("ui/Splash.qml", "ui/Splash.qml", SPLASH_QML, 0o644),
        ],
    ),
]
