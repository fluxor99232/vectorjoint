; Inno Setup 6 script for the VectorJoint installer. Run by packaging\build_windows.ps1:
;   ISCC.exe /DVersion=0.1.0 /DRoot=<repository> packaging\windows\VectorJoint.iss
; Installs for the current user (no administrator rights needed; an administrator can choose
; all users), adds a Start menu entry, opens .vectorjoint projects and offers itself for
; .step/.stp files in "Open with".
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Root
  #define Root "..\.."
#endif

[Setup]
AppId={{3E2C4E7A-6F1B-4C55-9B0B-7A1D7C2F9E41}
AppName=VectorJoint
AppVersion={#Version}
AppPublisher=VectorJoint
DefaultDirName={autopf}\VectorJoint
DefaultGroupName=VectorJoint
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
OutputDir={#Root}\dist
OutputBaseFilename=VectorJoint-Setup
SetupIconFile={#Root}\build\VectorJoint.ico
UninstallDisplayIcon={app}\VectorJoint.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#Root}\dist\VectorJoint\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\VectorJoint"; Filename: "{app}\VectorJoint.exe"
Name: "{autodesktop}\VectorJoint"; Filename: "{app}\VectorJoint.exe"; Tasks: desktopicon

[Registry]
; .vectorjoint projects open in VectorJoint
Root: HKA; Subkey: "Software\Classes\.vectorjoint"; ValueType: string; ValueName: ""; ValueData: "VectorJoint.Project"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\VectorJoint.Project"; ValueType: string; ValueName: ""; ValueData: "VectorJoint Project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\VectorJoint.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\VectorJoint.exe,0"
Root: HKA; Subkey: "Software\Classes\VectorJoint.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\VectorJoint.exe"" ""%1"""
; STEP models: offered in "Open with", without taking them over
Root: HKA; Subkey: "Software\Classes\VectorJoint.Model"; ValueType: string; ValueName: ""; ValueData: "STEP 3D Model"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\VectorJoint.Model\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\VectorJoint.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.step\OpenWithProgids"; ValueType: string; ValueName: "VectorJoint.Model"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.stp\OpenWithProgids"; ValueType: string; ValueName: "VectorJoint.Model"; ValueData: ""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\VectorJoint.exe"; Description: "{cm:LaunchProgram,VectorJoint}"; Flags: nowait postinstall skipifsilent
