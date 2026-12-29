; L'installateur de MusicSorter. Pour l'utilisateur en cours seulement : pas besoin d'être administrateur,
; et les mises à jour peuvent s'installer sans rien demander.
Unicode True
ManifestDPIAware true
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include WinVer.nsh
!include FileFunc.nsh

!define NOM "MusicSorter"
!define CLE "Software\Microsoft\Windows\CurrentVersion\Uninstall\MusicSorter"

Name "${NOM}"
OutFile "${SORTIE}"
InstallDir "$LOCALAPPDATA\Programs\MusicSorter"
InstallDirRegKey HKCU "Software\MusicSorter" "Dossier"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "MusicSorter ${VERSION}"
ShowInstDetails nevershow
ShowUninstDetails nevershow
AllowSkipFiles off

VIProductVersion "${V4}"
VIFileVersion "${V4}"
VIAddVersionKey /LANG=1036 "ProductName" "MusicSorter"
VIAddVersionKey /LANG=1036 "CompanyName" "MAT"
VIAddVersionKey /LANG=1036 "FileDescription" "Installation de MusicSorter"
VIAddVersionKey /LANG=1036 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1036 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1036 "LegalCopyright" "MAT"

!define MUI_ICON "${STAGE}\icone.ico"
!define MUI_UNICON "${STAGE}\icone.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${__FILEDIR__}\accueil.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "${__FILEDIR__}\accueil.bmp"
!define MUI_WELCOMEFINISHPAGE_BITMAP_STRETCH AspectFitHeight
!define MUI_ABORTWARNING
!define MUI_ABORTWARNING_TEXT "Arrêter l'installation de MusicSorter ?"
!define MUI_WELCOMEPAGE_TITLE "Installer MusicSorter ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "MusicSorter analyse ta musique, trouve son style et la range.$\r$\n$\r$\nTout est inclus, il n'y a rien d'autre à installer. Si tu avais déjà MusicSorter, tes réglages, ta bibliothèque et tes travaux enregistrés sont repris.$\r$\n$\r$\nFerme MusicSorter s'il est ouvert, puis clique sur Suivant."
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE DossierOK
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "C'est installé"
!define MUI_FINISHPAGE_TEXT "Tu trouveras MusicSorter dans le menu Démarrer. Les mises à jour se font ensuite depuis le logiciel."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Lancer MusicSorter"
!define MUI_FINISHPAGE_RUN_FUNCTION Lancer
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Mettre un raccourci sur le bureau"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION Bureau
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "French"

Function Lancer
  Exec '"$INSTDIR\MusicSorter.exe"'
FunctionEnd
Function Bureau
  CreateShortCut "$DESKTOP\MusicSorter.lnk" "$INSTDIR\MusicSorter.exe"
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "MusicSorter a besoin d'un Windows 64 bits." /SD IDOK
    Abort
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "MusicSorter a besoin de Windows 10 ou 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function DossierOK
  ClearErrors
  CreateDirectory "$INSTDIR"
  FileOpen $0 "$INSTDIR\essai.tmp" w
  ${If} ${Errors}
    MessageBox MB_ICONEXCLAMATION "Windows protège ce dossier. Choisis-en un autre, ou garde celui proposé."
    Abort
  ${EndIf}
  FileClose $0
  Delete "$INSTDIR\essai.tmp"
FunctionEnd

; Ferme MusicSorter proprement (il enregistre son travail), puis vérifie que ses fichiers sont libres.
; (On essaie de les ouvrir en écriture : Windows refuse tant qu'ils servent. Les renommer, lui, serait permis.)
!macro LIBRE fichier
  ${If} ${FileExists} "${fichier}"
    ClearErrors
    FileOpen $2 "${fichier}" a
    ${If} ${Errors}
      StrCpy $3 0
    ${Else}
      FileClose $2
    ${EndIf}
  ${EndIf}
!macroend
!macro FERMER un
Function ${un}Fermer
  ${IfNot} ${FileExists} "$INSTDIR\moteur\python313.dll"
    Return
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\MusicSorter.exe"
    nsExec::Exec /TIMEOUT=40000 '"$INSTDIR\MusicSorter.exe" --quitter'
    Pop $0
  ${EndIf}
  StrCpy $4 0
  recommencer:
  StrCpy $1 0
  encore:
    StrCpy $3 1
    !insertmacro LIBRE "$INSTDIR\moteur\python313.dll"
    !insertmacro LIBRE "$INSTDIR\MusicSorter.exe"
    ${If} $3 = 1
      Return
    ${EndIf}
    IntOp $1 $1 + 1
    Sleep 500
    IntCmp $1 20 0 encore 0
  ${If} $4 = 0
    StrCpy $4 1
    MessageBox MB_OKCANCEL|MB_ICONEXCLAMATION "MusicSorter est encore ouvert et ne se ferme pas tout seul.$\r$\n$\r$\nClique sur OK pour le fermer. Ton travail est enregistré au fur et à mesure." /SD IDOK IDOK forcer
    Abort
    forcer:
    nsExec::Exec /TIMEOUT=15000 'taskkill /F /T /IM MusicSorter.exe'
    Pop $0
    Goto recommencer
  ${EndIf}
  MessageBox MB_OK|MB_ICONSTOP "Impossible de fermer MusicSorter. Redémarre le PC, puis relance ce programme. Rien n'a été modifié." /SD IDOK
  Abort
FunctionEnd
!macroend
!insertmacro FERMER ""
!insertmacro FERMER "un."

; Mise à jour demandée par MusicSorter, mais impossible : on rouvre la version qui était là
Function .onInstFailed
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/RELANCE" $1
  ${IfNot} ${Errors}
  ${AndIf} ${FileExists} "$INSTDIR\MusicSorter.exe"
    Exec '"$INSTDIR\MusicSorter.exe"'
  ${EndIf}
FunctionEnd

Section "MusicSorter"
  SetOverwrite on
  DetailPrint "Fermeture de MusicSorter s'il est ouvert…"
  Call Fermer
  SetDetailsPrint textonly
  DetailPrint "Copie des fichiers…"
  SetDetailsPrint none
  ${If} ${FileExists} "$INSTDIR\moteur\moteur.json"
    RMDir /r "$INSTDIR\moteur"
  ${EndIf}
  RMDir /r "$INSTDIR\versions\${VERSION}"
  SetOutPath "$INSTDIR\moteur"
  File /r /x moteur.json "${STAGE}\moteur\*.*"
  File "${STAGE}\moteur\moteur.json"
  SetOutPath "$INSTDIR\versions\${VERSION}"
  File /r /x maj.json "${STAGE}\versions\${VERSION}\*.*"
  File "${STAGE}\versions\${VERSION}\maj.json"          ; en dernier : sans lui, la version est ignorée
  SetOutPath "$INSTDIR"
  File "${STAGE}\MusicSorter.exe"
  File "${STAGE}\demarrage.py"
  File "${STAGE}\icone.ico"
  WriteUninstaller "$INSTDIR\Desinstaller.exe"
  SetDetailsPrint both
  DetailPrint "Raccourcis…"

  CreateShortCut "$SMPROGRAMS\MusicSorter.lnk" "$INSTDIR\MusicSorter.exe"
  WriteRegStr HKCU "Software\MusicSorter" "Dossier" "$INSTDIR"
  WriteRegStr HKCU "${CLE}" "DisplayName" "MusicSorter"
  WriteRegStr HKCU "${CLE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLE}" "DisplayIcon" "$INSTDIR\MusicSorter.exe"
  WriteRegStr HKCU "${CLE}" "Publisher" "MAT"
  WriteRegStr HKCU "${CLE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CLE}" "UninstallString" '"$INSTDIR\Desinstaller.exe"'
  WriteRegStr HKCU "${CLE}" "QuietUninstallString" '"$INSTDIR\Desinstaller.exe" /S'
  WriteRegDWORD HKCU "${CLE}" "EstimatedSize" ${TAILLE}
  WriteRegDWORD HKCU "${CLE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLE}" "NoRepair" 1

  ; Double-clic sur une mise à jour (.msmaj)
  WriteRegStr HKCU "Software\Classes\.msmaj" "" "MusicSorter.MiseAJour"
  WriteRegStr HKCU "Software\Classes\MusicSorter.MiseAJour" "" "Mise à jour de MusicSorter"
  WriteRegStr HKCU "Software\Classes\MusicSorter.MiseAJour\DefaultIcon" "" "$INSTDIR\icone.ico"
  WriteRegStr HKCU "Software\Classes\MusicSorter.MiseAJour\shell\open\command" "" '"$INSTDIR\MusicSorter.exe" "%1"'
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'

  ; Lancé par MusicSorter lui-même (nouveau moteur) : il se rouvre tout seul
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/RELANCE" $1
  ${IfNot} ${Errors}
    Exec '"$INSTDIR\MusicSorter.exe"'
  ${EndIf}
SectionEnd

; Rien d'autre que nos propres fichiers n'est effacé, même si le dossier contient autre chose.
Section "Uninstall"
  Call un.Fermer
  RMDir /r "$INSTDIR\moteur"
  RMDir /r "$INSTDIR\versions"
  Delete "$INSTDIR\MusicSorter.exe"
  Delete "$INSTDIR\demarrage.py"
  Delete "$INSTDIR\demarrage.log"
  Delete "$INSTDIR\icone.ico"
  Delete "$INSTDIR\Desinstaller.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\MusicSorter.lnk"
  Delete "$DESKTOP\MusicSorter.lnk"
  DeleteRegKey HKCU "${CLE}"
  DeleteRegKey HKCU "Software\MusicSorter"
  DeleteRegKey HKCU "Software\Classes\.msmaj"
  DeleteRegKey HKCU "Software\Classes\MusicSorter.MiseAJour"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON1 "Garder tes réglages, tes corrections et tes travaux enregistrés, au cas où tu réinstalles MusicSorter ?$\r$\n$\r$\n(Ta musique n'est jamais touchée.)" /SD IDYES IDYES garde
  RMDir /r "$APPDATA\MusicSorter"
  garde:
SectionEnd
