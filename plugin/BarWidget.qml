import QtQuick
import Quickshell.Io
import qs.Ui

// Opens the omaFace settings window. The service plugin owns the lock screen
// and polkit dialog; this bar mark is just a launcher that dims when no face
// is enrolled.
BarWidget {
  id: root
  moduleName: "io.github.l0adn9.omaface"

  // The last `omaface status --json` answer, or null before the first one and
  // when omaface is not installed. Only used to dim the mark; the settings
  // window still opens either way.
  property var omafaceStatus: null

  readonly property bool configured: {
    var status = root.omafaceStatus
    if (!status || !status.installed) return false
    return Array.isArray(status.appearances) && status.appearances.length > 0
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function refreshStatus() {
    if (!statusProc.running) statusProc.running = true
  }

  function openSettings() {
    if (root.bar) root.bar.run("omarchy-shell omaface settings")
    // The window toggles and can stay open for a while; read the state again
    // after the click so an enrollment made in it updates the mark.
    refreshTimer.restart()
  }

  Component.onCompleted: refreshStatus()

  Process {
    id: statusProc
    command: ["omaface", "status", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          root.omafaceStatus = JSON.parse(String(text || ""))
        } catch (error) {
          root.omafaceStatus = null
        }
      }
    }
  }

  // One-shot after the settings toggle, never running on an idle bar.
  Timer {
    id: refreshTimer
    interval: 1200
    repeat: false
    onTriggered: root.refreshStatus()
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰱻"
    dimmed: root.omafaceStatus !== null && !root.configured
    tooltipText: root.configured ? "omaFace settings" : "omaFace settings — no face enrolled"
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.LeftButton) root.openSettings()
    }
  }
}
