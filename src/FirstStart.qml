import QtQuick

// The first thing a new person sees: about three seconds, once, before the setup form.
// The bee arrives, honeycomb grows around it, the name settles. For a blink the other side shows
// (violet, acid green, a grin) and is gone. Thin lines only, never a flash of the whole window.
Rectangle {
    id:intro
    property color base:"#0d1018"
    property color accent:"#66e3ed"
    property color ink:"#e1e8f5"
    property color muted:"#9aaac3"
    property string artwork:"qrc:/assets/hive-bee.png"
    readonly property color violet:"#bd78ff"
    readonly property color lime:"#b4ff57"
    readonly property color pink:"#ff66d8"

    property bool playing:false
    property bool hint:false      // the blink itself
    property bool hinted:false    // after it: one cell keeps the other side's colour
    property real beeIn:0
    property real cells:0
    property real titleIn:0
    property real taglineIn:0
    signal finished()

    function play(){hint=false;hinted=false;beeIn=0;cells=0;titleIn=0;taglineIn=0;opacity=1;playing=true;forceActiveFocus();timeline.restart()}
    function skip(){if(!playing || fade.running)return;timeline.stop();hint=false;fade.start()}

    color:base;opacity:0;visible:opacity>0
    Accessible.role:Accessible.Graphic
    Accessible.name:qsTr("Hive is starting. Click or press a key to skip.")
    Keys.onPressed:event=>{if(playing){event.accepted=true;skip()}}
    MouseArea {anchors.fill:parent;hoverEnabled:true;acceptedButtons:Qt.AllButtons;onPressed:intro.skip();onWheel:wheel=>wheel.accepted=true}

    readonly property real cx:width/2
    readonly property real cy:height/2-46
    readonly property real beeSize:Math.max(120,Math.min(176,height*0.22))

    Canvas {
        id:comb;anchors.fill:parent
        property real grown:intro.cells
        property bool hint:intro.hint
        property bool hinted:intro.hinted
        onGrownChanged:requestPaint()
        onHintChanged:requestPaint()
        onHintedChanged:requestPaint()
        onWidthChanged:requestPaint()
        onHeightChanged:requestPaint()
        onPaint:{
            let c=getContext("2d");c.reset()
            const r=intro.beeSize*0.2,w=Math.sqrt(3)*r,rings=7,other=["3,-1","-4,2","1,3"]
            c.lineWidth=1.2
            for(let q=-rings;q<=rings;q++)for(let s=-rings;s<=rings;s++){
                const d=Math.max(Math.abs(q),Math.abs(s),Math.abs(q+s))
                if(d<3 || d>rings)continue
                // Rings appear from the bee outwards and fade towards the edge.
                const shown=Math.max(0,Math.min(1,grown*(rings+1)-d))*(1-(d-2)/(rings-1))
                if(shown<=0)continue
                const x=intro.cx+w*(q+s/2),y=intro.cy+1.5*r*s,mine=other.indexOf(q+","+s)
                c.beginPath()
                for(let k=0;k<6;k++){const a=Math.PI/3*k+Math.PI/6;if(k)c.lineTo(x+(r-3)*Math.cos(a),y+(r-3)*Math.sin(a));else c.moveTo(x+(r-3)*Math.cos(a),y+(r-3)*Math.sin(a))}
                c.closePath()
                if(mine>=0 && hint){c.globalAlpha=0.22;c.fillStyle=intro.violet;c.fill();c.globalAlpha=0.8;c.strokeStyle=intro.lime}
                else if(mine===0 && hinted){c.globalAlpha=0.55;c.strokeStyle=intro.violet}
                else{c.globalAlpha=shown*0.34;c.strokeStyle=intro.accent}
                c.stroke()
            }
        }
    }

    Item {
        id:bee;width:intro.beeSize;height:width;x:intro.cx-width/2+(intro.hint?5:0);y:intro.cy-height/2
        opacity:Math.min(1,intro.beeIn*1.6);scale:0.62+0.38*intro.beeIn
        Rectangle {anchors.fill:parent;anchors.margins:-7;radius:width/2;color:"transparent";border.width:2
            border.color:intro.hint?intro.violet:intro.accent;opacity:0.75}
        Canvas {
            anchors.fill:parent
            Component.onCompleted:loadImage(intro.artwork)
            onImageLoaded:requestPaint()
            onWidthChanged:requestPaint()
            onPaint:{let c=getContext("2d");c.reset();c.save();c.beginPath();c.arc(width/2,height/2,width/2-1,0,Math.PI*2);c.clip();if(isImageLoaded(intro.artwork))c.drawImage(intro.artwork,0,0,width,height);c.restore()}
        }
    }
    // The grin: there for a blink, under the bee.
    Canvas {
        opacity:intro.hint?1:0;width:intro.beeSize*1.5;height:intro.beeSize*0.42;x:intro.cx-width/2;y:intro.cy+intro.beeSize*0.42
        onWidthChanged:requestPaint()
        onPaint:{let c=getContext("2d");c.reset();c.lineWidth=2.5;c.lineCap="round";c.strokeStyle=intro.lime;c.globalAlpha=0.85
            c.beginPath();c.moveTo(6,8);c.quadraticCurveTo(width/2,height*1.5,width-6,8);c.stroke()
            c.strokeStyle=intro.violet;c.beginPath();c.moveTo(2,14);c.lineTo(12,3);c.moveTo(width-2,14);c.lineTo(width-12,3);c.stroke()}
    }
    Rectangle {visible:intro.hint;x:intro.width*0.18;y:intro.cy+intro.beeSize*0.08;width:intro.width*0.4;height:2;color:intro.pink;opacity:0.5}

    Text {
        id:title;text:"HIVE";font.family:"JetBrains Mono";font.pixelSize:46;font.bold:true
        font.letterSpacing:26-14*intro.titleIn
        color:intro.hint?intro.pink:intro.ink;opacity:intro.titleIn
        x:intro.cx-width/2+font.letterSpacing/2+(intro.hint?-6:0);y:intro.cy+intro.beeSize/2+34
    }
    Text {
        text:qsTr("Your AI assistants, working together.");font.family:"JetBrains Mono";font.pixelSize:15
        color:intro.muted;opacity:intro.taglineIn
        anchors.horizontalCenter:parent.horizontalCenter;y:title.y+title.height+12+8*(1-intro.taglineIn)
    }
    Text {
        text:qsTr("Click or press a key to skip");font.family:"JetBrains Mono";font.pixelSize:11
        color:intro.muted;opacity:0.55*intro.taglineIn
        anchors.horizontalCenter:parent.horizontalCenter;anchors.bottom:parent.bottom;anchors.bottomMargin:22
    }

    SequentialAnimation {
        id:timeline
        ParallelAnimation {
            NumberAnimation {target:intro;property:"beeIn";from:0;to:1;duration:700;easing.type:Easing.OutBack}
            NumberAnimation {target:intro;property:"cells";from:0;to:1;duration:1500;easing.type:Easing.OutCubic}
            SequentialAnimation {
                PauseAnimation {duration:420}
                NumberAnimation {target:intro;property:"titleIn";from:0;to:1;duration:620;easing.type:Easing.OutCubic}
            }
            SequentialAnimation {
                PauseAnimation {duration:950}
                NumberAnimation {target:intro;property:"taglineIn";from:0;to:1;duration:500;easing.type:Easing.OutCubic}
            }
        }
        PauseAnimation {duration:260}
        PropertyAction {target:intro;property:"hint";value:true}
        PauseAnimation {duration:130}
        PropertyAction {target:intro;property:"hint";value:false}
        PropertyAction {target:intro;property:"hinted";value:true}
        PauseAnimation {duration:190}
        PropertyAction {target:intro;property:"hint";value:true}
        PauseAnimation {duration:70}
        PropertyAction {target:intro;property:"hint";value:false}
        PauseAnimation {duration:760}
        ScriptAction {script:fade.start()}
    }
    NumberAnimation {
        id:fade;target:intro;property:"opacity";to:0;duration:420;easing.type:Easing.InCubic
        onFinished:{intro.playing=false;intro.finished()}
    }
}
