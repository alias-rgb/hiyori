' Starts Hiyori without a console window. The desktop, Start menu and startup shortcuts all point here.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
dist = root & "\app\node_modules\electron\dist\"
exe = dist & "Hiyori.exe"
If Not fso.FileExists(exe) Then exe = dist & "electron.exe"
If Not fso.FileExists(exe) Then
  MsgBox "Setup is not finished yet. Please run setup.bat first.", 48, "Hiyori"
  WScript.Quit 1
End If
sh.CurrentDirectory = root & "\app"
sh.Run """" & exe & """ """ & root & "\app""", 1, False
