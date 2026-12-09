# Ouvre un tunnel Cloudflare (quick tunnel) vers l'API PharmaMaroc (http://localhost:8000).
# Utilisation :  powershell -ExecutionPolicy Bypass -File scripts\tunnel.ps1
# Le tunnel reste actif tant que cette fenetre est ouverte.

$ErrorActionPreference = "Stop"

# 1. Trouver cloudflared.exe
$exe = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
if (-not (Test-Path $exe)) {
    $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($cmd) { $exe = $cmd.Source } else {
        Write-Host "cloudflared.exe introuvable. Installe-le avec : winget install Cloudflare.cloudflared" -ForegroundColor Red
        return
    }
}

# 2. Verifier que l'API tourne
try {
    $sante = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 10
    Write-Host "API locale OK (statut : $($sante.statut))" -ForegroundColor Cyan
} catch {
    Write-Host "L'API ne repond pas sur http://localhost:8000. Lance d'abord : docker compose up -d" -ForegroundColor Red
    return
}

# 3. Lancer cloudflared dans cette fenetre, avec un fichier de log
$log = Join-Path $env:TEMP "cloudflared.log"
Remove-Item $log -ErrorAction SilentlyContinue
if (Test-Path $log) {
    Write-Host "Attention : l'ancien log n'a pas pu etre efface (un autre cloudflared tourne peut-etre encore). Ferme son ancienne fenetre." -ForegroundColor Yellow
}
$proc = Start-Process -FilePath $exe `
    -ArgumentList "tunnel", "--url", "http://localhost:8000", "--logfile", "`"$log`"" `
    -NoNewWindow -PassThru

# 4. Attendre que l'adresse publique apparaisse dans le log (60 s max)
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) {
    Start-Sleep -Seconds 1
    if ($proc.HasExited) { break }
    if (Test-Path $log) {
        # On garde la DERNIERE adresse trouvee, en ignorant api.trycloudflare.com
        $adresses = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -AllMatches |
            ForEach-Object { $_.Matches } | ForEach-Object { $_.Value } |
            Where-Object { $_ -ne "https://api.trycloudflare.com" }
        if ($adresses) { $url = @($adresses)[-1] }
    }
}

if (-not $url) {
    Write-Host "Impossible de recuperer l'adresse du tunnel. Regarde le log : $log" -ForegroundColor Red
    return
}

Write-Host ""
Write-Host "==============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "   $url" -ForegroundColor Black -BackgroundColor Green
Write-Host ""
Write-Host "   Colle cette adresse dans ⚙️ de l'appli PharmaMaroc" -ForegroundColor Green
Write-Host ""
Write-Host "==============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "Le tunnel tourne. Ferme cette fenetre (ou Ctrl+C) pour l'arreter." -ForegroundColor Yellow

# 5. Laisser tourner tant que la fenetre est ouverte
Wait-Process -Id $proc.Id
