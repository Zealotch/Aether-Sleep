[Setup]
AppName=Aether Sleep
AppVersion=2.0.0
AppPublisher=Zealotch
DefaultDirName={autopf}\Aether Sleep
DefaultGroupName=Aether Sleep
OutputDir=Build_Outputs
OutputBaseFilename=AetherSleep_v2.0.0_Setup
Compression=lzma2/ultra
SolidCompression=yes
SetupIconFile=Hibernation APP\icon.ico
UninstallDisplayIcon={app}\AetherSleep.exe
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "Hibernation APP\dist\AetherSleep\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Aether Sleep"; Filename: "{app}\AetherSleep.exe"
Name: "{group}\Uninstall Aether Sleep"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Aether Sleep"; Filename: "{app}\AetherSleep.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AetherSleep.exe"; Description: "Launch Aether Sleep now"; Flags: nowait postinstall skipifsilent
