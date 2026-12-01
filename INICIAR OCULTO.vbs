' Roda o INICIAR AUTOMATICO.bat sem mostrar a janela preta.
' Usado pelo atalho da inicializacao do Windows. Para parar: PARAR SERVIDOR.bat
Set fso = CreateObject("Scripting.FileSystemObject")
pasta = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = pasta
sh.Run "cmd /c """ & pasta & "\INICIAR AUTOMATICO.bat""", 0, False
