@echo off
rem Zapusk kross-sistemy GR1804 v DOSBox (Windows).
rem Papka s etim BAT-faylom montiruetsya kak disk C:.
rem V dialoge GR1804: lyubaya klavisha, imya zadachi LAB4 ili V1417,
rem variant 100, obem PZU 256 dlya LAB4 i 512 dlya V1417, schitat fayl Y.
cd /d "%~dp0"
start "" dos.exe -noconsole -c "mount c ." -c "c:" -c "rus" -c "gr1804"
