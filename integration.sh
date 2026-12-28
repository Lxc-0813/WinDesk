#!/bin/sh
set -eu
mkdir -p .build
d=$(mktemp -d "$PWD/.build/client.XXXXXXXX")
trap 'rm -rf "$d"' EXIT
app="$d/Test.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources"
cp desk.py "$app/Resources/"
cp host.example.json "$app/Resources/host.json"
cp mock.py "$app/Resources/mock.py"
echo 'exec /usr/bin/python3 -I "${0:h}/mock.py"' > "$app/Resources/ssh.zsh"
cat > "$d/Test.swift" <<'SWIFT'
import SwiftUI
import AppKit
@main struct Integration {
    @MainActor static func main(){
        print("Test",home,Bundle.main.resourceURL!)
        precondition(home.path.contains("client."))
        let s=Desk()
        func waitFor(_ label:String,_ fn:()->Bool){
            let d=Date().addingTimeInterval(13)
            while Date()<d{
                RunLoop.current.run(until:Date().addingTimeInterval(0.06));s.refresh()
                if fn(){print(label,"ok");return}
            }
            print(label,s.notice,s.latest?.stage ?? "",s.turns.flatMap{$0.events.map{$0.text}})
            exit(1)
        }
        s.ping()
        waitFor("init"){s.online}
        s.draft="测试中文";s.send()
        waitFor("stream"){s.busy && s.turns.first?.events.contains(where:{$0.text=="你好"})==true}
        waitFor("done"){s.latest?.status=="returned" && s.turns.last?.events.last?.text=="答复1"}
        let tid=s.selected
        s.draft="第二次";s.writable=true;s.send()
        waitFor("resume"){s.selected==tid && s.turns.count==2 && s.turns.last?.events.last?.text=="答复2"}
        s.newChat();precondition(!s.writable && s.turns.isEmpty)
        s.choose(initial,tid);precondition(s.turns.count==2)
        s.draft="slow";s.send()
        waitFor("running"){s.busy && s.turns.count==3 && s.latest?.turn_id != nil}
        s.stop()
        waitFor("stop"){s.latest?.status=="interrupted"}
        precondition(!s.turns.flatMap{$0.events}.contains(where:{$0.text.contains("PRIVATE_SAMPLE")}))
        print("PASS")
    }
}
SWIFT
swiftc -DTESTING -swift-version 5 -parse-as-library -module-cache-path "$PWD/.build/module-cache" Core.swift "$d/Test.swift" -o "$app/MacOS/Test"
HOME="$d" "$app/MacOS/Test"
