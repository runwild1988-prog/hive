import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Hive on a phone (phone.py): turn it on, say where phones connect from, pair a phone with a short code, and see or
// remove the phones that are paired. The phone only ever shows a page served by this computer.
Dialog {
    id:phone
    required property var app
    property var status:({available:true,on:false,listen:"local",address:"",link:"",devices:[],pairing:false})
    property string code:""          // the pairing code being shown, if any
    property string qr:""            // a picture of the address for the phone's camera, when this computer can draw one
    property int minutes:10
    property string problem:""
    property bool busy:false
    function ask(action,more){problem="";if(app.api("phone",Object.assign({op:"phone",action:action},more || {})))busy=true}
    function day(seconds){return new Date(seconds*1000).toLocaleDateString(Qt.locale(),Locale.ShortFormat)}

    title:qsTr("Hive on your phone");anchors.centerIn:parent;width:660;modal:true;standardButtons:Dialog.Close
    onOpened:{code="";qr="";ask("status")}
    onClosed:{code="";qr=""}
    Connections {
        target:backend
        function onResult(tag,json){
            if(tag!=="phone")return
            phone.busy=false
            let value={};try{value=JSON.parse(json)}catch(e){}
            if(value.error){phone.problem=value.error;return}
            if(!value.devices)return
            phone.status=value
            if(value.code){phone.code=value.code;phone.qr=value.qr || "";phone.minutes=value.minutes || 10}
            else if(!value.pairing){phone.code="";phone.qr=""}     // used, expired or replaced
            if(!address.activeFocus)address.text=value.address || ""
        }
    }
    // While a code is on screen, look again every few seconds: the phone appears in the list as soon as it is paired.
    Timer {interval:3000;repeat:true;running:phone.visible && phone.code!=="" && !phone.busy;onTriggered:phone.ask("status")}

    ColumnLayout {
        width:parent.width;spacing:10
        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;color:phone.app.theme.muted;textFormat:Text.PlainText
            text:qsTr("Your phone opens a Hive page that this computer serves. You can read your projects, message your assistants and review stuck requests. Everything stays on this computer, which must be switched on.")}
        Label {visible:!phone.status.available;Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText
            text:qsTr("Phone access is not part of this copy of Hive.")}
        RowLayout {Layout.fillWidth:true;visible:phone.status.available
            Label {Layout.fillWidth:true;font.bold:true;textFormat:Text.PlainText
                text:phone.status.on?qsTr("Phone access is on"):qsTr("Phone access is off")}
            Button {objectName:"phoneSwitch";enabled:!phone.busy;highlighted:!phone.status.on
                text:phone.status.on?qsTr("Turn off"):qsTr("Turn on");onClicked:phone.ask(phone.status.on?"disable":"enable")}
        }
        Label {objectName:"phoneProblem";visible:phone.problem!=="";Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText;color:"#ff9fbf";text:phone.problem}

        ColumnLayout {Layout.fillWidth:true;visible:phone.status.available && phone.status.on;spacing:8
            Label {text:qsTr("Where phones connect from");font.bold:true}
            RadioButton {id:onlyHere;text:qsTr("Only through this computer (for Tailscale or a similar private link)");checked:phone.status.listen!=="lan"}
            RadioButton {id:homeNetwork;text:qsTr("Phones on my home network");checked:phone.status.listen==="lan"}
            Label {visible:homeNetwork.checked;Layout.fillWidth:true;wrapMode:Text.Wrap;color:phone.app.theme.muted;font.pixelSize:12;textFormat:Text.PlainText
                text:qsTr("On a home network the page is not encrypted, so use this only on a network you trust. A phone still needs a pairing code.")}
            RowLayout {Layout.fillWidth:true
                TextField {id:address;objectName:"phoneAddress";Layout.fillWidth:true;placeholderText:qsTr("Address your phone uses, if you have your own (https://…)")}
                Button {text:qsTr("Save");enabled:!phone.busy && (address.text.trim()!==(phone.status.address || "") || homeNetwork.checked!==(phone.status.listen==="lan"))
                    onClicked:phone.ask("configure",{listen:homeNetwork.checked?"lan":"local",address:address.text.trim()})}
            }
            Label {Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;textFormat:Text.PlainText;color:phone.app.theme.muted
                text:phone.status.link?qsTr("On the phone, open: %1").arg(phone.status.link)
                    :qsTr("No address to show yet. With Tailscale, serve port %1 of this computer and enter that address above.").arg(phone.status.port || 47930)}

            RowLayout {Layout.fillWidth:true
                Label {text:qsTr("Paired phones");font.bold:true;Layout.fillWidth:true}
                Button {objectName:"phonePair";text:phone.code?qsTr("New code"):qsTr("Pair a phone");highlighted:true;enabled:!phone.busy;onClicked:phone.ask("pair")}
            }
            Rectangle {visible:phone.code!=="";Layout.fillWidth:true;implicitHeight:pairing.implicitHeight+24;radius:9;color:phone.app.theme.panel;border.color:phone.app.theme.cyan
                RowLayout {id:pairing;anchors.fill:parent;anchors.margins:12;spacing:16
                    Image {visible:phone.qr!=="";source:phone.qr;Layout.preferredWidth:132;Layout.preferredHeight:132;fillMode:Image.PreserveAspectFit;smooth:false}
                    ColumnLayout {Layout.fillWidth:true;spacing:4
                        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText;color:phone.app.theme.muted
                            text:phone.qr?qsTr("Point the phone's camera at the picture, or open the address above, then type this code:"):qsTr("Open the address above on the phone, then type this code:")}
                        Label {objectName:"phoneCode";text:phone.code.slice(0,3)+" "+phone.code.slice(3);font.pixelSize:38;font.bold:true;font.letterSpacing:4;font.family:"JetBrains Mono";color:phone.app.theme.cyan
                            Accessible.name:qsTr("Pairing code %1").arg(phone.code.split("").join(" "))}
                        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText;color:phone.app.theme.muted;font.pixelSize:12
                            text:qsTr("Good for %1 minutes and one phone. Never give it to anyone you do not want reading your projects.").arg(phone.minutes)}
                    }
                }
            }
            Label {visible:!phone.status.devices.length && !phone.code;color:phone.app.theme.muted;text:qsTr("No phone is paired yet.")}
            Repeater {model:phone.status.devices
                RowLayout {
                    id:row
                    required property var modelData
                    Layout.fillWidth:true
                    Label {Layout.fillWidth:true;elide:Text.ElideRight;textFormat:Text.PlainText
                        text:qsTr("%1 · paired %2 · last used %3").arg(row.modelData.name).arg(phone.day(row.modelData.created)).arg(phone.day(row.modelData.seen))}
                    Button {text:qsTr("Remove");enabled:!phone.busy;onClicked:phone.ask("remove",{device:row.modelData.id})}
                }
            }
            Button {visible:phone.status.devices.length>1;text:qsTr("Sign out all phones");enabled:!phone.busy;onClicked:phone.ask("remove",{})}
        }
    }
}
