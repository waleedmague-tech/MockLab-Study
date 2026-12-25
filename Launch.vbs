Option Explicit
On Error Resume Next
Dim shell, fs, folder, home, gui, quote, code, env
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
home = shell.ExpandEnvironmentStrings("%USERPROFILE%") & "\.mocklab"
gui = home & "\venv\Scripts\pythonw.exe"
quote = Chr(34)
shell.CurrentDirectory = folder
Set env = shell.Environment("PROCESS")
env("PLAYWRIGHT_BROWSERS_PATH") = home & "\browsers"
env("PYTHONUTF8") = "1"
env("PYTHONDONTWRITEBYTECODE") = "1"
env("PYTHONNOUSERSITE") = "1"
env.Remove "PYTHONHOME"
env.Remove "PYTHONPATH"
If WScript.Arguments.Count > 1 Then WScript.Quit 3
If WScript.Arguments.Named.Exists("check") Then
    If Not fs.FileExists(folder & "\Setup.cmd") Or Not fs.FileExists(folder & "\panel.py") Then WScript.Quit 1
    If Not fs.FileExists(folder & "\panel_instance.py") Then WScript.Quit 1
    If Not fs.FileExists(gui) Then WScript.Quit 2
    WScript.Quit 0
ElseIf WScript.Arguments.Count > 0 Then
    WScript.Quit 3
End If
If Not fs.FileExists(gui) Or Not fs.FileExists(home & "\ollama\ollama.exe") Or Not fs.FileExists(home & "\models.json") Or _
    Not fs.FileExists(home & "\encoder\encoder.onnx") Or Not fs.FileExists(home & "\encoder\tokenizer.json") Or _
    Not fs.FileExists(home & "\clip\text_model_quantized.onnx") Or Not fs.FileExists(home & "\clip\vision_model_quantized.onnx") Or _
    Not fs.FileExists(home & "\clip\tokenizer.json") Or Not fs.FileExists(home & "\tessdata\eng.traineddata") Then
    Err.Clear
    code = shell.Run("%ComSpec% /d /c Setup.cmd", 0, True)
    If Err.Number <> 0 Or code <> 0 Or Not fs.FileExists(gui) Then WScript.Quit 1
End If
Err.Clear
shell.Run quote & gui & quote & " " & quote & folder & "\panel.py" & quote, 1, False
If Err.Number <> 0 Then WScript.Quit 1
