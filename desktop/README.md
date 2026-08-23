# JoseTechManage Windows app

This is a small Windows launcher for the hosted JoseTechManage application. It opens the hosted site in the user's default browser, so updates and authentication remain managed by the server.

## Build locally

From the repository root in PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\desktop\build_windows.ps1
```

The executable is created at `dist/JoseTechManage.exe`.

To point a local build at another deployment:

```powershell
$env:JOSETECH_APP_URL = 'https://your-domain.example/'
.\desktop\build_windows.ps1
```

The GitHub Actions workflow builds the executable on Windows and publishes it as a GitHub release asset when a version tag such as `v1.0.0` is pushed.

## Show the download on the hosted site

To serve the executable directly from Vercel, copy the built file to `static/downloads/JoseTechManage.exe` before deployment. The welcome page uses this path by default.

For a GitHub release instead, set this Vercel environment variable after the tagged release is created:

```text
DESKTOP_APP_DOWNLOAD_URL=https://github.com/OWNER/REPOSITORY/releases/latest/download/JoseTechManage.exe
```

Redeploy Vercel after saving the variable. The welcome page will then show the real Windows `.exe` download link.