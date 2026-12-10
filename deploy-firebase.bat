@echo off
REM One-time setup: deploy the Qubix frontend to Firebase Hosting and connect GitHub for auto-deploy.
cd /d "%~dp0"
where firebase >nul 2>nul || (echo Firebase CLI missing. Install it with: npm install -g firebase-tools & pause & exit /b 1)
echo [1/4] Signing in to Firebase (a browser window may open)...
call firebase login || goto fail

set "PROJECT="
for /f "usebackq delims=" %%a in (`node -e "try{process.stdout.write(JSON.parse(require('fs').readFileSync('.firebaserc','utf8')).projects.default||'')}catch(e){}"`) do set "PROJECT=%%a"
if not "%PROJECT%"=="" goto have_project

echo.
echo Your Firebase projects:
call firebase projects:list
set /p "PROJECT=Type the project ID to use, or press Enter to create a new one: "
if not "%PROJECT%"=="" goto have_project
set "PROJECT=qubix-sa02-%RANDOM%"
echo Creating Firebase project %PROJECT% ...
call firebase projects:create %PROJECT% --display-name "Qubix SA02" || goto fail

:have_project
> .firebaserc echo {"projects":{"default":"%PROJECT%"}}
echo [2/4] Deploying the frontend to https://%PROJECT%.web.app ...
call firebase deploy --only hosting --project %PROJECT% || goto fail
echo.
echo [3/4] Connecting GitHub for auto-deploy on every push.
echo   Answer: repository = shivang5209/Qubix ; build script = No ;
echo           deploy on merge = Yes ; branch = main ; overwrite workflow files = Yes
call firebase init hosting:github --project %PROJECT% || goto fail
echo.
echo [4/4] Push the new files so GitHub can deploy:
git add .firebaserc .github || goto fail
git commit -m "ci: Firebase Hosting auto-deploy" && git push origin main
echo.
echo DONE. Your site: https://%PROJECT%.web.app
echo Run start-qubix-public.bat to share the live app.
pause
exit /b 0
:fail
echo.
echo FAILED - see the message above. Nothing was lost.
pause
exit /b 1
