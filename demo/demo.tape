# Run from the repo root: vhs demo/demo.tape
Output demo/demo.gif

Set Shell bash
Set FontSize 16
Set Width 1280
Set Height 640
Set Padding 20
Set TypingSpeed 45ms
Set Theme "Catppuccin Mocha"

Hide
Type "export PATH=$PWD/bin:$PATH HOME=$(mktemp -d) PS1='\[\e[35m\]game \$\[\e[0m\] '" Enter
Type "python3 -I demo/make_demo.py $HOME && cd $HOME/game && clear" Enter
Sleep 500ms
Show

Type 'rewind search "axe hitbox"' Sleep 300ms Enter
Sleep 3.5s
Type "clear" Enter
Type "rewind read e1d68893#m2-m3" Sleep 300ms Enter
Sleep 3s
Type "clear" Enter
Type "git log --oneline -1" Enter
Sleep 1s
Type "rewind why HEAD" Sleep 300ms Enter
Sleep 5s
