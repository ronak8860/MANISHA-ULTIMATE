#define MyAppName "MANISHA ULTIMATE"
#define MyAppVersion "0.2.0"
[Setup]
AppId={{9A34C4E7-3D20-4F72-9D0D-1A2B3C4D5E6F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\MANISHA ULTIMATE
DefaultGroupName=MANISHA ULTIMATE
OutputDir=..\release
OutputBaseFilename=MANISHA_Setup
ArchitecturesInstallIn64BitMode=x64
[Files]
Source: "..\dist\MANISHA.exe"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\MANISHA ULTIMATE"; Filename: "{app}\MANISHA.exe"
Name: "{autodesktop}\MANISHA ULTIMATE"; Filename: "{app}\MANISHA.exe"
[Run]
Filename: "{app}\MANISHA.exe"; Description: "Launch MANISHA"; Flags: postinstall nowait
