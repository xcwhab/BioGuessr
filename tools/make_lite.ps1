# Build a small offline copy of BioGuessr.
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\make_lite.ps1 -Dest D:\Bioguessr-lite
#
# The lite copy keeps single / daily / local duo / gacha / codex.
# It removes online, profile, admin and cloud sync.

param(
  [string]$Dest = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Dest) { $Dest = Join-Path (Split-Path -Parent $Root) "Bioguessr-lite" }

$htmlFiles = @(
  "index.html",
  "guess.html",
  "duo.html",
  "gacha.html",
  "codex.html"
)

# Runtime data only. species.json / manifests / build tools stay in the repo.
$dataFiles = @(
  "tree.js",
  "tree_ext.js",
  "collection.js",
  "coins.js",
  "codex.js",
  "gacha_rates.js",
  "name_sort.js",
  "protected.js",
  "extinct_effect.js"
)

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "data") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "assets\css") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "assets\codex") | Out-Null

foreach ($f in $htmlFiles) {
  Copy-Item (Join-Path $Root $f) (Join-Path $Dest $f) -Force
}
foreach ($f in $dataFiles) {
  Copy-Item (Join-Path $Root "data\$f") (Join-Path $Dest "data\$f") -Force
}

# Shared assets: protection styles, codex fallback images, favicon and all species photos.
Copy-Item (Join-Path $Root "assets\css\protected.css") (Join-Path $Dest "assets\css\protected.css") -Force
Copy-Item (Join-Path $Root "assets\css\extinct-encounter.css") (Join-Path $Dest "assets\css\extinct-encounter.css") -Force
Copy-Item (Join-Path $Root "assets\codex\*") (Join-Path $Dest "assets\codex") -Force -ErrorAction SilentlyContinue
Copy-Item (Join-Path $Root "assets\icon.svg") (Join-Path $Dest "assets\icon.svg") -Force
Copy-Item (Join-Path $Root "assets\icon-192.png") (Join-Path $Dest "assets\icon-192.png") -Force
Copy-Item (Join-Path $Root "assets\favicon.ico") (Join-Path $Dest "assets\favicon.ico") -Force
Copy-Item (Join-Path $Root "assets\images") (Join-Path $Dest "assets\images") -Recurse -Force
Copy-Item (Join-Path $Root "local_grant.html") (Join-Path $Dest "local_grant.html") -Force

# Strip cloud / online / profile dependencies from the static pages.
$utf8 = New-Object System.Text.UTF8Encoding($false)
foreach ($f in $htmlFiles) {
  $p = Join-Path $Dest $f
  $s = [System.IO.File]::ReadAllText($p, $utf8)
  $s = $s -replace '<script src="data/cloud_config\.js"></script>\s*', ''
  $s = $s -replace '<script src="data/cloud\.js"></script>\s*', ''
  $s = $s -replace 'href="profile\.html"', 'href="index.html"'
  $s = $s -replace 'href="profile\.html#history"', 'href="index.html"'
  if ($f -eq "index.html") {
    $s = [regex]::Replace($s, '(?s)<button class="menu-card" data-action="online">.*?</button>\s*', '')
    $s = $s -replace '(<a class="profile-btn"[^>]*?)>', '$1 style="display:none">'
  }
  if ($f -eq "duo.html") {
    $s = $s -replace '<button class="submit" id="settleReplay">查看复盘</button>\s*', ''
  }
  [System.IO.File]::WriteAllText($p, $s, $utf8)
}

$readme = @"
BioGuessr 本地精简版

打开 index.html 即可游玩：
- 单人 / 每日挑战 / 双人同屏 / 抽卡 / 图鉴
- 包含全部 573 个物种（含国一、国二、IUCN-灭绝）
- 没有在线匹配、管理员、云同步
- 所有图片和题库都在本地，不依赖网络

生态币：
- 双击 local_grant.html，点一下按钮即可注入 1 亿
- 只写 localStorage，不会上传

如果浏览器限制 file:// 读取，可在本目录启动：
  python -m http.server 8000
然后访问 http://localhost:8000
"@
[System.IO.File]::WriteAllText((Join-Path $Dest "README-lite.txt"), $readme, $utf8)

$size = (Get-ChildItem $Dest -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ("lite -> {0} ({1:N1} MB)" -f $Dest, ($size / 1MB))
