import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root

  property string omarchyPath: Quickshell.env("OMARCHY_PATH")
  property var shell: null
  property var manifest: null

  readonly property string pluginDir: Qt.resolvedUrl(".").toString().replace(/^file:\/\//, "")
  readonly property string captureScript: pluginDir + "capture.sh"
  readonly property string askScript: pluginDir + "ask.sh"

  property bool opened: false
  property string attachedImage: ""
  property string attachedText: ""
  property string attachedSource: ""
  property string windowSummary: ""
  property string lastQuestion: ""
  property string answerText: ""
  property string extractedCode: ""
  property string errorText: ""
  property string statusText: ""
  property var history: []
  property bool copiedFeedback: false
  property bool copiedCodeFeedback: false

  readonly property bool hasAttachment: attachedImage.length > 0 || attachedText.length > 0
  readonly property bool hasBody: busy || answerText.length > 0 || errorText.length > 0
  readonly property bool busy: askProc.running

  property color background: Commons.Color.menu.background
  property color foreground: Commons.Color.menu.text
  property color border: Commons.Color.menu.border
  property var borderSpec: Border.surfaceSpec("menu", "border", border, Math.max(1, Style.space(2)))
  property color scrim: Commons.Color.menu.scrim
  property color accent: Commons.Color.accent
  readonly property int cornerRadius: Style.cornerRadius
  property int contentMargin: Style.spacing.panelPadding
  property int cardWidth: Math.min(Style.space(660), panel.width - Style.gapsOut * 2)
  property int maxCardHeight: Math.min(Style.space(620), panel.height - Style.gapsOut * 2)

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function open(payloadJson) {
    var payload = ({})
    try { payload = JSON.parse(payloadJson || "{}") } catch (e) { payload = ({}) }

    root.opened = true
    if (payload.ok) {
      root.applyCapturePayload(payload)
      if (payload.autoAsk) {
        root.askQuestion("Explain this error and give me the exact fix.")
      }
    }
    Qt.callLater(function() { promptField.forceActiveFocus() })
  }

  function close() {
    root.opened = false
  }

  function dismiss() {
    root.opened = false
    if (root.shell && typeof root.shell.hide === "function")
      root.shell.hide((root.manifest && root.manifest.id) || "hariom_joshi.onscreen-ai")
  }

  function toggle() {
    if (root.opened) root.dismiss()
    else root.open("{}")
  }

  function extractFirstCodeBlock(md) {
    var match = /```[a-zA-Z0-9_+-]*\n([\s\S]*?)```/.exec(md || "")
    return match ? match[1].replace(/\s+$/, "") : ""
  }

  function lineCount(text) {
    if (!text) return 0
    return text.split(/\r?\n/).length
  }

  function applyCapturePayload(payload) {
    if (!payload) return
    if (payload.cancelled) {
      if (!root.opened) root.opened = true
      Qt.callLater(function() { promptField.forceActiveFocus() })
      return
    }
    if (!payload.ok) {
      root.errorText = payload.error || "Capture failed"
      return
    }
    root.errorText = ""
    root.attachedImage = payload.image || ""
    root.attachedText = payload.ocr || ""
    root.attachedSource = payload.source || "screen"
    if (payload.window) root.windowSummary = payload.window
  }

  function captureScreen() {
    if (captureProc.running) return
    root.opened = false
    captureProc.command = [root.captureScript, "screen", "--from-ui"]
    captureProc.running = true
  }

  function captureClipboard() {
    if (captureProc.running) return
    captureProc.command = [root.captureScript, "clipboard"]
    captureProc.running = true
  }

  function clearContext() {
    root.attachedImage = ""
    root.attachedText = ""
    root.attachedSource = ""
    root.windowSummary = ""
  }

  function clearAll() {
    if (askProc.running) askProc.running = false
    root.clearContext()
    root.lastQuestion = ""
    root.answerText = ""
    root.extractedCode = ""
    root.errorText = ""
    root.statusText = ""
    root.history = []
    promptField.text = ""
    Qt.callLater(function() { promptField.forceActiveFocus() })
  }

  function submit() {
    var q = promptField.text.trim()
    if (!q) {
      if (root.hasAttachment) q = "Explain this error and give me the exact fix."
      else return
    }
    promptField.text = ""
    root.askQuestion(q)
  }

  function askQuestion(question) {
    if (askProc.running) askProc.running = false
    root.lastQuestion = question
    root.errorText = ""
    root.statusText = root.attachedImage ? strings.t("status.analyzing") : strings.t("status.thinking")

    var req = {
      question: question,
      image: root.attachedImage,
      context: root.attachedText,
      window: root.windowSummary,
      history: root.history
    }
    askProc.payload = JSON.stringify(req)
    askProc.stdinEnabled = true
    askProc.command = [root.askScript]
    askProc.running = true
  }

  function copyText(text, isCode) {
    if (!text) return
    Quickshell.execDetached(["bash", "-c", "printf '%s' \"$1\" | wl-copy", "onscreen-ai-copy", text])
    if (isCode) {
      root.copiedCodeFeedback = true
      copyCodeResetTimer.restart()
    } else {
      root.copiedFeedback = true
      copyResetTimer.restart()
    }
  }

  Timer {
    id: copyResetTimer
    interval: 1400
    onTriggered: root.copiedFeedback = false
  }

  Timer {
    id: copyCodeResetTimer
    interval: 1400
    onTriggered: root.copiedCodeFeedback = false
  }

  Process {
    id: captureProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var parsed = null
        try { parsed = JSON.parse(text.trim()) } catch (e) { parsed = null }
        root.opened = true
        if (parsed) root.applyCapturePayload(parsed)
        Qt.callLater(function() { promptField.forceActiveFocus() })
      }
    }
  }

  Process {
    id: askProc
    property string payload: ""
    onStarted: {
      if (stdinEnabled) {
        write(payload)
        payload = ""
        stdinEnabled = false
      }
    }
    stdout: SplitParser {
      onRead: function(line) {
        var trimmed = String(line || "").trim()
        if (!trimmed) return
        var ev = null
        try { ev = JSON.parse(trimmed) } catch (e) { return }
        if (ev.status) {
          root.statusText = String(ev.status)
        } else if (ev.done) {
          var ans = String(ev.answer || "")
          root.statusText = ""
          root.answerText = ans
          root.extractedCode = root.extractFirstCodeBlock(ans)
          root.history = root.history.concat([
            { role: "user", text: root.lastQuestion },
            { role: "assistant", text: ans }
          ]).slice(-6)
        } else if (ev.error) {
          root.statusText = ""
          root.errorText = String(ev.error)
        }
      }
    }
    onExited: function(exitCode) {
      if (exitCode !== 0 && !root.errorText && root.statusText) {
        root.statusText = ""
        root.errorText = "Request failed (exit " + exitCode + ")"
      }
    }
  }

  OverlayWindow {
    id: panel
    shown: root.opened
    WlrLayershell.namespace: "omarchy-onscreen-ai"

    Rectangle {
      anchors.fill: parent
      color: root.scrim
    }

    MouseArea {
      anchors.fill: parent
      onClicked: root.dismiss()
    }

    BorderSurface {
      id: card
      width: root.cardWidth
      height: Math.min(root.maxCardHeight, contentCol.implicitHeight + card.contentTopInset + card.contentBottomInset)
      radius: root.cornerRadius
      anchors.horizontalCenter: parent.horizontalCenter
      anchors.verticalCenter: parent.verticalCenter
      color: root.background
      borderSpec: root.borderSpec
      padding: root.contentMargin
      clip: true

      Behavior on height {
        NumberAnimation {
          duration: Style.duration(180)
          easing.type: Easing.Bezier
          easing.bezierCurve: Style.easeOut
        }
      }

      MouseArea { anchors.fill: parent; onClicked: {} }

      Column {
        id: contentCol
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: card.contentTopInset
        anchors.leftMargin: card.contentLeftInset
        anchors.rightMargin: card.contentRightInset
        spacing: Style.spacing.md

        // Top prompt row
        Row {
          id: inputRow
          width: parent.width
          spacing: Style.spacing.sm

          TextField {
            id: promptField
            width: parent.width - screenBtn.width - pasteBtn.width - askBtn.width - Style.spacing.sm * 3
            placeholderText: strings.t("placeholder")
            onAccepted: root.submit()

            Keys.onPressed: function(event) {
              if (event.key === Qt.Key_Escape) {
                if (root.busy) {
                  askProc.running = false
                  root.statusText = ""
                } else {
                  root.dismiss()
                }
                event.accepted = true
              } else if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_S) {
                root.captureScreen()
                event.accepted = true
              } else if ((event.modifiers & Qt.ControlModifier) && (event.modifiers & Qt.ShiftModifier) && event.key === Qt.Key_V) {
                root.captureClipboard()
                event.accepted = true
              } else if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_L) {
                root.clearAll()
                event.accepted = true
              }
            }
          }

          Button {
            id: screenBtn
            text: strings.t("btn.screen")
            bordered: true
            height: promptField.height
            onClicked: root.captureScreen()
          }

          Button {
            id: pasteBtn
            text: strings.t("btn.paste")
            bordered: true
            height: promptField.height
            onClicked: root.captureClipboard()
          }

          Button {
            id: askBtn
            text: root.busy ? strings.t("btn.stop") : strings.t("btn.ask")
            selected: !root.busy
            bordered: true
            height: promptField.height
            onClicked: {
              if (root.busy) {
                askProc.running = false
                root.statusText = ""
              } else {
                root.submit()
              }
            }
          }
        }

        // Attached screenshot / clipboard strip
        BorderSurface {
          id: attachCard
          visible: root.hasAttachment
          width: parent.width
          height: attachRow.implicitHeight + padding * 2
          padding: Style.spacing.sm
          radius: Math.max(4, root.cornerRadius - 2)
          color: Qt.darker(root.background, 1.25)
          borderSpec: Border.controlSpec("normal", root.foreground, root.accent)

          Row {
            id: attachRow
            anchors.fill: parent
            anchors.margins: attachCard.padding
            spacing: Style.spacing.md

            SizedImage {
              visible: root.attachedImage.length > 0
              url: root.attachedImage ? Util.fileUrl(root.attachedImage) : ""
              width: Style.space(64)
              height: Style.space(40)
              crop: true
            }

            Column {
              width: parent.width - (root.attachedImage ? Style.space(64) + Style.spacing.md : 0) - dropAttachBtn.width - Style.spacing.md
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(2)

              Text {
                textFormat: Text.PlainText
                width: parent.width
                text: {
                  var label = root.attachedSource === "clipboard" ? strings.t("context.clipboard") : strings.t("context.screen")
                  var lines = root.lineCount(root.attachedText)
                  if (lines > 0) label += " · " + strings.tn("context.lines", lines).arg(Commons.I18n.formatNumber(lines))
                  if (root.windowSummary) label += " · " + root.windowSummary
                  return label
                }
                color: root.accent
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                font.bold: true
                elide: Text.ElideRight
              }

              Text {
                textFormat: Text.PlainText
                visible: root.attachedText.length > 0
                width: parent.width
                text: root.attachedText.replace(/\s+/g, " ").slice(0, 140)
                color: root.foreground
                opacity: 0.72
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                elide: Text.ElideRight
              }
            }

            Button {
              id: dropAttachBtn
              text: "×"
              anchors.verticalCenter: parent.verticalCenter
              onClicked: root.clearContext()
            }
          }
        }

        // Status / Error / Answer block
        Column {
          visible: root.hasBody
          width: parent.width
          spacing: Style.spacing.sm

          Text {
            textFormat: Text.PlainText
            visible: root.statusText.length > 0
            width: parent.width
            text: root.statusText
            color: root.accent
            font.family: Style.font.family
            font.pixelSize: Style.font.body
          }

          Text {
            textFormat: Text.PlainText
            visible: root.errorText.length > 0
            width: parent.width
            wrapMode: Text.Wrap
            text: root.errorText
            color: Commons.Color.urgent
            font.family: Style.font.family
            font.pixelSize: Style.font.body
          }

          Flickable {
            id: answerFlick
            visible: root.answerText.length > 0
            width: parent.width
            height: Math.min(Style.space(360), answerEdit.implicitHeight)
            contentWidth: width
            contentHeight: answerEdit.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            WheelScroll {
              flickable: answerFlick
            }

            TextEdit {
              id: answerEdit
              width: answerFlick.width
              textFormat: TextEdit.PlainText
              readOnly: true
              selectByMouse: true
              wrapMode: TextEdit.Wrap
              text: root.answerText
              color: root.foreground
              selectionColor: Style.selectionFillFor(root.foreground, root.accent)
              selectedTextColor: root.foreground
              font.family: Style.font.family
              font.pixelSize: Style.font.body
            }
          }

          // Compact action footer when answer is shown
          Row {
            visible: root.answerText.length > 0
            width: parent.width
            spacing: Style.spacing.sm

            Button {
              id: copyBtn
              text: root.copiedFeedback ? strings.t("btn.copied") : strings.t("btn.copy")
              bordered: true
              onClicked: root.copyText(root.answerText, false)
            }

            Button {
              id: copyCodeBtn
              visible: root.extractedCode.length > 0
              text: root.copiedCodeFeedback ? strings.t("btn.copied") : strings.t("btn.copyCode")
              bordered: true
              onClicked: root.copyText(root.extractedCode, true)
            }

            Item {
              height: 1
              width: Math.max(0, parent.width - copyBtn.width - clearBtn.width - Style.spacing.sm * 2 - (copyCodeBtn.visible ? copyCodeBtn.width + Style.spacing.sm : 0))
            }

            Button {
              id: clearBtn
              text: strings.t("btn.clear")
              onClicked: root.clearAll()
            }
          }
        }

        // Subtle single-line shortcut hint when collapsed
        Text {
          textFormat: Text.PlainText
          visible: !root.hasBody
          width: parent.width
          text: strings.t("hint.shortcuts")
          color: root.foreground
          opacity: 0.48
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          elide: Text.ElideRight
        }
      }
    }
  }
}
