import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
Rectangle {
    id: screen
    color: "#101011"
    Image { anchors.fill: parent; source: "wallpaper.png"; fillMode: Image.PreserveAspectCrop; opacity: 0.32 }
    FontLoader { id: dotted; source: "Doto.ttf" }
    ColumnLayout {
        anchors.centerIn: parent
        width: 310
        spacing: 12
        Label {
            id: clock
            Layout.alignment: Qt.AlignHCenter
            color: "#f6f3f1"; font.family: dotted.name; font.pixelSize: 74
            text: Qt.formatTime(new Date(), "HH:mm")
            Timer { interval: 1000; repeat: true; running: true; onTriggered: clock.text = Qt.formatTime(new Date(), "HH:mm") }
        }
        TextField { id: account; Layout.fillWidth: true; placeholderText: "Имя пользователя"; text: userModel.lastUser || ""; onAccepted: password.forceActiveFocus() }
        TextField {
            id: password; Layout.fillWidth: true; placeholderText: "Пароль"; echoMode: TextInput.Password
            onAccepted: screen.login()
            Component.onCompleted: if (account.text) forceActiveFocus()
        }
        ComboBox {
            id: session; Layout.fillWidth: true; model: sessionModel; textRole: "name"
            currentIndex: sessionModel.lastIndex
        }
        Button { Layout.fillWidth: true; text: "Войти"; enabled: account.text.length > 0 && password.text.length > 0; onClicked: screen.login() }
        Label { id: result; color: "#ef9f9f" }
    }
    function login() { if (account.text && password.text && session.currentIndex >= 0) sddm.login(account.text,password.text,session.currentIndex) }
    Connections { target: sddm; function onLoginFailed() { result.text="Проверь имя и пароль"; password.clear(); password.forceActiveFocus() } }
}
