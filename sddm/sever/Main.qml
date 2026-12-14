pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: root

    width: 1280
    height: 720
    color: "#0c1521"

    readonly property color foreground: "#f4faff"
    readonly property color muted: "#c4d8eb"
    readonly property color surface: "#e0101f30"
    readonly property color outline: "#4b647b"
    readonly property color focusRing: "#80e6d1"
    readonly property bool russian: Qt.locale().name.startsWith("ru")
    readonly property bool wide: width >= 920 && width >= height * 1.28
    readonly property bool compact: height < 630
    readonly property int gutter: wide && !compact ? 36 : 14
    property date now: new Date()
    readonly property string day: now.toLocaleDateString(Qt.locale(), "dddd, d MMMM")
    property bool signingIn: false
    property string message: ""

    function label(ru: string, en: string): string {
        return russian ? ru : en
    }

    function submit() {
        if (!signIn.enabled)
            return

        message = ""
        signingIn = true
        sddm.login(username.text.trim(), password.text, session.currentIndex)
        password.clear()
    }

    Component.onCompleted: (username.text.length ? password : username).forceActiveFocus()

    Timer {
        interval: 1000
        running: true
        repeat: true
        onTriggered: root.now = new Date()
    }

    Connections {
        target: sddm

        function onLoginFailed() {
            root.signingIn = false
            if (!root.message)
                root.message = root.label("Не удалось войти. Проверьте имя и пароль.",
                                          "Sign-in failed. Check your username and password.")
            password.forceActiveFocus()
        }

        function onInformationMessage(message) {
            root.message = message
        }
    }

    Image {
        anchors.fill: parent
        source: "night.png"
        fillMode: Image.PreserveAspectCrop
    }

    Rectangle {
        anchors.fill: parent
        visible: !root.wide
        color: "#880b1929"
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.gutter
        spacing: root.compact ? 6 : 12

        RowLayout {
            Layout.fillWidth: true
            visible: !root.compact
            spacing: 12

            Image {
                source: "summit.svg"
                sourceSize.width: 36
                sourceSize.height: 32
            }

            Text {
                Layout.fillWidth: true
                text: sddm.hostName || root.label("Локальная система", "Local system")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.family: "Adwaita Sans"
                font.weight: Font.DemiBold
                font.pixelSize: 18
                color: root.foreground
            }
        }

        Flickable {
            id: loginArea

            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: Math.max(height, card.height)
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}

            Item {
                id: card

                x: Math.round((root.wide ? root.width / 4 - root.gutter : loginArea.width / 2) - width / 2)
                y: Math.round((loginArea.contentHeight - height) / 2)
                width: Math.min(344, loginArea.width - 4)
                height: form.implicitHeight

                ColumnLayout {
                    id: form

                    anchors.fill: parent
                    spacing: root.compact ? 9 : 14

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.bottomMargin: root.compact ? 6 : 26
                        spacing: 0

                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: Qt.formatTime(root.now, "HH:mm")
                            color: root.foreground
                            font.family: "Adwaita Sans"
                            font.pixelSize: root.compact ? 62 : 104
                            font.weight: Font.Medium
                            font.features: { "tnum": 1 }
                        }

                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: root.day.charAt(0).toUpperCase() + root.day.slice(1)
                            color: root.muted
                            font.family: "Adwaita Sans"
                            font.pixelSize: root.compact ? 16 : 21
                        }
                    }

                    LoginField {
                        id: username

                        symbol: "user.svg"
                        Accessible.name: root.label("Имя пользователя", "Username")
                        placeholderText: Accessible.name
                        text: userModel.lastUser
                        onAccepted: password.forceActiveFocus()
                    }

                    LoginField {
                        id: password

                        symbol: "lock.svg"
                        Accessible.name: root.label("Пароль", "Password")
                        placeholderText: root.label("Введите пароль", "Enter your password")
                        echoMode: TextInput.Password
                        passwordMaskDelay: 0
                        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                        onAccepted: root.submit()
                    }

                    ActionButton {
                        id: signIn

                        Layout.fillWidth: true
                        primary: true
                        enabled: !root.signingIn && username.text.trim().length > 0
                                 && session.currentIndex >= 0
                        text: root.signingIn ? root.label("Вход…", "Signing in…")
                                             : root.label("Войти", "Sign in")
                        onClicked: root.submit()
                    }

                    Text {
                        Layout.fillWidth: true
                        Layout.minimumHeight: 20
                        horizontalAlignment: Text.AlignHCenter
                        color: root.message ? "#ffb5af" : "#ffdb9d"
                        font.family: "Adwaita Sans"
                        font.pixelSize: 14
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        text: root.message || (keyboard.capsLock
                              ? root.label("Включён Caps Lock", "Caps Lock is on") : "")
                    }
                }
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: root.width >= 780 ? 2 : 1
            columnSpacing: 12
            rowSpacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Picker {
                    id: session

                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: 312
                    Layout.maximumWidth: 312
                    model: sessionModel
                    textRole: "name"
                    currentIndex: count > 0 ? Math.max(0, Math.min(sessionModel.lastIndex, count - 1)) : -1
                    Accessible.name: root.label("Сеанс", "Session")
                    displayText: Accessible.name + ": " + (currentText
                                 || root.label("нет сеансов", "no sessions"))
                    enabled: count > 0 && !root.signingIn
                }

                Picker {
                    id: layout

                    readonly property var activeLayout: keyboard.layouts[currentIndex]
                    Layout.minimumWidth: 64
                    Layout.maximumWidth: 140
                    model: keyboard.layouts
                    textRole: "longName"
                    currentIndex: keyboard.currentLayout
                    displayText: activeLayout?.shortName.toUpperCase() || currentText
                                 || root.label("Раскладка", "Layout")
                    Accessible.name: root.label("Раскладка клавиатуры", "Keyboard layout")
                    visible: keyboard.enabled && count > 0
                    enabled: count > 1 && !root.signingIn
                    popup.width: Math.max(layout.width, 174)
                    onActivated: function(index) { keyboard.currentLayout = index }
                }

                Item {
                    Layout.fillWidth: true
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8

                ActionButton {
                    icon.source: "restart.svg"
                    text: root.label("Перезагрузка", "Restart")
                    enabled: sddm.canReboot && !root.signingIn
                    onClicked: sddm.reboot()
                }

                ActionButton {
                    icon.source: "shutdown.svg"
                    text: root.label("Выключить", "Power off")
                    enabled: sddm.canPowerOff && !root.signingIn
                    onClicked: sddm.powerOff()
                }
            }
        }
    }

    component LoginField: TextField {
        id: field

        required property url symbol
        Layout.fillWidth: true
        leftPadding: 49
        rightPadding: 16
        font.family: "Adwaita Sans"
        font.pixelSize: 16
        verticalAlignment: TextInput.AlignVCenter
        color: root.foreground
        placeholderTextColor: root.muted
        selectionColor: root.focusRing
        selectedTextColor: root.color
        selectByMouse: true
        readOnly: root.signingIn

        Image {
            anchors.left: parent.left
            anchors.leftMargin: 15
            anchors.verticalCenter: parent.verticalCenter
            source: field.symbol
            sourceSize: Qt.size(20, 20)
        }

        background: Rectangle {
            implicitHeight: root.compact ? 44 : 54
            radius: 13
            color: root.surface
            border.color: field.activeFocus ? root.focusRing : root.outline
            Behavior on border.color { ColorAnimation { duration: 130 } }
        }
    }

    component ActionButton: Button {
        id: action

        property bool primary: false
        padding: 8
        horizontalPadding: 14
        spacing: 8
        font.family: "Adwaita Sans"
        font.pixelSize: primary ? 16 : 14
        font.weight: primary ? Font.DemiBold : Font.Medium
        palette.buttonText: primary && enabled ? root.color : root.foreground
        icon.width: 17
        icon.height: 17
        icon.color: root.foreground
        opacity: enabled ? 1 : (primary ? 0.85 : 0.6)

        background: Rectangle {
            implicitHeight: action.primary ? (root.compact ? 44 : 52) : 40
            radius: action.primary ? 13 : 10
            color: {
                if (!action.enabled)
                    return action.primary ? "#27525c" : root.surface
                if (action.primary)
                    return action.down ? "#55c8b3" : action.hovered ? "#a3f4e3" : root.focusRing
                return action.down ? "#293e52" : action.hovered ? "#213346" : root.surface
            }
            border.color: action.visualFocus ? root.foreground
                                           : action.primary ? "transparent" : root.outline
            border.width: action.visualFocus ? 2 : 1
            Behavior on color { ColorAnimation { duration: 130 } }
        }
    }

    component Picker: ComboBox {
        id: picker

        padding: 8
        leftPadding: 12
        spacing: 5
        font.family: "Adwaita Sans"
        font.pixelSize: 14
        palette.buttonText: root.foreground
        palette.text: root.foreground
        palette.highlightedText: root.foreground
        palette.window: "#131f2e"
        palette.base: "#131f2e"
        palette.light: "#213346"
        palette.midlight: "#334459"
        palette.mid: root.outline
        palette.highlight: "#26525a"

        indicator: Text {
            x: picker.width - width - picker.padding
            anchors.verticalCenter: picker.verticalCenter
            visible: picker.count > 1
            text: "▾"
            color: root.muted
            font.pixelSize: 13
        }

        contentItem: Text {
            text: picker.displayText
            textFormat: Text.PlainText
            font: picker.font
            color: root.foreground
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }

        background: Rectangle {
            implicitHeight: 40
            radius: 10
            color: picker.down || picker.hovered ? "#213346" : root.surface
            border.color: picker.visualFocus ? root.focusRing : root.outline
            border.width: picker.visualFocus ? 2 : 1
        }
    }
}
