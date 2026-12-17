Option Explicit
Dim shell, fso, base, py
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
py = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe")
If Not fso.FileExists(py) Then py = "pyw.exe"
shell.Run Chr(34) & py & Chr(34) & " " & Chr(34) & fso.BuildPath(base, "server.py") & Chr(34), 0, False
